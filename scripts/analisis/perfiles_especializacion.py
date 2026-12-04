"""CLI que lee un corte publicado y aplica SQL_LQ. Recibe corte y tres umbrales, agrupa la salida por municipio e imprime perfiles sin modificar PostgreSQL ni S3."""


import argparse
from collections import defaultdict
from entrenar_kmeans_puebla import conexion
from especializaciones import SQL_LQ

parser = argparse.ArgumentParser()
parser.add_argument("--corte", type=int, default=4)
parser.add_argument("--min-est", type=int, default=10)
parser.add_argument("--min-pct", type=float, default=5.0)
parser.add_argument("--min-lq", type=float, default=2.0)
args = parser.parse_args()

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
        SQL_LQ,
        (
            args.corte,
            args.min_est,
            args.min_pct,
            args.min_lq,
            None,
            None,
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
            f"Municipio: {pct:.2f}% | "
            f"Puebla: {pct_puebla:.2f}% | "
            f"LQ: {lq:.2f}"
        )

print("\nAnálisis finalizado.")
print("No se modificó PostgreSQL ni S3.")
