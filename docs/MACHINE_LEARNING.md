# Modelado y especialización económica

## Estructura y compatibilidad

| Implementación | Funciones públicas | Dependencias |
| --- | --- | --- |
| `ml/general/entrenar_kmeans_puebla.py` | `conexion`, `sector_scian`, `cargar_y_validar`, `evaluar`, `mostrar_grupos`, `guardar`, `main` | psycopg, pandas, NumPy, scikit-learn, joblib, boto3 y python-dotenv. |
| `ml/subgrupos/entrenar_subgrupos.py` | `db`, `cargar`, `evaluar`, `resumen`, `guardar`, `main` | Las mismas bibliotecas. Lee el modelo general publicado desde PostgreSQL, sin importar el entrenador general. |

Los imports raíz y los imports nuevos devuelven el mismo objeto módulo. Esto conserva los atributos usados por `worker_denue.py`, los análisis y los parches de pruebas. La ejecución como script delega al módulo correspondiente con los argumentos originales. No se duplica lógica.

Desde la raíz, estos comandos muestran solo la ayuda, sin conexiones ni entrenamiento:

```bash
python entrenar_kmeans_puebla.py --help
python entrenar_subgrupos.py --help
python -m ml.general.entrenar_kmeans_puebla --help
python -m ml.subgrupos.entrenar_subgrupos --help
```

Los comandos históricos con `--corte 4 --verificar` siguen disponibles. En un entorno autorizado, ese modo lee PostgreSQL y ajusta candidatos en memoria. Ambos módulos resuelven el `.env` desde su archivo Python con `Path(__file__).resolve().parents[2]` y conservan `override=True`. La ruta no depende del directorio desde el que se invoque el comando.

## Entrenamiento general

[`ml/general/entrenar_kmeans_puebla.py`](../ml/general/entrenar_kmeans_puebla.py) exige un corte publicado en su CLI. El worker puede pasar explícitamente un corte en procesamiento y una conexión transaccional. `cargar_y_validar` consulta 217 municipios y sus indicadores, compara las sumas municipales con los establecimientos, exige totales positivos y construye una matriz `municipio × sector`. Las clases de seis dígitos se reducen a sectores, unificando 31–33, 44–45 y 48–49. Un sector ausente en un municipio vale cero. Se divide cada fila entre el total del municipio para comparar composición económica, con filas que suman uno.

K-Means minimiza la suma de distancias euclidianas cuadráticas a los centroides; un centroide resume la mezcla de actividades de su grupo. El código contrasta `k=2..10` si hay suficientes perfiles distintos, usa semilla 42 y 20 inicializaciones. Elige el mayor Silhouette, con preferencia por el menor k en empate. El número del cluster es una etiqueta, no una clasificación de calidad o prioridad.

## Segundo nivel

[`ml/subgrupos/entrenar_subgrupos.py`](../ml/subgrupos/entrenar_subgrupos.py) elige el modelo general más reciente del corte y su grupo con más municipios; en empate prioriza el menor número de grupo. Usa proporciones por **subsector** SCIAN de tres dígitos para distinguir mezclas económicas que el sector amplio oculta. Evalúa hasta `k=8` con 30 inicializaciones y semilla 42. Para seleccionar un candidato exige al menos el mayor de cinco municipios o el 3 % redondeado hacia arriba del grupo padre por subgrupo. Un `--k` fijo sigue sujeto a validación. Silhouette decide entre candidatos, junto con el desempate por menor k; Davies–Bouldin y Calinski–Harabasz se informan como diagnósticos.

| Métrica | Lectura |
| --- | --- |
| Silhouette | Compara cercanía al grupo propio frente al vecino. Un valor más alto indica mayor separación en la representación evaluada. |
| Davies–Bouldin | Compara dispersión dentro de cada grupo con la separación entre grupos. En la misma representación, se prefiere menor. |
| Calinski–Harabasz | Cociente ajustado de dispersión entre grupos e intragrupo. En la misma representación, suele preferirse mayor. |
| ARI | Acuerdo entre dos particiones ajustado por azar; 1 indica la misma asignación hasta permutar etiquetas. |

`--verificar` prepara matrices y ajusta candidatos en memoria, sin subir modelos ni insertar asignaciones. `--entrenar` guarda un `joblib` versionado en S3 y registra asignaciones en PostgreSQL bajo bloqueo transaccional. Para el segundo nivel también se comprueba que la pertenencia al grupo padre no cambió. La API lee las asignaciones y perfiles sectoriales de los grupos; no vuelve a entrenar al atender consultas.

