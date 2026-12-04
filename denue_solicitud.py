"""Señal local ligera que utiliza la API para solicitar una comprobación."""

import logging
import json
import os
import time
from pathlib import Path


def intervalo():
    segundos = int(os.getenv("DENUE_INTERVALO_SEGUNDOS", "86400"))
    if segundos < 60:
        raise ValueError("DENUE_INTERVALO_SEGUNDOS debe ser de al menos 60 segundos")
    return segundos


def toca_comprobar(directorio, ahora):
    estado = leer_estado(directorio)
    if estado:
        return ahora >= estado["proxima_comprobacion"]
    try:
        ultimo = (directorio / "ultima-comprobacion").stat().st_mtime
    except FileNotFoundError:
        return True
    return ahora - ultimo >= intervalo()


def leer_estado(directorio):
    try:
        return json.loads((directorio / "estado.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def guardar_estado(directorio, estado):
    temporal = directorio / "estado.json.tmp"
    with temporal.open("w", encoding="utf-8") as archivo:
        json.dump(estado, archivo, ensure_ascii=False)
        archivo.flush()
        os.fsync(archivo.fileno())
    temporal.replace(directorio / "estado.json")


def solicitar():
    ruta = os.getenv("DENUE_DIRECTORIO_ESTADO")
    if not ruta:
        return
    directorio = Path(ruta)
    try:
        if toca_comprobar(directorio, time.time()):
            (directorio / "pendiente").touch(exist_ok=False)
    except FileExistsError:
        pass
    except (KeyError, TypeError, ValueError, OSError) as exc:
        logging.getLogger(__name__).warning("Señal DENUE: %s", type(exc).__name__)
