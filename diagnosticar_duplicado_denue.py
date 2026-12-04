"""Diagnóstico de solapamientos DENUE por bloque SCIAN y página.

SOLO LECTURA: consulta la API y únicamente hace SELECT sobre PostgreSQL.
No modifica S3, tablas, cortes ni archivos del proyecto.

Ejecutar dentro de ~/segmentacion-puebla:
    python diagnosticar_duplicado_denue.py --municipio 21154

Requiere importar_denue.py, reanudar_denue.py y .env junto al archivo.
"""

# Diagnóstico de paginación. Consulta el municipio con el cliente DENUE compartido e imprime dónde reaparece un ID; no importa registros.
import argparse
import re

import psycopg
import importar_denue as denue
import reanudar_denue as recuperar


def diagnosticar(municipio: str):
    """Consulta lotes del municipio para identificar IDs presentes en más de una página."""
    if not re.fullmatch(r'21\d{3}', municipio):
        raise ValueError('Se requiere clave municipal de cinco digitos que empiece con 21')
    if not denue.TOKEN or not denue.DB_PASSWORD:
        raise ValueError('Falta DENUE_TOKEN o DB_PASSWORD en .env')

    # Única operación PostgreSQL: SELECT del catálogo existente.
    with psycopg.connect(host=denue.DB_HOST, dbname=denue.DB_NAME,
                         user=denue.DB_USER, password=denue.DB_PASSWORD) as con:
        with con.cursor() as cur:
            cur.execute('SELECT codigo FROM actividades_scian')
            catalogo = {fila[0] for fila in cur.fetchall()}
    if not catalogo:
        raise ValueError('El catalogo de actividades_scian esta vacio')

    sesion = denue.sesion_http()
    total, sectores, conteos = denue.totales_por_sector(sesion, municipio)
    bloques = recuperar.particiones(sesion, municipio, sectores, conteos, catalogo)
    print(f'Municipio: {municipio} | Esperados: {total} | Bloques: {len(bloques)}', flush=True)
    vistos = {}
    consultas = 0

    for numero, (tipo, codigo, esperados) in enumerate(bloques, 1):
        for inicio in range(1, esperados + 1, recuperar.TAMANO):
            fin = min(inicio + recuperar.TAMANO - 1, esperados)
            pagina = recuperar.obtener_pagina_filtrada(
                sesion, municipio, tipo, codigo, inicio, fin
            )
            consultas += 1
            if len(pagina) != fin - inicio + 1:
                print(f'PAGINA INCOMPLETA bloque {numero}: {tipo}={codigo}, '
                      f'pagina {inicio}-{fin}: {len(pagina)} resultados')
                return

            for fila in pagina:
                if not isinstance(fila, dict):
                    raise ValueError('La API devolvio una fila que no es objeto JSON')
                ident = str(fila.get('Id') or '').strip()
                scian = str(fila.get('CLASE_ACTIVIDAD_ID') or '').strip()
                area = str(fila.get('AreaGeo') or '').strip()
                actual = {
                    'bloque': numero, 'tipo': tipo, 'codigo': codigo,
                    'pagina': f'{inicio}-{fin}', 'scian': scian,
                }
                if not ident:
                    print('ID AUSENTE:', actual)
                    return
                if ident in vistos:
                    anterior = vistos[ident]
                    print('\n=== DUPLICADO ENCONTRADO ===')
                    print('ID:', ident)
                    print('Primera aparicion:', anterior)
                    print('Segunda aparicion:', actual)
                    print('¿Mismo bloque?:', anterior['bloque'] == numero)
                    print('¿Misma clase SCIAN?:', anterior['scian'] == scian)
                    print('IDs distintos observados hasta aqui:', len(vistos))
                    print('Consultas API realizadas:', consultas)
                    print('No se modifico PostgreSQL ni S3.')
                    return
                if not area.startswith(municipio):
                    print('AREA INCORRECTA:', ident, actual, 'AreaGeo:', area)
                    return
                if not scian.startswith(codigo):
                    print('RESPUESTA FUERA DE FILTRO:', ident, actual)
                    return
                vistos[ident] = actual

        if numero % 20 == 0:
            print(f'Bloques revisados: {numero}/{len(bloques)} | '
                  f'IDs unicos: {len(vistos)}', flush=True)

    print('\nSIN DUPLICADOS detectados en esta ejecucion.')
    print(f'IDs unicos: {len(vistos)} | Total Cuantificar: {total}')
    if len(vistos) != total:
        print('ADVERTENCIA: la cantidad no coincide; no debe publicarse el corte.')
    print('No se modifico PostgreSQL ni S3.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--municipio', default='21154')
    args = parser.parse_args()
    try:
        diagnosticar(args.municipio)
    except Exception as exc:
        token = denue.TOKEN or ''
        mensaje = str(exc).replace(token, '[TOKEN_OCULTO]') if token else str(exc)
        print('ERROR:', type(exc).__name__, mensaje[:300])
        raise SystemExit(1)
