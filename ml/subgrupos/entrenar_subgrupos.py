"""Segundo nivel de K-Means para el clúster más grande del modelo publicado.

Prueba sin escrituras: python entrenar_subgrupos.py --corte 4 --verificar
Guardar submodelo:     python entrenar_subgrupos.py --corte 4 --entrenar

Conserva el modelo general ya entrenado. Características: proporciones por
subsector SCIAN (3 dígitos) del municipio, no cantidades absolutas.
"""

# Entrena el segundo nivel sobre proporciones por subsector del grupo general mayoritario. Puede evaluar en memoria o publicar una versión del submodelo con sus asignaciones.
import argparse
import io
import math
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
from dotenv import load_dotenv
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score, davies_bouldin_score, calinski_harabasz_score

load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=True)


def db():
    """Abre una conexión PostgreSQL con variables del servidor; el llamador administra su contexto y cierre."""
    return psycopg.connect(
        host=os.getenv('DB_HOST', '127.0.0.1'),
        port=int(os.getenv('DB_PORT', '5432')),
        dbname=os.getenv('DB_NAME', 'segmentacion_puebla'),
        user=os.getenv('DB_USER', 'denue_app'),
        password=os.getenv('DB_PASSWORD'),
    )


def cargar(corte_id, *, conn=None, estado_requerido='publicado'):
    """Selecciona el grupo mayoritario del modelo general más reciente y construye proporciones por subsector."""
    with (db() if conn is None else nullcontext(conn)) as conn, conn.cursor() as cur:
        cur.execute("SELECT periodo FROM cortes_denue WHERE id=%s AND estado=%s", (corte_id, estado_requerido))
        corte = cur.fetchone()
        if corte is None:
            raise ValueError('El corte no existe o no está publicado')
        cur.execute("""SELECT id, numero_clusters, silhouette_score
                       FROM modelos_ml WHERE corte_id=%s
                       ORDER BY version DESC, id DESC LIMIT 1""", (corte_id,))
        padre = cur.fetchone()
        if padre is None:
            raise ValueError('Primero debes entrenar el K-Means general')
        padre_id, k_general, silhouette_general = padre
        cur.execute("""SELECT cm.clave_municipio, m.nombre, cm.numero_cluster
                       FROM clusters_municipales cm
                       JOIN municipios m ON m.clave=cm.clave_municipio
                       WHERE cm.modelo_id=%s ORDER BY cm.clave_municipio""", (padre_id,))
        asignaciones = [(clave.strip(), nombre, int(grupo)) for clave, nombre, grupo in cur.fetchall()]
        if len(asignaciones) != 217 or len({x[0] for x in asignaciones}) != 217:
            raise ValueError('El modelo general no tiene los 217 municipios correctamente asignados')
        counts = Counter(row[2] for row in asignaciones)
        cluster_padre, cantidad = max(counts.items(), key=lambda item: (item[1], -item[0]))
        seleccion = [(clave, nombre) for clave, nombre, grupo in asignaciones if grupo == cluster_padre]
        claves = [x[0] for x in seleccion]
        cur.execute("""SELECT clave_municipio, codigo_scian, cantidad
                       FROM indicadores_municipales
                       WHERE corte_id=%s AND clave_municipio=ANY(%s::char(5)[])""", (corte_id, claves))
        rows = [(c.strip(), scian, n) for c, scian, n in cur.fetchall()]
    if not rows:
        raise ValueError('No hay indicadores para el subgrupo')
    df = pd.DataFrame(rows, columns=['municipio', 'scian', 'cantidad'])
    if not df.scian.str.fullmatch(r'\d{6}').all() or (df.cantidad < 0).any():
        raise ValueError('Datos SCIAN inválidos')
    df['subsector'] = df.scian.str[:3]
    matrix = df.pivot_table(index='municipio', columns='subsector', values='cantidad', aggfunc='sum', fill_value=0)
    matrix = matrix.reindex(claves, fill_value=0).reindex(sorted(matrix.columns), axis=1)
    values = matrix.to_numpy(dtype=float)
    totals = values.sum(axis=1)
    if np.any(totals <= 0):
        raise ValueError('Hay municipios sin establecimientos')
    X = values / totals[:, None]
    if not np.allclose(X.sum(axis=1), 1, atol=1e-9):
        raise ValueError('No se obtuvieron proporciones válidas')
    print(f'Corte: {corte_id} ({corte[0]}) | Modelo general: {padre_id} | k={k_general}')
    print(f'Grupo seleccionado: {cluster_padre} | Municipios: {cantidad}')
    print(f'Matriz detallada: {len(X)} municipios x {len(matrix.columns)} subsectores SCIAN')
    return (padre_id, cluster_padre, seleccion, list(matrix.columns), X)


