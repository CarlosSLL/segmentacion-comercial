"""Importación validada de establecimientos DENUE (Puebla) a S3 y PostgreSQL.

USO:
  python importar_denue.py --municipio 21001  # prueba (NO publica un corte)
  python importar_denue.py --todos             # captura completa (217 municipios)

Requiere un archivo .env con DENUE_TOKEN, S3_BUCKET y DB_PASSWORD.
No descarga ni sustituye los archivos históricos oficiales del INEGI.
"""

# Importador manual y biblioteca de captura DENUE. Valida filas y totales, guarda JSON comprimido en S3 y calcula indicadores en PostgreSQL. Usa credenciales del servidor.
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
import os
import re
import time
from urllib.parse import quote

import boto3
import psycopg
import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from denue_bloqueo import bloqueo_importacion

load_dotenv(override=True)
TOKEN = os.getenv("DENUE_TOKEN", "").strip()
BUCKET = os.getenv("S3_BUCKET", "").strip()
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_USER = os.getenv("DB_USER", "denue_app")
DB_NAME = os.getenv("DB_NAME", "segmentacion_puebla")
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
BASE = "https://www.inegi.org.mx/app/api/denue/v1/consulta"
PAGINA = 100  # Tamaño probado con Acajete
PAUSA = 0.3  # Trato conservador al servicio público


class ErrorConsultaDenue(RuntimeError):
    """Error controlado del cliente INEGI con clasificación transitoria y mensaje sanitizado."""
    def __init__(self, mensaje, transitorio):
        """Inicializa el estado que conserva este objeto durante su uso."""
        super().__init__(mensaje)
        self.transitorio = transitorio


def consulta_transitoria(exc):
    """Reconoce errores HTTP y de transporte que permiten reintentar una consulta DENUE."""
    if isinstance(exc, requests.HTTPError):
        return exc.response is not None and exc.response.status_code in {408, 429, 500, 502, 503, 504}
    return isinstance(exc, (requests.ConnectionError, requests.Timeout, requests.exceptions.RetryError,
                            requests.exceptions.ChunkedEncodingError))


