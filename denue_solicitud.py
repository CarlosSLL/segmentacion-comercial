"""Señal local ligera que utiliza la API para solicitar una comprobación."""

# Coordina la señal local del panel con el worker systemd. Lee el próximo intento de un JSON y crea el archivo pendiente si procede; no consulta INEGI ni PostgreSQL.

import logging
import json
import os
import time
from pathlib import Path


def intervalo():
    """Lee los segundos del intervalo y valida el mínimo; un valor inválido produce ValueError."""
    segundos = int(os.getenv("DENUE_INTERVALO_SEGUNDOS", "86400"))
    if segundos < 60:
        raise ValueError("DENUE_INTERVALO_SEGUNDOS debe ser de al menos 60 segundos")
    return segundos


def toca_comprobar(directorio, ahora):
    """Compara la hora del llamador con el estado persistido o con la marca de comprobación antigua."""
    estado = leer_estado(directorio)
    if estado:
        return ahora >= estado["proxima_comprobacion"]
    try:
        ultimo = (directorio / "ultima-comprobacion").stat().st_mtime
    except FileNotFoundError:
        return True
    return ahora - ultimo >= intervalo()


def leer_estado(directorio):
    """Lee estado.json o devuelve un diccionario vacío si todavía no existe."""
    try:
        return json.loads((directorio / "estado.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def guardar_estado(directorio, estado):
    """Escribe el JSON en un temporal, sincroniza los datos y lo reemplaza para que los lectores vean una versión completa."""
    temporal = directorio / "estado.json.tmp"
    with temporal.open("w", encoding="utf-8") as archivo:
        json.dump(estado, archivo, ensure_ascii=False)
        archivo.flush()
        os.fsync(archivo.fileno())
    temporal.replace(directorio / "estado.json")


def solicitar():
    """Deja una señal agrupable si la comprobación está vencida y hay directorio configurado. Registra fallos locales sin propagarlos."""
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
