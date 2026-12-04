"""Escritura de JSON comprimido con el cliente S3 del llamador."""

import gzip
import json


def guardar_json(s3, bucket, prefijo, nombre, datos):
    """Serializa y comprime el contenido original y lo escribe en el prefijo del corte en S3."""
    ruta = f"{prefijo}/{nombre}.json.gz"
    contenido = gzip.compress(
        json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    s3.put_object(
        Bucket=bucket, Key=ruta, Body=contenido,
        ContentType="application/json", ContentEncoding="gzip",
    )
    return ruta
