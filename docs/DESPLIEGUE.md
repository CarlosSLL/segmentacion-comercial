# Instalación y operación

## Entorno de desarrollo

Desde un checkout local de la rama que vas a revisar:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r deploy/requirements-denue.txt -r requirements-ia.txt
python -m pip install fastapi uvicorn httpx
python -m unittest discover -s tests -t . -v
cd segmentacion-puebla-react
npm ci
node --test test-similares.js
npm run build
```

En desarrollo, usa `uvicorn api_puebla_v2:app --host 127.0.0.1 --port 8000` desde la raíz y `npm run dev` en el frontend. Node debe cumplir los requisitos de Vite 7 de [README](../README.md#5-requisitos-e-instalación-de-desarrollo). Levantar una base nueva y crear el esquema son operaciones separadas. Consulta [Base de datos](BASE_DATOS.md) antes de aplicar DDL en una base de desarrollo o usar datos autorizados.

Las utilidades de [diagnóstico manual](GUIA_DESARROLLADOR.md#herramientas-manuales-de-diagnóstico) se ejecutan desde la raíz bajo `scripts/diagnosticos/`. Quedan fuera de la instalación y de las unidades systemd. La herramienta de S3 escribe un objeto de prueba y requiere una decisión operativa independiente.

Los entrenadores en `ml/` conservan sus comandos de raíz. Ambos cargan el `.env` de la raíz del checkout y mantienen los módulos de compatibilidad que utiliza el worker. Consulta [estructura y ejecución de ML](MACHINE_LEARNING.md#estructura-y-compatibilidad).

## Variables y límites

| Variable | Uso |
| --- | --- |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Conexión psycopg. Varias utilidades manuales antiguas tienen su propia configuración. |
| `DENUE_TOKEN` | Token para llamadas INEGI. |
| `S3_BUCKET` | Archivo original y modelos del importador. La lectura del mapa usa la ruta S3 guardada en el corte. |
| `DENUE_EDICION_BASE` | Referencia para comparar una edición posterior. |
| `DENUE_DIRECTORIO_ESTADO`, `DENUE_INTERVALO_SEGUNDOS` | Señal, candado, historial local e intervalo del worker. |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `IA_MAX_LLAMADAS_DIA` | Configuración y presupuesto local del asistente. |
| Credenciales AWS | La cadena de proveedores de boto3 obtiene credenciales del rol o del entorno/perfil autorizado. No deben viajar al navegador. |

## Infraestructura existente

El [README del proyecto](../README.md#7-despliegue-existente-en-aws-ec2) documenta la ruta estática usada en EC2 y la unidad de aplicación disponible en esa instancia. Nginx termina HTTPS, sirve `dist/` y reenvía `/api/` a Uvicorn en loopback. El repositorio no contiene el virtual host, el certificado ni la unidad activa de FastAPI. Verifica esos archivos en tu entorno autorizado antes de aplicar cambios.

Los archivos `denue-worker.service`, `denue-worker.timer` y `denue-worker.path` se explican en [deploy/DENUE.md](../deploy/DENUE.md). `--verificar` comprueba accesos y referencias sin descargar establecimientos ni entrenar modelos; habilitar unidades puede disparar una carga. Antes de una actualización aprobada, toma respaldo, ejecuta las pruebas y valida las rutas y permisos. Después de un cambio estático, comprueba que la versión servida corresponde al nuevo build; si cambia FastAPI, valida OpenAPI y reinicia el servicio según el procedimiento de la instancia.
