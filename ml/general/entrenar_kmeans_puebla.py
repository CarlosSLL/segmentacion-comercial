#!/usr/bin/env python3
"""Entrena K-Means para los municipios de Puebla desde indicadores precalculados.

Uso:
  python entrenar_kmeans_puebla.py --corte 4 --verificar
  python entrenar_kmeans_puebla.py --corte 4 --entrenar

--verificar no modifica PostgreSQL ni S3.
--entrenar inserta una nueva version de modelo y las asignaciones en PostgreSQL,
           y guarda el modelo en el bucket S3 definido en .env.
"""

# Entrena el modelo general sobre proporciones sectoriales. Lee indicadores de un corte, devuelve métricas y, en modo de escritura, guarda el artefacto en S3 y las asignaciones en PostgreSQL.

import argparse
import io
import json
import os
import uuid
from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path

import boto3
import joblib
import numpy as np
import pandas as pd
import psycopg
import sklearn
from dotenv import load_dotenv
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

# Carga el .env de la raíz del repositorio, sin depender del directorio de trabajo.
load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=True)


def conexion():
    """Abre PostgreSQL con parámetros del servidor y exige una contraseña configurada."""
    password = os.getenv('DB_PASSWORD')
    if not password:
        raise RuntimeError('Falta DB_PASSWORD en .env')
    return psycopg.connect(
        host=os.getenv('DB_HOST', '127.0.0.1'),
        port=int(os.getenv('DB_PORT', '5432')),
        dbname=os.getenv('DB_NAME', 'segmentacion_puebla'),
        user=os.getenv('DB_USER', 'denue_app'),
        password=password,
        connect_timeout=15,
    )


def sector_scian(codigo):
    """Unificar sectores SCIAN: 31-33, 44-45 y 48-49."""
    prefijo = str(codigo).strip()[:2]
    if len(prefijo) != 2 or not prefijo.isdigit():
        raise ValueError(f'Codigo SCIAN no valido: {codigo!r}')
    numero = int(prefijo)
    if 31 <= numero <= 33:
        return '31-33'
    if 44 <= numero <= 45:
        return '44-45'
    if 48 <= numero <= 49:
        return '48-49'
    return prefijo


