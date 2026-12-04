"""API de consulta de segmentación comercial de Puebla.

Ejecutar desde la carpeta del proyecto:
    uvicorn api_puebla_v2:app --host 127.0.0.1 --port 8000

No ejecuta ETL, no entrena modelos y no modifica la base de datos.
"""

# API activa. Valida solicitudes y asocia cada consulta al corte publicado de PostgreSQL. Devuelve agregados JSON, lee coordenadas de S3 y monta el asistente. La señal DENUE se emite tras responder.

from pathlib import Path
from decimal import Decimal
from collections import defaultdict
import logging
import os
import re
import unicodedata

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from botocore.exceptions import BotoCoreError, ClientError

from asistente_datos import recuperar
from asistente_ia import crear_router
from ubicaciones_denue import leer_ubicaciones
from denue_solicitud import solicitar
from especializaciones import PARAMETROS_LQ, SQL_LQ, SUBSECTORES

load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

app = FastAPI(
    title="Segmentación comercial de Puebla",
    description="API de solo lectura para consultar DENUE, indicadores municipales y K-Means.",
    version="0.1.0",
)


# Abre una conexión PostgreSQL con variables del servidor; el llamador administra su contexto y cierre.
def db():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "segmentacion_puebla"),
        user=os.getenv("DB_USER", "denue_app"),
        password=os.getenv("DB_PASSWORD"),
        row_factory=dict_row,
        connect_timeout=10,
    )


# Convierte Decimal a float para serializar agregados JSON y conserva otros tipos.
def num(value):
    return float(value) if isinstance(value, Decimal) else value


# Devuelve el corte publicado pedido o el publicado con mayor ID cuando se omite. Lanza HTTP 404 si no existe.
def corte_publicado(cur, corte_id: int | None = None):
    if corte_id is None:
        cur.execute("""
            SELECT id, periodo, estado
              FROM cortes_denue
             WHERE estado = 'publicado'
             ORDER BY id DESC LIMIT 1
        """)
    else:
        cur.execute("""
            SELECT id, periodo, estado
              FROM cortes_denue
             WHERE id = %s AND estado = 'publicado'
        """, (corte_id,))
    c = cur.fetchone()
    if c is None:
        raise HTTPException(404, "No existe un corte publicado con ese ID")
    return c


# Comprueba una clave poblana de cinco dígitos; una entrada inválida produce HTTP 422.
def validar_clave(clave: str):
    if not re.fullmatch(r"21\d{3}", clave):
        raise HTTPException(422, "La clave municipal debe tener 5 dígitos y empezar con 21")
    return clave


# Normaliza y deduplica hasta 30 clases SCIAN de seis dígitos; rechaza entradas inválidas con HTTP 422.
def validar_giros(giros: str):
    codigos = sorted(set(x.strip() for x in giros.split(",") if x.strip()))
    if not codigos or len(codigos) > 30 or any(not re.fullmatch(r"\d{6}", x) for x in codigos):
        raise HTTPException(422, "Proporciona entre 1 y 30 clases SCIAN de seis dígitos, separadas por comas")
    return codigos


# Devuelve corte, totales y modelo vigente desde PostgreSQL. En v2 registra la señal DENUE como tarea posterior a la respuesta.
@app.get("/api/v1/estado")
def estado(background_tasks: BackgroundTasks):
    background_tasks.add_task(solicitar)
    with db() as conn, conn.cursor() as cur:
        try:
            c = corte_publicado(cur)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, background=background_tasks)
        cur.execute("SELECT COUNT(*) AS total FROM establecimientos_corte WHERE corte_id = %s", (c["id"],))
        establecimientos = cur.fetchone()["total"]
        cur.execute("""SELECT COUNT(DISTINCT clave_municipio) AS total
                          FROM establecimientos_corte WHERE corte_id = %s""", (c["id"],))
        municipios = cur.fetchone()["total"]
        cur.execute("SELECT COUNT(*) AS total FROM indicadores_municipales WHERE corte_id = %s", (c["id"],))
        indicadores = cur.fetchone()["total"]
        cur.execute("""SELECT id, numero_clusters, silhouette_score FROM modelos_ml
                        WHERE corte_id = %s ORDER BY version DESC, id DESC LIMIT 1""", (c["id"],))
        modelo = cur.fetchone()
        if modelo:
            modelo["silhouette_score"] = num(modelo["silhouette_score"])
        return {"corte": c, "establecimientos": establecimientos,
                "municipios": municipios, "indicadores": indicadores, "modelo": modelo}


