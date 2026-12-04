# Aplicación de la metodología CRISP-DM al proyecto Segmentación Comercial de Puebla

**Proyecto:** Segmentación Comercial de Puebla  
**Área:** Minería de datos y aprendizaje automático no supervisado  
**Versión del informe:** 1.0 — diciembre de 2026  
**Conjunto analizado:** Corte 4, `captura_api_20261128` (captura de la API, no una edición histórica oficial independiente)  
**Alcance territorial:** 217 municipios del estado de Puebla, México

## Resumen ejecutivo

El proyecto Segmentación Comercial de Puebla utiliza registros de establecimientos económicos del Directorio Estadístico Nacional de Unidades Económicas (DENUE) del INEGI para caracterizar y agrupar municipios según su composición de actividades económicas. El sistema permite consultar perfiles municipales, comparar giros y competidores, identificar municipios similares y detectar especializaciones mediante el cociente de localización (LQ).

Se aplicó CRISP-DM (*Cross-Industry Standard Process for Data Mining*) mediante seis fases iterativas: comprensión del negocio, comprensión de los datos, preparación, modelado, evaluación y despliegue. En el corte analizado se utilizaron **411,395 establecimientos**, **217 municipios** y **31,046 registros de indicadores municipales por clase SCIAN**. La auditoría de integridad no encontró identificadores duplicados dentro del corte, nombres vacíos, diferencias de conteos por municipio y código SCIAN, ni porcentajes inconsistentes bajo las reglas implementadas.

El modelo general K-Means sobre proporciones de **20 sectores SCIAN** seleccionó **k = 2**, con **Silhouette = 0.6958** y grupos de **195 y 22 municipios**. Para el grupo mayoritario se entrenó un segundo nivel con **89 subsectores SCIAN**, que seleccionó **k = 2**, **Silhouette = 0.2089**, **Davies–Bouldin = 1.712** y grupos de **77 y 118 municipios**. Experimentos con PCA, Hellinger y ponderación de características no aportaron suficiente evidencia para sustituir el modelo publicado. En una prueba de 50 remuestreos del 85 % de los municipios, el submodelo actual obtuvo un **ARI promedio de 0.9620**, frente a **0.7482** para k = 3 sin ponderación y **0.8010** para k = 3 ponderado.

Como complemento interpretable se implementó el índice LQ por subsector, con un criterio inicial de **20 establecimientos**, **5 % de participación municipal** y **LQ ≥ 3**. Con estos umbrales se identificaron **79 especializaciones en 62 municipios**. La API y su visualización en React fueron verificadas con el municipio de Acteopan.

## 1. Comprensión del negocio

### 1.1 Problema

Los datos públicos de establecimientos están disponibles, pero su volumen y nivel de detalle dificultan su uso directo para comparar mercados locales. Un distribuidor, emprendedor, investigador o responsable de desarrollo económico necesita identificar qué actividades predominan en cada municipio, dónde existen concentraciones de determinados giros y qué municipios muestran estructuras económicas semejantes.

### 1.2 Objetivo general

Desarrollar una plataforma web que procese información pública del DENUE para caracterizar y segmentar los 217 municipios de Puebla, facilitar consultas de competencia y nichos comerciales y presentar información interpretable y actualizable.

### 1.3 Objetivos específicos

1. Extraer y conservar registros DENUE de los municipios del estado de Puebla y documentar el corte utilizado.
2. Validar integridad, cobertura municipal y consistencia de indicadores antes de publicar datos y modelos.
3. Agrupar municipios por **proporciones** de establecimientos según actividad SCIAN utilizando K-Means.
4. Evaluar distintos valores de *k*, métricas internas y estabilidad de las asignaciones.
5. Facilitar perfiles municipales, comparaciones de actividades y búsqueda de municipios similares.
6. Identificar actividades sobrerrepresentadas mediante el cociente de localización (LQ), sin confundir concentración relativa con demanda o rentabilidad.
7. Automatizar la comprobación de nuevas ediciones de referencia del DENUE y conservar cortes previos.

