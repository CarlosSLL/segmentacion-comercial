# Inventario del repositorio

Base de la auditoría: main en 586893c. La tabla cubre los archivos versionados y los manuales de esta revisión. No incluye entornos virtuales, node_modules, dist, credenciales privadas, capturas S3 ni artefactos de modelos, que se generan o administran aparte.

Los JSON estrictos se describen aquí porque no admiten comentarios. El lockfile y el respaldo histórico .save conservan su contenido. Las instrucciones antiguas de README_CAMBIOS y las utilidades de diagnóstico conservan interés histórico; para desplegar utiliza la guía actual.

| Archivo | Responsabilidad |
| --- | --- |
| [.env.example](../.env.example) | Plantilla pública de variables de Gemini; conservar sin secretos. |
| [.gitignore](../.gitignore) | Excluye entornos, credenciales y artefactos locales. |
| [ASISTENTE_IA.md](../ASISTENTE_IA.md) | Configuración, privacidad, contrato y uso de Gemini. |
| [CRISP_DM_Segmentacion_Comercial_Puebla.md](../CRISP_DM_Segmentacion_Comercial_Puebla.md) | Metodología y evidencia histórica del corte 4. |
| [README.md](../README.md) | Entrada del proyecto, resultados e instalación. |
| [README_CAMBIOS.md](../README_CAMBIOS.md) | Notas históricas del segundo nivel y referencia de migración. |
| [api_puebla.py](../api_puebla.py) | API v1 histórica; conserva rutas originales para diagnóstico. |
| [api_puebla_v2.py](../api_puebla_v2.py) | API actual; cortes, agregados, mapa, LQ, segmentación y montaje de Gemini. |
| [asistente_datos.py](../asistente_datos.py) | Adapta funciones de consulta a evidencias y alcances verificables. |
| [asistente_ia.py](../asistente_ia.py) | Router Pydantic, validación de planes, caché, límites y transporte Gemini. |
| [auditar_calidad.py](../auditar_calidad.py) | Lanzador de compatibilidad. |
| [scripts/analisis/__init__.py](../scripts/analisis/__init__.py) | Paquete de herramientas manuales, sin ejecutar análisis al importarlo. |
| [scripts/analisis/auditar_calidad.py](../scripts/analisis/auditar_calidad.py) | Auditor de solo lectura del corte 4 y de la matriz de entrenamiento. |
| [comparar_subgrupos.py](../comparar_subgrupos.py) | Lanzador de compatibilidad. |
| [scripts/analisis/comparar_subgrupos.py](../scripts/analisis/comparar_subgrupos.py) | Experimento PCA y raíz de proporciones; obtiene métricas sin persistir modelos. |
| [denue_bloqueo.py](../denue_bloqueo.py) | Candado de archivo Linux compartido y directorio de estado. |
| [denue_solicitud.py](../denue_solicitud.py) | Programación local y señal posterior a la respuesta web. |
| [deploy/DENUE.md](../deploy/DENUE.md) | Instalación del worker, verificación y recuperación. |
| [deploy/requirements-denue.txt](../deploy/requirements-denue.txt) | Dependencias de extracción, PostgreSQL, S3 y entrenamiento. |
| [deploy/systemd/denue-worker.path](../deploy/systemd/denue-worker.path) | Activa el servicio si existe el archivo pendiente. |
| [deploy/systemd/denue-worker.service](../deploy/systemd/denue-worker.service) | Ejecuta el proceso Python bajo un usuario de EC2. |
| [deploy/systemd/denue-worker.timer](../deploy/systemd/denue-worker.timer) | Lanza el servicio por calendario. |
| [diagnosticar_duplicado_denue.py](../diagnosticar_duplicado_denue.py) | Consultas reales para detectar solapamiento de IDs por páginas. |
| [entrenar_kmeans_puebla.py](../entrenar_kmeans_puebla.py) | Punto de entrada e import compatible del modelo general. |
| [ml/__init__.py](../ml/__init__.py) | Paquete de entrenadores. |
| [ml/general/__init__.py](../ml/general/__init__.py) | Paquete del modelo general. |
| [ml/general/entrenar_kmeans_puebla.py](../ml/general/entrenar_kmeans_puebla.py) | Preparación por sectores, evaluación y persistencia opcional del modelo general. |
| [entrenar_subgrupos.py](../entrenar_subgrupos.py) | Punto de entrada e import compatible del nivel detallado. |
| [ml/subgrupos/__init__.py](../ml/subgrupos/__init__.py) | Paquete del modelo detallado. |
| [ml/subgrupos/entrenar_subgrupos.py](../ml/subgrupos/entrenar_subgrupos.py) | Preparación por subsectores, evaluación y persistencia opcional del nivel detallado. |
| [especializaciones.py](../especializaciones.py) | SQL compartido de LQ, etiquetas y umbrales de FastAPI. |
| [esquema.sql](../esquema.sql) | Tablas, restricciones e índices del esquema base. |
| [importar_denue.py](../importar_denue.py) | Cliente INEGI, importación manual e interfaces reutilizadas por el worker. |
| [importar_muestra_denue.py](../importar_muestra_denue.py) | Importador histórico de muestra; puede escribir en PostgreSQL y S3. |
| [importar_municipios.py](../importar_municipios.py) | Carga por upsert del catálogo geográfico de Puebla. |
| [perfiles_especializacion.py](../perfiles_especializacion.py) | Lanzador de compatibilidad. |
| [scripts/analisis/perfiles_especializacion.py](../scripts/analisis/perfiles_especializacion.py) | CLI de solo lectura para consultar LQ con umbrales configurables. |
| [probar_clase_sin_paginacion.py](../probar_clase_sin_paginacion.py) | Diagnóstico de una clase con consulta completa y validación de IDs. |
| [scripts/diagnosticos/probar_denue.py](../scripts/diagnosticos/probar_denue.py) | Utilidad interactiva para explorar la API DENUE. |
| [probar_denue.py.save](../probar_denue.py.save) | Respaldo histórico de utilería interactiva. Se conserva sin editar y queda fuera de los comandos de instalación y las pruebas. |
| [scripts/diagnosticos/probar_paginacion.py](../scripts/diagnosticos/probar_paginacion.py) | Compara rangos e IDs con el total esperado de INEGI. |
| [scripts/diagnosticos/probar_s3.py](../scripts/diagnosticos/probar_s3.py) | Diagnóstico AWS que escribe y lee un objeto de prueba. |
| [reanudar_denue.py](../reanudar_denue.py) | Recuperación histórica con particiones SCIAN y páginas filtradas. |
| [denue/extraccion.py](../denue/extraccion.py) | Captura municipal, particiones SCIAN y validaciones compartidas. |
| [denue/persistencia/s3.py](../denue/persistencia/s3.py) | Escritura de JSON gzip con el cliente y el bucket del llamador. `importar_denue.guardar_json` conserva su firma histórica. |
| [reanudar_denue_jerarquia_corregida.py](../reanudar_denue_jerarquia_corregida.py) | Recuperación jerárquica y reexportación de la extracción para el worker y otros consumidores históricos. |
| [reanudar_denue_sin_paginacion.py](../reanudar_denue_sin_paginacion.py) | Recuperación histórica con bloque completo. |
| [requirements-ia.txt](../requirements-ia.txt) | SDK y validación del asistente Gemini. |
| [scian_subsectores_2023.json](../scian_subsectores_2023.json) | Etiquetas de subsectores para LQ obtenidas del catálogo oficial. |
| [segmentacion-puebla-react/.gitignore](../segmentacion-puebla-react/.gitignore) | Exclusiones del frontend. |
| [segmentacion-puebla-react/README.md](../segmentacion-puebla-react/README.md) | Ejecución, módulos, LQ y verificación de React. |
| [segmentacion-puebla-react/index.html](../segmentacion-puebla-react/index.html) | Documento servido y contenedor de React. |
| [segmentacion-puebla-react/package-lock.json](../segmentacion-puebla-react/package-lock.json) | Árbol npm generado para npm ci. |
| [segmentacion-puebla-react/package.json](../segmentacion-puebla-react/package.json) | Metadatos, scripts y dependencias de React y Vite. |
| [segmentacion-puebla-react/src/App.jsx](../segmentacion-puebla-react/src/App.jsx) | Pantallas, consultas y navegación. |
| [segmentacion-puebla-react/src/api.js](../segmentacion-puebla-react/src/api.js) | Peticiones HTTP del mismo origen y formato es-MX. |
| [segmentacion-puebla-react/src/components/ActivityPicker.jsx](../segmentacion-puebla-react/src/components/ActivityPicker.jsx) | Búsqueda de actividades SCIAN con debounce. |
| [segmentacion-puebla-react/src/components/AsistenteIA.jsx](../segmentacion-puebla-react/src/components/AsistenteIA.jsx) | Selección de filtros, interacción y presentación de Gemini. |
| [segmentacion-puebla-react/src/components/EstablishmentsMap.jsx](../segmentacion-puebla-react/src/components/EstablishmentsMap.jsx) | Ciclo de vida de Leaflet y un marcador por punto disponible. |
| [segmentacion-puebla-react/src/components/Widgets.jsx](../segmentacion-puebla-react/src/components/Widgets.jsx) | Controles, métricas, estados, tablas, barras y exportación. |
| [segmentacion-puebla-react/src/main.jsx](../segmentacion-puebla-react/src/main.jsx) | Montaje de React y carga de estilos. |
| [segmentacion-puebla-react/src/resultadosCSV.js](../segmentacion-puebla-react/src/resultadosCSV.js) | Serialización del conjunto visible a CSV. |
| [segmentacion-puebla-react/src/similares.js](../segmentacion-puebla-react/src/similares.js) | Filtro de actividad y ordenación del universo comparable. |
| [segmentacion-puebla-react/src/styles.css](../segmentacion-puebla-react/src/styles.css) | Estilos visuales compartidos y reglas responsivas. |
| [segmentacion-puebla-react/test-similares.js](../segmentacion-puebla-react/test-similares.js) | Pruebas Node de filtros, resultados nuevos y CSV. |
| [segmentacion-puebla-react/vite.config.js](../segmentacion-puebla-react/vite.config.js) | Plugin React, host de desarrollo y proxy /api. |
| [segmentacion_detallada.sql](../segmentacion_detallada.sql) | DDL e índices del segundo nivel. |
| [tests/__init__.py](../tests/__init__.py) | Paquete para el descubrimiento de Python desde la raíz. |
| [tests/test_asistente_ia.py](../tests/test_asistente_ia.py) | Validación, evidencias, contrato HTTP, cuotas y privacidad con mocks. |
| [tests/test_especializaciones.py](../tests/test_especializaciones.py) | Consulta LQ y endpoint ASGI con SQLite en memoria. |
| [tests/test_similares.py](../tests/test_similares.py) | Referencia, comparables y contexto Gemini con SQL y dobles de prueba. |
| [tests/test_ubicaciones_denue.py](../tests/test_ubicaciones_denue.py) | Lectura de objetos S3, formatos y coordenadas simuladas. |
| [tests/test_worker_denue.py](../tests/test_worker_denue.py) | Cortes, candado, reintentos, expiración AWS y señal ASGI simulados. |
| [ubicaciones_denue.py](../ubicaciones_denue.py) | Lee archivos originales para extraer coordenadas válidas del municipio. |
| [scripts/diagnosticos/verificar_token.py](../scripts/diagnosticos/verificar_token.py) | Diagnóstico interactivo de credencial INEGI. |
| [worker_denue.py](../worker_denue.py) | Orquesta comprobaciones, captura, validación, almacenamiento y publicación. |
| [docs/GUIA_DESARROLLADOR.md](../docs/GUIA_DESARROLLADOR.md) | Orientación para nuevos colaboradores. |
| [docs/ARQUITECTURA.md](../docs/ARQUITECTURA.md) | Componentes, dependencias y React. |
| [docs/FLUJO_DATOS.md](../docs/FLUJO_DATOS.md) | Origen y publicación de datos DENUE. |
| [docs/BASE_DATOS.md](../docs/BASE_DATOS.md) | Tablas, índices y almacenamiento. |
| [docs/MACHINE_LEARNING.md](../docs/MACHINE_LEARNING.md) | Entrenamiento, experimentos y LQ. |
| [docs/API.md](../docs/API.md) | Parámetros, contratos y ejemplos. |
| [docs/DESPLIEGUE.md](../docs/DESPLIEGUE.md) | Entornos, configuración y operación. |
| [docs/SOLUCION_PROBLEMAS.md](../docs/SOLUCION_PROBLEMAS.md) | Diagnóstico y recuperación. |
| [docs/ESTRUCTURA_REPOSITORIO.md](../docs/ESTRUCTURA_REPOSITORIO.md) | Inventario y alcance de la auditoría. |