# Lista solo cortes en estado publicado, del mayor al menor ID.
@app.get("/api/v1/cortes")
def cortes():
    with db() as conn, conn.cursor() as cur:
        cur.execute("""SELECT id, periodo, revision, fecha_publicacion, estado
                        FROM cortes_denue WHERE estado = 'publicado' ORDER BY id DESC""")
        return cur.fetchall()


# Devuelve el catálogo de claves y nombres en orden alfabético.
@app.get("/api/v1/municipios")
def municipios():
    with db() as conn, conn.cursor() as cur:
        cur.execute("SELECT clave, nombre FROM municipios ORDER BY nombre")
        return cur.fetchall()


# Consulta un municipio y devuelve total y clases predominantes del corte, hasta limite. Un municipio inexistente produce HTTP 404.
@app.get("/api/v1/municipios/{clave}/perfil")
def perfil(clave: str, corte_id: int | None = None, limite: int = Query(20, ge=1, le=1000)):
    validar_clave(clave)
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("SELECT nombre FROM municipios WHERE clave = %s", (clave,))
        m = cur.fetchone()
        if not m:
            raise HTTPException(404, "Municipio no encontrado")
        cur.execute("""SELECT COALESCE(SUM(cantidad),0) AS total
                        FROM indicadores_municipales
                        WHERE corte_id=%s AND clave_municipio=%s""", (corte["id"], clave))
        total = cur.fetchone()["total"]
        cur.execute("""
            SELECT i.codigo_scian, a.descripcion, i.cantidad, i.porcentaje
              FROM indicadores_municipales i
              JOIN actividades_scian a ON a.codigo=i.codigo_scian
             WHERE i.corte_id=%s AND i.clave_municipio=%s
             ORDER BY i.cantidad DESC, i.codigo_scian LIMIT %s
        """, (corte["id"], clave, limite))
        actividades = cur.fetchall()
        for a in actividades:
            a["porcentaje"] = num(a["porcentaje"])
        return {"corte": corte, "municipio": {"clave": clave, "nombre": m["nombre"]},
                "total_establecimientos": total, "actividades": actividades}


# Consulta SQL_LQ para la clave y el corte publicado y devuelve criterios y subsectores calificados. Una lista vacía es válida.
@app.get("/api/v1/municipios/{clave}/especializaciones")
def especializaciones(clave: str, corte_id: int | None = None):
    validar_clave(clave)
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("SELECT nombre FROM municipios WHERE clave = %s", (clave,))
        municipio = cur.fetchone()
        if not municipio:
            raise HTTPException(404, "Municipio no encontrado")
        cur.execute(SQL_LQ, (
            corte["id"], PARAMETROS_LQ["min_establecimientos"],
            PARAMETROS_LQ["min_porcentaje_municipal"], PARAMETROS_LQ["min_lq"], clave, clave,
        ))
        resultados = []
        for fila in cur.fetchall():
            codigo = fila["subsector"]
            resultados.append({
                "subsector": codigo,
                "descripcion": SUBSECTORES.get(codigo, f"Subsector {codigo} (sin etiqueta en SCIAN 2023)"),
                "establecimientos": fila["establecimientos"],
                "total_establecimientos_municipales": int(fila["total_establecimientos_municipales"]),
                "porcentaje_municipal": num(fila["porcentaje_municipal"]),
                "porcentaje_estatal": num(fila["porcentaje_estatal"]),
                "lq": num(fila["lq"]),
            })
    return {
        "municipio": {"clave": clave, "nombre": municipio["nombre"]},
        "corte_id": corte["id"], "periodo": corte["periodo"],
        "parametros": PARAMETROS_LQ, "especializaciones": resultados,
    }