def sesion_http():
    """Crea una sesión requests con reintentos y backoff para los GET de INEGI."""
    s = requests.Session()
    reintentos = Retry(
        total=4, connect=4, read=3,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    s.mount("https://", HTTPAdapter(max_retries=reintentos))
    return s


def api(s, *partes):
    # No imprimir la URL: el token va en el último segmento.
    """Construye una ruta DENUE con el token del servidor y exige una lista JSON. Enmascara la URL en errores reportados."""
    url = BASE + "/" + "/".join(
        quote(str(p), safe="") for p in (*partes, TOKEN)
    )
    try:
        r = s.get(url, timeout=(15, 90))
        r.raise_for_status()
        datos = r.json()
    except (requests.RequestException, ValueError) as exc:
        raise ErrorConsultaDenue(
            f"No se pudo consultar DENUE ({type(exc).__name__}); "
            "revisa la red, el token y el estado del servicio.",
            consulta_transitoria(exc),
        ) from None
    if not isinstance(datos, list):
        raise RuntimeError(
            "DENUE no devolvió una lista: " + str(datos).replace(TOKEN, "[OCULTO]")[:120]
        )
    time.sleep(PAUSA)
    return datos


def totales_por_sector(s, municipio):
    """Obtiene total municipal por sectores SCIAN no superpuestos.

    Cuantificar/0 devuelve una jerarquía de actividades (2, 3, 4... dígitos).
    No debemos sumar todos los niveles, ni exigir clases de seis dígitos.
    """
    filas = api(s, "Cuantificar", "0", municipio, "0")
    sectores = {}
    prefijos_ocupados = set()

    for fila in filas:
        if not isinstance(fila, dict):
            raise ValueError(f"Cuantificar: estructura inválida en {municipio}")
        if str(fila.get("AG", "")).strip() != municipio:
            raise ValueError(f"Cuantificar: municipio diferente de {municipio}")

        codigo = str(fila.get("AE", "")).strip()
        # Sectores individuales (46) o agrupados (31-33, 44-45, 48-49).
        if not re.fullmatch(r"\d{2}(?:-\d{2})?", codigo):
            continue

        texto_total = str(fila.get("Total", "")).strip()
        if not texto_total.isdigit():
            raise ValueError(f"Cuantificar: total inválido para sector {codigo}")
        if codigo in sectores:
            raise ValueError(f"Cuantificar: sector repetido: {codigo}")

        if "-" in codigo:
            primero, ultimo = map(int, codigo.split("-"))
            if primero > ultimo or ultimo - primero > 3:
                raise ValueError(f"Cuantificar: sector agrupado inválido: {codigo}")
            prefijos = {f"{n:02d}" for n in range(primero, ultimo + 1)}
        else:
            prefijos = {codigo}

        if prefijos_ocupados & prefijos:
            raise ValueError(
                f"Cuantificar devolvió sectores superpuestos para {municipio}. "
                "No es seguro sumarlos."
            )
        prefijos_ocupados.update(prefijos)
        sectores[codigo] = (int(texto_total), prefijos)

    if not sectores:
        muestra = [str(f.get("AE")) for f in filas[:10] if isinstance(f, dict)]
        raise ValueError(
            f"Cuantificar no devolvió sectores SCIAN para {municipio}; "
            f"primeras claves AE: {muestra}"
        )

    total = sum(cantidad for cantidad, _ in sectores.values())
    return total, sectores, filas


def obtener_pagina(s, municipio, inicio, fin):
    """Solicita el rango de establecimientos de un municipio sin guardar la respuesta."""
    return api(
        s, "BuscarAreaAct", "21", municipio[2:],
        "0", "0", "0", "0", "0", "0", "0", "0",
        str(inicio), str(fin), "0"
    )


def verificar_fila(f, municipio, ids):
    """Valida pertenencia municipal, ID único y SCIAN; añade el ID al conjunto y devuelve una fila normalizada."""
    if not isinstance(f, dict):
        raise ValueError("El establecimiento no es un objeto JSON")
    ident = str(f.get("Id") or "").strip()
    area = str(f.get("AreaGeo") or "").strip()
    scian = str(f.get("CLASE_ACTIVIDAD_ID") or "").strip()
    actividad = str(f.get("Clase_actividad") or "").strip()
    if not ident or ident in ids:
        raise ValueError(f"ID ausente o duplicado en {municipio}: {ident}")
    if not re.fullmatch(r"21\d{7}", area) or area[:5] != municipio:
        raise ValueError(f"Área geográfica inválida en {municipio}: {area}")
    if not re.fullmatch(r"\d{6}", scian) or not actividad:
        raise ValueError(f"SCIAN incompleto en {municipio}: {scian}")
    ids.add(ident)
    return ident, str(f.get("Nombre") or ""), municipio, scian, actividad


def guardar_json(s3, prefijo, nombre, datos):
    """Serializa y comprime el contenido original y lo escribe en el prefijo del corte en S3."""
    ruta = f"{prefijo}/{nombre}.json.gz"
    contenido = gzip.compress(
        json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    s3.put_object(
        Bucket=BUCKET, Key=ruta, Body=contenido,
        ContentType="application/json", ContentEncoding="gzip",
    )
    return ruta


def registrar_corte(con, periodo, ruta_base, *, url_fuente=BASE + "/BuscarAreaAct"):
    """Reserva una revisión en preparación y su registro de inicio en PostgreSQL."""
    with con.transaction():
        with con.cursor() as cur:
            cur.execute(
                "SELECT id FROM cortes_denue WHERE periodo=%s AND estado='publicado' LIMIT 1",
                (periodo,),
            )
            if cur.fetchone():
                raise RuntimeError("Ya existe una captura publicada para esta fecha; se omite")
            cur.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM cortes_denue WHERE periodo=%s",
                (periodo,),
            )
            revision = cur.fetchone()[0] + 1
            cur.execute(
                """INSERT INTO cortes_denue
                   (periodo, revision, url_fuente, ruta_s3, estado)
                   VALUES (%s,%s,%s,%s,'procesando') RETURNING id""",
                (periodo, revision, url_fuente, f"s3://{BUCKET}/{ruta_base}/rev-{revision}"),
            )
            cid = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO importaciones_log(corte_id, estado, mensaje) VALUES (%s,'iniciado',%s)",
                (cid, "Importación automática en progreso"),
            )
            return cid, revision


