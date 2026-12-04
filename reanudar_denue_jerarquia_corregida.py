"""Diagnóstico y recuperación segura de una captura DENUE existente.

Requiere el archivo importar_denue.py (versión corregida) en la misma carpeta.

Uso:
  python reanudar_denue_sin_paginacion.py --probar 21154
  python reanudar_denue_sin_paginacion.py --reanudar 4

Nunca ignora IDs duplicados ni publica una captura incompleta.
Nota: la API DENUE refleja datos consultados en momentos distintos; NO equivale
necesariamente a un corte histórico oficial ni garantiza instantáneas atómicas.
Corrección: para ramas pequeñas consulta toda la rama en una sola petición;
si el catálogo parcial de clases no cubre una rama mayor, intenta la rama
completa (hasta 10 000) y valida cantidad, ID único y prefijo SCIAN.
"""

# Recuperación manual y ruta de compatibilidad para la extracción municipal.
import argparse
from datetime import datetime, timezone
import re
from urllib.parse import urlparse

import boto3

from denue_bloqueo import bloqueo_importacion
import importar_denue as denue
import psycopg

# Estas importaciones conservan la API histórica y el punto de entrada del worker.
from denue.extraccion import (
    DIRECTO_RAMA_HASTA,
    MAX_POR_BLOQUE,
    TAMANO,
    comprobar_suma,
    consultar_clases,
    extraer_municipio,
    mapa_conteos,
    obtener_pagina_filtrada,
    particiones,
)


def conteo_existente(conexion, corte_id, municipio):
    """Lee de PostgreSQL las cantidades persistidas por sector para cotejarlas con Cuantificar."""
    with conexion.cursor() as cur:
        cur.execute('''SELECT LEFT(codigo_scian,2), COUNT(*) FROM establecimientos_corte
                       WHERE corte_id=%s AND clave_municipio=%s
                       GROUP BY LEFT(codigo_scian,2)''', (corte_id, municipio))
        return {c: n for c, n in cur.fetchall()}


def esta_validado(conexion, corte_id, municipio, sectores):
    """Decide si los datos persistidos ya cubren los sectores esperados."""
    conteos = conteo_existente(conexion, corte_id, municipio)
    for sector, (esperado, prefijos) in sectores.items():
        if sum(conteos.get(p, 0) for p in prefijos) != esperado:
            return False
    prefijos_validos = set().union(*(p for _, p in sectores.values()))
    return not (set(conteos) - prefijos_validos)


def sustituir_municipio(conexion, corte_id, municipio, registros):
    # Solo borrar los registros parciales del municipio DESPUÉS de descargar y validar
    # la información nueva. Un error SQL revierte todo el cambio municipal.
    """Reemplaza registros parciales de esa revisión para el municipio dentro de una transacción."""
    with conexion.transaction():
        with conexion.cursor() as cur:
            cur.execute('''DELETE FROM establecimientos_corte
                           WHERE corte_id=%s AND clave_municipio=%s''', (corte_id, municipio))
            clases = {r[3]: r[4] for r in registros}
            cur.executemany('''INSERT INTO actividades_scian(codigo,descripcion) VALUES (%s,%s)
                               ON CONFLICT(codigo) DO UPDATE SET descripcion=EXCLUDED.descripcion''',
                            list(clases.items()))
            for p in range(0, len(registros), 1000):
                lote = registros[p:p+1000]
                cur.executemany('''INSERT INTO establecimientos_corte
                    (corte_id,id_denue,nombre,clave_municipio,codigo_scian)
                    VALUES (%s,%s,%s,%s,%s)''',
                    [(corte_id, i, n, m, c) for i, n, m, c, _ in lote])
    print(f'{municipio}: guardados {len(registros)} en PostgreSQL', flush=True)


def lectura_corte(conexion, corte_id):
    """Carga metadatos para recuperación manual y rechaza cortes publicados, del worker o de un bucket distinto."""
    with conexion.cursor() as cur:
        cur.execute('SELECT id, periodo, estado, ruta_s3 FROM cortes_denue WHERE id=%s', (corte_id,))
        fila = cur.fetchone()
    if not fila:
        raise ValueError('No existe ese corte')
    if fila[3] and fila[3].partition("://")[2].partition("/")[2].startswith("raw/denue/ediciones/"):
        raise ValueError("Los cortes del worker se recuperan con worker_denue.py")
    if fila[2] == 'publicado':
        raise ValueError('No se modifica un corte publicado')
    if not fila[3] or not fila[3].startswith(f's3://{denue.BUCKET}/'):
        raise ValueError('El bucket del corte no corresponde al S3_BUCKET configurado')
    return fila


def actualizar_estado(conexion, corte_id, estado, mensaje):
    """Actualiza el estado y escribe una entrada de auditoría en PostgreSQL."""
    with conexion.transaction():
        with conexion.cursor() as cur:
            cur.execute('UPDATE cortes_denue SET estado=%s WHERE id=%s', (estado, corte_id))
            cur.execute('''INSERT INTO importaciones_log(corte_id,estado,mensaje,fecha_fin)
                           VALUES (%s,%s,%s, CASE WHEN %s='error' THEN NOW() ELSE NULL END)''',
                        (corte_id, estado, mensaje[:1000], estado))


