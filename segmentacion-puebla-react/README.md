# Segmentacion Comercial — Plataforma React de segmentación comercial Puebla

Frontend React + Vite de **solo lectura**, conectado a `api_puebla_v2.py` (FastAPI) en una única EC2.

## Requisitos

- FastAPI debe estar ejecutándose en la **misma EC2** con `uvicorn api_puebla_v2:app --host 127.0.0.1 --port 8000`.
- Node.js 20.19+ o 22.12+ y npm.
- PostgreSQL y los datos del DENUE ya publicados.

## Instalación en EC2

```bash
# Subir y descomprimir el ZIP en ~/segmentacion-puebla
cd ~/segmentacion-puebla/segmentacion-puebla-react
npm install
npm run dev
```

En VS Code Remote SSH, reenviar el **puerto 5173** y abrir `http://localhost:5173` en el navegador. Se puede reenviar también el 8000 para ver Swagger, pero no es necesario para la app React.

## Cómo funciona la conexión

- React realiza peticiones a **rutas relativas**: `/api/v1/...`.
- `vite.config.js` hace proxy a `http://127.0.0.1:8000`.
- No debes habilitar el puerto 8000 en el grupo de seguridad ni añadir CORS a FastAPI para esta configuración.
- Producción: `npm run build` genera `dist/`; Nginx debe servir `dist/` y hacer proxy de `/api/` a FastAPI en localhost. No exponer el servidor de desarrollo Vite a internet.

## Módulos

- Panel general (estado del corte, estadísticas, perfil de Puebla).
- Perfil municipal con mapa Leaflet y OpenStreetMap (RF-03).
- Nichos y competencia con búsqueda y exportación comunes (RF-04 y RF-05).
- Municipios similares por K-Means (RF-09).
- Fuentes y cortes.

El mapa consulta los archivos originales del DENUE en la ruta S3 del corte publicado y comprueba cada ID contra los establecimientos del municipio en PostgreSQL. El esquema del repositorio guarda la identificación de los establecimientos y el importador conserva la respuesta original en S3. La API necesita `boto3` y acceso de lectura a esos objetos (`s3:GetObject` y, para rutas con prefijo, `s3:ListBucket`). El mapa muestra hasta 2,000 puntos por consulta y avisa cuando hay más. Si faltan coordenadas válidas, muestra un estado vacío.

## IMPORTANTE: automatización

Esta versión no ejecuta importaciones ni entrena modelos cuando se abre la página. La extracción automática (RF-01) y el procesamiento automático se implementarán en un **worker independiente en EC2** con `systemd` y una cola persistente. Esta separación evita bloquear la web. La app muestra únicamente datos publicados; no presenta datos ficticios cuando la API falla.

## Seguridad

No guardes `DENUE_TOKEN`, contraseñas de PostgreSQL ni credenciales de AWS en React ni en variables VITE_ (terminan visibles en el navegador). Esos secretos permanecen en el backend de la EC2.

## Endpoints usados

```
GET /api/v1/estado
GET /api/v1/municipios
GET /api/v1/cortes
GET /api/v1/municipios/{clave}/perfil?limite=20&corte_id=4
GET /api/v1/municipios/{clave}/ubicaciones?corte_id=4
GET /api/v1/nichos?giros=461110&orden=porcentaje
GET /api/v1/municipios/{clave}/similares?giro=461110
```

## Municipios similares

El resultado distingue el total de comparables del grupo o subgrupo, excluyendo al municipio de referencia, y el número de municipios que cumple el filtro. La pantalla inicia con los municipios con actividad registrada. La tabla y el CSV comparten el filtro y el orden, y el asistente recibe el filtro junto con los conteos de todo el grupo.

El endpoint de similares conserva los comparables completos y agrega `referencia` con nombre, cantidad del giro y porcentaje sobre el total municipal del mismo corte. Cuando faltan registros del giro o el total municipal es cero, el indicador correspondiente devuelve cero. La ausencia de establecimientos registrados puede motivar una investigación, pero no demuestra demanda.

### Verificación

- `python -m unittest discover -v` desde la raíz del repositorio. Pasaron 17 pruebas, con servicios simulados y comprobación del cálculo de indicadores en SQL local.
- `node --test test-similares.js` desde esta carpeta. Pasaron 3 pruebas de filtros, orden y CSV.
- `npm run build` desde esta carpeta. Compiló correctamente.


## Especializaciones económicas

En Perfil municipal, la tabla de especializaciones usa el mismo corte publicado que el perfil. El endpoint `GET /api/v1/municipios/{clave}/especializaciones?corte_id=4` usa el corte publicado más reciente si se omite el identificador. Devuelve la procedencia, los umbrales y la lista de subsectores ordenada por LQ descendente. Si el municipio no cumple los criterios, la lista está vacía.

La consulta agrupa las clases SCIAN por sus primeros tres dígitos sumando cantidades. Divide la participación municipal del subsector entre la participación del mismo subsector en todo Puebla, usando el mismo corte. Los tres umbrales se aplican antes de presentar resultados redondeados. Los nombres corresponden a la estructura SCIAN México 2023; si un código de otro catálogo no tiene equivalente, se muestra su código con un aviso. [Estructura SCIAN México 2023 del INEGI](https://www.inegi.org.mx/contenidos/app/scian/estructura2023.pdf)

El LQ mide concentración relativa de establecimientos registrados. Su cálculo es de solo lectura y no cambia la agrupación K-Means. El análisis de línea de comandos comparte la consulta y conserva sus parámetros previos.
