# Segmentación Comercial de Puebla

**Plataforma de análisis territorial y comercial de los 217 municipios del estado de Puebla**, basada en establecimientos del Directorio Estadístico Nacional de Unidades Económicas (DENUE) del INEGI, aprendizaje automático no supervisado y un asistente de inteligencia comercial.

El sistema permite consultar la estructura económica de un municipio, encontrar otros municipios con perfiles similares, comparar la presencia de actividades económicas, explorar establecimientos en un mapa e identificar especializaciones mediante el **cociente de localización (LQ)**. Se encuentra desplegado sobre una instancia **AWS EC2** con PostgreSQL, FastAPI, React y almacenamiento de archivos y modelos en **Amazon S3**.

> **Alcance de los resultados:** el DENUE registra unidades económicas. El número de establecimientos, su participación sectorial o un LQ elevado **no demuestran por sí solos demanda, ventas, rentabilidad ni viabilidad de inversión**. Los resultados son descriptivos y deben complementarse con investigación de campo.

## 1. Objetivo

Facilitar el análisis de la distribución de actividades económicas en Puebla para apoyar decisiones de exploración de mercados, comparación territorial y estudio de competencia, utilizando información oficial y métodos reproducibles de análisis de datos.

### Funcionalidades

- **Panel general:** estado del corte publicado, estadísticas y panorama económico.
- **Perfil municipal:** principales actividades SCIAN, conteos, porcentajes y mapa de establecimientos con Leaflet y OpenStreetMap.
- **Nichos y competencia:** comparación de presencia de giros SCIAN en los municipios; búsqueda por nombre de actividad y exportación de resultados.
- **Municipios similares:** comparación por grupos generales y, cuando exista, subgrupos detallados; filtros de actividad, ordenamiento y exportación CSV.
- **Municipios clasificados:** visualización de las agrupaciones K-Means y sus sectores representativos.
- **Especializaciones económicas:** actividades que presentan una concentración proporcional superior a la estatal, mediante LQ.
- **Asistente de inteligencia comercial (Gemini):** interpreta los indicadores del corte y responde preguntas con evidencias, recomendaciones de validación y limitaciones explícitas.
- **Actualización DENUE:** comprobación periódica de la edición metodológica de referencia mediante un worker independiente activado con `systemd`.

## 2. Arquitectura

```mermaid
flowchart TD
    INEGI[INEGI · API DENUE y catálogos SCIAN]
    WORKER[Worker DENUE · Python · systemd]
    S3[(Amazon S3 · capturas y modelos)]
    PG[(PostgreSQL · EC2)]
    ML[Scikit-learn · K-Means]
    API[FastAPI · Uvicorn · EC2]
    WEB[Nginx · HTTPS · EC2]
    UI[React · Vite · navegador]
    GEMINI[API de Gemini]

    INEGI --> WORKER
    WORKER --> S3
    WORKER --> PG
    PG --> ML
    ML --> S3
    ML --> PG
    PG --> API
    S3 --> API
    API <--> GEMINI
    UI <-->|HTTP /api/v1| WEB
    WEB --> API
    UI -->|consulta de estado| WEB
    API -.->|señal de comprobación| WORKER
```

**Infraestructura del proyecto:** una instancia Ubuntu en AWS EC2 y un bucket S3. PostgreSQL, FastAPI, Nginx y el worker residen en la misma instancia. React se compila como archivos estáticos servidos por Nginx. El backend utiliza `psycopg` para comunicarse con PostgreSQL; **no se utiliza SQLAlchemy ni Streamlit**.

### Tecnologías

| Capa | Tecnología |
| --- | --- |
| Fuente de datos | INEGI DENUE y clasificación SCIAN |
| Ingesta y procesamiento | Python, requests, pandas, NumPy |
| Base de datos | PostgreSQL y psycopg 3 |
| Archivos y artefactos | Amazon S3 y boto3 |
| Modelado | Scikit-learn (K-Means, PCA experimental, métricas) y joblib |
| API | FastAPI, Pydantic y Uvicorn |
| Interfaz | React, Vite, Leaflet y OpenStreetMap |
| Asistente de IA | Gemini mediante SDK Google Gen AI |
| Despliegue | Ubuntu EC2, Nginx, HTTPS y systemd |

