# Territorio v2 — buscador SCIAN + segmentación detallada

Adaptado al proyecto que ya funciona en tu EC2. **No se borra ni cambia el modelo general 1** ni el corte 4.

## Mejoras

1. **Búsqueda por nombre:** elige primero un sector opcionalmente; escribe «ferreterías», «abarrotes», etc. Los códigos SCIAN siguen utilizándose internamente, sin tener que escribirlos.
2. **Municipios clasificados:** muestra los 2 grupos generales existentes, sus 217 municipios y, después de entrenarlo, los subgrupos del grupo mayoritario.
3. **K-Means jerárquico de dos niveles:** conserva el modelo general (20 sectores, k=2) y divide **solo el grupo mayoritario** con proporciones por subsector SCIAN de 3 dígitos; permite comparar k=2 a 8 usando Silhouette, Davies–Bouldin y Calinski–Harabasz, y evita elegir subgrupos muy pequeños por defecto.
4. **Municipios similares:** ahora ofrece «Detallado» (subgrupo, si existe) o «General». El código SCIAN se escoge por nombre.

## Paso a paso en EC2

Sube `segmentacion_puebla_v2.zip` a `/home/ubuntu/segmentacion-puebla/`. Luego:

```bash
cd ~/segmentacion-puebla
unzip -o segmentacion_puebla_v2.zip
source venv/bin/activate
```

### 1. Respaldar la base (recomendado)

```bash
pg_dump -h 127.0.0.1 -U denue_app -d segmentacion_puebla -Fc -f respaldo_antes_subgrupos.dump
```

### 2. Crear solamente las tablas nuevas

```bash
psql -h 127.0.0.1 -U denue_app -d segmentacion_puebla -v ON_ERROR_STOP=1 -f segmentacion_detallada.sql
```

Estas tablas nuevas son `submodelos_ml` y `subclusters_municipales`. Las tablas, los cortes, el modelo general y los 411,395 establecimientos anteriores se conservan.

### 3. Evaluar primero el segundo nivel (sin cambios)

```bash
python entrenar_subgrupos.py --corte 4 --verificar
```

Revisa los tamaños de subgrupo y las métricas que aparecen. Por defecto, se elige el `k` de mejor Silhouette entre los que mantienen un tamaño mínimo por subgrupo. Si tiene sentido en tu caso, puedes evaluar un k específico usando `--k 3` (o 4, etc.). Más grupos no siempre significa mejor segmentación.

### 4. Entrenar y guardar (solo después de revisar la evaluación)

```bash
python entrenar_subgrupos.py --corte 4 --entrenar
```

Esto guarda un submodelo en S3 y la clasificación de los municipios del grupo mayoritario en las dos tablas nuevas. Si deseas fijar un k previamente evaluado: `--entrenar --k 3`.

### 5. Reiniciar FastAPI con la nueva API

**Detén el Uvicorn anterior** (`Ctrl+C` en su terminal) para liberar el puerto 8000.

```bash
cd ~/segmentacion-puebla
source venv/bin/activate
uvicorn api_puebla_v2:app --host 127.0.0.1 --port 8000
```

Comprueba desde otra terminal:

```bash
curl -s 'http://127.0.0.1:8000/api/v1/actividades?buscar=ferreterias' | python -m json.tool
curl -s 'http://127.0.0.1:8000/api/v1/sectores' | python -m json.tool
curl -s 'http://127.0.0.1:8000/api/v1/segmentacion' | python -m json.tool
curl -s 'http://127.0.0.1:8000/api/v1/municipios/21154/similares?giro=461110&nivel=detallado' | python -m json.tool
```

Se conserva la API original `api_puebla.py` intacta. Esta versión corre en `api_puebla_v2.py` para que puedas regresar a la anterior fácilmente.

### 6. React

```bash
cd ~/segmentacion-puebla/segmentacion-puebla-react
npm install --include=dev
npm run dev
```

Si el proceso Vite anterior sigue ejecutándose, detenlo primero con `Ctrl+C`, porque el puerto 5173 ya estaría ocupado. En VS Code reenvía el puerto **5173** y abre `http://localhost:5173`.

## Notas importantes

- No introduce servicios AWS nuevos: se sigue usando **una EC2, un bucket S3 y PostgreSQL local**.
- React **no contiene tokens ni contraseñas**. El archivo `.env` debe seguir en `~/segmentacion-puebla/.env`, no dentro de React.
- El trabajador de extracción automática **no está implementado todavía**; esta entrega mejora la consulta y la segmentación, no el RF-01.
- La API de histórico muestra cortes efectivamente importados; no inventa datos 2023–2026.
- El segundo nivel mejora la **granularidad** del análisis, pero su calidad debe juzgarse con los resultados reales: una alta puntuación no garantiza utilidad comercial.
- Para evitar mezclar versiones, revisa que `modelo_id=1` y `corte_id=4` correspondan a tus resultados. La API consulta el último modelo publicado para el corte.
- Validación en este entorno: Python compila y las rutas FastAPI se registran; los archivos JSX pasan un análisis sintáctico. No se pudo completar una compilación real con `npm run build` en este entorno, así que realiza la prueba final en tu EC2 donde ya instalaste npm.
