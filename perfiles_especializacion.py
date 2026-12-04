
import argparse
from collections import defaultdict
from entrenar_kmeans_puebla import conexion

parser = argparse.ArgumentParser()
parser.add_argument("--corte", type=int, default=4)
parser.add_argument("--min-est", type=int, default=10)
parser.add_argument("--min-pct", type=float, default=5.0)
parser.add_argument("--min-lq", type=float, default=2.0)
args = parser.parse_args()

SQL = """
WITH conteos AS (
    SELECT
        clave_municipio,
        LEFT(codigo_scian, 3) AS subsector,
        SUM(cantidad)::bigint AS cantidad
    FROM indicadores_municipales
    WHERE corte_id = %s
    GROUP BY clave_municipio, LEFT(codigo_scian, 3)
),
totales_municipales AS (
    SELECT
        clave_municipio,
        SUM(cantidad) AS total
    FROM conteos
    GROUP BY clave_municipio
),
totales_puebla AS (
    SELECT
        subsector,
        SUM(cantidad) AS total_subsector
    FROM conteos
    GROUP BY subsector
),
total_general AS (
    SELECT SUM(cantidad) AS total
    FROM conteos
)
SELECT
    m.clave,
    m.nombre,
    c.subsector,
    c.cantidad,
    tm.total,
    ROUND(100.0 * c.cantidad / tm.total, 2)
        AS porcentaje_municipal,
    ROUND(100.0 * tp.total_subsector / tg.total, 2)
        AS porcentaje_puebla,
    ROUND(
        (c.cantidad::numeric / tm.total) /
        (tp.total_subsector::numeric / tg.total),
        2
    ) AS lq
FROM conteos c
JOIN municipios m
    ON m.clave = c.clave_municipio
JOIN totales_municipales tm
    ON tm.clave_municipio = c.clave_municipio
JOIN totales_puebla tp
    ON tp.subsector = c.subsector
CROSS JOIN total_general tg
WHERE c.cantidad >= %s
  AND (100.0 * c.cantidad / tm.total) >= %s
  AND (
      (c.cantidad::numeric / tm.total) /
      (tp.total_subsector::numeric / tg.total)
  ) >= %s
ORDER BY m.nombre, lq DESC, c.cantidad DESC
"""

with conexion() as conn, conn.cursor() as cur:
    cur.execute("SET TRANSACTION READ ONLY")
    cur.execute(
        "SELECT estado FROM cortes_denue WHERE id = %s",
        (args.corte,)
    )
    corte = cur.fetchone()
    if not corte or corte[0] != "publicado":
        raise ValueError("El corte no existe o no está publicado")

    cur.execute(
        SQL,
        (
            args.corte,
            args.min_est,
            args.min_pct,
            args.min_lq,
        )
    )
    filas = cur.fetchall()

perfiles = defaultdict(list)

for fila in filas:
    clave = fila[0].strip()
    perfiles[clave].append(fila)

print("\n=== ESPECIALIZACIÓN ECONÓMICA DE PUEBLA ===")
print("Corte:", args.corte)
print("Municipios con alguna especialización:", len(perfiles))
print("Especializaciones identificadas:", len(filas))

print("\n=== MUNICIPIOS DE INTERÉS ===")

objetivos = [
    "21078",  # Huitzilan de Serdán
    "21087",  # Jolalpan
    "21100",  # Naupan
    "21120",  # San Antonio Cañada
    "21182",  # Tlanepantla
    "21204",  # Yaonáhuac
    "21005",  # Acteopan
    "21033",  # Cohuecan
]

for clave in objetivos:
    lista = perfiles.get(clave, [])

    print(f"\nMunicipio {clave}")

    if not lista:
        print("Sin actividades que cumplan los umbrales")
        continue

    for fila in lista[:5]:
        _, nombre, subsector, cantidad, total, pct, pct_puebla, lq = fila

        print(
            f"{nombre} | SCIAN {subsector} | "
            f"{cantidad}/{total} establecimientos | "
            f"Municipio: {pct}% | "
            f"Puebla: {pct_puebla}% | "
            f"LQ: {lq}"
        )

print("\nAnálisis finalizado.")
print("No se modificó PostgreSQL ni S3.")