### 1.4 Criterios de éxito

- Cobertura de **217 municipios** para el corte publicado.
- Concordancia entre conteos de establecimientos e indicadores agregados.
- Modelos interpretables, con separación y estabilidad evaluadas y grupos no excesivamente pequeños.
- Disponibilidad de consultas funcionales en FastAPI y React.
- Conservación de las versiones publicadas sin sobrescribirlas por experimentos.
- Trazabilidad del origen y periodo de captura de los datos.

## 2. Comprensión de los datos

### 2.1 Fuente y unidad de observación

La fuente es la **API DENUE del INEGI**. Cada registro de `establecimientos_corte` representa un establecimiento identificado por `id_denue` y asociado a una clave municipal y una clase SCIAN de seis dígitos. Para agrupar municipios, la unidad de observación deja de ser el establecimiento y pasa a ser el **municipio**, representado por proporciones de establecimientos según sector o subsector económico.

El corte evaluado tiene identificador `4` y etiqueta `captura_api_20261128`. La fecha de captura **no debe confundirse con la fecha de edición oficial del DENUE**. La automatización toma como referencia documental la edición `2026-05`; la API puede incorporar correcciones sin ofrecer una selección histórica equivalente a una fotografía inmutable.

### 2.2 Dimensiones observadas

| Elemento | Resultado observado |
|---|---:|
| Municipios | 217 |
| Establecimientos del corte 4 | 411,395 |
| Registros de `indicadores_municipales` | 31,046 |
| Variables del modelo general | 20 sectores SCIAN |
| Municipios del grupo mayoritario | 195 |
| Variables del segundo nivel | 89 subsectores SCIAN |
| Proporción de ceros en la matriz del segundo nivel | 54.84 % |

Los ceros de la matriz indican **ausencia de establecimientos registrados en un subsector para el municipio**, no necesariamente valores perdidos. No se sustituyeron por promedios.

### 2.3 Hallazgos exploratorios

Se identificaron municipios con concentraciones elevadas en actividades específicas: por ejemplo, Acteopan registra 520 de 620 establecimientos en la clase de alfarería SCIAN 327111 (83.87 % del municipio). Cohuecan registra 380 de 507 en la misma clase (74.95 %). Estos casos se conservaron porque pueden representar especializaciones reales y no errores de medición.

El subsector SCIAN 314 resultó particularmente relevante para un conjunto de seis municipios: Huitzilan de Serdán, Jolalpan, Naupan, San Antonio Cañada, Tlanepantla y Yaonáhuac. En conjunto muestran una participación municipal promedio de 17.40 % en ese subsector, frente a 0.46 % en los otros 189 municipios del segundo nivel. Esa observación motivó el análisis de especialización LQ, pero **no justificó forzar un tercer cluster**.

## 3. Preparación de los datos

### 3.1 Ingesta, almacenamiento y agregación

Los scripts de importación consultan el DENUE, validan las respuestas y almacenan los establecimientos asociados a un corte. PostgreSQL mantiene los catálogos de municipios y actividades, los establecimientos y los indicadores agregados. S3 se utiliza para respaldar objetos de la extracción y artefactos de modelos. Los indicadores agregan establecimientos por **municipio y clase SCIAN**, con cantidades y porcentajes municipales.

### 3.2 Auditoría de integridad

Se ejecutó [`scripts/analisis/auditar_calidad.py`](scripts/analisis/auditar_calidad.py) en modo de solo lectura sobre el corte publicado. Los resultados fueron:

| Comprobación | Resultado |
|---|---:|
| Nombres vacíos o nulos | 0 |
| IDs DENUE duplicados dentro del corte | 0 |
| Municipios con registros | 217 |
| Conteos inconsistentes entre establecimientos e indicadores por municipio/clase SCIAN | 0 |
| Porcentajes municipales inconsistentes según tolerancia aplicada | 0 |
| Valores no finitos en matriz general | 0 |
| Proporciones negativas | 0 |

