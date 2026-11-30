"""Comprueba la edición oficial y prepara un corte de Puebla fuera de la API."""

import io
import json
import logging
import os
import re
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import boto3
from pypdf import PdfReader

import entrenar_kmeans_puebla as general
import entrenar_subgrupos as detalle
import importar_denue as denue
from denue_solicitud import intervalo, toca_comprobar
from reanudar_denue_jerarquia_corregida import extraer_municipio


FUENTE = "https://www.inegi.org.mx/contenidos/temas/directorio/doc/metodologia.pdf"
EDICION = r"20\d{2}-(?:0[1-9]|1[0-2])"
LOG = logging.getLogger(__name__)


def consultar_edicion(sesion):
    # Solo se descarga el documento de metadatos en esta fase.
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
    with con.transaction(), con.cursor() as cur:
        cur.execute(
            """UPDATE cortes_denue SET estado='error'
               WHERE url_fuente=%s AND periodo ~ '^DENUE_[0-9]{4}-[0-9]{2}$'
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
    with con.cursor() as cur:
        cur.execute(
            """SELECT MAX(SUBSTRING(periodo FROM 7)) FROM cortes_denue
               WHERE estado='publicado' AND url_fuente=%s
                 AND periodo ~ '^DENUE_[0-9]{4}-[0-9]{2}$'""",
            (FUENTE,),
        )
        publicada = cur.fetchone()[0]
    base = os.getenv("DENUE_EDICION_BASE", "").strip()
    if (base and not re.fullmatch(EDICION, base)) or not (base or publicada):
        raise ValueError("Configura DENUE_EDICION_BASE con la edición comprobada, en formato AAAA-MM")
    return max(base, publicada or "")


def catalogos(con):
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
    with con.transaction():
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
                (f"Edición de referencia {edicion}. Captura validada: {registros} establecimientos.", corte),
            )


def actualizar(con, sesion, resultado):
    recuperar_interrupciones(con)
    previa = ultima_edicion(con)
    edicion, documento = consultar_edicion(sesion)
    resultado["edicion"] = edicion
    if edicion <= previa:
        return "sin_novedad"

    if not denue.TOKEN or not denue.BUCKET:
        raise RuntimeError("La importación requiere DENUE_TOKEN y S3_BUCKET")
    municipios, clases = catalogos(con)
    raiz = f"raw/denue/ediciones/{edicion}"
    with closing(boto3.client("s3")) as s3:
        corte, revision = denue.registrar_corte(con, f"DENUE_{edicion}", raiz, url_fuente=FUENTE)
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
    entrenar_y_publicar(con, corte, edicion, resultado["registros"])
    return "publicado"


def comprobar():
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
    finally:
        resultado["duracion_segundos"] = round(time.monotonic() - inicio, 2)
        LOG.info(json.dumps(resultado, ensure_ascii=False))
    return resultado


def mensaje_error(exc):
    mensaje = str(exc)
    for secreto in (denue.TOKEN, os.getenv("DB_PASSWORD")):
        if secreto:
            mensaje = mensaje.replace(secreto, "[OCULTO]")
    return f"{type(exc).__name__}: {mensaje}"[:1000]


def main():
    import fcntl  # El servicio se ejecuta en EC2 Linux.

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    directorio = Path(os.environ["DENUE_DIRECTORIO_ESTADO"])
    intervalo()  # Validar también cuando no hay comprobaciones previas.
    with (directorio / "worker.lock").open("a") as candado:
        try:
            fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            LOG.info("Otro worker tiene el candado DENUE")
            return 0
        ahora = time.time()
        if not toca_comprobar(directorio, ahora):
            (directorio / "pendiente").unlink(missing_ok=True)
            return 0
        (directorio / "ultima-comprobacion").touch()
        (directorio / "pendiente").unlink(missing_ok=True)
        return int(comprobar()["estado"] == "error")


if __name__ == "__main__":
    raise SystemExit(main())
