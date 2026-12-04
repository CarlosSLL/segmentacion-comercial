# Actualización del DENUE en EC2

El worker lee el mes y año impresos en la portada del documento metodológico vigente del INEGI. Por ejemplo, `DENUE 05/2026` se usa como edición oficial de referencia `2026-05`. La fecha de la petición y las cabeceras HTTP quedan fuera de la detección de ediciones. [Documento metodológico vigente](https://www.inegi.org.mx/contenidos/temas/directorio/doc/metodologia.pdf) · [Nota de corrección del INEGI](https://www.inegi.org.mx/app/mapa/denue/nota.pdf)

La API DENUE entrega datos vigentes y carece de un selector de edición. El corte `CAP_2026-05_20261130` identifica una **captura de la API iniciada el 30 de noviembre de 2026 UTC** con la edición `2026-05` como referencia. La captura se valida contra `Cuantificar`. La coincidencia del documento antes y después de la extracción no garantiza que los datos sean una instantánea histórica oficial. En S3, `captura.json.gz` consigna las dos fuentes, la edición de referencia, el inicio y fin UTC de la extracción y la cantidad de registros. Las correcciones dentro del mismo mes quedan fuera de la actualización automática. Los cortes previos con etiqueta `DENUE_AAAA-MM` se siguen reconociendo para deduplicación. [Métodos de la API DENUE](https://www.inegi.org.mx/servicios/api-denue/default.html)

## Instalación

Las unidades de ejemplo usan Ubuntu, la cuenta `ubuntu` y un checkout en `/home/ubuntu/segmentacion-puebla`. Ajusta usuario y rutas en las tres unidades y comandos si tu EC2 usa otros valores. El worker y FastAPI comparten una cuenta Linux o necesitan acceso al mismo directorio de estado. La base debe tener ya las tablas del proyecto, incluidas `submodelos_ml` y `subclusters_municipales`.

Desde el checkout en EC2:

```bash
./venv/bin/python -m pip install -r deploy/requirements-denue.txt
sudo install -d -o ubuntu -g ubuntu -m 0750 /var/lib/denue-worker
sudo install -m 0644 deploy/systemd/denue-worker.{service,timer,path} /etc/systemd/system/
sudoedit /etc/default/denue-worker
```

Ejemplo de configuración en `/etc/default/denue-worker`

```ini
DENUE_DIRECTORIO_ESTADO=/var/lib/denue-worker
DENUE_INTERVALO_SEGUNDOS=86400
DENUE_EDICION_BASE=2026-05
```

Elige `DENUE_EDICION_BASE` después de comprobar qué edición cubre tu último corte. El valor anterior es un ejemplo. La primera ejecución compara con esa fecha y con las ediciones de referencia de las capturas previas del worker. Si tu corte anterior solo tiene fecha de captura, verifica su procedencia antes de fijar la base. Los valores de conexión (incluido `DB_PORT`), `DENUE_TOKEN` y `S3_BUCKET` se toman de la configuración existente. La sesión o el rol de la EC2 necesita `s3:ListBucket` para el prefijo `raw/denue/ediciones/` y `s3:PutObject` en ese prefijo y en `modelos/` del bucket existente.

Si FastAPI usa una unidad systemd, añade esta configuración a su override con `systemctl edit <unidad-fastapi>`:

```ini
[Service]
EnvironmentFile=/etc/default/denue-worker
```

Si Uvicorn se ejecuta desde una terminal, exporta `DENUE_DIRECTORIO_ESTADO` y `DENUE_INTERVALO_SEGUNDOS` antes de iniciarlo. Al abrir el panel, la consulta existente a `GET /api/v1/estado` deja una señal local en segundo plano. La unidad `.path` activa el mismo servicio que la unidad `.timer`, cuyo pulso es cada 15 minutos. Ambos respetan la próxima comprobación registrada en disco.

El worker y los comandos manuales `importar_denue.py`, `importar_municipios.py`, `importar_muestra_denue.py` y las tres variantes de `reanudar_denue*.py --reanudar` comparten `worker.lock`. Ejecuta todos desde este checkout, con la misma cuenta Linux y el mismo `DENUE_DIRECTORIO_ESTADO`. El sistema operativo libera el bloqueo al cerrar el proceso. Conserva el archivo mientras los servicios estén activos. Cuando un importador manual tiene el candado, el worker difiere la comprobación hasta la siguiente activación.

```bash
sudo systemd-analyze verify /etc/systemd/system/denue-worker.{service,timer,path}
sudo systemctl daemon-reload
sudo systemctl enable --now denue-worker.timer denue-worker.path
sudo systemctl restart <unidad-fastapi>
systemctl list-timers denue-worker.timer
journalctl -u denue-worker.service -n 50
```

Habilitar estas unidades permite una carga real si el INEGI anuncia una edición posterior a la base.

## Verificación de solo lectura

Ejecuta este comando con la configuración del servicio. Consulta la portada oficial, el corte de referencia y el catálogo municipal en una transacción PostgreSQL de solo lectura. En S3 únicamente lista hasta un objeto del prefijo del worker. Informa si hay una edición posterior sin descargar establecimientos, crear registros, guardar objetos, cambiar el estado local ni entrenar.

```bash
sudo systemd-run --wait --pipe --collect \
  -p User=ubuntu -p WorkingDirectory=/home/ubuntu/segmentacion-puebla \
  -p EnvironmentFile=/etc/default/denue-worker \
  /home/ubuntu/segmentacion-puebla/venv/bin/python worker_denue.py --verificar
```

Para simular una carga completa sin servicios reales:

```bash
./venv/bin/python -m unittest discover -v
```

La simulación recorre 217 claves municipales, envía originales y metadatos a S3 simulado y registra el corte con PostgreSQL simulado. La suite también verifica el bloqueo, los reintentos tras fallos de INEGI, S3 y PostgreSQL, la caducidad de AWS antes y durante la carga, la recuperación de revisiones interrumpidas, el rechazo de coberturas incompletas y el modo de solo lectura.

Resultado de la revisión del 30 de noviembre de 2026: 19 pruebas aprobadas con `python -m unittest discover -v`. La caducidad de AWS Academy, la exclusión de procesos y las transacciones de publicación se comprobaron con servicios simulados. Sigue pendiente validar `--verificar` con la cuenta del servicio en EC2.

## Credenciales temporales de AWS Academy

El token de sesión de Academy caduca junto con la clave temporal. Una comprobación de `ListObjectsV2` detecta errores como `ExpiredToken` antes de reservar un corte. Si el token caduca durante la importación o al subir un modelo, se registra `aws_credenciales`; el corte en preparación queda en error si PostgreSQL está disponible. Los objetos parciales conservan su prefijo y el último corte publicado sigue visible. Esa categoría no activa el backoff rápido, porque repetir la operación con la misma sesión vencida vuelve a fallar. [Credenciales temporales de AWS](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_temp_use-resources.html)

Renueva la sesión en AWS Academy y actualiza las tres variables de la fuente de credenciales que ya usa el servicio, o las tres entradas del perfil configurado: clave de acceso, clave secreta y token de sesión. Las variables de entorno tienen prioridad sobre un perfil de archivo. Una nueva ejecución de este servicio vuelve a leer la fuente de credenciales. Usa primero `--verificar` con el mismo usuario y entorno de systemd; si funciona, puedes iniciar de inmediato otro intento con el comando de recuperación. [Configuración de credenciales del SDK](https://docs.aws.amazon.com/sdkref/latest/guide/feature-static-credentials.html)

## Recuperación

1. Consulta `journalctl -u denue-worker.service` y `/var/lib/denue-worker/estado.json`. El estado conserva por separado `ultima_comprobacion` (incluido un intento en curso), `ultima_comprobacion_exitosa` (publicado o sin novedad) y `ultimo_error` (se conserva después de un éxito). Cada resultado registra fecha UTC, estado, registros validados, duración y, cuando aplica, el tipo de error. PostgreSQL conserva el inicio y el desenlace de la importación en `importaciones_log`.
2. Para errores transitorios el worker programa hasta tres reintentos separados por 15, 30 y 60 minutos. Tras agotarlos espera el intervalo normal, con un mínimo de una hora, hasta una comprobación exitosa. El timer puede sumar hasta 15 minutos a esa espera. Los errores de configuración, credenciales o validación usan el intervalo normal. Si el proceso termina abruptamente, el siguiente intento registra la interrupción y marca la revisión en preparación como fallida.
3. Si necesitas reintentar de inmediato tras corregir la causa, detén las activaciones y confirma que el servicio esté inactivo. Ejecuta `--ahora` con el entorno del servicio y vuelve a habilitar las activaciones. El worker reserva una revisión nueva para la fecha de captura o una ruta nueva si cambió el día UTC. Conserva las revisiones parciales para auditoría. Recupera los cortes del worker con este procedimiento; los comandos manuales de reanudación rechazan estos cortes.

```bash
sudo systemctl stop denue-worker.timer denue-worker.path
systemctl is-active denue-worker.service
# Continúa únicamente si el servicio está inactivo.
sudo systemd-run --wait --pipe --collect \
  -p User=ubuntu -p WorkingDirectory=/home/ubuntu/segmentacion-puebla \
  -p EnvironmentFile=/etc/default/denue-worker \
  /home/ubuntu/segmentacion-puebla/venv/bin/python worker_denue.py --ahora
sudo systemctl start denue-worker.timer denue-worker.path
journalctl -u denue-worker.service -f
```

La publicación, los indicadores y los dos modelos nuevos se confirman en una sola transacción PostgreSQL tras verificar la cobertura de 217 municipios y subir los artefactos S3. Una falla después de una subida puede dejar un objeto S3 sin referencia. Los establecimientos de una revisión fallida se conservan asociados a esa revisión para diagnóstico.


## Verificación de la integración con main

La rama integra main en 028a90b, que incluye Gemini y las mejoras de Municipios similares. React, el código del asistente y el esquema SQL coinciden con esa revisión. Los 14 contratos OpenAPI coinciden con main. En FastAPI, la prueba ASGI confirma que la respuesta de estado se envía antes de crear la señal local, incluso cuando todavía no hay corte publicado. Los demás GET no solicitan la comprobación.

Pasaron 35 pruebas de Python, 3 pruebas de JavaScript para Municipios similares y la compilación de React. Las pruebas del worker usan servicios simulados: prueban que una edición oficial anterior o igual no activa la carga y que una posterior puede iniciar la simulación. No se ejecutó una importación real ni se modificó EC2.

Al actualizar manualmente el proyecto después de revisar y fusionar, trae main con git pull --ff-only origin main, instala también requirements-ia.txt si el servidor aún no tiene Gemini, recompila React y publica el dist mediante el procedimiento habitual. Sigue la instalación de esta guía para preparar systemd y ejecuta primero --verificar con la cuenta del servicio. Habilita el timer y la activación por visita cuando hayas comprobado la referencia y quieras permitir importaciones reales.
