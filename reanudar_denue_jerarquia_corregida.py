"""Diagnóstico y recuperación segura de una captura DENUE existente.

Requiere el archivo importar_denue.py (versión corregida) en la misma carpeta.

Uso:
  python reanudar_denue_sin_paginacion.py --probar 21154
  python reanudar_denue_sin_paginacion.py --reanudar 4

Nunca ignora IDs duplicados ni publica una captura incompleta.
Nota: la API DENUE refleja datos consultados en momentos distintos; NO equivale
necesariamente a un corte histórico oficial ni garantiza instantáneas atómicas.
Corrección: para ramas pequeñas consulta toda la rama en una sola petición;
si el catálogo parcial de clases no cubre una rama mayor, intenta la rama
completa (hasta 10 000) y valida cantidad, ID único y prefijo SCIAN.
"""

# Recuperación manual y proveedor de extraer_municipio para el worker. Obtiene bloques completos de la jerarquía SCIAN y comprueba totales, claves e IDs antes de guardar.
import argparse
from collections import Counter
from datetime import datetime, timezone
import re
from urllib.parse import urlparse

import boto3

from denue_bloqueo import bloqueo_importacion
import importar_denue as denue
import psycopg

# Máximo cautelar por bloque. 917 registros en una petición ya fueron
# verificados en el municipio 21154; este máximo NO es un límite oficial.
MAX_POR_BLOQUE = 10000
TAMANO = 100  # Umbral para solicitar subsectores pequeños completos.
DIRECTO_RAMA_HASTA = 1000  # Una petición completa de 917 registros ya se validó contra DENUE.


def mapa_conteos(filas, municipio):
    """Convierte las filas válidas de Cuantificar en un mapa de códigos SCIAN y cantidades."""
    conteos = {}
    for fila in filas:
        if not isinstance(fila, dict):
            raise ValueError('Cuantificar devolvió un registro inválido')
        if str(fila.get('AG', '')).strip() != municipio:
            raise ValueError('Cuantificar devolvió otro municipio')
        codigo = str(fila.get('AE', '')).strip()
        if not re.fullmatch(r'\d{2,6}', codigo):
            continue  # Sectores agrupados tratados por separado.
        if not str(fila.get('Total', '')).strip().isdigit():
            raise ValueError('Total inválido para SCIAN ' + codigo)
        if codigo in conteos:
            raise ValueError('Código SCIAN repetido en Cuantificar: ' + codigo)
        conteos[codigo] = int(fila['Total'])
    return conteos


def comprobar_suma(padre, esperado, hijos):
    """Exige que las particiones hijas cuadren con el total declarado por INEGI."""
    suma = sum(hijos.values())
    if suma != esperado:
        raise ValueError(
            f'Jerarquía SCIAN incompleta en {padre}: '
            f'Cuantificar indica {esperado}, hijos suman {suma}. '
            'No se publicarán datos incompletos.'
        )


def consultar_clases(sesion, municipio, prefijo, esperado, codigos_catalogo):
    """Consulta las clases conocidas por bloques y valida la suma frente a la rama."""
    candidatos = sorted(c for c in codigos_catalogo if c.startswith(prefijo))
    if not candidatos:
        raise ValueError(f'No hay clases SCIAN conocidas para {prefijo}')
    conteos = {}
    for inicio in range(0, len(candidatos), 20):
        lote = candidatos[inicio:inicio + 20]
        filas = denue.api(sesion, 'Cuantificar', ','.join(lote), municipio, '0')
        for fila in filas:
            if not isinstance(fila, dict) or str(fila.get('AG', '')).strip() != municipio:
                raise ValueError('Respuesta Cuantificar incompatible')
            codigo = str(fila.get('AE', '')).strip()
            if codigo not in lote:
                continue
            total = str(fila.get('Total', '')).strip()
            if not total.isdigit() or codigo in conteos:
                raise ValueError('Total de clase repetido o inválido: ' + codigo)
            conteos[codigo] = int(total)
    comprobar_suma(prefijo, esperado, conteos)
    return {c: n for c, n in conteos.items() if n > 0}


