"""Cociente de localización por subsector SCIAN para un corte DENUE."""

# Define la consulta de solo lectura del cociente de localización y carga las etiquetas SCIAN 2023 locales. FastAPI y la CLI comparten el cálculo.

import json
from pathlib import Path


SUBSECTORES = json.loads(Path(__file__).with_name("scian_subsectores_2023.json").read_text(encoding="utf-8"))

PARAMETROS_LQ = {
    "min_establecimientos": 20,
    "min_porcentaje_municipal": 5,
    "min_lq": 3,
    "digitos_scian": 3,
}

# La referencia estatal incluye todos los municipios antes de aplicar los umbrales.
# Los productos cruzados aplican los umbrales sin redondear porcentajes ni cocientes.
SQL_LQ = """
WITH conteos AS (
    SELECT clave_municipio, SUBSTR(codigo_scian, 1, 3) AS subsector, SUM(cantidad) AS cantidad
    FROM indicadores_municipales
    WHERE corte_id = %s
    GROUP BY clave_municipio, SUBSTR(codigo_scian, 1, 3)
), totales_municipales AS (
    SELECT clave_municipio, SUM(cantidad) AS total FROM conteos GROUP BY clave_municipio
), totales_puebla AS (
    SELECT subsector, SUM(cantidad) AS total_subsector FROM conteos GROUP BY subsector
), total_general AS (
    SELECT SUM(cantidad) AS total FROM conteos
)
SELECT m.clave, m.nombre, c.subsector, c.cantidad AS establecimientos,
       tm.total AS total_establecimientos_municipales,
       100.0 * c.cantidad / NULLIF(tm.total, 0) AS porcentaje_municipal,
       100.0 * tp.total_subsector / NULLIF(tg.total, 0) AS porcentaje_estatal,
       (1.0 * c.cantidad * tg.total) / NULLIF(tm.total * tp.total_subsector, 0) AS lq
FROM conteos c
JOIN municipios m ON m.clave = c.clave_municipio
JOIN totales_municipales tm ON tm.clave_municipio = c.clave_municipio
JOIN totales_puebla tp ON tp.subsector = c.subsector
CROSS JOIN total_general tg
WHERE c.cantidad >= %s
  AND tm.total > 0 AND tp.total_subsector > 0 AND tg.total > 0
  AND 100.0 * c.cantidad >= %s * tm.total
  AND 1.0 * c.cantidad * tg.total >= %s * tm.total * tp.total_subsector
  AND (CAST(%s AS text) IS NULL OR c.clave_municipio = %s)
ORDER BY m.nombre, lq DESC, c.cantidad DESC, c.subsector
"""