def reanudar(corte_id):
    """Recupera la revisión manual bajo bloqueo y archiva originales de los municipios que requieren sustitución."""
    if not all((denue.TOKEN, denue.BUCKET, denue.DB_PASSWORD)):
        raise ValueError('Faltan DENUE_TOKEN, S3_BUCKET o DB_PASSWORD en .env')
    with psycopg.connect(host=denue.DB_HOST, dbname=denue.DB_NAME,
                         user=denue.DB_USER, password=denue.DB_PASSWORD,
                         autocommit=True) as con:
        # Bloqueo de esta captura: impide dos ejecuciones de este nuevo importador.
        with con.cursor() as cur:
            cur.execute('SELECT pg_try_advisory_lock(%s)', (81207001,))
            if not cur.fetchone()[0]:
                raise RuntimeError('Ya existe una importación de recuperación en curso')
        try:
            _, periodo, estado, ruta_s3 = lectura_corte(con, corte_id)
            with con.cursor() as cur:
                cur.execute('SELECT clave FROM municipios ORDER BY clave')
                municipios = [r[0].strip() for r in cur.fetchall()]
                cur.execute('SELECT codigo FROM actividades_scian')
                catalogo = {r[0] for r in cur.fetchall()}
            if len(municipios) != 217 or len(set(municipios)) != 217:
                raise RuntimeError('Catálogo municipal incompleto')
            if not catalogo:
                raise RuntimeError('No se encontraron códigos SCIAN conocidos')
            actualizar_estado(con, corte_id, 'procesando', 'Reanudación con filtrado SCIAN')
            sesion = denue.sesion_http()
            s3 = boto3.client('s3')
            sello = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            prefijo = ruta_s3[len(f's3://{denue.BUCKET}/'):]
            try:
                for n, m in enumerate(municipios, 1):
                    print(f'[{n}/217] Comprobando {m}', flush=True)
                    total, sectores, _ = denue.totales_por_sector(sesion, m)
                    if esta_validado(con, corte_id, m, sectores):
                        print(f'  {m}: ya validado; se conserva ({total})', flush=True)
                        continue
                    registros, resumen, originales = extraer_municipio(sesion, m, catalogo)
                    # Archivos nuevos bajo un prefijo distinto: no sobreescribir
                    # los originales de la importación fallida.
                    denue.guardar_json(s3, f'{prefijo}/recuperacion-{sello}',
                                      f'{m}/establecimientos', originales)
                    denue.guardar_json(s3, f'{prefijo}/recuperacion-{sello}',
                                      f'{m}/cuantificar', resumen)
                    sustituir_municipio(con, corte_id, m, registros)
                    if not esta_validado(con, corte_id, m, sectores):
                        raise ValueError(f'{m}: validación posterior al guardado falló')
                denue.publicar(con, corte_id)
                actualizar_estado(con, corte_id, 'publicado',
                                  'Captura recuperada y validada en los 217 municipios')
                print(f'Corte {corte_id} publicado. Indicadores creados.', flush=True)
            except Exception as exc:
                actualizar_estado(con, corte_id, 'error', str(exc).replace(denue.TOKEN,'[OCULTO]'))
                raise
        finally:
            with con.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(%s)', (81207001,))


def probar(municipio):
    """Comprueba la extracción de un municipio y reporta el resultado sin persistirlo."""
    if not re.fullmatch(r'21\d{3}', municipio):
        raise ValueError('Clave municipal inválida')
    if not denue.TOKEN or not denue.DB_PASSWORD:
        raise ValueError('Faltan DENUE_TOKEN o DB_PASSWORD')
    with psycopg.connect(host=denue.DB_HOST, dbname=denue.DB_NAME,
                         user=denue.DB_USER, password=denue.DB_PASSWORD) as con:
        with con.cursor() as cur:
            cur.execute('SELECT codigo FROM actividades_scian')
            catalogo = {r[0] for r in cur.fetchall()}
    registros, _, _ = extraer_municipio(denue.sesion_http(), municipio, catalogo)
    print(f'PRUEBA EXITOSA: {len(registros)} registros; sin cambios en S3 ni PostgreSQL')


def main():
    """Elige el modo de diagnóstico o de recuperación solicitado por la CLI."""
    cli = argparse.ArgumentParser(description=__doc__)
    grupo = cli.add_mutually_exclusive_group(required=True)
    grupo.add_argument('--probar', metavar='21XXX')
    grupo.add_argument('--reanudar', type=int, metavar='CORTE_ID')
    args = cli.parse_args()
    if args.probar:
        probar(args.probar)
    else:
        with bloqueo_importacion():
            reanudar(args.reanudar)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('ERROR:', type(error).__name__, str(error).replace(denue.TOKEN, '[OCULTO]')[:500])
        raise SystemExit(1)
