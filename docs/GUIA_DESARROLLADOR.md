# Guía del desarrollador

## Primer recorrido

1. Lee el [README](../README.md) para conocer las pantallas y los datos verificados del corte 4.
2. Revisa la [arquitectura](ARQUITECTURA.md), el [flujo DENUE](FLUJO_DATOS.md) y el [inventario](ESTRUCTURA_REPOSITORIO.md).
3. Instala las dependencias en un entorno virtual y corre las pruebas antes de conectarte a servicios. Los ejemplos de instalación y validación están en [Despliegue](DESPLIEGUE.md).
4. Cuando tengas un PostgreSQL de desarrollo con cortes publicados, inicia FastAPI y React en terminales separadas. Abre `http://localhost:5173`. En `http://127.0.0.1:8000/docs` puedes explorar las rutas de la API v2.

Un **corte** identifica los datos que corresponden a una captura. Una **clase SCIAN** identifica una actividad con seis dígitos, un **subsector** usa los primeros tres y un **sector** agrupa los primeros dos con algunas combinaciones. Un **indicador** cuenta establecimientos de una clase en un municipio y corte. Un **cluster** agrupa estructuras económicas semejantes. Una **especialización** es una concentración relativa medida por LQ.

## Dónde trabajar

| Cambio | Entrada | Verificación |
| --- | --- | --- |
| Consulta o contrato | `api_puebla_v2.py`, [API](API.md) | Agrega una prueba del endpoint con datos controlados. Conserva la resolución del corte. |
| Pantalla, filtro o CSV | `segmentacion-puebla-react/src/`, [Frontend](ARQUITECTURA.md#frontend) | Ejecuta Node tests y build. Comprueba cargas, listas vacías y errores. |
| Worker o ingesta | `worker_denue.py`, `denue/extraccion.py`, [Contratos DENUE](CONTRATOS_DENUE.md) | Usa simulaciones y verifica que el último corte publicado siga accesible ante fallos. |

Para código nuevo, importa `extraer_municipio` desde `denue.extraccion`. La importación histórica desde `reanudar_denue_jerarquia_corregida` apunta a la misma función, y el script de raíz conserva las opciones `--probar` y `--reanudar`. Comprueba la extracción con `python -m unittest tests.test_extraccion_denue -v`.

Para el archivado JSON, usa `importar_denue.guardar_json` en los flujos que ya dependen de su bucket. Si el cliente y el bucket se reciben como argumentos, el escritor está en `denue.persistencia.s3`. Ejecuta `python -m unittest tests.test_persistencia_denue_s3 -v` para verificar el formato y la compatibilidad con clientes simulados.
| Descripción de grupos | [Machine learning](MACHINE_LEARNING.md) | Busca las implementaciones en `ml/general/` y `ml/subgrupos/`. Empieza con `--help` y reserva `--verificar` para un entorno aprobado. |
| IA | `asistente_datos.py` y `asistente_ia.py`, [guía Gemini](../ASISTENTE_IA.md) | Usa mocks. Los datos citados deben existir en el contexto. |

La suite local usa dobles de INEGI, S3 y Gemini, además de SQLite en memoria para ciertos cálculos SQL. Los scripts de nombre `probar_*` son diagnósticos manuales. Revisa el inventario antes de ejecutarlos.

## Herramientas manuales de diagnóstico

Estos comandos parten de la raíz y usan el entorno virtual del proyecto. Sus efectos son distintos de los de la suite automatizada.

| Comando | Tipo | Dependencias y efecto |
| --- | --- | --- |
| `python scripts/diagnosticos/verificar_token.py` | Lectura · INEGI | Usa `requests` y `DENUE_TOKEN`, o solicita el token de forma interactiva. Hace una consulta de prueba. |
| `python scripts/diagnosticos/probar_denue.py` | Lectura · INEGI | Usa `requests` y el token DENUE. Permite realizar consultas de la API y mostrar la respuesta o un error. |
| `python scripts/diagnosticos/probar_paginacion.py` | Lectura · INEGI | Usa `requests` y el token DENUE. Compara conteos e IDs por rangos de registros. |
| `python scripts/diagnosticos/probar_s3.py` | Escritura de prueba · S3 | Usa `boto3` y la cadena habitual de credenciales AWS. Crea o sobrescribe `pruebas/conexion.txt` en el bucket definido en el script y luego lo lee. |

Las tres herramientas de INEGI no escriben en PostgreSQL ni en S3. Pueden solicitar el token al cargar el módulo si falta en el entorno. Ejecuta estas utilidades solo cuando quieras realizar el diagnóstico correspondiente. Antes de usar la de S3, verifica el bucket, la cuenta y los permisos de escritura. La comprobación local sin servicios se hace con `python -m compileall -q scripts`.

## Ejecutar las pruebas Python

Las cinco suites están en [tests/](../tests/). Ejecuta estos comandos desde la raíz del repositorio:

```bash
python -m unittest discover -v
python -m unittest discover -s tests -t . -v
python -m unittest -v tests.test_especializaciones.EspecializacionesTest.test_cohuecan_devuelve_especializaciones_multiples_ordenadas
```

Para una suite completa, usa su módulo, por ejemplo `python -m unittest -v tests.test_similares`.

## Validación de esta revisión

Pasaron 39 pruebas Python, 3 pruebas Node y la compilación React. Se comparó el AST de los 31 módulos Python, descontando docstrings, y el contrato OpenAPI completo de las 15 rutas. También se comparó el contenido de SQL, unidades y frontend sin los comentarios, y se verificaron los enlaces internos en 15 documentos.

El DDL y las unidades systemd se verificaron estáticamente. No se aplicaron contra PostgreSQL ni se activaron servicios. Los resultados históricos y experimentales son los registrados en README y CRISP-DM. No se repitieron las pruebas contra EC2, las credenciales de AWS, la API de INEGI ni Gemini.
