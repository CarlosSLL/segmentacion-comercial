"""Comprueba la edición oficial y prepara un corte de Puebla fuera de la API."""

# Proceso systemd para comprobar ediciones y preparar cortes. Coordina INEGI, PostgreSQL, S3 y ambos entrenadores bajo un candado; devuelve estado y registra intentos.

import argparse
import io
import json
import logging
import os
import re
import time
from contextlib import closing
from datetime import datetime, timezone

import boto3
import psycopg
from botocore.config import Config
from botocore.exceptions import ClientError, EndpointConnectionError, HTTPClientError, NoCredentialsError, PartialCredentialsError
from pypdf import PdfReader

import entrenar_kmeans_puebla as general
import entrenar_subgrupos as detalle
import importar_denue as denue
from denue_bloqueo import ImportacionOcupada, bloqueo_importacion, directorio_estado
from denue_solicitud import guardar_estado, intervalo, leer_estado, toca_comprobar
from reanudar_denue_jerarquia_corregida import extraer_municipio


FUENTE = "https://www.inegi.org.mx/contenidos/temas/directorio/doc/metodologia.pdf"
EDICION = r"20\d{2}-(?:0[1-9]|1[0-2])"
LOG = logging.getLogger(__name__)
ESPERAS = (900, 1800, 3600)
TOKEN_VENCIDO = {"ExpiredToken", "ExpiredTokenException", "RequestExpired"}
CONFIG_S3 = Config(connect_timeout=5, read_timeout=30, retries={"mode": "standard", "total_max_attempts": 3})


def consultar_edicion(sesion):
    # Solo se descarga el documento de metadatos en esta fase.
    """Lee la portada oficial limitada a 20 MiB; devuelve edición normalizada y PDF o falla ante una edición ambigua."""
    with sesion.get(FUENTE, stream=True, timeout=(10, 45)) as respuesta:
        respuesta.raise_for_status()
        documento = bytearray()
        for bloque in respuesta.iter_content(65536):
            documento.extend(bloque)
            if len(documento) > 20 * 1024**2:
                raise ValueError("Documento metodológico mayor que el límite de 20 MiB")
    portada = PdfReader(io.BytesIO(documento)).pages[0].extract_text()
    ediciones = set(re.findall(
        r"\bDENUE\s+(?:Interactivo\s+)?(0[1-9]|1[0-2])\s*/\s*(20\d{2})\b", portada
    ))
    if len(ediciones) != 1:
        raise ValueError("La portada del INEGI no identifica una edición DENUE inequívoca")
    mes, anio = ediciones.pop()
    return f"{anio}-{mes}", bytes(documento)


def recuperar_interrupciones(con):
    # El candado de EC2 está tomado. Los cortes de los scripts manuales tienen otra fuente.
    """Marca como fallidas las capturas inconclusas del worker y actualiza su registro de importación."""
    with con.transaction(), con.cursor() as cur:
        cur.execute(
            """UPDATE cortes_denue SET estado='error'
               WHERE url_fuente=%s AND periodo ~ '^(DENUE_[0-9]{4}-[0-9]{2}|CAP_[0-9]{4}-[0-9]{2}_[0-9]{8})$'
                 AND estado='procesando' RETURNING id""",
            (FUENTE,),
        )
        ids = [fila[0] for fila in cur.fetchall()]
        cur.execute(
            """UPDATE importaciones_log SET estado='error', fecha_fin=NOW(),
                   mensaje='Worker interrumpido. Se conserva la revisión para auditoría.'
               WHERE corte_id=ANY(%s::bigint[]) AND estado='iniciado'""",
            (ids,),
        )
    if ids:
        LOG.warning("Cortes del worker interrumpidos: %s", ids)


def ultima_edicion(con):
    """Compara la referencia configurada con las capturas publicadas del worker y devuelve la mayor."""
    with con.cursor() as cur:
        cur.execute(
            """SELECT MAX(CASE WHEN LEFT(periodo, 4) = 'CAP_' THEN SUBSTRING(periodo FROM 5 FOR 7)
                               ELSE SUBSTRING(periodo FROM 7) END) FROM cortes_denue
               WHERE estado='publicado' AND url_fuente=%s
                 AND periodo ~ '^(DENUE_[0-9]{4}-[0-9]{2}|CAP_[0-9]{4}-[0-9]{2}_[0-9]{8})$'""",
            (FUENTE,),
        )
        publicada = cur.fetchone()[0]
    base = os.getenv("DENUE_EDICION_BASE", "").strip()
    if (base and not re.fullmatch(EDICION, base)) or not (base or publicada):
        raise ValueError("Configura DENUE_EDICION_BASE con la edición comprobada, en formato AAAA-MM")
    return max(base, publicada or "")


