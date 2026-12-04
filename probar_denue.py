"""Cliente interactivo para probar operaciones DENUE. Obtiene parámetros del usuario, consulta INEGI y muestra resultados; oculta el token de las salidas controladas."""


import os
import re
import requests
from getpass import getpass
from urllib.parse import quote

# =====================================
# CONFIGURACIÓN
# =====================================

BASE_URL = "https://www.inegi.org.mx/app/api/denue/v1/consulta"

ENTIDAD = "21"  # Puebla

# Obtener el token desde las variables de entorno
TOKEN = os.getenv("DENUE_TOKEN", "").strip()

# Si no existe, solicitarlo sin mostrarlo
if not TOKEN:
    TOKEN = getpass("Ingresa tu token DENUE: ").strip()

if not TOKEN:
    raise SystemExit("ERROR: No proporcionaste un token.")

# =====================================
# FUNCIONES
# =====================================

def ocultar_token(texto):
    """Evita mostrar el token en los errores."""
    return str(texto).replace(TOKEN, "[TOKEN_OCULTO]")


def construir_url():
    """
    Construye la consulta BuscarAreaAct.

    Parámetros:
    Entidad, Municipio, Localidad, AGEB,
    Manzana, Sector, Subsector, Rama,
    Clase, Nombre, Inicio, Fin, Id, Token.
    """

    parametros = [
        ENTIDAD,  # Puebla
        "0",      # Todos los municipios
        "0",      # Todas las localidades
        "0",      # Todas las AGEB
        "0",      # Todas las manzanas
        "0",      # Todos los sectores
        "0",      # Todos los subsectores
        "0",      # Todas las ramas
        "0",      # Todas las clases SCIAN
        "0",      # Todos los nombres
        "1",      # Registro inicial
        "10",     # Registro final
        "0"       # Todos los identificadores
    ]

    ruta = "/".join(parametros)

    return (
        f"{BASE_URL}/BuscarAreaAct/"
        f"{ruta}/{quote(TOKEN, safe='')}"
    )


def mostrar_error(datos):
    """Muestra información útil del error de INEGI."""

    print("\nLa API no devolvió una lista.")

    if isinstance(datos, dict):

        print("Tipo de respuesta: diccionario")
        print("Claves recibidas:", list(datos.keys()))

        claves_error = [
            "Message",
            "message",
            "Mensaje",
            "mensaje",
            "Error",
            "error",
            "detail",
            "ExceptionMessage"
        ]

        encontrado = False

        for clave in claves_error:
            if clave in datos:
                mensaje = ocultar_token(datos[clave])
                print(f"{clave}: {mensaje[:500]}")
                encontrado = True

        if not encontrado:
            print("No se encontró un mensaje de error conocido.")

    elif isinstance(datos, str):
        print("Respuesta:", ocultar_token(datos[:500]))

    else:
        print("Tipo recibido:", type(datos).__name__)


def consultar_denue():
    """Consulta establecimientos del estado de Puebla."""

    print("=" * 50)
    print("CONSULTA API DENUE - INEGI")
    print("Estado: Puebla (21)")
    print("=" * 50)

    url = construir_url()

    try:
        print("\nConectando con INEGI...")

        respuesta = requests.get(
            url,
            headers={"Accept": "application/json"},
            timeout=(10, 60)
        )

        print("Código HTTP:", respuesta.status_code)
        print(
            "Content-Type:",
            respuesta.headers.get("Content-Type", "No informado")
        )

        if respuesta.status_code != 200:
            print("La solicitud HTTP no fue exitosa.")
            return

        # Convertir la respuesta a JSON
        try:
            datos = respuesta.json()

        except ValueError:
            print("ERROR: INEGI no devolvió JSON válido.")
            print(
                "Inicio de respuesta:",
                ocultar_token(respuesta.text[:300])
            )
            return

        print("Tipo JSON:", type(datos).__name__)

        # Validar la estructura de la respuesta
        if not isinstance(datos, list):
            mostrar_error(datos)
            return

        if len(datos) == 0:
            print("La consulta no devolvió establecimientos.")
            return

        print(
            f"\nEstablecimientos recibidos: {len(datos)}"
        )

        # =====================================
        # MOSTRAR LOS ESTABLECIMIENTOS
        # =====================================

        for numero, negocio in enumerate(datos, start=1):

            if not isinstance(negocio, dict):
                print(f"Registro {numero}: formato inválido")
                continue

            identificador = negocio.get("Id")
            nombre = negocio.get("Nombre")
            actividad = negocio.get("Clase_actividad")
            codigo_scian = str(
                negocio.get("CLASE_ACTIVIDAD_ID") or ""
            )
            area_geo = str(
                negocio.get("AreaGeo") or ""
            )

            # La clave municipal usa los primeros 5 dígitos
            municipio = area_geo[:5]

            print("\n" + "-" * 50)
            print(f"ESTABLECIMIENTO {numero}")
            print("-" * 50)

            print("ID:", identificador)
            print("Nombre:", nombre)
            print("Actividad:", actividad)
            print("Código SCIAN:", codigo_scian)
            print("Área geográfica:", area_geo)
            print("Clave municipio:", municipio)

            # Validar código SCIAN
            if not re.fullmatch(r"[0-9]{6}", codigo_scian):
                print("ADVERTENCIA: Código SCIAN inválido")

            # Validar área geográfica
            if not re.fullmatch(r"21[0-9]{7}", area_geo):
                print("ADVERTENCIA: Área geográfica inválida")

        print("\n" + "=" * 50)
        print("CONSULTA FINALIZADA CORRECTAMENTE")
        print("=" * 50)

    except requests.Timeout:
        print("ERROR: INEGI tardó demasiado en responder.")

    except requests.RequestException as error:
        print("ERROR de conexión:")
        print(ocultar_token(error))


if __name__ == "__main__":
    consultar_denue()
