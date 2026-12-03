# Asistente de inteligencia comercial

Los dos endpoints bajo `/api/v1/ia/` usan los filtros del módulo que el usuario está viendo. FastAPI obtiene agregados del corte publicado con las consultas existentes de perfil, giros, municipios similares y segmentación. Hay una consulta parametrizada adicional para comparar la participación municipal de una actividad con la estatal. Una comparación de dos municipios usa el mismo corte para ambos.

El servicio envía indicadores agregados y, si aplica, la pregunta a la API Gemini mediante el SDK oficial Google Gen AI. La salida JSON estructurada restringe la salida del modelo a un plan de evidencia y acciones. FastAPI rechaza referencias fuera del contexto e inserta nombres, observaciones, cantidades, porcentajes y procedencia desde los datos recuperados. Una respuesta insuficiente lo indica explícitamente. El modelo carece de herramientas, acceso a PostgreSQL y acceso a registros individuales de establecimientos. [Salida estructurada de Gemini](https://ai.google.dev/gemini-api/docs/structured-output)

## Configuración en el servidor

1. Instala las dependencias adicionales en el entorno virtual que usa FastAPI.

   ```bash
   ./venv/bin/python -m pip install -r requirements-ia.txt
   ```

2. Añade `GEMINI_API_KEY` y `GEMINI_MODEL` a la configuración privada que lee `api_puebla_v2.py`. Usa una clave del proyecto y un modelo Gemini compatible con salida JSON estructurada. `.env.example` documenta las claves y deja las credenciales vacías. Evita variables `VITE_`, registros de depuración del SDK y registro de cuerpos HTTP.
3. Configura `IA_MAX_LLAMADAS_DIA` según el presupuesto del proyecto. El valor predeterminado es 100 llamadas a Gemini por día UTC y por proceso.
4. En el despliegue habitual, compila React con `npm ci` y `npm run build` desde `segmentacion-puebla-react` y reinicia el servicio FastAPI después de cargar la configuración privada. El mismo proxy `/api/` sirve las rutas nuevas. Si faltan las variables, solo las rutas del asistente responden con un mensaje de configuración pendiente.

## Límites, costos y privacidad

- Máximo por proceso de 6 solicitudes por cliente por minuto, 60 solicitudes totales por minuto y 3 llamadas simultáneas al proveedor. Los periodos por minuto tienen ventanas fijas. Se usa la dirección del cliente que entrega ASGI. Configura los proxies de confianza en Uvicorn si necesitas distinguir clientes detrás de Nginx.
- El máximo diario cuenta intentos al proveedor, incluso fallidos. El caché en memoria conserva hasta 128 interpretaciones durante 15 minutos y distingue modelo, corte, filtros y evidencia. Las preguntas libres no se guardan en el caché. Un reinicio reinicia los contadores. Con varios procesos, los límites se aplican a cada uno. Usa los límites del proyecto Gemini según tu volumen de tráfico. [Precios de la API](https://ai.google.dev/gemini-api/docs/pricing)
- Límite de 4 KiB por solicitud, 500 caracteres por pregunta, 24.000 bytes para el contexto JSON y 1024 tokens de salida por llamada. El SDK usa un timeout de 20 segundos y queda configurado sin reintentos automáticos.
- El proveedor recibe la pregunta libre y los agregados pertinentes en una solicitud normal de generación. El filtro rechaza correos, enlaces, números con apariencia de teléfono y claves con prefijo `AIza` o `sk-`. El filtro no puede reconocer todos los datos personales. El formulario pide evitarlos. Los errores del proveedor, las solicitudes inválidas y las claves del servidor se excluyen de las respuestas al cliente. [Tratamiento de datos de la API](https://ai.google.dev/gemini-api/terms)

## Uso

El botón **Interpretar con IA** aparece al cargar los datos de Perfil municipal, Nichos y competencia, Municipios similares y Municipios clasificados. El perfil permite elegir un segundo municipio; Nichos y competencia, elegir el enfoque. Ambos endpoints muestran el identificador y el periodo del corte con los indicadores citados.

Ejemplos de cuerpos JSON para `POST /api/v1/ia/interpretar`

```json
{"tipo":"comparacion","municipio":"21114","municipio_comparar":"21119","corte_id":4}
```

```json
{"tipo":"nichos","giros":["461110"],"orden":"porcentaje","corte_id":4}
```

Ejemplo para `POST /api/v1/ia/preguntar`

```json
{"tipo":"kmeans","grupo":0,"corte_id":4,"pregunta":"¿Qué actividades caracterizan este grupo?"}
```

Usa un identificador de corte publicado. Si se omite, se consulta el último disponible. Los tipos válidos son `perfil`, `comparacion`, `nichos`, `competencia`, `similares` y `kmeans`. Una respuesta incluye `resumen`, `hallazgos`, `oportunidades`, `riesgos`, `recomendaciones`, `datos_utilizados`, `limitaciones`, `corte_id` y `periodo`.

El contexto se limita a las actividades predominantes, los municipios destacados o los grupos del corte, según el módulo. El asistente puede seleccionar un indicador válido que resulte poco relevante para una pregunta ambigua. El DENUE registra unidades económicas y no mide demanda, ventas ni rentabilidad. Las acciones y oportunidades son hipótesis para validar en campo.

## Pruebas

```bash
./venv/bin/python -m pip install httpx
./venv/bin/python -m unittest discover -v
cd segmentacion-puebla-react
npm ci
npm run build
```

Las pruebas usan PostgreSQL y Gemini simulados y ejercitan las rutas ASGI, la procedencia del corte, las consultas y la validación de evidencia, privacidad, cuotas, errores y caché. No consumen la API de Gemini.

Resultado del 3 de diciembre de 2026. Pasaron las 15 pruebas de `python -m unittest discover -v` y la compilación `npm run build`. Los 12 contratos GET de OpenAPI coincidieron con `main`. Queda pendiente probar el proveedor con una clave y un modelo de producción.