def particiones(sesion, municipio, sectores, filas, codigos_catalogo):
    """Elige divisiones de la jerarquía SCIAN según tamaño y cobertura de Cuantificar."""
    mapa = mapa_conteos(filas, municipio)
    resultado = []
    for sector, (total_sector, prefijos) in sorted(sectores.items()):
        if total_sector == 0:
            continue
        subsectores = {
            c: n for c, n in mapa.items()
            if len(c) == 3 and c[:2] in prefijos
        }
        comprobar_suma(sector, total_sector, subsectores)
        for subsector, n_sub in sorted(subsectores.items()):
            if n_sub == 0:
                continue
            if n_sub <= TAMANO:
                resultado.append(('subsector', subsector, n_sub))
                continue
            ramas = {
                c: n for c, n in mapa.items()
                if len(c) == 4 and c.startswith(subsector)
            }
            comprobar_suma(subsector, n_sub, ramas)
            for rama, n_rama in sorted(ramas.items()):
                if n_rama == 0:
                    continue
                if n_rama <= DIRECTO_RAMA_HASTA:
                    # Evitar dependencia del catálogo parcial de clases SCIAN.
                    # Se validará la longitud, el prefijo SCIAN y la unicidad
                    # de TODOS los IDs obtenidos en una sola petición.
                    resultado.append(('rama', rama, n_rama))
                else:
                    # Si el catálogo de clases no cubre toda la rama, no
                    # asumir que la respuesta de Cuantificar está mal: el
                    # catálogo local deriva de establecimientos ya importados.
                    try:
                        clases = consultar_clases(
                            sesion, municipio, rama, n_rama, codigos_catalogo
                        )
                    except ValueError as exc:
                        if (str(exc).startswith('Jerarquía SCIAN incompleta')
                                and n_rama <= MAX_POR_BLOQUE):
                            print(
                                f'  {municipio}: rama {rama}: ' 
                                f'clases no cuadran con Cuantificar; '
                                f'se probará rama completa ({n_rama}) y se '
                                'validarán sus IDs y códigos SCIAN',
                                flush=True
                            )
                            resultado.append(('rama', rama, n_rama))
                        else:
                            raise
                    else:
                        resultado.extend(
                            ('clase', c, n) for c, n in sorted(clases.items())
                        )
    return resultado


def obtener_pagina_filtrada(sesion, municipio, tipo, codigo, inicio, fin):
    """Solicita en INEGI un rango acotado al nivel SCIAN elegido."""
    filtros = {'sector': '0', 'subsector': '0', 'rama': '0', 'clase': '0'}
    filtros[tipo] = codigo
    return denue.api(
        sesion, 'BuscarAreaAct', '21', municipio[2:],
        '0', '0', '0', filtros['sector'], filtros['subsector'],
        filtros['rama'], filtros['clase'], '0', str(inicio), str(fin), '0'
    )


def extraer_municipio(sesion, municipio, codigos_catalogo):
    """Reúne filas originales, indicadores de validación y registros normalizados; falla si no cuadran cobertura o IDs."""
    total, sectores, filas_cuantificar = denue.totales_por_sector(sesion, municipio)
    bloques = particiones(sesion, municipio, sectores, filas_cuantificar, codigos_catalogo)
    if sum(n for _, _, n in bloques) != total:
        raise ValueError('Los bloques SCIAN no suman el total municipal')
    print(f'{municipio}: {total} establecimientos esperados en {len(bloques)} bloques SCIAN', flush=True)
    ids = set()
    conteos_sector = Counter()
    registros = []
    originales = []
    for numero_bloque, (tipo, codigo, esperados) in enumerate(bloques, 1):
        if esperados > MAX_POR_BLOQUE:
            raise ValueError(
                f'{municipio}/{codigo}: {esperados} registros superan el límite '
                f'cautelar de {MAX_POR_BLOQUE}. Subdividir por localidad/AGEB '
                'en vez de regresar a paginación inestable.'
            )

        # Se solicita el bloque completo en UNA sola petición. Así se elimina
        # el solapamiento observado entre páginas consecutivas de la API.
        pagina = obtener_pagina_filtrada(sesion, municipio, tipo, codigo, 1, esperados)
        if len(pagina) != esperados:
            raise ValueError(
                f'{municipio}/{codigo} ({tipo}): esperados {esperados}, '
                f'recibidos {len(pagina)} en una sola petición. '
                'No se guardará una captura parcial.'
            )
        originales.extend(pagina)
        for fila in pagina:
            registro = denue.verificar_fila(fila, municipio, ids)
            if not registro[3].startswith(codigo):
                raise ValueError(
                    f'{municipio}/{codigo}: clase {registro[3]} fuera del filtro'
                )
            conteos_sector[registro[3][:2]] += 1
            registros.append(registro)
        if numero_bloque % 20 == 0 or numero_bloque == len(bloques):
            print(
                f'  {municipio}: {numero_bloque}/{len(bloques)} bloques '
                f'verificados; {len(ids)} IDs únicos',
                flush=True
            )
    if len(registros) != total:
        raise ValueError(f'{municipio}: obtenidos {len(registros)} de {total}')
    for sector, (esperado, prefijos) in sectores.items():
        obtenido = sum(conteos_sector[p] for p in prefijos)
        if obtenido != esperado:
            raise ValueError(f'{municipio}: sector {sector}: {obtenido} != {esperado}')
    prefijos_validos = set().union(*(p for _, p in sectores.values()))
    if set(conteos_sector) - prefijos_validos:
        raise ValueError(f'{municipio}: códigos de sector desconocidos')
    print(f'{municipio}: VALIDADOS {len(registros)} IDs únicos', flush=True)
    return registros, filas_cuantificar, originales


