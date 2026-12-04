# Contratos del procesamiento DENUE

Esta referencia describe el flujo actual del worker y los límites que deben conservarse al reorganizar sus módulos.

## Edición, captura y persistencia

1. El worker adquiere el candado compartido, revisa capturas automáticas interrumpidas y compara la edición del documento metodológico oficial del INEGI con la mayor referencia entre `DENUE_EDICION_BASE` y las ediciones ya publicadas por el worker. Si no hay una edición posterior, termina sin descargar establecimientos.
2. Comprueba el catálogo de municipios y las tablas de segmentación detallada. Verifica acceso de listado a S3 y reserva en PostgreSQL una revisión en estado `procesando`.
3. Captura los municipios del catálogo. En S3 guarda el PDF oficial, el resumen `Cuantificar` y las filas originales de cada municipio, bajo `raw/denue/ediciones/<AAAA-MM>/capturas/<AAAAMMDD>/rev-<N>/`. Las respuestas de la API y el manifiesto `captura` se guardan como JSON comprimido. Para cada municipio validado inserta los establecimientos y las nuevas actividades en una transacción PostgreSQL.
4. Vuelve a consultar la edición y el PDF, exige que ambos coincidan con los del inicio y registra el manifiesto. El periodo `CAP_<edición>_<fecha UTC>` distingue la referencia oficial de la fecha de captura. La consulta de la API puede abarcar varios momentos y el PDF no garantiza una instantánea histórica oficial de esas filas.

## Funciones que consume el worker

| Módulo | Funciones y contrato |
| --- | --- |
| [`denue_bloqueo.py`](../denue_bloqueo.py) | `directorio_estado()` resuelve el directorio compartido. `bloqueo_importacion()` usa `flock` exclusivo no bloqueante sobre `worker.lock`; otro titular provoca `ImportacionOcupada`. El cierre del descriptor libera el candado y el archivo permanece. |
| [`denue_solicitud.py`](../denue_solicitud.py) | `intervalo()`, `toca_comprobar()`, `leer_estado()` y `guardar_estado()` administran la próxima comprobación. El estado reemplaza el JSON mediante un archivo temporal y mantiene por separado última comprobación, último éxito y último error. |
| [`importar_denue.py`](../importar_denue.py) | `sesion_http()` configura el cliente. `registrar_corte()` reserva la revisión. `guardar_json()` archiva la captura. `preparar_indicadores()` usa la conexión del llamador. `marcar_error()` puede limitarse a cortes en procesamiento. `ErrorConsultaDenue` y `consulta_transitoria()` permiten clasificar errores sin exponer el token. |
| [`denue/extraccion.py`](../denue/extraccion.py) | Implementa `extraer_municipio(sesion, municipio, codigos_catalogo)`. El worker conserva la importación histórica desde [`reanudar_denue_jerarquia_corregida.py`](../reanudar_denue_jerarquia_corregida.py). Ambas rutas exponen la misma función. |
| [Entrenador general](../ml/general/entrenar_kmeans_puebla.py) y [subgrupos](../ml/subgrupos/entrenar_subgrupos.py) | El worker llama a `conexion()`, `cargar_y_validar()`, `evaluar()` y `guardar()` del general, y a `cargar()`, `evaluar()` y `guardar()` del detallado. Las cargas y escrituras reciben el corte nuevo, la conexión del worker y el estado requerido `procesando`. |

## Extracción municipal y cobertura

Usa `from denue.extraccion import extraer_municipio` para código nuevo. El script de recuperación reexporta la función, sus auxiliares y los límites históricos. El extractor conserva el cliente HTTP de `importar_denue` y devuelve los datos al llamador, que decide cómo persistirlos.

- `extraer_municipio` recibe una sesión HTTP, la clave municipal de cinco dígitos y la colección de clases SCIAN conocidas. Devuelve `(registros, filas_cuantificar, originales)`. Cada registro normalizado contiene ID, nombre, clave municipal, clase SCIAN y descripción de la actividad.
- Suma sectores SCIAN disjuntos, incluidos sectores agrupados como `44-45`, y comprueba que las particiones hijas cuadren con su padre. Solicita subsectores de hasta 100 registros y ramas de hasta 1 000 en un bloque. Para ramas mayores intenta usar clases del catálogo. Si sus conteos no cuadran, puede intentar la rama completa hasta el máximo cautelar de 10 000. Estos umbrales son decisiones del código, no límites oficiales del INEGI.
- Valida el municipio en `AG` y en el prefijo de `AreaGeo`, el formato de la clase SCIAN, la pertenencia al filtro solicitado y la cantidad exacta por bloque. Rechaza un ID vacío o repetido en cualquier bloque del municipio.
- El worker exige 217 claves distintas del catálogo, recorre esas claves y rechaza una captura municipal vacía. Antes de entrenar, contrasta el conteo acumulado con PostgreSQL y exige 217 municipios distintos dentro del corte. La selección se basa en el catálogo de la base, sin una segunda lista canónica dentro del worker.
- La clave primaria `(corte_id, id_denue)` rechaza duplicados entre municipios durante la inserción automática y revierte el lote municipal. La importación manual y la recuperación tienen operaciones propias de actualización o sustitución. Sus reglas de escritura deben conservarse al separar la persistencia.

