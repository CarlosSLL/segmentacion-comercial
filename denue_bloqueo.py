"""Candado compartido por las operaciones de importación de la EC2."""

# Exclusión mutua de importadores en Linux. Resuelve el directorio compartido y mantiene un flock no bloqueante mientras el llamador conserva abierto el archivo.

import os
from contextlib import contextmanager
from pathlib import Path


class ImportacionOcupada(RuntimeError):
    """Notifica que otro proceso conserva el candado de importación."""
    pass


def directorio_estado():
    """Resuelve el directorio compartido por worker, FastAPI e importadores."""
    return Path(os.getenv("DENUE_DIRECTORIO_ESTADO") or "/var/lib/denue-worker")


@contextmanager
def bloqueo_importacion():
    """Mantiene un bloqueo exclusivo no bloqueante mientras dura el bloque with. Falla si el directorio falta o el bloqueo está ocupado."""
    import fcntl

    ruta = directorio_estado() / "worker.lock"
    try:
        archivo = ruta.open("a")
    except FileNotFoundError as exc:
        raise RuntimeError(f"Crea primero el directorio compartido {ruta.parent}") from exc
    with archivo:
        try:
            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ImportacionOcupada("Ya hay una importación DENUE en curso") from exc
        yield