def evaluar(X, k_fijo=None):
    """Evalúa k de 2 a 8, o k_fijo. Exige grupos de al menos max(5, techo(3 % de los municipios)) y elige por Silhouette."""
    n = len(X)
    min_size = max(5, math.ceil(n * 0.03))
    k_max = min(8, n - 1, len(np.unique(X, axis=0)))
    if k_max < 2:
        raise ValueError('No hay suficientes perfiles diferentes para subdividir')
    ks = [k_fijo] if k_fijo is not None else range(2, k_max + 1)
    evaluaciones = []
    print(f'\nEvaluando segundo nivel (tamaño mínimo orientativo por subgrupo: {min_size})')
    for k in ks:
        if not 2 <= k <= k_max:
            raise ValueError(f'k debe estar entre 2 y {k_max}')
        km = KMeans(n_clusters=k, n_init=30, random_state=42)
        labels = km.fit_predict(X)
        sizes = sorted(Counter(map(int, labels)).values())
        if len(sizes) != k:
            continue
        sil = float(silhouette_score(X, labels))
        dbi = float(davies_bouldin_score(X, labels))
        chi = float(calinski_harabasz_score(X, labels))
        valido = min(sizes) >= min_size
        print(f'  k={k} | silhouette={sil:.4f} | Davies-Bouldin={dbi:.3f} | Calinski-Harabasz={chi:.1f} | tamaños={sizes} | equilibrio={"aceptable" if valido else "grupo pequeño"}')
        evaluaciones.append((k, sil, km, labels, valido, sizes))
    candidatos = [e for e in evaluaciones if e[4]]
    if not candidatos:
        raise ValueError('Ningún k cumple el tamaño mínimo: revisa resultados antes de entrenar')
    return max(candidatos, key=lambda e: (e[1], -e[0])), min_size


def resumen(seleccion, subsectores, X, labels):
    """Imprime perfiles de subsector y ejemplos de miembros de cada subgrupo."""
    for grupo in sorted(set(map(int, labels))):
        idx = np.flatnonzero(labels == grupo)
        mean = X[idx].mean(axis=0)
        tops = np.argsort(mean)[::-1][:4]
        principales = ', '.join(f'{subsectores[j]}: {mean[j]*100:.1f}%' for j in tops)
        ejemplo = ', '.join(seleccion[j][1] for j in idx[:4])
        print(f'  Subgrupo {grupo}: {len(idx)} municipios | subsectores {principales}')
        print(f'    Ejemplos: {ejemplo}')