## Persistencia JSON en S3

El worker y los scripts de recuperación conservan `importar_denue.guardar_json(s3, prefijo, nombre, datos)`. La función lee `importar_denue.BUCKET` en cada llamada y delega en [`denue/persistencia/s3.py`](../denue/persistencia/s3.py), que recibe el cliente y el bucket explícitamente.

El escritor devuelve `<prefijo>/<nombre>.json.gz` y usa JSON compacto con Unicode sin escapar, codificación UTF-8 y compresión gzip. Envía `ContentType=application/json` y `ContentEncoding=gzip`. Las excepciones de `put_object` llegan al llamador. La escritura del PDF metodológico sigue a cargo del worker.

## Entorno y disparadores

- El importador carga `.env` al importarse con `load_dotenv(override=True)`. En una importación normal, la búsqueda implícita parte del archivo del importador. Con un lanzamiento mediante `python -c`, python-dotenv puede buscar desde el directorio de trabajo, como se verifica con la versión instalada durante esta fase. FastAPI y los entrenadores construyen explícitamente la ruta al `.env` de la raíz a partir de `__file__` y también permiten que sus valores sobrescriban el entorno.
- Los parámetros incluyen `DENUE_TOKEN`, `S3_BUCKET`, las variables `DB_*`, la edición base y el intervalo `DENUE_INTERVALO_SEGUNDOS`. Boto3 resuelve credenciales mediante su cadena de proveedores. El listado previo a la captura detecta algunos fallos de AWS temprano, y una sesión temporal todavía puede expirar durante una escritura posterior.
- `DENUE_DIRECTORIO_ESTADO` debe apuntar al mismo directorio para el servicio y los importadores. El candado usa `/var/lib/denue-worker` por defecto. La señal de FastAPI requiere que la variable esté definida. Una ruta relativa se interpreta desde el directorio de trabajo; en EC2 se usa una ruta absoluta compartida.
- `GET /api/v1/estado` registra `solicitar()` como tarea posterior a la respuesta, incluso cuando aún no hay un corte publicado. Si toca comprobar, la tarea crea un solo archivo `pendiente`. El servicio `oneshot` puede arrancar por la unidad `.path` o por el timer persistente de 15 minutos. El servicio trabaja desde `/home/ubuntu/segmentacion-puebla` y lee `/etc/default/denue-worker`. Véanse las [unidades systemd](../deploy/systemd/).

## Publicación y fallo

Para publicar se requiere una edición posterior, cobertura y conteos completos, PDF sin cambios durante la captura, archivo de originales en S3, indicadores y ambos modelos guardados para el nuevo corte. Indicadores, escrituras PostgreSQL de ambos entrenadores, transición a `publicado` y cierre del registro de importación comparten una transacción. La transición exige que el corte siga en `procesando`.

Una excepción previa al cierre impide publicar el corte nuevo. FastAPI sigue seleccionando cortes en estado `publicado`. Los objetos S3 y los lotes municipales confirmados previamente pueden permanecer asociados a la revisión fallida. La recuperación automática registra revisiones interrumpidas y los reintentos respetan el estado persistido. La prueba de transacción usa una conexión simulada y verifica la propagación del fallo y la ausencia de la sentencia de publicación.

## Verificación local

Ejecutar desde la raíz con las dependencias de [DENUE](../deploy/requirements-denue.txt), [Gemini](../requirements-ia.txt), FastAPI y HTTPX instaladas en un entorno aislado.

```sh
python -m unittest discover -v
python -m unittest discover -s tests -t . -v
python -m compileall -q tests
git diff --check
```

La prueba de exclusión usa procesos Linux, un directorio temporal propio y el candado real. Se puede ejecutar por separado con `python -m unittest tests.test_candado_denue -v`. Las pruebas nuevas de extracción sustituyen la consulta HTTP antes de que salga del proceso. La prueba de configuración copia únicamente los módulos necesarios y crea sus propios archivos `.env` sintéticos.


### Resultados de la fase 4B

| Verificación | Resultado |
| --- | --- |
| Línea base de `main` en `1735674` | 39 de 39 aprobadas |
| Ambos comandos de descubrimiento en Windows | 54 detectadas, 53 aprobadas y una omitida por requerir Linux |
| `python -m unittest tests.test_candado_denue -v` en Linux local | 1 de 1 aprobada con dos procesos reales |
| `python -m compileall -q tests` y `git diff --check` | Aprobadas |

Se añadieron 15 pruebas. La validación no conectó con INEGI, PostgreSQL ni S3 y no entrenó modelos.