Los resultados **no acreditan una depuración exhaustiva del directorio en origen**: no comprueban exhaustivamente coordenadas, identidad real de negocios, actualidad individual de los establecimientos ni posibles errores de clasificación SCIAN. Por tanto, la conclusión correcta es que **no se detectaron anomalías de integridad en las pruebas aplicadas**, no que el conjunto de datos carezca de todo error.

### 3.3 Construcción de variables para aprendizaje automático

Se agregaron las clases de seis dígitos al nivel de sector (dos dígitos, unificando los grupos SCIAN 31–33, 44–45 y 48–49) para obtener la matriz general de **217 × 20**. En el segundo nivel se utilizaron las primeras tres cifras SCIAN, con matriz de **195 × 89**.

Para cada municipio *m* y actividad *s* se calculó:

**p(m,s) = establecimientos(m,s) / establecimientos_totales(m)**

Cada fila de proporciones suma aproximadamente 1, lo cual permite comparar la **estructura relativa** de municipios grandes y pequeños sin que el número absoluto de establecimientos domine las distancias euclidianas. No se aplicó `StandardScaler` al modelo publicado. Se conservaron las variables y municipios atípicos cuando no existía evidencia de error.

### 3.4 Decisión sobre limpieza

No se eliminaron registros ni municipios como consecuencia de la auditoría: las comprobaciones resultaron satisfactorias y se identificaron especializaciones potencialmente informativas. La preparación consistió principalmente en **validación, agregación SCIAN y normalización por proporciones**. Esta decisión evita confundir *valores atípicos económicos* con *registros incorrectos*.

## 4. Modelado

### 4.1 Modelo general de K-Means

El script `entrenar_kmeans_puebla.py` entrena K-Means con `random_state=42` y `n_init=20`, evalúa *k* de 2 a 10 mediante Silhouette y selecciona la mejor puntuación, favoreciendo el *k* menor en caso de empate. Los resultados principales del corte 4 fueron:

| k | Silhouette | Tamaños de clusters |
|---:|---:|---|
| **2** | **0.6958** | **22, 195** |
| 3 | 0.3969 | 20, 37, 160 |
| 4 | 0.2603 | 10, 26, 63, 118 |
| 5 | 0.2909 | 8, 12, 38, 58, 101 |
| 6 | 0.3026 | 4, 8, 12, 25, 62, 106 |

Se conservaron **dos grupos**: uno de 195 municipios con mayor participación promedio de comercio minorista, y otro de 22 con mayor proporción manufacturera. La etiqueta numérica del cluster no tiene significado ordinal.

### 4.2 Segundo nivel de K-Means

El script `entrenar_subgrupos.py` toma el grupo mayoritario y representa sus municipios mediante **89 subsectores**. Evalúa *k* de 2 a 8 con `random_state=42`, `n_init=30`, Silhouette, Davies–Bouldin y Calinski–Harabasz. El criterio de tamaño mínimo orientativo es **máx(5, techo(3 % del total de municipios))**, equivalente a 6 para 195 municipios.

| k | Silhouette | Davies–Bouldin | Calinski–Harabasz | Tamaños | Cumple mínimo |
|---:|---:|---:|---:|---|---|
| **2** | **0.2089** | **1.712** | **52.5** | **77, 118** | Sí |
| 3 | 0.1347 | 2.070 | 37.5 | 35, 75, 85 | Sí |
| 4 | 0.1408 | 1.770 | 32.9 | 6, 36, 73, 80 | Sí |
| 5 | 0.1525 | 1.548 | 30.6 | 4, 6, 35, 75, 75 | No |

La puntuación Silhouette más baja que en el modelo general indica perfiles menos separados en el segundo nivel. Dos grupos ofrecen una clasificación más gruesa, pero con mejor estabilidad experimental.

### 4.3 Experimento PCA

Se contrastó la agrupación con y sin reducción de dimensionalidad, conservando al menos el 95 % de la varianza:

| Nivel | Variables originales | Componentes PCA | Varianza conservada | Resultado para k = 2 |
|---|---:|---:|---:|---|
| General | 20 | 4 | 96.29 % | Misma partición: ARI = 1.0000, Silhouette original = 0.6958 |
| Detallado | 89 | 21 | 95.01 % | Misma partición: ARI = 1.0000, Silhouette original = 0.2089 |