# Cruza establecimientos del corte con S3 y devuelve hasta limite coordenadas; informa hay_mas y devuelve 503 si falla el almacenamiento.
@app.get("/api/v1/municipios/{clave}/ubicaciones")
def ubicaciones(clave: str, corte_id: int | None = None, limite: int = Query(2000, ge=1, le=5000)):
    validar_clave(clave)
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("SELECT ruta_s3 FROM cortes_denue WHERE id = %s", (corte["id"],))
        ruta = cur.fetchone()["ruta_s3"]
        cur.execute("""
            SELECT id_denue, nombre FROM establecimientos_corte
             WHERE corte_id = %s AND clave_municipio = %s
        """, (corte["id"], clave))
        establecimientos = {fila["id_denue"]: fila["nombre"] for fila in cur.fetchall()}

    try:
        puntos = leer_ubicaciones(ruta, clave, establecimientos, limite + 1)
    except (BotoCoreError, ClientError, OSError, ValueError) as exc:
        logging.getLogger(__name__).warning("Lectura DENUE fallida: %s", type(exc).__name__)
        raise HTTPException(503, "No fue posible consultar el archivo de coordenadas del DENUE.") from exc
    return {"ubicaciones": puntos[:limite], "hay_mas": len(puntos) > limite}


# Agrega clases por municipio con un LEFT JOIN para incluir ceros. Aplica solo variantes de orden aprobadas y parametriza criterios.
def comparar_giros(giros: str, corte_id: int | None, orden: str):
    codigos = validar_giros(giros)
    if orden not in {"cantidad", "porcentaje"}:
        raise HTTPException(422, "orden debe ser cantidad o porcentaje")
    order_sql = ("cantidad DESC, municipio ASC" if orden == "cantidad"
                 else "porcentaje DESC, cantidad DESC, municipio ASC")
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute(f"""
            WITH nichos AS (
                SELECT m.clave, m.nombre AS municipio,
                       COALESCE(SUM(i.cantidad),0)::integer AS cantidad
                  FROM municipios m
                  LEFT JOIN indicadores_municipales i
                    ON i.clave_municipio=m.clave
                   AND i.corte_id=%s
                   AND i.codigo_scian=ANY(%s::varchar[])
                 GROUP BY m.clave, m.nombre
            ), totales AS (
                SELECT clave_municipio, SUM(cantidad) AS total
                  FROM indicadores_municipales
                 WHERE corte_id=%s
                 GROUP BY clave_municipio
            )
            SELECT n.clave, n.municipio, n.cantidad,
                   COALESCE(ROUND(100.0*n.cantidad/NULLIF(t.total,0),4),0) AS porcentaje
              FROM nichos n
              LEFT JOIN totales t ON t.clave_municipio=n.clave
             ORDER BY {order_sql}
        """, (corte["id"], codigos, corte["id"]))
        resultados = cur.fetchall()
        for r in resultados:
            r["porcentaje"] = num(r["porcentaje"])
        return {"corte": corte, "giros": codigos, "orden": orden, "municipios": resultados}


# Compara la presencia de los giros indicados en el corte publicado.
@app.get("/api/v1/nichos")
def nichos(giros: str, corte_id: int | None = None, orden: str = "cantidad"):
    return comparar_giros(giros, corte_id, orden)


# Expone el mismo agregado que nichos para explorar presencia de competidores.
@app.get("/api/v1/competencia")
def competencia(giros: str, corte_id: int | None = None, orden: str = "cantidad"):
    return comparar_giros(giros, corte_id, orden)