def conteo_existente(conexion, corte_id, municipio):
    """Lee de PostgreSQL las cantidades persistidas por sector para cotejarlas con Cuantificar."""
    with conexion.cursor() as cur:
        cur.execute('''SELECT LEFT(codigo_scian,2), COUNT(*) FROM establecimientos_corte
                       WHERE corte_id=%s AND clave_municipio=%s
                       GROUP BY LEFT(codigo_scian,2)''', (corte_id, municipio))
        return {c: n for c, n in cur.fetchall()}


def esta_validado(conexion, corte_id, municipio, sectores):
    """Decide si los datos persistidos ya cubren los sectores esperados."""
    conteos = conteo_existente(conexion, corte_id, municipio)
    for sector, (esperado, prefijos) in sectores.items():
        if sum(conteos.get(p, 0) for p in prefijos) != esperado:
            return False
    prefijos_validos = set().union(*(p for _, p in sectores.values()))
    return not (set(conteos) - prefijos_validos)


def sustituir_municipio(conexion, corte_id, municipio, registros):
    # Solo borrar los registros parciales del municipio DESPUÉS de descargar y validar
    # la información nueva. Un error SQL revierte todo el cambio municipal.
    """Reemplaza registros parciales de esa revisión para el municipio dentro de una transacción."""
    with conexion.transaction():
        with conexion.cursor() as cur:
            cur.execute('''DELETE FROM establecimientos_corte
                           WHERE corte_id=%s AND clave_municipio=%s''', (corte_id, municipio))
            clases = {r[3]: r[4] for r in registros}
            cur.executemany('''INSERT INTO actividades_scian(codigo,descripcion) VALUES (%s,%s)
                               ON CONFLICT(codigo) DO UPDATE SET descripcion=EXCLUDED.descripcion''',
                            list(clases.items()))
            for p in range(0, len(registros), 1000):
                lote = registros[p:p+1000]
                cur.executemany('''INSERT INTO establecimientos_corte
                    (corte_id,id_denue,nombre,clave_municipio,codigo_scian)
                    VALUES (%s,%s,%s,%s,%s)''',
                    [(corte_id, i, n, m, c) for i, n, m, c, _ in lote])
    print(f'{municipio}: guardados {len(registros)} en PostgreSQL', flush=True)


def lectura_corte(conexion, corte_id):
    """Carga metadatos para recuperación manual y rechaza cortes publicados, del worker o de un bucket distinto."""
    with conexion.cursor() as cur:
        cur.execute('SELECT id, periodo, estado, ruta_s3 FROM cortes_denue WHERE id=%s', (corte_id,))
        fila = cur.fetchone()
    if not fila:
        raise ValueError('No existe ese corte')
    if fila[3] and fila[3].partition("://")[2].partition("/")[2].startswith("raw/denue/ediciones/"):
        raise ValueError("Los cortes del worker se recuperan con worker_denue.py")
    if fila[2] == 'publicado':
        raise ValueError('No se modifica un corte publicado')
    if not fila[3] or not fila[3].startswith(f's3://{denue.BUCKET}/'):
        raise ValueError('El bucket del corte no corresponde al S3_BUCKET configurado')
    return fila


def actualizar_estado(conexion, corte_id, estado, mensaje):
    """Actualiza el estado y escribe una entrada de auditoría en PostgreSQL."""
    with conexion.transaction():
        with conexion.cursor() as cur:
            cur.execute('UPDATE cortes_denue SET estado=%s WHERE id=%s', (estado, corte_id))
            cur.execute('''INSERT INTO importaciones_log(corte_id,estado,mensaje,fecha_fin)
                           VALUES (%s,%s,%s, CASE WHEN %s='error' THEN NOW() ELSE NULL END)''',
                        (corte_id, estado, mensaje[:1000], estado))