**Decisión:** conservar las variables SCIAN originales en producción por su interpretabilidad y porque PCA no mejoró la partición seleccionada. PCA sí puede utilizarse para visualización exploratoria de dos dimensiones, sin afirmar que las dos componentes preservan el 95 % de la varianza.

### 4.4 Transformación Hellinger y ponderación

Se probó la raíz cuadrada de proporciones (geometría relacionada con Hellinger). Con *k* = 2, Silhouette en el espacio transformado fue 0.1576 y Davies–Bouldin 2.5361; el resultado no mostró ventajas suficientes para sustituir el submodelo actual. Las métricas calculadas sobre espacios diferentes no deben compararse como si utilizaran la misma distancia.

También se ensayó reducir la contribución a la **distancia cuadrática** del subsector SCIAN 461: para un peso 0.75, la coordenada se multiplica por √0.75. Con *k* = 3 se obtuvieron Silhouette = 0.2182 y Davies–Bouldin = 1.4546, medidos sobre el espacio original, y tamaños 6, 74 y 115. Aunque el tercer grupo reflejó especialización textil, su tamaño pequeño exigió una comprobación de robustez.

### 4.5 Robustez mediante remuestreo

Se entrenaron los candidatos sobre **50 submuestras de 85 % de los 195 municipios**, utilizando las mismas muestras para todos los modelos. Posteriormente se asignaron los 195 municipios y se calculó el índice de Rand ajustado (ARI) respecto a la agrupación de referencia de cada candidato.

| Indicador | Actual k = 2 | Original k = 3 | Ponderado k = 3 |
|---|---:|---:|---:|
| **ARI promedio** | **0.9620** | 0.7482 | 0.8010 |
| ARI mínimo | **0.6782** | 0.2916 | 0.3184 |
| Percentil 10 de ARI | **0.9172** | 0.3045 | 0.3594 |
| Pruebas con algún grupo menor de 6 | **0/50** | 1/50 | 18/50 |

**Decisión de modelado:** mantener **k = 2 sin ponderación** como segundo nivel publicado: fue el más estable de los tres enfoques y respetó siempre el tamaño mínimo en las pruebas. La evaluación de estabilidad ante submuestreo no sustituye una validación con un corte DENUE futuro.

## 5. Evaluación de resultados

### 5.1 Cumplimiento técnico y utilidad económica

El modelo general separa bien un perfil manufacturero de otro conjunto de economías predominantemente comerciales. El segundo nivel, aunque tiene Silhouette modesto, resulta más estable que los modelos alternativos de tres subgrupos. La interpretación debe apoyarse en la composición por actividad y no únicamente en una métrica estadística.

No se forzó la creación de un cluster textil. Un grupo identificado experimentalmente de seis municipios presentó una proporción media del SCIAN 314 de 17.40 %, frente a 0.46 % en los 189 municipios restantes, pero bajo remuestreo su recuperación fue menos confiable. Por ello, la especialización pasó a ser **una característica descriptiva independiente de K-Means**.

### 5.2 Cociente de localización (LQ)

Para un municipio *m* y subsector *s*, el índice es:

**LQ(m,s) = [establecimientos(m,s) / total_municipal(m)] / [establecimientos(Puebla,s) / total_Puebla]**

Se eligieron como umbrales iniciales: **≥ 20 establecimientos**, **≥ 5 % municipal** y **LQ ≥ 3**, calculados antes del redondeo y con una referencia estatal que incluye a los 217 municipios. En el corte 4 se obtuvieron **62 municipios con al menos una especialización** y **79 combinaciones municipio–subsector** que cumplieron los criterios. Estos umbrales constituyen una regla de interpretación de la plataforma, no un estándar universal.

**Caso verificado: Acteopan, subsector 327.** 520 de 620 establecimientos (83.87 % municipal), frente a 1.62 % estatal; LQ = **51.76**. El resultado fue corroborado mediante `GET /api/v1/municipios/21005/especializaciones` y visualizado correctamente en React.