def catalogos(con):
    """Verifica tablas del segundo nivel y devuelve claves de 217 municipios y clases SCIAN conocidas."""
    with con.cursor() as cur:
        cur.execute("SELECT to_regclass('submodelos_ml'), to_regclass('subclusters_municipales')")
        if not all(cur.fetchone()):
            raise RuntimeError("Las tablas existentes de segmentación detallada no están disponibles")
        cur.execute("SELECT clave FROM municipios ORDER BY clave")
        municipios = [fila[0].strip() for fila in cur.fetchall()]
        cur.execute("SELECT codigo FROM actividades_scian ORDER BY codigo")
        clases = {fila[0].strip() for fila in cur.fetchall()}
    if len(municipios) != 217 or len(set(municipios)) != 217:
        raise ValueError("Se requieren 217 municipios distintos en el catálogo")
    return municipios, clases


def insertar_municipio(con, corte, registros):
    """Inserta registros ya validados en una transacción. La PK de establecimientos rechaza duplicados dentro del corte."""
    with con.transaction(), con.cursor() as cur:
        clases = {codigo: descripcion for _, _, _, codigo, descripcion in registros}
        cur.executemany(
            """INSERT INTO actividades_scian(codigo,descripcion) VALUES (%s,%s)
               ON CONFLICT(codigo) DO NOTHING""",
            sorted(clases.items()),
        )
        # La PK rechaza duplicados entre municipios y revierte el lote.
        cur.executemany(
            """INSERT INTO establecimientos_corte
               (corte_id,id_denue,nombre,clave_municipio,codigo_scian) VALUES (%s,%s,%s,%s,%s)""",
            [(corte, ident, nombre, municipio, codigo) for ident, nombre, municipio, codigo, _ in registros],
        )
    return clases.keys()


def entrenar_y_publicar(con, corte, edicion, registros):
    # Ambos entrenamientos y la publicación comparten la misma transacción SQL.
    """Verifica cantidades y cobertura y confirma indicadores, modelos y publicación en una transacción PostgreSQL."""
    with con.transaction():
        with con.cursor() as cur:
            cur.execute(
                """SELECT COUNT(*), COUNT(DISTINCT clave_municipio) FROM establecimientos_corte
                   WHERE corte_id=%s""",
                (corte,),
            )
            if cur.fetchone() != (registros, 217):
                raise ValueError("El corte no contiene el total validado de los 217 municipios")
        denue.preparar_indicadores(con, corte)
        opciones = {"conn": con, "estado_requerido": "procesando"}
        municipios, sectores, X, periodo = general.cargar_y_validar(corte, **opciones)
        k, score, modelo, labels = general.evaluar(X)
        general.guardar(corte, municipios, sectores, X, periodo, k, score, modelo, labels, **opciones)
        padre, grupo, seleccion, subsectores, X = detalle.cargar(corte, **opciones)
        (k, score, modelo, labels, _, _), minimo = detalle.evaluar(X)
        detalle.guardar(corte, padre, grupo, seleccion, subsectores, k, score, modelo, labels, minimo, **opciones)
        with con.cursor() as cur:
            cur.execute(
                "UPDATE cortes_denue SET estado='publicado' WHERE id=%s AND estado='procesando'",
                (corte,),
            )
            if cur.rowcount != 1:
                raise RuntimeError("El corte dejó de estar en procesamiento")
            cur.execute(
                """UPDATE importaciones_log SET estado='completado', fecha_fin=NOW(), mensaje=%s
                   WHERE corte_id=%s AND estado='iniciado'""",
                (f"Captura API: {registros} establecimientos. Edición oficial de referencia: {edicion}.", corte),
            )


