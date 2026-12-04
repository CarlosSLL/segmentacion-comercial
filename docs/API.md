# Contratos FastAPI

Aplicación activa: `api_puebla_v2:app`. La ruta `/docs` muestra OpenAPI en un entorno iniciado. Todas las rutas abajo comienzan con `/api/v1`. Las claves municipales tienen cinco dígitos y empiezan con `21`. Si una ruta admite `corte_id`, al omitirlo se toma el mayor ID publicado, y un ID no publicado produce 404. Las validaciones de entrada pueden producir 422. Las consultas usan placeholders de psycopg; el orden de giros se restringe a opciones conocidas.

| Método y ruta | Parámetros | Respuesta o caso especial |
| --- | --- | --- |
| GET `/estado` | — | `corte`, `establecimientos`, `municipios`, `indicadores`, `modelo`. La señal DENUE se emite después del cuerpo cuando está configurada. |
| GET `/cortes` | — | Lista publicada con ID, periodo, revisión, fecha de publicación y estado. |
| GET `/municipios` | — | Lista de `clave` y `nombre`. |
| GET `/municipios/{clave}/perfil` | `corte_id`, `limite` 1–1000, por defecto 20 | Identifica el municipio, corte, total y actividades. Devuelve 404 si no existe. |
| GET `/municipios/{clave}/especializaciones` | `corte_id` | Municipio, `corte_id`, `periodo`, `parametros` y lista ordenada de resultados con subsector, descripción, conteos, porcentajes y LQ. |
| GET `/municipios/{clave}/ubicaciones` | `corte_id`, `limite` 1–5000, por defecto 2000 | `ubicaciones` y `hay_mas`. Requiere pertenencia municipal e ID presente en base; 503 ante fallos manejados de S3 o del archivo. |
| GET `/nichos` / `/competencia` | `giros`, `corte_id`, `orden` cantidad o porcentaje | Mismo agregado por municipio, con clases deduplicadas y ceros. Admite hasta 30 códigos de seis dígitos separados por comas. |
| GET `/municipios/{clave}/similares` | `giro` de seis dígitos, `corte_id`, `nivel` general o detallado | Modelo, grupo, nivel aplicado, referencia y comparables. Excluye el origen. Puede aplicar el grupo general si falta subgrupo. Devuelve 404 si falta modelo o asignación. |
| GET `/historico` | `municipio` y `giro` | Datos de la clase por cada corte publicado. Sigue disponible en la API aunque el frontend no lo presente como pantalla. |
| GET `/actividades` | `buscar` hasta 120 caracteres, `sector`, `corte_id`, `limite` 1–100 | Catálogo activo con total de coincidencias y la selección limitada. Sector inválido produce 422. |
| GET `/sectores` | `corte_id` | Catálogo de sectores presentes y conteos agregados. |
| GET `/segmentacion` | `corte_id` | Modelo, número de municipios y grupos con perfiles sectoriales, subgrupos y miembros. 404 si falta el modelo. |
| POST `/ia/interpretar` | JSON con `tipo` y filtros válidos | Análisis con evidencia y procedencia. |
| POST `/ia/preguntar` | Los filtros de interpretación y `pregunta` | Análisis del contexto sin caché de preguntas libres. |

Ejemplos de lectura local:

```bash
curl -fsS 'http://127.0.0.1:8000/api/v1/municipios/21005/especializaciones?corte_id=4'
curl -fsS 'http://127.0.0.1:8000/api/v1/municipios/21005/similares?giro=461110&nivel=detallado'
```

Forma de respuesta válida para un corte y municipio **ilustrativos** sin especializaciones:

```json
{"municipio":{"clave":"21005","nombre":"Acteopan"},"corte_id":99,"periodo":"ejemplo","parametros":{"min_establecimientos":20,"min_porcentaje_municipal":5,"min_lq":3,"digitos_scian":3},"especializaciones":[]}
```

## Integración Gemini

El router valida filtros con Pydantic y el cuerpo con un límite de 4 KiB. `asistente_datos.recuperar` invoca lectores autorizados, agrega las cifras y les asigna IDs. Gemini recibe el tipo, filtros, pregunta opcional, corte y contexto acotado. Genera un plan estructurado con IDs y acciones admitidas. FastAPI valida que cada ID exista, usa las observaciones originales y devuelve procedencia, hallazgos, estrategias y límites. Un plan sin evidencia explícita puede devolver insuficiencia; un ID inventado, JSON inválido o salida incoherente produce 502. Los controles de presupuesto y concurrencia devuelven 429. La falta de configuración, algunos errores de credenciales y conectividad se indican con 503; el timeout produce 504.

El límite del proyecto y el local son independientes. El local usa ventanas por proceso, 6 peticiones/minuto por cliente y 60 globales, máximo de 3 en curso, presupuesto diario, y caché de interpretaciones por 15 minutos y hasta 128 entradas. La consulta de Gemini usa 20 segundos, un intento y hasta 1024 tokens. Las claves viven en el servidor, y los errores del proveedor se traducen antes de devolverlos. El DENUE no mide demanda, ventas ni rentabilidad. Consulta [ASISTENTE_IA](../ASISTENTE_IA.md) para ejemplos POST, manejo de información sensible y condiciones de uso.