**Advertencia:** un LQ alto expresa **sobrerrepresentación relativa de establecimientos**, no producción, empleo, ingresos, consumo, demanda insatisfecha ni rentabilidad. Para tomar decisiones de inversión serían necesarias variables externas adicionales.

### 5.3 Limitaciones y riesgos

- El DENUE representa establecimientos registrados; la cobertura puede diferir de toda la actividad económica real e informal.
- La fecha de captura API no constituye una serie histórica homogénea de ediciones oficiales.
- Un municipio pequeño puede alcanzar un LQ elevado con una cantidad relativamente reducida de establecimientos; los umbrales mitigan, pero no eliminan, este efecto.
- Los 217 municipios presentan tamaños de mercado distintos. Las **proporciones** miden estructura relativa, no potencial comercial absoluto.
- Los grupos no representan causalidad ni certifican conveniencia de establecer un negocio.
- Los ensayos usan el corte 4; faltan pruebas de generalización con una nueva edición independiente del DENUE.
- El ajuste de ponderaciones se exploró sobre el mismo conjunto de datos; no debe presentarse como una mejora confirmada fuera de la muestra.
- La auditoría no validó exhaustivamente precisión geográfica, clasificación correcta de cada establecimiento ni cambios administrativos futuros.

### 5.4 Uso responsable de la información

Los resultados se presentan como evidencia descriptiva para apoyar análisis territoriales, no como recomendaciones automáticas de éxito o fracaso empresarial. Se debe identificar la fuente INEGI, el periodo del corte y las definiciones de los indicadores. Conviene evitar etiquetas despectivas para municipios o interpretaciones que estigmaticen economías pequeñas o especializadas. Los resultados deben poder rastrearse hasta sus conteos y porcentajes originales.

## 6. Despliegue y operación

### 6.1 Arquitectura implementada

- **Fuente externa:** API DENUE del INEGI y documento metodológico de referencia.
- **Infraestructura:** una instancia **AWS EC2 Ubuntu**, una base **PostgreSQL** alojada en EC2 y un bucket **Amazon S3** para objetos de extracción y modelos.
- **Procesamiento:** scripts Python para ingestión, auditoría, agregación, modelado K-Means y especialización LQ.
- **API:** **FastAPI** (`api_puebla_v2.py`) con endpoints de perfiles, clasificación, municipios similares, actividades, competencia y especializaciones.
- **Interfaz:** **React + Vite**, publicado a través de **Nginx**; mapa de establecimientos con Leaflet.
- **Automatización:** `worker_denue.py` con unidades systemd `.timer`, `.path` y `.service`, directorio de estado y bloqueo de importación.
- **Asistente:** integración Gemini para interpretación y consultas, componente separado del cálculo estadístico de K-Means y LQ.

### 6.2 Actualización DENUE

El worker comprueba la edición metodológica de referencia, evita procesar automáticamente una edición igual a la ya registrada y registra sus comprobaciones en `estado.json`. Se verificó una ejecución real bajo systemd con `edicion_referencia = 2026-05`, `edicion_base = 2026-05`, 217 municipios y acceso S3. Al no haber edición posterior, terminó con estado `sin_novedad`, sin importar establecimientos nuevos. Las rutas de actualización completa ante una nueva edición fueron probadas con servicios simulados, **no mediante una nueva importación real en producción**.

La operación depende de la disponibilidad de la EC2 y las credenciales del entorno AWS Academy. No debe afirmarse que la actualización está garantizada cuando el laboratorio está apagado o la sesión ha caducado.

### 6.3 Validación funcional realizada