## Auditoría y experimentos

[`scripts/analisis/auditar_calidad.py`](../scripts/analisis/auditar_calidad.py) inspecciona el corte 4, compara establecimientos e indicadores mediante unión externa, revisa porcentajes y reporta concentraciones y presencia sectorial. No limpia ni sustituye datos. [`scripts/analisis/comparar_subgrupos.py`](../scripts/analisis/comparar_subgrupos.py) es experimental y de solo lectura. Toma el grupo mayoritario, prueba PCA con 95 % de varianza y raíz cuadrada de proporciones (distancia proporcional a Hellinger), evalúa candidatos de 2 a 8 y calcula Silhouette y Davies–Bouldin de las asignaciones sobre el espacio original. Su ARI mide acuerdo contra el K-Means original del mismo k.

Los resultados reportados en [CRISP-DM](../CRISP_DM_Segmentacion_Comercial_Puebla.md#4-modelado) documentan que PCA preservó 96.29 % de varianza general y 95.01 % en el segundo nivel sin mejorar los modelos seleccionados. La ponderación SCIAN 461 y las pruebas de robustez no son una funcionalidad desplegada ni están reproducidas por [`scripts/analisis/comparar_subgrupos.py`](../scripts/analisis/comparar_subgrupos.py). En las 50 submuestras del 85 % reportadas, el ARI medio fue 0.9620 para el segundo nivel publicado, frente a 0.7482 y 0.8010 para los dos candidatos de tres grupos. Se mantuvieron las proporciones originales por interpretabilidad y estabilidad. Esto no valida estabilidad temporal en cortes futuros.

## Cociente de localización

`LQ = (establecimientos del subsector en el municipio / total municipal) / (establecimientos del subsector en Puebla / total estatal)`. `especializaciones.SQL_LQ` suma clases por los tres primeros dígitos y usa todos los municipios del corte para los denominadores estatales. Los umbrales del endpoint se aplican sin redondear. La cantidad mínima de 20 reduce la influencia de conteos muy pequeños. El mínimo municipal del 5 % exige una presencia local material. LQ ≥ 3 destaca una participación al menos triple de la estatal. Son criterios operativos, sin calibración estadística reportada.

`NULLIF` y los filtros de totales positivos evitan denominadores cero. La lista vacía es un resultado válido. FastAPI devuelve el corte, los umbrales y valores con descripción del catálogo SCIAN. React presenta cantidad, participación estatal y municipal y LQ descendente. [`scripts/analisis/perfiles_especializacion.py`](../scripts/analisis/perfiles_especializacion.py) comparte el SQL y conserva umbrales CLI configurables, con valores predeterminados diferentes (10, 5 y 2). Un LQ elevado no implica más ventas ni pertenencia a un cluster concreto. [Caso Acteopan y cifras reportadas](../README.md#especialización-económica-lq)


## Herramientas de análisis manual

Desde la raíz del proyecto, con su entorno virtual activo:

| Comando | Dependencias directas y efectos |
| --- | --- |
| `python -m scripts.analisis.auditar_calidad` | Usa NumPy y `cargar_y_validar` y `conexion` de `entrenar_kmeans_puebla.py`. Lee PostgreSQL para el corte 4 y emite la auditoría. |
| `python -m scripts.analisis.comparar_subgrupos` | Usa NumPy, scikit-learn y `cargar` de `entrenar_subgrupos.py`. Lee el corte 4 y ajusta modelos experimentales en memoria sin publicar ni guardar artefactos. |
| `python -m scripts.analisis.perfiles_especializacion --corte 4 --min-est 20 --min-pct 5 --min-lq 3` | Usa `argparse`, `defaultdict`, `conexion` del entrenador general y `SQL_LQ` de `especializaciones.py`. Consulta PostgreSQL y emite perfiles del corte. |

Los lanzadores raíz conservan los tres comandos `python <archivo>.py`, con sus argumentos. Tanto el modo `-m` desde la raíz como los lanzadores importan los entrenadores en su ubicación original. Los módulos de compatibilidad apuntan a las implementaciones en `ml/`, que cargan el `.env` de la raíz. Ejecuta el módulo o el lanzador para hacer un análisis; importar las implementaciones directamente también ejecutaría su código de nivel superior.
