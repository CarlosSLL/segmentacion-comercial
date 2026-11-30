"""Candado compartido por las operaciones de importación de la EC2."""

import os
from contextlib import contextmanager
from pathlib import Path


class ImportacionOcupada(RuntimeError):
    pass


def directorio_estado():
    return Path(os.getenv("DENUE_DIRECTORIO_ESTADO") or "/var/lib/denue-worker")


@contextmanager
def bloqueo_importacion():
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
