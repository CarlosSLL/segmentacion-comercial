"""Captura y validación municipal por bloques de la jerarquía SCIAN."""

from collections import Counter
import re

import importar_denue as denue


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
