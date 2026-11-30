"""Señal local ligera que utiliza la API para solicitar una comprobación."""

import logging
import os
import time
from pathlib import Path


def intervalo():
    segundos = int(os.getenv("DENUE_INTERVALO_SEGUNDOS", "86400"))
    if segundos < 60:
        raise ValueError("DENUE_INTERVALO_SEGUNDOS debe ser de al menos 60 segundos")
    return segundos


def toca_comprobar(directorio, ahora):
    try:
        ultimo = (directorio / "ultima-comprobacion").stat().st_mtime
    except FileNotFoundError:
        return True
    return ahora - ultimo >= intervalo()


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
    except (ValueError, OSError) as exc:
        logging.getLogger(__name__).warning("Señal DENUE: %s", type(exc).__name__)