def actualizar(con, sesion, resultado):
    """Comprueba avance de edición antes de reservar un corte; si hay avance captura, archiva, valida y publica."""
    recuperar_interrupciones(con)
    previa = ultima_edicion(con)
    edicion, documento = consultar_edicion(sesion)
    resultado["edicion_referencia"] = edicion
    if edicion <= previa:
        return "sin_novedad"

    if not denue.TOKEN or not denue.BUCKET:
        raise RuntimeError("La importación requiere DENUE_TOKEN y S3_BUCKET")
    municipios, clases = catalogos(con)
    inicio = datetime.now(timezone.utc)
    fecha_captura = inicio.strftime("%Y%m%d")
    resultado["captura_iniciada_utc"] = inicio.isoformat()
    raiz = f"raw/denue/ediciones/{edicion}/capturas/{fecha_captura}"
    with closing(boto3.client("s3", config=CONFIG_S3)) as s3:
        comprobar_s3(s3)
        corte, revision = denue.registrar_corte(con, f"CAP_{edicion}_{fecha_captura}", raiz, url_fuente=FUENTE)
        resultado["corte_id"] = corte
        prefijo = f"{raiz}/rev-{revision}"
        s3.put_object(Bucket=denue.BUCKET, Key=f"{prefijo}/metodologia.pdf",
                      Body=documento, ContentType="application/pdf")
        for municipio in municipios:
            registros, resumen, originales = extraer_municipio(sesion, municipio, clases)
            if not registros:
                raise ValueError(f"{municipio}: la captura no contiene establecimientos")
            denue.guardar_json(s3, prefijo, f"{municipio}/cuantificar", resumen)
            denue.guardar_json(s3, prefijo, f"{municipio}/pagina_0000001_{len(registros):07d}", originales)
            clases.update(insertar_municipio(con, corte, registros))
            resultado["registros"] += len(registros)
        if consultar_edicion(sesion) != (edicion, documento):
            raise RuntimeError("El documento oficial cambió durante la captura")
        denue.guardar_json(s3, prefijo, "captura", {
            "tipo": "captura_api_vigente",
            "edicion_oficial_referencia": edicion,
            "fuente_edicion": FUENTE,
            "fuente_datos": denue.BASE + "/BuscarAreaAct",
            "inicio_utc": inicio.isoformat(),
            "fin_utc": datetime.now(timezone.utc).isoformat(),
            "registros": resultado["registros"],
        })
    entrenar_y_publicar(con, corte, edicion, resultado["registros"])
    return "publicado"


def comprobar():
    """Ejecuta un intento con conexiones y sesión propias; clasifica errores y registra duración, cantidad y estado."""
    inicio = time.monotonic()
    resultado = {"fecha": datetime.now(timezone.utc).isoformat(), "registros": 0, "estado": "error"}
    LOG.info(json.dumps({"fecha": resultado["fecha"], "estado": "comprobando"}))
    try:
        with general.conexion() as con, denue.sesion_http() as sesion:
            con.autocommit = True
            try:
                resultado["estado"] = actualizar(con, sesion, resultado)
            except Exception as exc:
                if "corte_id" in resultado:
                    try:
                        denue.marcar_error(con, resultado["corte_id"], mensaje_error(exc), solo_procesando=True)
                    except Exception as registro_exc:
                        LOG.error("No se guardó el error en PostgreSQL: %s", mensaje_error(registro_exc))
                raise
    except Exception as exc:
        resultado["error"] = mensaje_error(exc)
        resultado["tipo_error"] = clasificar_error(exc)
    finally:
        resultado["duracion_segundos"] = round(time.monotonic() - inicio, 2)
        LOG.info(json.dumps(resultado, ensure_ascii=False))
    return resultado


def mensaje_error(exc):
    """Redacta credenciales conocidas y traduce expiración de AWS en un mensaje operativo."""
    if clasificar_error(exc) == "aws_credenciales":
        return "AWS rechazó la sesión temporal o faltan credenciales. Revisa y renueva la sesión de AWS Academy."
    mensaje = str(exc)
    for secreto in (denue.TOKEN, os.getenv("DB_PASSWORD"), os.getenv("AWS_ACCESS_KEY_ID"),
                    os.getenv("AWS_SECRET_ACCESS_KEY"), os.getenv("AWS_SESSION_TOKEN")):
        if secreto:
            mensaje = mensaje.replace(secreto, "[OCULTO]")
    return f"{type(exc).__name__}: {mensaje}"[:1000]


def clasificar_error(exc):
    """Distingue fallos transitorios de INEGI, S3 o PostgreSQL, credenciales AWS y casos que requieren revisión."""
    if isinstance(exc, (NoCredentialsError, PartialCredentialsError)):
        return "aws_credenciales"
    if isinstance(exc, ClientError):
        codigo = exc.response.get("Error", {}).get("Code")
        estado = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
        if codigo in TOKEN_VENCIDO or codigo in {"InvalidToken", "InvalidAccessKeyId"}:
            return "aws_credenciales"
        if codigo in {"SlowDown", "ServiceUnavailable", "InternalError", "RequestTimeout"} or estado in {429, 500, 502, 503, 504}:
            return "s3_transitorio"
    if isinstance(exc, (EndpointConnectionError, HTTPClientError)):
        return "s3_transitorio"
    if isinstance(exc, psycopg.OperationalError):
        estado = exc.sqlstate
        if not estado or estado.startswith(("08", "40")) or estado in {"53300", "57P01", "57P02", "57P03"}:
            return "postgres_transitorio"
    if isinstance(exc, denue.ErrorConsultaDenue):
        return "inegi_transitorio" if exc.transitorio else "requiere_revision"
    if denue.consulta_transitoria(exc):
        return "inegi_transitorio"
    return "requiere_revision"