## 3. Datos y resultados verificados

Los resultados siguientes corresponden al **corte 4** publicado en el entorno de pruebas/despliegue utilizado para el proyecto, con identificador `captura_api_20261128`:

| Indicador | Resultado |
| --- | ---: |
| Municipios con establecimientos | 217 |
| Establecimientos registrados | 411,395 |
| Filas de indicadores por municipio y clase SCIAN | 31,046 |
| Sectores SCIAN de la matriz general | 20 |
| Subsectores SCIAN del segundo nivel | 89 |
| K-Means general | `k=2` · 195 y 22 municipios |
| Silhouette del modelo general | **0.6958** |
| K-Means detallado (grupo de 195) | `k=2` · 77 y 118 municipios |
| Silhouette del segundo nivel | **0.2089** |
| Robustez del segundo nivel | **ARI promedio = 0.9620** en 50 submuestras del 85 % |
| Especializaciones con umbrales seleccionados | **79** en **62 municipios** |

> **Procedencia temporal:** `captura_api_20261128` indica una captura de la API realizada el 28 de noviembre de 2026, **no** una edición histórica oficial independiente. La edición metodológica de referencia configurada para la comprobación automática fue `2026-05`. La API DENUE entrega datos vigentes y no proporciona un selector de ediciones históricas; véase [deploy/DENUE.md](deploy/DENUE.md).

### Calidad y preparación de datos

La auditoría del corte 4 verificó la cobertura de municipios, unicidad de IDs DENUE dentro del corte, nombres no vacíos, coherencia entre establecimientos e indicadores por municipio y clase SCIAN, porcentajes agregados y validez de la matriz de ML. **No se detectaron anomalías en estas comprobaciones.** Esto no equivale a verificar exhaustivamente la exactitud geográfica, la clasificación económica o la actualidad de cada establecimiento.

Para entrenar los modelos se utilizan **proporciones por actividad** y no conteos absolutos, de modo que la comparación atiende a la composición económica y no únicamente al tamaño del municipio. Los ceros que representan actividades sin establecimientos registrados se conservan; tampoco se eliminan municipios especializados solo por presentar concentraciones elevadas.

### Evaluación de K-Means, PCA y robustez

- El modelo general con 20 sectores seleccionó `k=2` por Silhouette. PCA redujo la matriz a **4 componentes**, conservando **96.29 %** de la varianza, pero produjo la misma partición para `k=2` (ARI de 1.0000).
- En el segundo nivel, PCA redujo **89 subsectores a 21 componentes**, conservando **95.01 %** de varianza, sin mejorar el agrupamiento elegido (`k=2`).
- Se probaron la transformación Hellinger y una ponderación experimental del SCIAN 461. Un candidato `k=3` detectó un núcleo de seis municipios con especialización textil, pero mostró menor robustez ante submuestreo.
- En 50 pruebas con las **mismas submuestras**, el segundo nivel actual (`k=2`) obtuvo ARI promedio **0.9620**, frente a **0.7482** (`k=3` sin ponderación) y **0.8010** (`k=3` ponderado). Por ello se conservó el modelo publicado.

Los experimentos exploratorios no sustituyen una evaluación temporal con un corte independiente futuro. El proceso y la interpretación están documentados en [CRISP-DM](CRISP_DM_Segmentacion_Comercial_Puebla.md).

### Especialización económica (LQ)

El cociente de localización compara la proporción de establecimientos de un subsector en un municipio con su proporción en el estado de Puebla:

\[
LQ = \frac{\text{establecimientos del subsector / total municipal}}{\text{establecimientos del subsector en Puebla / total estatal}}
\]

La interfaz utiliza subsectores SCIAN de **3 dígitos** y, como reglas operativas iniciales, requiere al menos **20 establecimientos**, **5 % del total municipal** y **LQ ≥ 3**. Un municipio puede tener varias especializaciones. Estas etiquetas son independientes de los clusters de K-Means.