def importar_municipio(s, s3, con, corte_id, prefijo, municipio):
    """Descarga y valida páginas municipales, guarda originales y actualiza el corte preparado."""
    total_esperado, por_sector, resumen = totales_por_sector(s, municipio)
    guardar_json(s3, prefijo, f"{municipio}/cuantificar", resumen)
    print(f"  {municipio}: total esperado por sectores SCIAN = {total_esperado}", flush=True)
    ids, encontrados_por_sector = set(), Counter()
    recibidos = 0
    for inicio in range(1, total_esperado + 1, PAGINA):
        fin = min(inicio + PAGINA - 1, total_esperado)
        pagina = obtener_pagina(s, municipio, inicio, fin)
        if len(pagina) != fin - inicio + 1:
            raise ValueError(
                f"{municipio}: página {inicio}-{fin} incompleta "
                f"({len(pagina)} recibidos)"
            )
        registros = [verificar_fila(f, municipio, ids) for f in pagina]
        encontrados_por_sector.update(r[3][:2] for r in registros)
        guardar_json(s3, prefijo, f"{municipio}/pagina_{inicio:07d}_{fin:07d}", pagina)
        with con.transaction():
            with con.cursor() as cur:
                clases_unicas = {r[3]: r[4] for r in registros}
                cur.executemany(
                    """INSERT INTO actividades_scian(codigo, descripcion)
                       VALUES (%s,%s) ON CONFLICT(codigo) DO UPDATE
                       SET descripcion=EXCLUDED.descripcion
                       WHERE actividades_scian.descripcion IS DISTINCT FROM EXCLUDED.descripcion""",
                    list(clases_unicas.items()),
                )
                cur.executemany(
                    """INSERT INTO establecimientos_corte
                       (corte_id,id_denue,nombre,clave_municipio,codigo_scian)
                       VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT(corte_id,id_denue) DO UPDATE SET
                       nombre=EXCLUDED.nombre,
                       clave_municipio=EXCLUDED.clave_municipio,
                       codigo_scian=EXCLUDED.codigo_scian""",
                    [(corte_id, i, n, m, c) for i, n, m, c, _ in registros],
                )
        recibidos += len(registros)
    if recibidos != total_esperado:
        raise ValueError(f"{municipio}: total distinto de Cuantificar")
    # Comprobar el total de cada sector o grupo de sectores contra Cuantificar.
    diferencias = []
    prefijos_cubiertos = set()
    for codigo, (esperado, prefijos) in por_sector.items():
        prefijos_cubiertos.update(prefijos)
        real = sum(encontrados_por_sector[p] for p in prefijos)
        if esperado != real:
            diferencias.append((codigo, esperado, real))
    fuera_de_catalogo = set(encontrados_por_sector) - prefijos_cubiertos
    if diferencias or fuera_de_catalogo:
        raise ValueError(
            f"{municipio}: divergencia frente a Cuantificar; "
            f"sectores distintos (máx. 5): {diferencias[:5]}; "
            f"sectores no contemplados: {sorted(fuera_de_catalogo)}"
        )
    print(f"  {municipio}: validado ({recibidos} establecimientos)", flush=True)
    return recibidos


def preparar_indicadores(con, corte_id):
    """Agrega establecimientos por municipio y SCIAN y persiste sus porcentajes en la transacción del llamador."""
    with con.cursor() as cur:
        cur.execute(
            """WITH cuenta AS (
                   SELECT clave_municipio, codigo_scian, COUNT(*)::integer AS cantidad
                   FROM establecimientos_corte WHERE corte_id=%s
                   GROUP BY clave_municipio, codigo_scian
               ), total AS (
                   SELECT clave_municipio, SUM(cantidad) AS n
                   FROM cuenta GROUP BY clave_municipio
               )
               INSERT INTO indicadores_municipales
               (corte_id,clave_municipio,codigo_scian,cantidad,porcentaje)
               SELECT %s, c.clave_municipio, c.codigo_scian, c.cantidad,
                      ROUND((100.0*c.cantidad/t.n)::numeric, 4)
               FROM cuenta c JOIN total t USING(clave_municipio)
               ON CONFLICT(corte_id,clave_municipio,codigo_scian) DO UPDATE
               SET cantidad=EXCLUDED.cantidad, porcentaje=EXCLUDED.porcentaje""",
            (corte_id, corte_id),
        )