def guardar(corte_id, padre_id, cluster_padre, seleccion, subsectores, k, score, km, labels, min_size, *, conn=None, estado_requerido='publicado'):
    """Comprueba que los miembros del grupo padre no cambiaron, sube el artefacto y registra submodelo y asignaciones."""
    bucket = os.getenv('S3_BUCKET', '').strip()
    if not bucket:
        raise RuntimeError('Falta S3_BUCKET en .env')
    objeto = {
        'modelo': km, 'subsectores': subsectores, 'corte_id': corte_id,
        'modelo_padre_id': padre_id, 'cluster_padre': cluster_padre,
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'feature': 'proporciones_por_subsector_scian_3_digitos',
        'silhouette': score, 'k': k,
    }
    buffer = io.BytesIO()
    joblib.dump(objeto, buffer)
    ruta = f'modelos/corte_{corte_id}/subgrupos/padre_{padre_id}_grupo_{cluster_padre}_{uuid.uuid4().hex}.joblib'
    ruta_s3 = f's3://{bucket}/{ruta}'
    s3 = boto3.client('s3')

    with (db() if conn is None else nullcontext(conn)) as conn, conn.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(%s, %s)', (974212, int(padre_id)))
        cur.execute('SELECT estado FROM cortes_denue WHERE id=%s', (corte_id,))
        if cur.fetchone() != (estado_requerido,):
            raise ValueError('El corte ha dejado de estar publicado')
        cur.execute("""SELECT clave_municipio FROM clusters_municipales
                       WHERE modelo_id=%s AND numero_cluster=%s ORDER BY clave_municipio""",
                    (padre_id, cluster_padre))
        if [x[0].strip() for x in cur.fetchall()] != [x[0] for x in seleccion]:
            raise ValueError('Cambió la pertenencia al grupo general durante el entrenamiento')
        cur.execute("""SELECT COALESCE(MAX(version), 0) + 1 FROM submodelos_ml
                       WHERE modelo_padre_id=%s AND cluster_padre=%s""", (padre_id, cluster_padre))
        version = cur.fetchone()[0]
        cur.execute("""INSERT INTO submodelos_ml
                       (modelo_padre_id, cluster_padre, version, nivel_scian,
                        numero_clusters, silhouette_score, min_tamano, ruta_modelo_s3)
                       VALUES (%s,%s,%s,'subsector',%s,%s,%s,%s) RETURNING id""",
                    (padre_id, cluster_padre, version, k, score, min_size, ruta_s3))
        sid = cur.fetchone()[0]
        cur.executemany("""INSERT INTO subclusters_municipales
                           (submodelo_id, clave_municipio, numero_cluster)
                           VALUES (%s,%s,%s)""",
                        [(sid, clave, int(labels[i])) for i, (clave, _) in enumerate(seleccion)])
        # S3 se escribe antes de confirmar transacción SQL.
        # Si SQL falla después, puede quedar un objeto huérfano en S3.
        s3.put_object(Bucket=bucket, Key=ruta, Body=buffer.getvalue(), ContentType='application/octet-stream')
    print(f'SUBMODELO GUARDADO: id={sid}, padre={padre_id}, cluster_padre={cluster_padre}, version={version}, k={k}')
    print(f'S3: {ruta_s3}')
    print(f'Municipios asignados: {len(seleccion)}')


def main():
    """Valida argumentos y elige entre verificar o guardar el submodelo del corte."""
    parser = argparse.ArgumentParser(description='K-Means de segundo nivel para Puebla')
    parser.add_argument('--corte', type=int, required=True)
    parser.add_argument('--k', type=int, default=None, help='Opcional: fuerza un k concreto, sujeto a tamaño mínimo')
    modo = parser.add_mutually_exclusive_group(required=True)
    modo.add_argument('--verificar', action='store_true')
    modo.add_argument('--entrenar', action='store_true')
    args = parser.parse_args()
    padre_id, grupo, municipios, subsectores, X = cargar(args.corte)
    (k, score, km, labels, _, sizes), min_size = evaluar(X, args.k)
    print(f'\nElección segundo nivel: k={k} | Silhouette={score:.4f} | tamaños={sizes}')
    resumen(municipios, subsectores, X, labels)
    if args.verificar:
        print('\nVERIFICACIÓN TERMINADA: sin cambios en PostgreSQL ni S3')
    else:
        guardar(args.corte, padre_id, grupo, municipios, subsectores, k, score, km, labels, min_size)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'ERROR {type(exc).__name__}: {exc}')
        raise SystemExit(1)
