# PostgreSQL y almacenamiento S3

El DDL base vive en [esquema.sql](../esquema.sql). [segmentacion_detallada.sql](../segmentacion_detallada.sql) agrega el segundo nivel. `PK` indica clave primaria y `FK`, clave foránea.

| Tabla | PK y referencias | Datos principales |
| --- | --- | --- |
| `municipios` | `clave` | Código poblano de cinco dígitos y nombre. |
| `actividades_scian` | `codigo` | Clase de seis dígitos y descripción. |
| `cortes_denue` | `id`; único `(periodo, revision)` y `sha256` | Fuente, fecha, estado y ruta de los originales. |
| `establecimientos_corte` | `(corte_id,id_denue)`; FK al corte y catálogos | ID de la unidad, nombre, municipio y clase. |
| `indicadores_municipales` | `(corte_id,clave_municipio,codigo_scian)`; FK al corte y catálogos | Cantidad no negativa y porcentaje municipal entre 0 y 100. |
| `importaciones_log` | `id`; FK opcional al corte | Estado, mensaje y marcas de tiempo del intento. |
| `modelos_ml` | `id`; FK al corte, único `(corte_id,version)` | Algoritmo, número de grupos, Silhouette y ruta S3. |
| `clusters_municipales` | `(modelo_id,clave_municipio)`; FK al modelo y catálogo | Número de cluster general por municipio. |
| `submodelos_ml` | `id`; FK al modelo, único `(modelo_padre_id,cluster_padre,version)` | Grupo padre, nivel SCIAN, mínimo, Silhouette y ruta S3. |
| `subclusters_municipales` | `(submodelo_id,clave_municipio)`; FK al submodelo y catálogo | Número de subcluster del municipio. |

Se indexan establecimientos por corte, municipio y clase; indicadores por corte, clase y municipio; asignaciones generales por modelo y grupo; submodelos por padre, grupo y versión; y asignaciones detalladas por submodelo y grupo. Las consultas de corte eligen el ID publicado más alto al omitir el parámetro, y las de modelo ordenan por versión e ID según el nivel.

El porcentaje persistido se calcula a cuatro decimales sobre el total municipal del corte. LQ agrega las cantidades desde los indicadores y calcula nuevamente porcentajes y referencia estatal. Las coordenadas se leen de los originales; el esquema de establecimientos no contiene columnas geográficas.

## Objetos S3

- El worker guarda `raw/denue/ediciones/<edicion>/capturas/<fecha>/rev-<n>/`. Contiene `metodologia.pdf`, `captura.json.gz` y archivos municipales de `cuantificar` y `pagina_*`.
- Hay prefijos históricos de captura manual, recuperación y muestras. El lector del mapa admite JSON simple o comprimido y descubre recuperaciones y páginas municipales.
- Los entrenadores guardan artefactos `joblib` con UUID en `modelos/corte_<id>/` y `subgrupos/`. Carga artefactos únicamente desde una fuente confiable. PostgreSQL guarda rutas y asignaciones, por lo que las vistas habituales no deserializan los modelos.
