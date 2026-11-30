# Territorio — Plataforma React de segmentación comercial Puebla

Frontend React + Vite de **solo lectura**, conectado a `api_puebla.py` (FastAPI) en una única EC2. No requiere más recursos de AWS.

## Requisitos

- FastAPI debe estar ejecutándose en la **misma EC2** en `127.0.0.1:8000`.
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
- Perfil municipal (RF-03).
- Competencia (RF-04).
- Nichos económicos (RF-05).
- Municipios similares por K-Means (RF-09).
- Comparación histórica (RF-07, solo cortes **realmente disponibles**).
- Fuentes y cortes.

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
GET /api/v1/competencia?giros=461110,467111&orden=cantidad
GET /api/v1/nichos?giros=461110&orden=porcentaje
GET /api/v1/municipios/{clave}/similares?giro=461110
GET /api/v1/historico?municipio=21114&giro=461110
```