def reanudar(corte_id):
    """Recupera la revisión manual bajo bloqueo y archiva originales de los municipios que requieren sustitución."""
    if not all((denue.TOKEN, denue.BUCKET, denue.DB_PASSWORD)):
        raise ValueError('Faltan DENUE_TOKEN, S3_BUCKET o DB_PASSWORD en .env')
    with psycopg.connect(host=denue.DB_HOST, dbname=denue.DB_NAME,
                         user=denue.DB_USER, password=denue.DB_PASSWORD,
                         autocommit=True) as con:
        # Bloqueo de esta captura: impide dos ejecuciones de este nuevo importador.
        with con.cursor() as cur:
            cur.execute('SELECT pg_try_advisory_lock(%s)', (81207001,))
            if not cur.fetchone()[0]:
                raise RuntimeError('Ya existe una importación de recuperación en curso')
        try:
            _, periodo, estado, ruta_s3 = lectura_corte(con, corte_id)
            with con.cursor() as cur:
                cur.execute('SELECT clave FROM municipios ORDER BY clave')
                municipios = [r[0].strip() for r in cur.fetchall()]
                cur.execute('SELECT codigo FROM actividades_scian')
                catalogo = {r[0] for r in cur.fetchall()}
            if len(municipios) != 217 or len(set(municipios)) != 217:
                raise RuntimeError('Catálogo municipal incompleto')
            if not catalogo:
                raise RuntimeError('No se encontraron códigos SCIAN conocidos')
            actualizar_estado(con, corte_id, 'procesando', 'Reanudación con filtrado SCIAN')
            sesion = denue.sesion_http()
            s3 = boto3.client('s3')
            sello = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            prefijo = ruta_s3[len(f's3://{denue.BUCKET}/'):]
            try:
                for n, m in enumerate(municipios, 1):
                    print(f'[{n}/217] Comprobando {m}', flush=True)
                    total, sectores, _ = denue.totales_por_sector(sesion, m)
                    if esta_validado(con, corte_id, m, sectores):
                        print(f'  {m}: ya validado; se conserva ({total})', flush=True)
                        continue
                    registros, resumen, originales = extraer_municipio(sesion, m, catalogo)
                    # Archivos nuevos bajo un prefijo distinto: no sobreescribir
                    # los originales de la importación fallida.
                    denue.guardar_json(s3, f'{prefijo}/recuperacion-{sello}',
                                      f'{m}/establecimientos', originales)
                    denue.guardar_json(s3, f'{prefijo}/recuperacion-{sello}',
                                      f'{m}/cuantificar', resumen)
                    sustituir_municipio(con, corte_id, m, registros)
                    if not esta_validado(con, corte_id, m, sectores):
                        raise ValueError(f'{m}: validación posterior al guardado falló')
                denue.publicar(con, corte_id)
                actualizar_estado(con, corte_id, 'publicado',
                                  'Captura recuperada y validada en los 217 municipios')
                print(f'Corte {corte_id} publicado. Indicadores creados.', flush=True)
            except Exception as exc:
                actualizar_estado(con, corte_id, 'error', str(exc).replace(denue.TOKEN,'[OCULTO]'))
                raise
        finally:
            with con.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(%s)', (81207001,))


def probar(municipio):
    """Comprueba la extracción de un municipio y reporta el resultado sin persistirlo."""
    if not re.fullmatch(r'21\d{3}', municipio):
        raise ValueError('Clave municipal inválida')
    if not denue.TOKEN or not denue.DB_PASSWORD:
        raise ValueError('Faltan DENUE_TOKEN o DB_PASSWORD')
    with psycopg.connect(host=denue.DB_HOST, dbname=denue.DB_NAME,
                         user=denue.DB_USER, password=denue.DB_PASSWORD) as con:
        with con.cursor() as cur:
            cur.execute('SELECT codigo FROM actividades_scian')
            catalogo = {r[0] for r in cur.fetchall()}
    registros, _, _ = extraer_municipio(denue.sesion_http(), municipio, catalogo)
    print(f'PRUEBA EXITOSA: {len(registros)} registros; sin cambios en S3 ni PostgreSQL')


def main():
    """Elige el modo de diagnóstico o de recuperación solicitado por la CLI."""
    cli = argparse.ArgumentParser(description=__doc__)
    grupo = cli.add_mutually_exclusive_group(required=True)
    grupo.add_argument('--probar', metavar='21XXX')
    grupo.add_argument('--reanudar', type=int, metavar='CORTE_ID')
    args = cli.parse_args()
    if args.probar:
        probar(args.probar)
    else:
        with bloqueo_importacion():
            reanudar(args.reanudar)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('ERROR:', type(error).__name__, str(error).replace(denue.TOKEN, '[OCULTO]')[:500])
        raise SystemExit(1)
