"""Lectura de coordenadas desde los archivos originales de un corte DENUE."""

# Lee objetos originales de S3 para el mapa. Cruza IDs del municipio y del corte y devuelve solo filas con coordenadas utilizables; no geocodifica.

import gzip
import json
import re
from contextlib import closing
from urllib.parse import urlsplit

import boto3
from botocore.config import Config


def objetos_municipales(s3, bucket, prefijo, clave):
    """Enumera solo objetos del municipio en las variantes de rutas compatibles."""
    if prefijo.endswith((".json", ".json.gz")):
        yield prefijo
        return

    paginator = s3.get_paginator("list_objects_v2")
    raiz = prefijo.rstrip("/") + "/"
    recuperaciones = []
    for pagina in paginator.paginate(Bucket=bucket, Prefix=raiz + "recuperacion-", Delimiter="/"):
        recuperaciones.extend(item["Prefix"] for item in pagina.get("CommonPrefixes", []))

    for recuperacion in sorted(recuperaciones, reverse=True):
        archivo = f"{recuperacion}{clave}/establecimientos.json.gz"
        for pagina in paginator.paginate(Bucket=bucket, Prefix=archivo):
            if any(item["Key"] == archivo for item in pagina.get("Contents", [])):
                yield archivo

    for pagina in paginator.paginate(Bucket=bucket, Prefix=f"{raiz}{clave}/pagina_"):
        for item in pagina.get("Contents", []):
            if item["Key"].endswith(".json.gz"):
                yield item["Key"]


def leer_ubicaciones(ruta, clave, establecimientos, limite):
    """Devuelve coordenadas válidas para IDs autorizados hasta el límite; descarta coordenadas ausentes, inválidas o repetidas por ID."""
    if not ruta or not establecimientos:
        return []
    origen = urlsplit(ruta)
    if origen.scheme != "s3" or not origen.netloc or not origen.path.strip("/"):
        return []

    resultado = []
    vistos = set()
    config = Config(connect_timeout=3, read_timeout=8, retries={"total_max_attempts": 2})
    with closing(boto3.client("s3", config=config)) as s3:
        for key in objetos_municipales(s3, origen.netloc, origen.path.lstrip("/"), clave):
            objeto = s3.get_object(Bucket=origen.netloc, Key=key)
            with closing(objeto["Body"]) as cuerpo:
                contenido = cuerpo.read()
            filas = json.loads(gzip.decompress(contenido) if key.endswith(".gz") else contenido)
            if not isinstance(filas, list):
                raise ValueError("El archivo DENUE no contiene un listado")

            for fila in filas:
                if not isinstance(fila, dict):
                    continue
                ident = str(fila.get("Id") or "").strip()
                if ident not in establecimientos or ident in vistos:
                    continue
                area = str(fila.get("AreaGeo") or "").strip()
                if not re.fullmatch(rf"{clave}\d{{4}}", area):
                    continue
                vistos.add(ident)
                latitud, longitud = fila.get("Latitud"), fila.get("Longitud")
                if isinstance(latitud, bool) or isinstance(longitud, bool):
                    continue
                try:
                    lat = float(latitud)
                    lon = float(longitud)
                except (TypeError, ValueError, OverflowError):
                    continue
                if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat, lon) == (0, 0):
                    continue
                resultado.append({
                    "id_denue": ident, "nombre": establecimientos[ident],
                    "latitud": lat, "longitud": lon,
                })
                if len(resultado) == limite:
                    return resultado
    return resultado