def publicar(con, corte_id):
    """Calcula indicadores y cambia a publicado el corte del importador manual en la misma transacción."""
    with con.transaction():
        preparar_indicadores(con, corte_id)
        with con.cursor() as cur:
            cur.execute("UPDATE cortes_denue SET estado='publicado' WHERE id=%s", (corte_id,))
            cur.execute(
                """UPDATE importaciones_log SET estado='completado', fecha_fin=NOW(),
                   mensaje='Captura API validada (no es una edición histórica oficial)'
                   WHERE corte_id=%s AND estado='iniciado'""",
                (corte_id,),
            )


def marcar_error(con, corte_id, error, *, solo_procesando=False):
    """Registra el fallo del corte y su log; opcionalmente exige que siga en procesamiento."""
    with con.transaction():
        with con.cursor() as cur:
            cur.execute(
                """UPDATE cortes_denue SET estado='error'
                   WHERE id=%s AND (NOT %s OR estado='procesando')""",
                (corte_id, solo_procesando),
            )
            if cur.rowcount != 1:
                return
            cur.execute(
                """UPDATE importaciones_log SET estado='error', fecha_fin=NOW(), mensaje=%s
                   WHERE corte_id=%s AND estado='iniciado'""",
                (str(error)[:1000], corte_id),
            )


def main():
    """Interpreta los modos municipal y estatal y coordina la importación manual bajo el candado del comando."""
    p = argparse.ArgumentParser()
    grupo = p.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--municipio", metavar="21XXX", help="Prueba con un municipio, sin publicar")
    grupo.add_argument("--todos", action="store_true", help="Procesar y publicar los 217 municipios")
    args = p.parse_args()
    if not TOKEN or not BUCKET or not DB_PASSWORD:
        raise SystemExit("Configura DENUE_TOKEN, S3_BUCKET y DB_PASSWORD en el archivo .env")
    if args.municipio and not re.fullmatch(r"21\d{3}", args.municipio):
        raise SystemExit("La clave municipal debe tener cinco dígitos y comenzar con 21")

    s = sesion_http()
    s3 = boto3.client("s3")
    ahora = datetime.now(timezone.utc).strftime("%Y%m%d")
    periodo = f"captura_api_{ahora}" if args.todos else f"test_{args.municipio}_{ahora}"
    raiz = f"raw/denue/api/{ahora}"

    with psycopg.connect(
        host=DB_HOST, dbname=DB_NAME, user=DB_USER,
        password=DB_PASSWORD, autocommit=True,
    ) as con:
        with con.cursor() as cur:
            cur.execute("SELECT clave FROM municipios ORDER BY clave")
            lista = [x[0].strip() for x in cur.fetchall()]
        if len(lista) != 217 or len(set(lista)) != 217:
            raise RuntimeError("La tabla municipios no tiene 217 claves distintas")
        municipios = lista if args.todos else [args.municipio]
        if municipios[0] not in lista or any(m not in lista for m in municipios):
            raise RuntimeError("El municipio indicado no está en el catálogo")
        corte_id, revision = registrar_corte(con, periodo, raiz)
        prefijo = f"{raiz}/rev-{revision}"
        try:
            acumulado = 0
            for pos, m in enumerate(municipios, 1):
                print(f"[{pos}/{len(municipios)}] Procesando municipio {m}", flush=True)
                acumulado += importar_municipio(s, s3, con, corte_id, prefijo, m)
            if args.todos:
                publicar(con, corte_id)
                print(f"Captura publicada: corte_id={corte_id}, registros={acumulado}")
            else:
                # Prueba deliberadamente no publicada para no confundir una
                # carga municipal con un conjunto completo del estado.
                with con.transaction():
                    with con.cursor() as cur:
                        cur.execute("UPDATE importaciones_log SET estado='prueba_validada', fecha_fin=NOW() WHERE corte_id=%s AND estado='iniciado'", (corte_id,))
                print(f"Prueba validada: corte_id={corte_id}, registros={acumulado}")
                print("No se publicaron indicadores: falta capturar los 217 municipios")
        except Exception as exc:
            marcar_error(con, corte_id, exc)
            raise


if __name__ == "__main__":
    try:
        with bloqueo_importacion():
            main()
    except Exception as exc:
        # No se imprimen direcciones de solicitud ni credenciales.
        print(f"ERROR {type(exc).__name__}: {str(exc).replace(TOKEN, '[OCULTO]')[:300]}")
        raise SystemExit(1)