def comprobar_s3(s3):
    # ListObjectsV2 devuelve el código de error de AWS cuando el token caducó.
    """Lista como máximo un objeto del prefijo del worker para validar acceso sin escrituras."""
    s3.list_objects_v2(Bucket=denue.BUCKET, Prefix="raw/denue/ediciones/", MaxKeys=1)


def verificar():
    """Consulta capacidades de acceso y metadatos de lectura; el worker no reserva cortes, guarda objetos ni entrena en este modo."""
    with general.conexion() as con, denue.sesion_http() as sesion:
        con.read_only = True
        previa = ultima_edicion(con)
        municipios, _ = catalogos(con)
        edicion, _ = consultar_edicion(sesion)
        if not denue.BUCKET:
            raise RuntimeError("Configura S3_BUCKET para comprobar el acceso de lectura")
        with closing(boto3.client("s3", config=CONFIG_S3)) as s3:
            comprobar_s3(s3)
    return {"modo": "verificar", "edicion_referencia": edicion, "edicion_base": previa,
            "hay_edicion_posterior": edicion > previa, "municipios": len(municipios), "s3": "accesible"}


def programar_resultado(estado, resultado, ahora):
    """Actualiza próximos intentos y distingue última comprobación, último éxito y último error con backoff."""
    estado["ultima_comprobacion"] = resultado
    anticipar = intervalo()
    if resultado["estado"] == "error":
        estado["ultimo_error"] = resultado
        if resultado["tipo_error"].endswith("_transitorio"):
            intentos = estado.get("fallos_transitorios", 0)
            anticipar = ESPERAS[intentos] if intentos < len(ESPERAS) else max(anticipar, ESPERAS[-1])
            estado["fallos_transitorios"] = min(intentos + 1, len(ESPERAS))
        else:
            estado["fallos_transitorios"] = 0
    else:
        estado["ultima_comprobacion_exitosa"] = resultado
        estado["fallos_transitorios"] = 0
    estado["proxima_comprobacion"] = ahora + anticipar


def ejecutar_programado(ahora_forzado=False):
    """Procesa la señal si venció el intervalo y se obtuvo el candado; persiste el estado y devuelve código de salida."""
    directorio = directorio_estado()
    intervalo()
    try:
        with bloqueo_importacion():
            pendiente = directorio / "pendiente"
            if not ahora_forzado and not toca_comprobar(directorio, time.time()):
                pendiente.unlink(missing_ok=True)
                return 0
            estado = leer_estado(directorio)
            anterior = estado.get("ultima_comprobacion", {})
            if anterior.get("estado") == "comprobando":
                estado["ultimo_error"] = {**anterior, "estado": "error",
                                           "tipo_error": "interrupcion", "error": "Proceso interrumpido"}
            estado["ultima_comprobacion"] = {"fecha": datetime.now(timezone.utc).isoformat(), "estado": "comprobando"}
            estado["proxima_comprobacion"] = time.time() + ESPERAS[0]
            guardar_estado(directorio, estado)
            pendiente.unlink(missing_ok=True)
            resultado = comprobar()
            programar_resultado(estado, resultado, time.time())
            guardar_estado(directorio, estado)
            return int(resultado["estado"] == "error")
    except ImportacionOcupada:
        # La visita se agrupa en la siguiente activación del timer mientras haya un importador manual.
        (directorio / "pendiente").unlink(missing_ok=True)
        LOG.info("Ya hay una importación DENUE en curso")
        return 0


def main():
    """Interpreta --verificar o --ahora y ejecuta el modo pedido con su código de salida."""
    cli = argparse.ArgumentParser(description=__doc__)
    modos = cli.add_mutually_exclusive_group()
    modos.add_argument("--verificar", action="store_true")
    modos.add_argument("--ahora", action="store_true")
    args = cli.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        if args.verificar:
            LOG.info(json.dumps(verificar(), ensure_ascii=False))
            return 0
        return ejecutar_programado(args.ahora)
    except Exception as exc:
        LOG.error("%s", mensaje_error(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
