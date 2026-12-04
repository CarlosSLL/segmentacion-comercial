# Diagnóstico y recuperación

| Síntoma | Qué verificar |
| --- | --- |
| FastAPI no arranca | Desde la raíz y con el entorno virtual, inicia `api_puebla_v2:app`. Comprueba las dependencias de backend y los logs del servicio. Usa `/docs` para comprobar que estás en la versión correcta. |
| Todos los módulos muestran errores | Comprueba `GET /api/v1/estado` y `/cortes`. Un 404 puede indicar que falta un corte publicado; revisa conectividad PostgreSQL y el proxy de Nginx. |
| Una pantalla o botón no aparece | Confirma que Nginx sirve el build correspondiente a la revisión. El asistente solo se monta en módulos con datos cargados; una clave ausente afecta la solicitud, no la visibilidad del botón. |
| Especializaciones vacías | Verifica el corte y compara cantidad, cuota municipal y LQ en conjunto. Una lista vacía válida tiene HTTP 200. |
| Municipios similares sin filas | Revisa el filtro de actividad y el grupo/subgrupo aplicado. El total comparable puede ser mayor que el resultado de la tabla. |
| El mapa no presenta puntos | Verifica ruta S3 del corte, permisos List/Get y correspondencia por ID y municipio. Una lista vacía puede indicar que no hay coordenadas válidas; un 503 corresponde a un fallo de lectura contemplado. |
| Gemini devuelve 429, 503 o 504 | Distingue límite local, cuota del proveedor, configuración/credenciales, servicio y tiempo de espera. Consulta [ASISTENTE_IA](../ASISTENTE_IA.md). |
| Worker en `sin_novedad` | Compara la edición oficial detectada y la referencia efectiva. Es un resultado esperado si no hay avance. |
| Worker no inicia o quedó inconcluso | Revisa timer, path, permisos, candado y `estado.json`. El resultado de estado de FastAPI no acredita una importación. |
| Token de AWS Academy expiró | Renueva los tres valores de la sesión en la fuente privada y ejecuta `--verificar` con el usuario del servicio. |
| Cortes incompletos o archivos S3 sin referencia | Conserva la revisión para diagnóstico; el worker crea otra tras corregir el problema. Sigue el [runbook DENUE](../deploy/DENUE.md#recuperación). |

Comandos de observación en EC2, con nombres de unidad documentados por el proyecto:

```bash
systemctl is-active segmentacion-api nginx postgresql denue-worker.timer denue-worker.path
systemctl list-timers denue-worker.timer
journalctl -u denue-worker.service -n 50 --no-pager
```

Los scripts manuales de recuperación pueden escribir en PostgreSQL y S3. Distingue `--probar` (extracción de diagnóstico) de `--reanudar`, y `--verificar` de `--entrenar`. [`scripts/diagnosticos/probar_s3.py`](../scripts/diagnosticos/probar_s3.py) también escribe un objeto. Para revisar el token DENUE o la paginación, consulta las [herramientas manuales](GUIA_DESARROLLADOR.md#herramientas-manuales-de-diagnóstico). Evita copiar valores de credenciales o cadenas de conexión completas a tickets y logs.
