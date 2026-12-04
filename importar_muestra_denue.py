"""Importador histórico de muestra. Consulta DENUE y, si se ejecuta la fase de almacenamiento, escribe la respuesta en S3 y registra la muestra en PostgreSQL."""


import os
import re
import json
import boto3

from denue_bloqueo import bloqueo_importacion
import psycopg
import requests

from datetime import datetime, timezone
from getpass import getpass
from urllib.parse import quote

# =====================================
# CONFIGURACIÓN
# =====================================

BASE_URL = (
    "https://www.inegi.org.mx"
    "/app/api/denue/v1/consulta"
)

BUCKET = os.getenv("S3_BUCKET", "").strip()

if not BUCKET:
    raise SystemExit("Falta configurar S3_BUCKET")

TOKEN = os.getenv("DENUE_TOKEN", "").strip()

if not TOKEN:
    TOKEN = getpass("Token DENUE: ").strip()

if not TOKEN:
    raise SystemExit("Falta el token DENUE")


# =====================================
# 1. CONSULTAR INEGI
# =====================================

def descargar():
    """Consulta una muestra DENUE y devuelve sus registros o informa un error del proveedor."""
    print("Consultando establecimientos de Puebla...")

    parametros = [
        "21", "0", "0", "0", "0",
        "0", "0", "0", "0", "0",
        "1", "10", "0"
    ]

    url = (
        f"{BASE_URL}/BuscarAreaAct/"
        + "/".join(parametros)
        + "/" + quote(TOKEN, safe="")
    )

    try:
        respuesta = requests.get(url, timeout=60)
        respuesta.raise_for_status()
        datos = respuesta.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError(
            "No se pudo obtener una respuesta JSON válida de INEGI"
        ) from None

    if not isinstance(datos, list):
        raise ValueError(
            "Respuesta DENUE no válida o no autorizada"
        )

    if not datos:
        raise ValueError("La consulta no devolvió registros")

    print(f"Registros descargados: {len(datos)}")
    return datos


# =====================================
# 2. VALIDAR REGISTROS
# =====================================

def validar(datos):
    """Normaliza los registros de la muestra y comprueba que correspondan al catálogo esperado."""
    establecimientos = []
    identificadores = set()

    for dato in datos:
        if not isinstance(dato, dict):
            raise ValueError("Registro inválido")

        identificador = str(dato.get("Id") or "").strip()
        nombre = str(dato.get("Nombre") or "").strip()
        codigo = str(
            dato.get("CLASE_ACTIVIDAD_ID") or ""
        ).strip()
        actividad = str(
            dato.get("Clase_actividad") or ""
        ).strip()
        area = str(dato.get("AreaGeo") or "").strip()

        if not identificador or identificador in identificadores:
            raise ValueError("ID ausente o duplicado")

        if not re.fullmatch(r"21[0-9]{7}", area):
            raise ValueError(f"Área geográfica inválida: {area}")

        if not re.fullmatch(r"[0-9]{6}", codigo):
            raise ValueError(f"SCIAN inválido: {codigo}")

        if not actividad:
            raise ValueError("Descripción SCIAN ausente")

        identificadores.add(identificador)

        establecimientos.append({
            "id": identificador,
            "nombre": nombre,
            "municipio": area[:5],
            "scian": codigo,
            "actividad": actividad
        })

    print("Validación de establecimientos correcta")
    return establecimientos


# =====================================
# 3. GUARDAR EN S3 Y POSTGRESQL
# =====================================

def almacenar(datos, establecimientos):
    """Guarda la muestra original en S3 y persiste las filas normalizadas en PostgreSQL."""
    ahora = datetime.now(timezone.utc)
    fecha = ahora.strftime("%Y%m%d")
    periodo = f"prueba_api_{fecha}"

    ruta = f"pruebas/denue/{fecha}/muestra.json"
    ruta_s3 = f"s3://{BUCKET}/{ruta}"

    password = getpass("Contraseña de denue_app: ")

    with psycopg.connect(
        host="127.0.0.1",
        dbname="segmentacion_puebla",
        user="denue_app",
        password=password
    ) as conexion:

        with conexion.cursor() as cursor:

            cursor.execute("SELECT clave FROM municipios")
            municipios_validos = {
                fila[0].strip() for fila in cursor.fetchall()
            }

            for item in establecimientos:
                if item["municipio"] not in municipios_validos:
                    raise ValueError(
                        "Municipio no registrado: "
                        + item["municipio"]
                    )

            # Guardar respuesta original en S3
            s3 = boto3.client("s3")
            contenido = json.dumps(
                datos,
                ensure_ascii=False,
                indent=2
            ).encode("utf-8")

            s3.put_object(
                Bucket=BUCKET,
                Key=ruta,
                Body=contenido,
                ContentType="application/json"
            )

            print("Archivo guardado en:", ruta_s3)

            # Registrar la importación como prueba.
            # NO es un corte histórico oficial.
            cursor.execute(
                """
                INSERT INTO cortes_denue (
                    periodo, revision, url_fuente,
                    ruta_s3, estado
                )
                VALUES (%s, 1, %s, %s, 'procesando')
                ON CONFLICT (periodo, revision)
                DO UPDATE SET ruta_s3 = EXCLUDED.ruta_s3
                RETURNING id
                """,
                (
                    periodo,
                    BASE_URL + "/BuscarAreaAct",
                    ruta_s3
                )
            )

            corte_id = cursor.fetchone()[0]

            # Registrar las clases SCIAN
            for item in establecimientos:
                cursor.execute(
                    """
                    INSERT INTO actividades_scian
                    (codigo, descripcion)
                    VALUES (%s, %s)
                    ON CONFLICT (codigo)
                    DO UPDATE SET
                    descripcion = EXCLUDED.descripcion
                    """,
                    (item["scian"], item["actividad"])
                )

            # Registrar establecimientos sin duplicados
            for item in establecimientos:
                cursor.execute(
                    """
                    INSERT INTO establecimientos_corte
                    (corte_id, id_denue, nombre,
                     clave_municipio, codigo_scian)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (corte_id, id_denue)
                    DO UPDATE SET
                      nombre = EXCLUDED.nombre,
                      clave_municipio = EXCLUDED.clave_municipio,
                      codigo_scian = EXCLUDED.codigo_scian
                    """,
                    (
                        corte_id,
                        item["id"],
                        item["nombre"],
                        item["municipio"],
                        item["scian"]
                    )
                )

    print("Datos guardados correctamente en PostgreSQL")
    print("Importación de prueba finalizada")


# =====================================
# EJECUCIÓN
# =====================================

if __name__ == "__main__":
    try:
        with bloqueo_importacion():
            datos = descargar()
            establecimientos = validar(datos)
            almacenar(datos, establecimientos)

    except Exception as error:
        print("Error:", str(error))
        raise SystemExit(1)
