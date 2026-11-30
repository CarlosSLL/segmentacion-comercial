# Actualización del DENUE en EC2

El worker lee el mes y año impresos en la portada del documento metodológico vigente del INEGI. Por ejemplo, `DENUE 05/2026` se registra como `DENUE_2026-05`. El documento y la [nota de corrección del INEGI](https://www.inegi.org.mx/app/mapa/denue/nota.pdf) identifican las ediciones por mes y año. La nota identifica la API como uno de los medios de publicación. La fecha de la petición y las cabeceras HTTP quedan fuera de la decisión. [Documento metodológico vigente](https://www.inegi.org.mx/contenidos/temas/directorio/doc/metodologia.pdf)

La API DENUE entrega datos vigentes y carece de un selector de edición. Por eso el corte registra una captura validada contra `Cuantificar` y una edición oficial de referencia. El worker compara el documento antes y después de la extracción y guarda una copia junto con los JSON originales en S3. Las correcciones del mismo mes se consideran parte de la misma edición; quedan fuera de la actualización automática. [Métodos de la API DENUE](https://www.inegi.org.mx/servicios/api-denue/default.html)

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

Elige `DENUE_EDICION_BASE` después de comprobar qué edición cubre tu último corte. El valor anterior es un ejemplo. La primera ejecución compara con esa fecha y con las ediciones previamente publicadas por el worker. Si tu corte anterior solo tiene fecha de captura, verifica su procedencia antes de fijar la base. Los valores de conexión (incluido `DB_PORT`), `DENUE_TOKEN` y `S3_BUCKET` se toman de la configuración existente. La sesión o el rol de la EC2 necesita escribir en `raw/denue/ediciones/` y `modelos/` del bucket existente.

Si FastAPI usa una unidad systemd, añade esta configuración a su override con `systemctl edit <unidad-fastapi>`:

```ini
[Service]
EnvironmentFile=/etc/default/denue-worker
```

Si Uvicorn se ejecuta desde una terminal, exporta `DENUE_DIRECTORIO_ESTADO` y `DENUE_INTERVALO_SEGUNDOS` antes de iniciarlo. Al abrir el panel, la consulta existente a `GET /api/v1/estado` deja una señal local en segundo plano. La unidad `.path` activa el mismo servicio que la unidad `.timer`. El timer despierta cada 15 minutos y el worker solo comprueba INEGI si transcurrió el intervalo configurado. El candado de archivo se mantiene durante toda la ejecución y el sistema operativo lo libera cuando el proceso termina.

```bash
sudo systemd-analyze verify /etc/systemd/system/denue-worker.{service,timer,path}
sudo systemctl daemon-reload
sudo systemctl enable --now denue-worker.timer denue-worker.path
sudo systemctl restart <unidad-fastapi>
systemctl list-timers denue-worker.timer
journalctl -u denue-worker.service -n 50
```

Habilitar estas unidades permite una carga real si el INEGI anuncia una edición posterior a la base. La simulación local usa servicios simulados y se ejecuta sin iniciar systemd:

```bash
./venv/bin/python -m unittest -v test_worker_denue
```

La simulación recorre 217 claves municipales, envía los originales a un cliente S3 simulado, registra el corte con un cursor simulado y comprueba que el entrenamiento recibe el corte correcto. También cubre ediciones sin novedades, errores de S3 y fallos de entrenamiento.

## Recuperación

1. Consulta `journalctl -u denue-worker.service`. Cada comprobación termina con una entrada JSON con fecha UTC, estado, registros validados, duración y, si aplica, el error. PostgreSQL conserva el inicio y desenlace de la importación en `importaciones_log`.
2. Corrige la causa registrada. Una edición incompleta queda en `error` y el último corte publicado sigue atendiendo las consultas. Si el proceso terminó abruptamente, la siguiente comprobación marca como fallida la revisión interrumpida del worker.
3. Espera la siguiente comprobación o, para reintentar de inmediato, detén las activaciones y confirma que el servicio esté inactivo. Quita únicamente el sello local de la última comprobación, ejecuta el servicio y vuelve a habilitar las activaciones. El próximo intento reserva una revisión y un prefijo nuevos. Conserva los prefijos parciales para auditoría.

```bash
sudo systemctl stop denue-worker.timer denue-worker.path
systemctl is-active denue-worker.service
# Continúa únicamente cuando el servicio esté inactivo.
sudo -u ubuntu rm -f /var/lib/denue-worker/ultima-comprobacion
sudo systemctl start --no-block denue-worker.service
sudo systemctl start denue-worker.timer denue-worker.path
journalctl -u denue-worker.service -f
```

La publicación, los indicadores y los dos modelos nuevos se confirman en una sola transacción PostgreSQL tras subir los artefactos S3. Una falla después de una subida puede dejar un objeto S3 sin referencia. Los establecimientos de una revisión fallida se conservan asociados a esa revisión para diagnóstico. Evita ejecutar a la vez los importadores manuales y el worker en la misma EC2.