def cargar_y_validar(corte_id, *, conn=None, estado_requerido='publicado'):
    """Lee indicadores de un corte permitido, reconcilia conteos y devuelve municipios, sectores, matriz de proporciones y periodo."""
    with (conexion() if conn is None else nullcontext(conn)) as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT periodo, estado FROM cortes_denue WHERE id = %s', (corte_id,))
            corte = cur.fetchone()
            if corte is None:
                raise ValueError(f'No existe el corte {corte_id}')
            periodo, estado = corte
            if estado != estado_requerido:
                raise ValueError(f'El corte {corte_id} no esta en estado {estado_requerido} (estado={estado})')

            cur.execute('SELECT clave, nombre FROM municipios ORDER BY clave')
            municipios = [(c.strip(), nombre) for c, nombre in cur.fetchall()]
            if len(municipios) != 217 or len({c for c, _ in municipios}) != 217:
                raise ValueError(f'Se requieren 217 municipios; se encontraron {len(municipios)}')

            cur.execute('''
                SELECT clave_municipio, codigo_scian, cantidad
                FROM indicadores_municipales
                WHERE corte_id = %s
            ''', (corte_id,))
            filas = cur.fetchall()

            cur.execute('''
                SELECT clave_municipio, COUNT(*)
                FROM establecimientos_corte
                WHERE corte_id = %s
                GROUP BY clave_municipio
            ''', (corte_id,))
            reales = {clave.strip(): cuenta for clave, cuenta in cur.fetchall()}

    if not filas:
        raise ValueError('No hay indicadores para el corte')

    df = pd.DataFrame(filas, columns=['municipio', 'codigo_scian', 'cantidad'])
    df['municipio'] = df['municipio'].str.strip()
    if df['cantidad'].isna().any() or (df['cantidad'] < 0).any():
        raise ValueError('Hay cantidades nulas o negativas en los indicadores')
    df['sector'] = df['codigo_scian'].map(sector_scian)
    catalogo = dict(municipios)
    if not set(df['municipio']).issubset(catalogo):
        raise ValueError('Los indicadores contienen municipios no registrados')

    indicadores_municipio = df.groupby('municipio')['cantidad'].sum().to_dict()
    discrepancias = [
        (clave, int(indicadores_municipio.get(clave, 0)), int(reales.get(clave, 0)))
        for clave, _ in municipios
        if int(indicadores_municipio.get(clave, 0)) != int(reales.get(clave, 0))
    ]
    if discrepancias:
        raise ValueError(f'Indicadores y establecimientos difieren por municipio: {discrepancias[:6]}')
    if any(reales.get(clave, 0) <= 0 for clave, _ in municipios):
        raise ValueError('Existen municipios sin establecimientos: revisar la importacion')

    matriz = df.pivot_table(
        index='municipio', columns='sector', values='cantidad',
        aggfunc='sum', fill_value=0
    )
    matriz = matriz.reindex([clave for clave, _ in municipios], fill_value=0)
    matriz = matriz.reindex(sorted(matriz.columns), axis=1)
    sectores = list(matriz.columns)
    valores = matriz.to_numpy(dtype=float)
    totales = valores.sum(axis=1)
    if (totales <= 0).any():
        raise ValueError('Matriz con uno o mas municipios sin establecimientos')

    # Cada fila suma 1: composicion economica por municipio (NO conteos absolutos).
    X = valores / totales[:, None]
    if not np.allclose(X.sum(axis=1), 1.0, atol=1e-10):
        raise ValueError('Error al calcular proporciones municipales')

    print(f'Corte: {corte_id} | periodo: {periodo} | estado: {estado}')
    print(f'Municipios: {len(municipios)} | sectores: {len(sectores)}')
    print(f'Indicadores: {len(df):,} | establecimientos: {sum(reales.values()):,}')
    print(f'Matriz de ML: {X.shape[0]} municipios x {X.shape[1]} sectores')
    return municipios, sectores, X, periodo


def evaluar(X):
    """Evalúa valores de k entre 2 y 10 según los datos disponibles; elige el Silhouette mayor y desempata por k menor."""
    distintos = len(np.unique(X, axis=0))
    max_k = min(10, len(X) - 1, distintos - 1)
    if max_k < 2:
        raise ValueError('No existen suficientes perfiles distintos para entrenar K-Means')

    resultados = []
    print('\nEvaluacion de K-Means (k=2..10, cuando sea posible):')
    for k in range(2, max_k + 1):
        modelo = KMeans(n_clusters=k, random_state=42, n_init=20)
        labels = modelo.fit_predict(X)
        grupos = sorted(Counter(map(int, labels)).values())
        if len(set(labels)) < 2 or len(set(labels)) >= len(X):
            continue
        score = float(silhouette_score(X, labels))
        resultados.append((k, score, modelo, labels))
        print(f'  k={k:2d} | silhouette={score:.4f} | tamanos={grupos}')

    if not resultados:
        raise ValueError('No se pudo calcular Silhouette para ningun k')
    # En empate, elegir menor cantidad de grupos.
    return max(resultados, key=lambda r: (r[1], -r[0]))


def mostrar_grupos(municipios, sectores, X, labels):
    """Imprime tamaños y los sectores de mayor participación promedio de cada grupo."""
    print('\nResumen de grupos (sectores de mayor proporcion promedio):')
    for numero in sorted(set(map(int, labels))):
        subset = X[labels == numero]
        promedio = subset.mean(axis=0)
        principales = np.argsort(promedio)[::-1][:5]
        texto = ', '.join(f'{sectores[i]}: {promedio[i]*100:.1f}%' for i in principales)
        print(f'  Grupo {numero}: {len(subset)} municipios | {texto}')


