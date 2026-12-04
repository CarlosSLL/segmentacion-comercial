"""Comprobación interactiva de la paginación para un municipio. Compara conteos e IDs recuperados con Cuantificar sin escribir en la base."""


import os
import re
import requests
from getpass import getpass
from urllib.parse import quote

BASE = "https://www.inegi.org.mx/app/api/denue/v1/consulta"
MUNICIPIO = "21001"
PAGINA = 100
LIMITE_PRUEBA = 200

TOKEN = os.getenv("DENUE_TOKEN", "").strip()

if not TOKEN:
    TOKEN = getpass("Token DENUE: ").strip()

if not TOKEN:
    raise SystemExit("Falta el token DENUE")

sesion = requests.Session()


def consultar(parametros):
    """Ejecuta una consulta del diagnóstico de paginación y devuelve el resultado JSON esperado."""
    partes = [
        quote(str(p), safe="")
        for p in parametros + [TOKEN]
    ]
    url = BASE + "/" + "/".join(partes)

    try:
        respuesta = sesion.get(url, timeout=(10, 60))
        respuesta.raise_for_status()
        datos = respuesta.json()

    except (requests.RequestException, ValueError) as e:
        raise RuntimeError(
            f"Error de consulta: {type(e).__name__}"
        ) from None

    if not isinstance(datos, list):
        raise ValueError(
            "Respuesta DENUE inesperada: "
            + str(datos).replace(TOKEN, "[OCULTO]")[:150]
        )

    return datos


def obtener_total():
    """Consulta el total de referencia que el diagnóstico debe conciliar."""
    print("\nConsultando Cuantificar...")

    datos = consultar([
        "Cuantificar",
        "0",        # Todas las actividades
        MUNICIPIO,  # Acajete
        "0"         # Todos los estratos
    ])

    print("Filas recibidas:", len(datos))
    print("Primeras filas:", datos[:5])

    filas = [
        fila for fila in datos
        if isinstance(fila, dict)
        and str(fila.get("AG", "")).strip() == MUNICIPIO
    ]

    # Si hay una única fila municipal,
    # podemos interpretar directamente su Total.
    if len(filas) == 1:
        return int(filas[0]["Total"])

    # Si hay varias filas, no sumamos automáticamente,
    # porque podrían representar categorías superpuestas.
    print("No se pudo determinar un total único.")
    print("Se probará la paginación sin total oficial.")
    return None


def obtener_pagina(inicio, fin):
    """Solicita el rango de páginas del diagnóstico para contrastar solapamientos."""
    return consultar([
        "BuscarAreaAct",
        "21",
        MUNICIPIO[2:],
        "0", "0", "0", "0",
        "0", "0", "0", "0",
        str(inicio),
        str(fin),
        "0"
    ])


def main():
    """Compara el total esperado con rangos sucesivos e informa cobertura y duplicados en consola."""
    print("=== PRUEBA DENUE: ACAJETE ===")

    total = obtener_total()
    ids = set()

    for inicio in range(1, LIMITE_PRUEBA + 1, PAGINA):
        fin = inicio + PAGINA - 1

        datos = obtener_pagina(inicio, fin)

        if len(datos) > PAGINA:
            raise ValueError("Página demasiado grande")

        if total is not None:
            esperado = min(PAGINA, max(total - inicio + 1, 0))
            if len(datos) != esperado:
                raise ValueError(
                    f"Página incompleta: {len(datos)}/{esperado}"
                )

        for negocio in datos:
            identificador = str(negocio.get("Id") or "")
            area = str(negocio.get("AreaGeo") or "")
            scian = str(
                negocio.get("CLASE_ACTIVIDAD_ID") or ""
            )

            if area[:5] != MUNICIPIO:
                raise ValueError("Municipio incorrecto")

            if not re.fullmatch(r"\d{6}", scian):
                raise ValueError("SCIAN inválido")

            if not identificador or identificador in ids:
                raise ValueError("ID ausente o duplicado")

            ids.add(identificador)

        print(
            f"Página {inicio}-{fin}: "
            f"{len(datos)} registros"
        )

        if len(datos) < PAGINA:
            break

    print("\nIdentificadores únicos:", len(ids))

    if total is not None:
        print("Total reportado por INEGI:", total)

    print("Prueba terminada")
    print("NO se han publicado datos ni clústeres")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as error:
        print("ERROR:", error)
        raise SystemExit(1)

