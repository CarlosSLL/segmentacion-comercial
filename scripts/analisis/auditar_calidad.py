"""Audita el corte 4 publicado con NumPy y el lector K-Means. Imprime cobertura, duplicados, coherencia de indicadores y concentración; solo consulta PostgreSQL."""


import numpy as np
from entrenar_kmeans_puebla import cargar_y_validar, conexion

CORTE = 4

print("\n=== AUDITORÍA DE CALIDAD DENUE ===")

# Utiliza el mismo proceso de validación que K-Means.
# No modifica los datos ni entrena un modelo nuevo.
municipios, sectores, X, periodo = cargar_y_validar(CORTE)

print(f"\nCorte: {CORTE} - {periodo}")
print(f"Municipios: {len(municipios)}")
print(f"Sectores económicos: {len(sectores)}")
print(f"Matriz K-Means: {X.shape}")
print(f"Valores no finitos en matriz: {np.size(X) - np.isfinite(X).sum()}")
print(f"Proporciones negativas: {np.count_nonzero(X < 0)}")

with conexion() as conn:
    with conn.cursor() as cur:
        # Garantiza que las consultas sean de solo lectura.
        cur.execute("SET TRANSACTION READ ONLY")

        # 1. Datos incompletos e identificadores repetidos
        cur.execute("""
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (
                    WHERE nombre IS NULL OR BTRIM(nombre) = ''
                ) AS sin_nombre,
                COUNT(DISTINCT id_denue) AS ids_unicos,
                COUNT(DISTINCT clave_municipio) AS municipios
            FROM establecimientos_corte
            WHERE corte_id = %s
        """, (CORTE,))
        total, sin_nombre, ids_unicos, municipios_con_datos = cur.fetchone()

        print("\n--- Integridad de establecimientos ---")
        print("Establecimientos:", total)
        print("Establecimientos sin nombre:", sin_nombre)
        print("IDs duplicados:", total - ids_unicos)
        print("Municipios con datos:", municipios_con_datos)

        # 2. Comparar conteos por municipio Y código SCIAN.
        cur.execute("""
            WITH reales AS (
                SELECT clave_municipio, codigo_scian,
                       COUNT(*) AS cantidad
                FROM establecimientos_corte
                WHERE corte_id = %s
                GROUP BY clave_municipio, codigo_scian
            ),
            indicadores AS (
                SELECT clave_municipio, codigo_scian, cantidad
                FROM indicadores_municipales
                WHERE corte_id = %s
            )
            SELECT COUNT(*)
            FROM reales r
            FULL OUTER JOIN indicadores i
              ON r.clave_municipio = i.clave_municipio
             AND r.codigo_scian = i.codigo_scian
            WHERE COALESCE(r.cantidad, 0)
               <> COALESCE(i.cantidad, 0)
        """, (CORTE, CORTE))

        inconsistencias = cur.fetchone()[0]
        print("Conteos SCIAN inconsistentes:", inconsistencias)

        # 3. Comprobar porcentajes municipales.
        cur.execute("""
            WITH totales AS (
                SELECT clave_municipio,
                       COUNT(*)::numeric AS total
                FROM establecimientos_corte
                WHERE corte_id = %s
                GROUP BY clave_municipio
            )
            SELECT COUNT(*)
            FROM indicadores_municipales i
            JOIN totales t
              ON t.clave_municipio = i.clave_municipio
            WHERE i.corte_id = %s
              AND ABS(
                  i.porcentaje -
                  ROUND(100.0 * i.cantidad / t.total, 4)
              ) > 0.0001
        """, (CORTE, CORTE))

        print("Porcentajes inconsistentes:", cur.fetchone()[0])

# 4. Detectar perfiles económicos altamente concentrados.
print("\n--- Municipios con mayor concentración económica ---")

concentracion = X.max(axis=1)
indices = np.argsort(concentracion)[::-1][:10]

for indice in indices:
    clave, nombre = municipios[indice]
    sector = sectores[int(np.argmax(X[indice]))]
    porcentaje = concentracion[indice] * 100
    print(f"{nombre} ({clave}) | Sector {sector}: {porcentaje:.2f}%")

# 5. Identificar sectores de presencia limitada.
print("\n--- Presencia de sectores ---")

for i, sector in enumerate(sectores):
    presentes = int(np.count_nonzero(X[:, i] > 0))
    if presentes < len(municipios) * 0.20:
        print(f"Sector {sector}: presente en {presentes} municipios")

print("\nAuditoría completada. No se modificó PostgreSQL ni S3.")