**Caso verificado: Acteopan, SCIAN 327.** Se registraron 520 de 620 establecimientos municipales (83.87 %), frente a 1.62 % del total estatal, con **LQ ≈ 51.76**. El indicador expresa concentración **relativa de establecimientos**; no equivale a producción económica, demanda ni ventaja competitiva garantizada.

## 4. Organización del repositorio

```text
segmentacion-comercial/
├── api_puebla_v2.py                 # API FastAPI en uso
├── asistente_datos.py               # Evidencias que consume el asistente
├── asistente_ia.py                  # Integración con Gemini
├── especializaciones.py            # Cálculo SQL del LQ
├── scian_subsectores_2023.json      # Etiquetas de subsectores SCIAN
├── importar_denue.py               # Importación de establecimientos
├── importar_municipios.py          # Catálogo de municipios de Puebla
├── worker_denue.py                 # Comprobación e importación automatizada
├── denue/extraccion.py             # Captura y validación municipal por SCIAN
├── entrenar_kmeans_puebla.py        # Entrada compatible del modelo general
├── entrenar_subgrupos.py            # Entrada compatible del modelo detallado
├── ml/
│   ├── general/                     # Implementación por sectores SCIAN
│   └── subgrupos/                   # Implementación por subsectores SCIAN
├── auditar_calidad.py  # Lanzador de compatibilidad
├── comparar_subgrupos.py  # Lanzador de compatibilidad
├── perfiles_especializacion.py  # Lanzador de compatibilidad
├── esquema.sql                     # Esquema PostgreSQL principal
├── segmentacion_detallada.sql      # Tablas de segundo nivel
├── requirements-ia.txt             # Dependencias del asistente
├── deploy/
│   ├── DENUE.md                    # Guía de actualización y recuperación
│   ├── requirements-denue.txt      # Dependencias de ingesta/modelado
│   └── systemd/                   # Worker service, timer y path
├── segmentacion-puebla-react/
│   ├── src/                        # Interfaz y componentes React
│   └── package.json
├── scripts/analisis/               # Auditoría, experimentos y perfiles LQ
├── scripts/diagnosticos/           # Diagnósticos manuales de INEGI y S3
├── tests/                          # Pruebas automatizadas Python
├── ASISTENTE_IA.md                 # Diseño, límites y pruebas de IA
├── CRISP_DM_Segmentacion_Comercial_Puebla.md
└── README.md
```