def guardar(corte_id, municipios, sectores, X, periodo, k, score, modelo, labels, *, conn=None, estado_requerido='publicado'):
    """Guarda el modelo general en S3 y registra una versión y sus asignaciones bajo bloqueo transaccional de PostgreSQL."""
    bucket = os.getenv('S3_BUCKET', '').strip()
    if not bucket:
        raise RuntimeError('Falta S3_BUCKET en .env')

    # El modelo y la lista ordenada de sectores se guardan juntos para predecir correctamente.
    objeto = {
        'modelo': modelo,
        'sectores': sectores,
        'corte_id': corte_id,
        'periodo': periodo,
        'creado_utc': datetime.now(timezone.utc).isoformat(),
        'sklearn_version': sklearn.__version__,
        'feature': 'proporcion_por_sector_scian',
        'random_state': 42,
        'silhouette': score,
    }
    buffer = io.BytesIO()
    joblib.dump(objeto, buffer)
    buffer.seek(0)
    key = f'modelos/corte_{corte_id}/kmeans_{uuid.uuid4().hex}.joblib'
    ruta_s3 = f's3://{bucket}/{key}'
    s3 = boto3.client('s3')

    # La transaccion evita publicar un modelo parcial en PostgreSQL.
    with (conexion() if conn is None else nullcontext(conn)) as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(%s, %s)', (874211, corte_id))
            cur.execute('SELECT estado FROM cortes_denue WHERE id = %s', (corte_id,))
            if cur.fetchone() != (estado_requerido,):
                raise ValueError('El estado del corte cambio durante el entrenamiento')
            cur.execute('SELECT COALESCE(MAX(version), 0) + 1 FROM modelos_ml WHERE corte_id = %s', (corte_id,))
            version = cur.fetchone()[0]
            cur.execute('''
                INSERT INTO modelos_ml
                    (corte_id, version, algoritmo, numero_clusters, silhouette_score, ruta_modelo_s3)
                VALUES (%s, %s, 'KMeans', %s, %s, %s)
                RETURNING id
            ''', (corte_id, version, k, score, ruta_s3))
            modelo_id = cur.fetchone()[0]
            cur.executemany('''
                INSERT INTO clusters_municipales (modelo_id, clave_municipio, numero_cluster)
                VALUES (%s, %s, %s)
            ''', [(modelo_id, clave, int(labels[i])) for i, (clave, _) in enumerate(municipios)])

            # Si la subida falla, psycopg revierte las inserciones SQL.
            s3.put_object(Bucket=bucket, Key=key, Body=buffer.getvalue(),
                          ContentType='application/octet-stream')

    print(f'\nMODELO GUARDADO: id={modelo_id}, version={version}, k={k}, silhouette={score:.4f}')
    print('S3:', ruta_s3)
    print(f'Asignaciones guardadas: {len(municipios)}')
    print('Nota: nunca cargues archivos .joblib de origen no confiable.')


def main():
    """Valida argumentos y elige entre evaluar en memoria o guardar una nueva versión general."""
    parser = argparse.ArgumentParser(description='K-Means municipios de Puebla')
    parser.add_argument('--corte', type=int, required=True)
    modo = parser.add_mutually_exclusive_group(required=True)
    modo.add_argument('--verificar', action='store_true', help='Solo verificar y evaluar; no guarda')
    modo.add_argument('--entrenar', action='store_true', help='Guardar modelo en S3 y grupos en PostgreSQL')
    args = parser.parse_args()

    municipios, sectores, X, periodo = cargar_y_validar(args.corte)
    k, score, modelo, labels = evaluar(X)
    print(f'\nMejor k segun Silhouette: {k} (score={score:.4f})')
    mostrar_grupos(municipios, sectores, X, labels)

    if args.verificar:
        print('\nVERIFICACION COMPLETADA. No se modifico PostgreSQL ni S3.')
        return

    guardar(args.corte, municipios, sectores, X, periodo, k, score, modelo, labels)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}')
        raise SystemExit(1)