@app.get("/api/v1/municipios/{clave}/similares")
def similares(clave: str, giro: str, corte_id: int | None = None,
              nivel: str = Query('detallado', pattern='^(detallado|general)$')):
    """Mismo grupo macro; usa el subgrupo detallado cuando esté entrenado."""
    validar_clave(clave)
    if not re.fullmatch(r"\d{6}", giro):
        raise HTTPException(422, "El giro debe ser un código SCIAN de seis dígitos")
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("""SELECT id, numero_clusters FROM modelos_ml WHERE corte_id=%s
                       ORDER BY version DESC, id DESC LIMIT 1""", (corte["id"],))
        modelo = cur.fetchone()
        if not modelo:
            raise HTTPException(404, "No hay modelo entrenado para ese corte")
        cur.execute("""SELECT numero_cluster FROM clusters_municipales
                       WHERE modelo_id=%s AND clave_municipio=%s""", (modelo["id"], clave))
        origen = cur.fetchone()
        if not origen:
            raise HTTPException(404, "Municipio no asignado al modelo general")
        macro = origen["numero_cluster"]
        subgrupo = None
        submodelo_id = None
        nivel_aplicado = 'general'
        nota_nivel = None
        if nivel == 'detallado':
            cur.execute("""SELECT id FROM submodelos_ml
                           WHERE modelo_padre_id=%s AND cluster_padre=%s
                           ORDER BY version DESC, id DESC LIMIT 1""", (modelo['id'], macro))
            sub = cur.fetchone()
            if sub:
                cur.execute("""SELECT numero_cluster FROM subclusters_municipales
                               WHERE submodelo_id=%s AND clave_municipio=%s""", (sub['id'], clave))
                assignment = cur.fetchone()
                if assignment:
                    subgrupo = assignment['numero_cluster']
                    submodelo_id = sub['id']
                    nivel_aplicado = 'detallado'
            if nivel_aplicado != 'detallado':
                nota_nivel = 'Este grupo todavía no tiene un submodelo entrenado; se usa el grupo general.'

        cur.execute("""
            SELECT m.nombre,
                   COALESCE(SUM(i.cantidad) FILTER (WHERE i.codigo_scian=%s),0) AS cantidad,
                   COALESCE(ROUND(
                       100.0 * SUM(i.cantidad) FILTER (WHERE i.codigo_scian=%s)
                       / NULLIF(SUM(i.cantidad),0), 4
                   ),0) AS porcentaje
            FROM municipios m
            LEFT JOIN indicadores_municipales i ON i.clave_municipio=m.clave AND i.corte_id=%s
            WHERE m.clave=%s
            GROUP BY m.nombre
        """, (giro, giro, corte["id"], clave))
        referencia = cur.fetchone()
        referencia["porcentaje"] = num(referencia["porcentaje"])

        if nivel_aplicado == 'detallado':
            cur.execute("""
                SELECT m.clave, m.nombre AS municipio,
                       COALESCE(i.cantidad,0) AS cantidad,
                       COALESCE(i.porcentaje,0) AS porcentaje
                FROM subclusters_municipales sc
                JOIN municipios m ON m.clave=sc.clave_municipio
                LEFT JOIN indicadores_municipales i
                  ON i.clave_municipio=sc.clave_municipio
                 AND i.corte_id=%s AND i.codigo_scian=%s
                WHERE sc.submodelo_id=%s AND sc.numero_cluster=%s
                  AND sc.clave_municipio<>%s
                ORDER BY cantidad DESC, m.nombre ASC
            """, (corte['id'], giro, submodelo_id, subgrupo, clave))
        else:
            cur.execute("""
                SELECT m.clave, m.nombre AS municipio,
                       COALESCE(i.cantidad,0) AS cantidad,
                       COALESCE(i.porcentaje,0) AS porcentaje
                FROM clusters_municipales cm
                JOIN municipios m ON m.clave=cm.clave_municipio
                LEFT JOIN indicadores_municipales i
                  ON i.clave_municipio=cm.clave_municipio
                 AND i.corte_id=%s AND i.codigo_scian=%s
                WHERE cm.modelo_id=%s AND cm.numero_cluster=%s
                  AND cm.clave_municipio<>%s
                ORDER BY cantidad DESC, m.nombre ASC
            """, (corte['id'], giro, modelo['id'], macro, clave))
        datos = cur.fetchall()
        for r in datos:
            r['porcentaje'] = num(r['porcentaje'])
        hay = any(x['cantidad'] > 0 for x in datos)
        return {
            'corte': corte, 'modelo_id': modelo['id'], 'grupo': macro,
            'subgrupo': subgrupo, 'submodelo_id': submodelo_id,
            'nivel_solicitado': nivel, 'nivel_aplicado': nivel_aplicado,
            'nota_nivel': nota_nivel, 'municipio_referencia': clave,
            'referencia': referencia,
            'giro': giro, 'hay_competidores': hay,
            'mensaje': None if hay else 'Los demás municipios del grupo no registran establecimientos de este giro',
            'municipios': datos,
        }