Las utilidades trasladadas a [scripts/diagnosticos/](scripts/diagnosticos/) se ejecutan manualmente. Consulta sus [dependencias y efectos](docs/GUIA_DESARROLLADOR.md#herramientas-manuales-de-diagnóstico). Otros scripts históricos de importación y recuperación permanecen en la raíz. La captura municipal se implementa en `denue.extraccion` y sigue disponible desde `reanudar_denue_jerarquia_corregida`. Consulta los [contratos DENUE](docs/CONTRATOS_DENUE.md). No todos están destinados a ejecutarse en producción.

## 5. Requisitos e instalación de desarrollo

**Requisitos:** Ubuntu o un entorno compatible, Python 3.10+ (revisar compatibilidad de versiones de librerías), PostgreSQL, Node.js compatible con Vite 7 (**20.19+ o 22.12+**), npm y una cuenta AWS con acceso al bucket S3. Para utilizar la extracción DENUE se necesita un token válido de su API; para el asistente, una clave de Gemini.

### 5.1 Clonar e instalar Python

```bash
git clone https://github.com/CarlosSLL/segmentacion-comercial.git
cd segmentacion-comercial
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r deploy/requirements-denue.txt -r requirements-ia.txt
python -m pip install fastapi uvicorn httpx
```

**Nota de reproducibilidad:** el repositorio distribuye dependencias de ingesta e IA en dos archivos; por el momento no incluye un archivo de dependencias de backend integral con versiones totalmente fijadas. El último comando añade los paquetes de API/pruebas que no están especificados en los dos anteriores. Conviene consolidar y fijar las dependencias en una futura mejora.

### 5.2 Variables de entorno

La configuración privada reside en un archivo `.env` en la **raíz del proyecto**. Puedes partir de `.env.example`, que actualmente documenta las variables de Gemini, y completar las demás:

```dotenv
DB_HOST=127.0.0.1
DB_PORT=5432
DB_NAME=segmentacion_puebla
DB_USER=denue_app
DB_PASSWORD=REEMPLAZAR_EN_SERVIDOR
DENUE_TOKEN=REEMPLAZAR_EN_SERVIDOR
S3_BUCKET=REEMPLAZAR_CON_BUCKET_REAL
GEMINI_API_KEY=REEMPLAZAR_EN_SERVIDOR
GEMINI_MODEL=REEMPLAZAR_CON_MODELO_COMPATIBLE
IA_MAX_LLAMADAS_DIA=100
```

No publiques estos valores reales en GitHub. `.gitignore` excluye `.env`, llaves privadas, datos exportados y modelos. Usa un rol de instancia con permisos mínimos cuando esté disponible; en AWS Academy el acceso puede depender de la vigencia del laboratorio y de las credenciales temporales.

### 5.3 Crear la base de datos (instalación nueva)

Crea un usuario PostgreSQL y la base `segmentacion_puebla` con los permisos correspondientes. Después ejecuta:

```bash
psql -h 127.0.0.1 -U denue_app -d segmentacion_puebla \
  -v ON_ERROR_STOP=1 -f esquema.sql
psql -h 127.0.0.1 -U denue_app -d segmentacion_puebla \
  -v ON_ERROR_STOP=1 -f segmentacion_detallada.sql
python importar_municipios.py
```

El importador de municipios solicita la contraseña de PostgreSQL de forma interactiva. **Crear el esquema y el catálogo no carga los 411,395 establecimientos**: una instalación nueva necesita su propia importación DENUE validada y los modelos asociados para mostrar el mismo contenido. Consulta el importador y la guía [deploy/DENUE.md](deploy/DENUE.md); la importación completa requiere autorización de acceso a INEGI/S3, tiempo de proceso y revisiones de consistencia. **No la ejecutes contra la base publicada sin respaldo y sin verificar el corte.**

### 5.4 Ejecutar FastAPI y React en desarrollo

En una terminal, desde la raíz y con el entorno Python activo:

```bash
uvicorn api_puebla_v2:app --host 127.0.0.1 --port 8000
```

En otra terminal:

```bash
cd segmentacion-puebla-react
npm ci
npm run dev
```

Abre `http://localhost:5173` en la máquina donde se ejecuta Vite (o usa reenvío de puertos con VS Code Remote-SSH). El proxy de Vite envía `/api/` a `127.0.0.1:8000`. FastAPI documenta sus endpoints en `http://127.0.0.1:8000/docs`.

La aplicación utiliza datos **publicados** que ya existan en PostgreSQL; no genera establecimientos de ejemplo automáticamente.

## 6. Pruebas y verificaciones seguras

Ejecutar desde la raíz del proyecto:

```bash
source venv/bin/activate
python -m unittest discover -v
```

Desde la raíz también puedes usar el descubrimiento explícito o ejecutar una suite:

```bash
python -m unittest discover -s tests -t . -v
python -m unittest -v tests.test_similares
```

Para verificar el corte 4 **sin guardar modelos ni alterar la base**:

```bash
python -m scripts.analisis.auditar_calidad
python entrenar_kmeans_puebla.py --corte 4 --verificar
python entrenar_subgrupos.py --corte 4 --verificar
python -m scripts.analisis.perfiles_especializacion --corte 4 --min-est 20 --min-pct 5 --min-lq 3
```

Los entrenadores también admiten `python -m ml.general.entrenar_kmeans_puebla --help` y `python -m ml.subgrupos.entrenar_subgrupos --help`. Los módulos de compatibilidad conservan los imports del worker y los comandos anteriores. Ambos entrenadores siguen cargando el `.env` de la raíz. [Organización de entrenadores](docs/MACHINE_LEARNING.md#estructura-y-compatibilidad)

Los comandos anteriores `python auditar_calidad.py`, `python comparar_subgrupos.py` y `python perfiles_especializacion.py` siguen disponibles como lanzadores. Consulta [herramientas de análisis](docs/MACHINE_LEARNING.md#herramientas-de-análisis-manual) para ver sus dependencias y efectos.

Estas comprobaciones presuponen que el corte 4 ya existe y está publicado. Para probar el frontend:

```bash
cd segmentacion-puebla-react
node --test test-similares.js
npm run build
```

En el entorno EC2 se verificaron **3/3 pruebas de frontend** y la compilación Vite. Las pruebas Python del repositorio utilizan mocks en diversos escenarios; no deben confundirse con una actualización real del DENUE o con pruebas exhaustivas en producción.

### API: ejemplos de consulta

```bash
curl -fsS http://127.0.0.1:8000/api/v1/estado
curl -fsS http://127.0.0.1:8000/api/v1/municipios/21005/perfil
curl -fsS http://127.0.0.1:8000/api/v1/municipios/21005/especializaciones
curl -fsS 'http://127.0.0.1:8000/api/v1/municipios/21005/similares?giro=461110&nivel=general'
```

El endpoint de estado también puede **solicitar una comprobación** al worker si el mecanismo de señales está configurado. Por defecto, los GET no publican datos nuevos directamente.

Para una interpretación del asistente configurado:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/ia/interpretar \
  -H 'Content-Type: application/json' \
  -d '{"tipo":"perfil","municipio":"21005","corte_id":4}'
```

Este POST **sí consume una llamada al proveedor Gemini** cuando hay evidencia y el resultado no se encuentra en caché. Los endpoints `POST /api/v1/ia/interpretar` y `POST /api/v1/ia/preguntar` se validaron funcionalmente desde la interfaz con datos de Acteopan y Acatlán; revisa [ASISTENTE_IA.md](ASISTENTE_IA.md) para límites, privacidad y errores.

## 7. Despliegue existente en AWS EC2

En el despliegue utilizado en el proyecto, Nginx sirve el directorio `/var/www/segmentacion-puebla/`, envía `/api/` al backend de FastAPI en `127.0.0.1:8000`, y PostgreSQL corre localmente. Las unidades de `systemd` incluyen `segmentacion-api`, `nginx`, `postgresql`, `denue-worker.timer` y `denue-worker.path`.

**Actualización del frontend, después de pasar pruebas y compilación:**

```bash
cd ~/segmentacion-puebla/segmentacion-puebla-react
npm ci && npm run build
sudo rsync -av --delete --exclude='/.well-known/' dist/ /var/www/segmentacion-puebla/
sudo nginx -t && sudo systemctl reload nginx
```

**Comprobación de servicios:**

```bash
sudo systemctl is-active segmentacion-api nginx postgresql \
  denue-worker.timer denue-worker.path
```

Los cambios del backend necesitan reiniciar `segmentacion-api` **solo después de pasar las pruebas**. La configuración real de Nginx, certificados y permisos de archivos depende de la instancia; este repositorio no contiene una unidad `segmentacion-api.service` ni una receta universal para crearla desde cero.

### Worker de actualización DENUE

El worker utiliza la edición oficial de referencia del documento metodológico del INEGI, un directorio de estado compartido y un bloqueo para evitar importaciones simultáneas. Puede activarse por temporizador o por señales del panel; **la consulta web no debe bloquearse mientras se revisa DENUE**.

Para una comprobación que no importe, entrene ni escriba datos:

```bash
cd ~/segmentacion-puebla
source venv/bin/activate
python worker_denue.py --verificar
```

En EC2 se verificó una ejecución real mediante `systemd-run` con acceso al bucket S3, 217 municipios y respuesta `sin_novedad`. El flujo de importación completa ante una **nueva edición** se ha probado con servicios simulados, no mediante una nueva publicación real observada. No actives el worker en una instalación nueva sin comprobar `DENUE_EDICION_BASE`, permisos, credenciales y estado publicado; sigue el procedimiento de [deploy/DENUE.md](deploy/DENUE.md).

## 8. Seguridad, ética y limitaciones

- **Secretos:** `DENUE_TOKEN`, `DB_PASSWORD`, `GEMINI_API_KEY` y credenciales AWS deben permanecer en el servidor, nunca en React ni en variables `VITE_`.
- **Acceso:** exponer al público únicamente el servicio web previsto mediante Nginx/HTTPS; PostgreSQL y el puerto interno de FastAPI deben mantenerse restringidos.
- **Disponibilidad:** el laboratorio AWS Academy y sus credenciales pueden expirar. Se requieren respaldo de PostgreSQL, control de accesos S3 y procedimientos de recuperación.
- **Asistente Gemini:** utiliza indicadores agregados del corte y devuelve evidencia contrastable. Sus sugerencias son hipótesis para investigar, no decisiones automáticas de inversión. Consulta [ASISTENTE_IA.md](ASISTENTE_IA.md).
- **Datos:** una captura vigente de la API DENUE no garantiza una instantánea histórica reproducible ni que todos los establecimientos sigan abiertos.
- **Cobertura:** la ausencia de un giro en el DENUE no demuestra demanda insatisfecha; la agrupación económica tampoco reemplaza información de población, poder adquisitivo, movilidad o ventas.
- **Enfoque territorial y SEAES:** se prioriza el uso transparente de datos oficiales para facilitar análisis territorial de los municipios de Puebla y evitar conclusiones discriminatorias sobre localidades con menor número de establecimientos. Las oportunidades deben validarse con trabajo de campo y contexto local.

## 9. Documentación adicional

- [Guía del desarrollador](docs/GUIA_DESARROLLADOR.md) y [arquitectura](docs/ARQUITECTURA.md)
- [Flujo DENUE](docs/FLUJO_DATOS.md) y [diccionario de datos](docs/BASE_DATOS.md)
- [Machine learning y especialización económica](docs/MACHINE_LEARNING.md)
- [Contratos y ejemplos de la API](docs/API.md)
- [Despliegue](docs/DESPLIEGUE.md) y [solución de problemas](docs/SOLUCION_PROBLEMAS.md)
- [Inventario de archivos](docs/ESTRUCTURA_REPOSITORIO.md)

- [Metodología CRISP-DM, limpieza, PCA y evaluación de modelos](CRISP_DM_Segmentacion_Comercial_Puebla.md)
- [Asistente Gemini: configuración, privacidad, límites y pruebas](ASISTENTE_IA.md)
- [Worker DENUE: instalación, actualizaciones y recuperación](deploy/DENUE.md)
- [Frontend React: ejecución y módulos](segmentacion-puebla-react/README.md)
- [Notas históricas de segmentación detallada](README_CAMBIOS.md) — algunas instrucciones corresponden a una versión anterior; para el estado actual deben prevalecer el código y la guía del worker.

**Fuentes oficiales:** [INEGI — DENUE](https://www.inegi.org.mx/app/mapa/denue/) · [API DENUE](https://www.inegi.org.mx/servicios/api-denue/default.html) · [Estructura SCIAN México 2023](https://www.inegi.org.mx/contenidos/app/scian/estructura2023.pdf).

## 10. Estado y trabajo futuro

La versión revisada tiene operativos el perfil municipal, el mapa, nichos y competencia, municipios similares, clasificaciones K-Means, especializaciones LQ y el asistente comercial. La comprobación programada de nuevas ediciones DENUE funciona en EC2; queda pendiente observar y validar el ciclo completo de una nueva edición real.

Mejoras futuras: documentación de instalación completamente automatizada, un `requirements.txt` integral con versiones fijadas, evidencias reproducibles de las corridas exploratorias y métricas en GitHub, respaldo/restauración verificables, evaluación temporal con nuevos cortes y presentación de resultados con indicadores socioeconómicos complementarios.

**Repositorio:** [CarlosSLL/segmentacion-comercial](https://github.com/CarlosSLL/segmentacion-comercial).

**Licencia:** el repositorio no incluye actualmente un archivo `LICENSE`; no se debe presumir una licencia de reutilización hasta que se defina expresamente.
