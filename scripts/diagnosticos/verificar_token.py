"""Diagnóstico interactivo del token INEGI. Hace una consulta de prueba y limpia la credencial del mensaje; no registra cortes."""


import os
import re
import requests
from getpass import getpass
from urllib.parse import quote

# ==========================================
# CONFIGURACIÓN
# ==========================================

BASE_URL = (
    "https://www.inegi.org.mx"
    "/app/api/denue/v1/consulta"
)

TOKEN = os.getenv("DENUE_TOKEN", "").strip()

if not TOKEN:
    TOKEN = getpass("Token DENUE: ").strip()

if not TOKEN:
    raise SystemExit("ERROR: Debes proporcionar un token.")


def limpiar(texto):
    """Oculta el token antes de mostrar respuestas."""
    texto = str(texto).replace(TOKEN, "[TOKEN_OCULTO]")
    texto = re.sub(r"\s+", " ", texto)
    return texto[:500]


def verificar():
    """Consulta INEGI con una operación pequeña para diagnosticar la credencial sin registrar datos."""
    print("\n=== VERIFICACIÓN API DENUE ===")

    # Método oficial BuscarEntidad
    # restaurantes = criterio de búsqueda
    # 21 = Puebla
    # 1/5 = primeros cinco resultados

    url = (
        f"{BASE_URL}/BuscarEntidad/"
        f"restaurantes/21/1/5/"
        f"{quote(TOKEN, safe='')}"
    )

    try:
        respuesta = requests.get(
            url,
            headers={"Accept": "application/json"},
            timeout=(15, 60)
        )
    except requests.RequestException as error:
        print("Error de conexión:", type(error).__name__)
        return

    print("HTTP:", respuesta.status_code)
    print(
        "Content-Type:",
        respuesta.headers.get("Content-Type")
    )
    print("Bytes recibidos:", len(respuesta.content))

    # Analizar el JSON por separado
    try:
        datos = respuesta.json()

    except requests.exceptions.JSONDecodeError:
        print("\nERROR: La respuesta no es JSON válido.")
        print("Contenido recibido:")
        print(limpiar(respuesta.text))
        return

    print("Tipo JSON:", type(datos).__name__)

    # Respuesta correcta
    if isinstance(datos, list):
        print("\nConsulta procesada correctamente.")
        print("Establecimientos:", len(datos))

        for negocio in datos:
            print(
                "-",
                negocio.get("Nombre", "Sin nombre")
            )

    # Respuesta de error como texto JSON
    elif isinstance(datos, str):
        print("\nMensaje devuelto por INEGI:")
        print(limpiar(datos))

    # Respuesta como objeto JSON
    elif isinstance(datos, dict):
        print("\nRespuesta recibida:")
        for clave, valor in datos.items():
            print(f"{clave}: {limpiar(valor)}")

    else:
        print("Formato inesperado:", type(datos).__name__)


if __name__ == "__main__":
    verificar()