- `python -m scripts.analisis.auditar_calidad` — auditoría en modo lectura.
- `python entrenar_kmeans_puebla.py --corte 4 --verificar` — comparación de K y grupos generales.
- `python entrenar_subgrupos.py --corte 4 --verificar` — comparación de K y grupos detallados.
- `python -m scripts.analisis.perfiles_especializacion --corte 4 --min-est 20 --min-pct 5 --min-lq 3` — perfilado LQ.
- `python worker_denue.py --verificar` — comprobación DENUE sin carga de datos.
- `python -m unittest discover -v` — suite de pruebas Python del repositorio (se debe conservar evidencia del resultado de la última ejecución).
- `node --test test-similares.js` — tres pruebas de frontend aprobadas durante despliegue.
- `npm run build` — compilación Vite verificada en EC2.
- `GET /api/v1/municipios/21005/especializaciones` — respuesta verificada, reflejada en la interfaz del perfil municipal.

### 6.4 Operación futura y reevaluación

Ante una nueva captura DENUE, se recomienda repetir las auditorías, recalcular proporciones, entrenar versiones nuevas, comparar los indicadores de calidad y estabilidad contra el modelo publicado y revisar si cambiaron las especializaciones LQ. Los modelos actuales deben conservarse como línea base y las nuevas versiones publicarse solo después de validar cobertura y consistencia. La interfaz debe mostrar el corte utilizado y diferenciar la pertenencia a un cluster de las especializaciones relativas.

## Conclusión

La aplicación de CRISP-DM permitió separar dos cuestiones diferentes: **integridad del conjunto de datos** y **utilidad de la representación económica para agrupar municipios**. Los controles aplicados al corte 4 no detectaron inconsistencias que exigieran borrar establecimientos o municipios. La transformación a proporciones SCIAN ofreció una base adecuada para comparar estructuras municipales. La reducción con PCA conservó la mayoría de la varianza, pero no mejoró las agrupaciones seleccionadas. Los ensayos con ponderaciones produjeron un tercer perfil textil interpretable, aunque menos robusto ante remuestreo. En consecuencia, se mantuvo la segmentación jerárquica actual (2 grupos generales, más 2 subgrupos dentro del grupo mayoritario) y se agregó el índice LQ para describir especializaciones económicas sin forzar clusters poco estables.

La solución combina una extracción trazable, validaciones reproducibles, aprendizaje automático no supervisado y una interfaz consultable. Para futuras mejoras se recomienda utilizar nuevas capturas del DENUE para verificar estabilidad temporal e incorporar indicadores externos de demanda, población y dinámica económica si se desea evolucionar hacia recomendaciones comerciales predictivas.

## Evidencias técnicas y referencias

**Repositorio del proyecto:** [CarlosSLL/segmentacion-comercial](https://github.com/CarlosSLL/segmentacion-comercial)

**Código del proyecto:**
- `importar_denue.py`: importación y validación de establecimientos.
- [`scripts/analisis/auditar_calidad.py`](scripts/analisis/auditar_calidad.py): auditoría de integridad del corte publicado.
- `entrenar_kmeans_puebla.py`: modelo general y evaluación de k.
- `entrenar_subgrupos.py`: segundo nivel y métricas internas.
- `especializaciones.py` y [`scripts/analisis/perfiles_especializacion.py`](scripts/analisis/perfiles_especializacion.py): cálculo y verificación de LQ.
- `api_puebla_v2.py`: endpoints de consulta.
- `worker_denue.py` y `deploy/DENUE.md`: automatización y criterios de actualización.
- [tests/test_especializaciones.py](tests/test_especializaciones.py): pruebas del endpoint.

**Fuentes oficiales:**
- INEGI, [API DENUE](https://www.inegi.org.mx/servicios/api-denue/default.html).
- INEGI, [Documento metodológico DENUE](https://www.inegi.org.mx/contenidos/temas/directorio/doc/metodologia.pdf).

**Alcance de la evidencia:** Las métricas experimentales provienen de las ejecuciones compartidas desde EC2 durante diciembre de 2026. Algunas comparaciones (PCA, Hellinger, ponderaciones y remuestreo) se ejecutaron de forma exploratoria en terminal y no corresponden a un nuevo modelo publicado. Para auditoría futura conviene versionar los scripts y sus salidas de métricas, junto con el identificador del corte y las versiones de librerías.
