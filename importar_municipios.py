"""Carga el catálogo geográfico con requests y psycopg. Valida claves de Puebla y actualiza nombres en PostgreSQL; el comando adquiere el candado de importación."""


import re
import requests
import psycopg

from denue_bloqueo import bloqueo_importacion
from getpass import getpass

# Servicio oficial de INEGI
URL = "https://gaia.inegi.org.mx/wscatgeo/v2/mgem/21"

def importar_municipios():
    """Descarga el catálogo de Puebla, valida claves y aplica el upsert de municipios."""
    print("Consultando municipios de Puebla en INEGI...")

    # 1. Descargar datos automáticamente
    respuesta = requests.get(URL, timeout=60)
    respuesta.raise_for_status()

    datos = respuesta.json()
    registros = datos["datos"]

    # 2. Validar información antes de insertarla
    municipios = []

    for registro in registros:
        clave = registro["cvegeo"]
        nombre = registro["nomgeo"]

        if not re.fullmatch(r"21[0-9]{3}", clave):
            raise ValueError(f"Clave inválida: {clave}")

        if registro["cve_ent"] != "21" or not nombre:
            raise ValueError("Registro inválido o ajeno a Puebla")

        municipios.append((clave, nombre))

    claves = {clave for clave, _ in municipios}

    if len(municipios) != 217 or len(claves) != 217:
        raise ValueError(
            "Se esperaban 217 municipios únicos; "
            f"se recibieron {len(municipios)}"
        )

    print("Validación correcta: 217 municipios")

    # 3. Conectar a PostgreSQL
    password = getpass("Contraseña de denue_app: ")

    with psycopg.connect(
        host="127.0.0.1",
        dbname="segmentacion_puebla",
        user="denue_app",
        password=password
    ) as conexion:

        # 4. Guardar sin crear duplicados
        with conexion.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO municipios (clave, nombre)
                VALUES (%s, %s)
                ON CONFLICT (clave)
                DO UPDATE SET nombre = EXCLUDED.nombre
                """,
                municipios
            )

            cursor.execute("SELECT COUNT(*) FROM municipios")
            total = cursor.fetchone()[0]

        print(f"Municipios en PostgreSQL: {total}")

if __name__ == "__main__":
    try:
        with bloqueo_importacion():
            importar_municipios()
    except Exception as error:
        print(f"Error durante la importación: {error}")
        raise