# Devuelve conteo y porcentaje de una clase por corte publicado, incluidos ceros por ausencia de fila.
@app.get("/api/v1/historico")
def historico(municipio: str, giro: str):
    validar_clave(municipio)
    if not re.fullmatch(r"\d{6}", giro):
        raise HTTPException(422, "El giro debe ser un código SCIAN de seis dígitos")
    with db() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT c.id AS corte_id, c.periodo,
                   COALESCE(i.cantidad,0) AS cantidad,
                   COALESCE(i.porcentaje,0) AS porcentaje
              FROM cortes_denue c
              LEFT JOIN indicadores_municipales i
                ON i.corte_id=c.id AND i.clave_municipio=%s AND i.codigo_scian=%s
             WHERE c.estado='publicado' ORDER BY c.id ASC
        """, (municipio, giro))
        resultados = cur.fetchall()
        for r in resultados:
            r["porcentaje"] = num(r["porcentaje"])
        return {"municipio": municipio, "giro": giro,
                "cortes_disponibles": len(resultados), "datos": resultados}


SECTORES = {
    '11':'Agricultura, cría y aprovechamiento forestal',
    '21':'Minería', '22':'Electricidad, agua y gas', '23':'Construcción',
    '31-33':'Industrias manufactureras', '43':'Comercio al por mayor',
    '44-45':'Comercio al por menor (clasificación 44-45)',
    '46':'Comercio al por menor', '48-49':'Transportes y correos',
    '51':'Información en medios masivos', '52':'Servicios financieros',
    '53':'Servicios inmobiliarios', '54':'Servicios profesionales',
    '55':'Corporativos', '56':'Servicios de apoyo a negocios',
    '61':'Servicios educativos', '62':'Servicios de salud',
    '71':'Servicios de esparcimiento', '72':'Alojamiento y preparación de alimentos',
    '81':'Otros servicios', '93':'Administración pública',
}


# Agrupa prefijos de clase en los sectores utilizados para describir grupos económicos.
def sector_de_scian(codigo):
    primero = str(codigo)[:2]
    numero = int(primero)
    if 31 <= numero <= 33:
        return '31-33'
    if 44 <= numero <= 45:
        return '44-45'
    if 48 <= numero <= 49:
        return '48-49'
    return primero


# Normaliza texto para buscar sin distinguir acentos ni mayúsculas.
def simplificar(texto):
    return ''.join(ch for ch in unicodedata.normalize('NFD', str(texto).lower())
                   if unicodedata.category(ch) != 'Mn')


@app.get('/api/v1/actividades')
def actividades(buscar: str = Query('', max_length=120), corte_id: int | None = None,
                sector: str = '', limite: int = Query(25, ge=1, le=100)):
    """Catálogo de actividades existentes en el corte. Busca por nombre o código."""
    texto = simplificar(buscar.strip())
    if sector and sector not in SECTORES:
        raise HTTPException(422, 'Sector económico no válido')
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("""SELECT a.codigo, a.descripcion, SUM(i.cantidad)::bigint AS establecimientos
                       FROM actividades_scian a
                       JOIN indicadores_municipales i ON i.codigo_scian=a.codigo
                       WHERE i.corte_id=%s
                       GROUP BY a.codigo, a.descripcion
                       ORDER BY establecimientos DESC, a.descripcion""", (corte['id'],))
        datos = cur.fetchall()
    filtrados = [r for r in datos
                 if (not sector or sector_de_scian(r['codigo']) == sector)
                 and (not texto or texto in simplificar(r['descripcion'])
                      or texto in r['codigo']
                      or texto in simplificar(SECTORES.get(sector_de_scian(r['codigo']), '')))]
    resultado = []
    for r in filtrados[:limite]:
        sector = sector_de_scian(r['codigo'])
        resultado.append({
            'codigo': r['codigo'], 'descripcion': r['descripcion'],
            'sector': sector, 'sector_nombre': SECTORES.get(sector, f'Sector {sector}'),
            'establecimientos': r['establecimientos'],
        })
    return {'corte': corte, 'buscar': buscar, 'total_coincidencias': len(filtrados),
            'actividades': resultado}


@app.get('/api/v1/segmentacion')
def segmentacion(corte_id: int | None = None):
    """Presenta grupos generales, subgrupos y sus municipios clasificados."""
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("""SELECT id, numero_clusters, silhouette_score FROM modelos_ml
                       WHERE corte_id=%s ORDER BY version DESC, id DESC LIMIT 1""", (corte['id'],))
        modelo = cur.fetchone()
        if not modelo:
            raise HTTPException(404, 'No existe modelo K-Means general para ese corte')
        modelo['silhouette_score'] = num(modelo['silhouette_score'])
        cur.execute("""SELECT cm.clave_municipio AS clave, m.nombre, cm.numero_cluster AS grupo
                       FROM clusters_municipales cm
                       JOIN municipios m ON m.clave=cm.clave_municipio
                       WHERE cm.modelo_id=%s
                       ORDER BY m.nombre""", (modelo['id'],))
        municipales = cur.fetchall()
        cur.execute("""SELECT DISTINCT ON (cluster_padre)
                         id, cluster_padre, numero_clusters, silhouette_score, version
                       FROM submodelos_ml
                       WHERE modelo_padre_id=%s
                       ORDER BY cluster_padre, version DESC, id DESC""", (modelo['id'],))
        submodelos = {r['cluster_padre']: r for r in cur.fetchall()}
        sub_map = {}
        for macro, sub in submodelos.items():
            cur.execute("""SELECT clave_municipio, numero_cluster FROM subclusters_municipales
                           WHERE submodelo_id=%s""", (sub['id'],))
            sub_map.update({r['clave_municipio'].strip(): (macro, r['numero_cluster']) for r in cur.fetchall()})
        cur.execute("""SELECT clave_municipio, codigo_scian, cantidad
                       FROM indicadores_municipales WHERE corte_id=%s""", (corte['id'],))
        indicadores = cur.fetchall()

    por_municipio = defaultdict(lambda: defaultdict(int))
    totales = defaultdict(int)
    for row in indicadores:
        clave = row['clave_municipio'].strip()
        sector = sector_de_scian(row['codigo_scian'])
        por_municipio[clave][sector] += row['cantidad']
        totales[clave] += row['cantidad']

    # Calcula participaciones sectoriales promedio por miembro y conserva los sectores más representativos.
    def destacados(miembros):
        promedio = defaultdict(float)
        if not miembros:
            return []
        for m in miembros:
            clave = m['clave']
            total = totales.get(clave, 0)
            if total:
                for sector, cuenta in por_municipio[clave].items():
                    promedio[sector] += cuenta / total / len(miembros) * 100
        return [{'sector': k, 'nombre': SECTORES.get(k, f'Sector {k}'), 'porcentaje_promedio': round(v, 2)}
                for k, v in sorted(promedio.items(), key=lambda t: (-t[1], t[0]))[:4]]

    respuesta = []
    for numero in sorted(set(x['grupo'] for x in municipales)):
        miembros = [{**r, 'subgrupo': (sub_map[r['clave']][1] if r['clave'] in sub_map else None)}
                    for r in municipales if r['grupo'] == numero]
        subgrupos = []
        sm = submodelos.get(numero)
        if sm:
            for grupo_hijo in sorted(set(x['subgrupo'] for x in miembros if x['subgrupo'] is not None)):
                hijos = [m for m in miembros if m['subgrupo'] == grupo_hijo]
                subgrupos.append({
                    'subgrupo': grupo_hijo, 'nombre': f'Subgrupo {numero}.{grupo_hijo}',
                    'cantidad_municipios': len(hijos), 'sectores': destacados(hijos),
                    'municipios': hijos,
                })
        perfil = destacados(miembros)
        respuesta.append({
            'grupo': numero,
            'nombre': (f'Perfil: {perfil[0]["nombre"]}' if perfil else f'Grupo {numero}'),
            'cantidad_municipios': len(miembros), 'sectores': perfil,
            'municipios': miembros, 'subgrupos': subgrupos,
            'submodelo': ({'id': sm['id'], 'k': sm['numero_clusters'],
                           'silhouette_score': num(sm['silhouette_score']),
                           'version': sm['version']} if sm else None),
        })
    return {'corte': corte, 'modelo': modelo, 'total_municipios': len(municipales),
            'grupos': respuesta, 'hay_segmentacion_detallada': bool(submodelos)}


@app.get('/api/v1/sectores')
def sectores(corte_id: int | None = None):
    """Sectores con establecimientos registrados en el corte publicado."""
    with db() as conn, conn.cursor() as cur:
        corte = corte_publicado(cur, corte_id)
        cur.execute("""SELECT codigo_scian, SUM(cantidad) AS total
                       FROM indicadores_municipales WHERE corte_id=%s
                       GROUP BY codigo_scian""", (corte['id'],))
        filas = cur.fetchall()
    acumulado = defaultdict(int)
    for f in filas:
        acumulado[sector_de_scian(f['codigo_scian'])] += f['total']
    return {'corte': corte, 'sectores': [
        {'codigo': key, 'nombre': SECTORES.get(key, f'Sector {key}'), 'establecimientos': n}
        for key, n in sorted(acumulado.items(), key=lambda p: (-p[1], p[0]))
    ]}


# Calcula porcentajes estatales de las clases solicitadas usando el total completo del mismo corte.
def participaciones_estatales(corte_id, codigos):
    if not codigos:
        return {}
    with db() as conn, conn.cursor() as cur:
        cur.execute("""
            WITH total AS (
                SELECT SUM(cantidad) AS n FROM indicadores_municipales WHERE corte_id=%s
            )
            SELECT codigo_scian, ROUND(100.0 * SUM(cantidad) / NULLIF(MAX(total.n), 0), 4) AS porcentaje
            FROM indicadores_municipales CROSS JOIN total
            WHERE corte_id=%s AND codigo_scian=ANY(%s::varchar[])
            GROUP BY codigo_scian
        """, (corte_id, corte_id, codigos))
        return {fila["codigo_scian"]: num(fila["porcentaje"]) for fila in cur.fetchall()
                if fila["porcentaje"] is not None}


app.include_router(crear_router(lambda consulta: recuperar(
    consulta, perfil=perfil, comparar_giros=comparar_giros,
    similares=similares, segmentacion=segmentacion,
    participaciones_estatales=participaciones_estatales,
)))
