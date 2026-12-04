"""API de consulta de segmentación comercial de Puebla.

Ejecutar desde la carpeta del proyecto:
    uvicorn api_puebla:app --host 127.0.0.1 --port 8000

No ejecuta ETL, no entrena modelos y no modifica la base de datos.
"""

# API original de consulta. Recibe filtros HTTP y lee agregados PostgreSQL con psycopg; devuelve JSON para clientes v1. La aplicación actual se inicia desde api_puebla_v2.

from pathlib import Path
from decimal import Decimal
import os
import re

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query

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
def estado():
    with db() as conn, conn.cursor() as cur:
        c = corte_publicado(cur)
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


# Usa el modelo del corte, excluye el origen y lista pares con conteo y participación del giro. En v2 añade referencia y aplica el subgrupo disponible si se solicita.
@app.get("/api/v1/municipios/{clave}/similares")
def similares(clave: str, giro: str, corte_id: int | None = None):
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
            raise HTTPException(404, "Municipio no asignado a un clúster en este modelo")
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
        """, (corte["id"], giro, modelo["id"], origen["numero_cluster"], clave))
        datos = cur.fetchall()
        for r in datos:
            r["porcentaje"] = num(r["porcentaje"])
        hay = any(x["cantidad"] > 0 for x in datos)
        return {"corte": corte, "modelo_id": modelo["id"],
                "grupo": origen["numero_cluster"], "municipio_referencia": clave,
                "giro": giro, "hay_competidores": hay,
                "mensaje": None if hay else "Los demás municipios del grupo no registran establecimientos de ese giro",
                "municipios": datos}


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
