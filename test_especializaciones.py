"""Pruebas del cálculo LQ y la ruta FastAPI con SQLite en memoria y datos sintéticos de municipios reales; no consulta PostgreSQL de producción."""

import asyncio
import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import httpx

import api_puebla_v2 as api


class CursorSQL:
    """Ejecuta también la consulta de producción, ajustando solo los marcadores del driver."""
    def __init__(self, conexion):
        """Inicializa el estado que conserva este objeto durante su uso."""
        self.cursor = conexion.cursor()

    def __enter__(self):
        """Entrega el cursor de prueba al bloque with."""
        return self

    def __exit__(self, *_):
        """Cierra el cursor temporal al salir del bloque."""
        self.cursor.close()

    def execute(self, sql, params=()):
        """Ejecuta la consulta de producción sustituyendo solo los marcadores de parámetros."""
        self.cursor.execute(sql.replace("%s", "?"), params)

    def fetchone(self):
        """Devuelve una fila como diccionario o None cuando se agotó el cursor."""
        fila = self.cursor.fetchone()
        return dict(fila) if fila is not None else None

    def fetchall(self):
        """Devuelve las filas restantes como diccionarios."""
        return [dict(fila) for fila in self.cursor.fetchall()]


class EspecializacionesTest(unittest.TestCase):
    """Agrupa las comprobaciones automatizadas de este módulo."""
    def setUp(self):
        """Prepara datos y dependencias simuladas para aislar cada caso."""
        self.con = sqlite3.connect(":memory:", check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.addCleanup(self.con.close)
        self.con.executescript("""
            CREATE TABLE municipios (clave TEXT PRIMARY KEY, nombre TEXT);
            CREATE TABLE cortes_denue (id INT PRIMARY KEY, periodo TEXT, estado TEXT);
            CREATE TABLE indicadores_municipales (clave_municipio TEXT, corte_id INT, codigo_scian TEXT, cantidad INT);
            INSERT INTO municipios VALUES
                ('21005','Acteopan'), ('21033','Cohuecan'), ('21078','Huitzilan de Serdán'),
                ('21182','Tlanepantla'), ('21114','Puebla'), ('21180','Tlahuapan');
            INSERT INTO cortes_denue VALUES (4,'captura_4','publicado'), (5,'captura_5','publicado'),
                                           (6,'captura_6','procesando');
            INSERT INTO indicadores_municipales VALUES
                ('21005',4,'327111',12), ('21005',4,'327112',8), ('21005',4,'461110',380),
                ('21033',4,'327111',20), ('21033',4,'311111',20), ('21033',4,'461110',60),
                ('21078',4,'312111',19), ('21078',4,'461110',81),
                ('21182',4,'313111',20), ('21182',4,'314111',40), ('21182',4,'461110',341),
                ('21114',4,'327111',160), ('21114',4,'311111',20), ('21114',4,'314111',960),
                ('21114',4,'461110',9859),
                ('21005',5,'327111',25), ('21114',5,'327111',25),
                ('21005',6,'327111',100);
        """)
        self.con.execute("PRAGMA query_only = ON")

        @contextmanager
        def db():
            """Entrega la base de prueba cuando la API solicita una conexión."""
            yield self

        parche = patch.object(api, "db", side_effect=db)
        parche.start()
        self.addCleanup(parche.stop)

    def cursor(self):
        """Abre el adaptador de cursor compartido por las solicitudes ASGI de prueba."""
        return CursorSQL(self.con)

    def peticion(self, clave, corte=None):
        """Ejecuta una solicitud ASGI en memoria contra el endpoint de prueba."""
        async def ejecutar():
            """Proporciona una operación simulada con datos de prueba controlados."""
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://test") as c:
                return await c.get(f"/api/v1/municipios/{clave}/especializaciones",
                                   params={} if corte is None else {"corte_id": corte})
        return asyncio.run(ejecutar())

    def test_acteopan_acepta_los_tres_umbrales_exactos_y_agrupa_clases(self):
        """Verifica acteopan acepta los tres umbrales exactos y agrupa clases."""
        respuesta = self.peticion("21005", 4)
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["municipio"], {"clave": "21005", "nombre": "Acteopan"})
        self.assertEqual((datos["corte_id"], datos["periodo"]), (4, "captura_4"))
        self.assertEqual(datos["parametros"], {
            "min_establecimientos": 20, "min_porcentaje_municipal": 5, "min_lq": 3, "digitos_scian": 3,
        })
        self.assertEqual(len(datos["especializaciones"]), 1)
        fila = datos["especializaciones"][0]
        self.assertEqual(fila["subsector"], "327")
        self.assertEqual(fila["descripcion"], "Fabricación de productos a base de minerales no metálicos")
        self.assertEqual((fila["establecimientos"], fila["total_establecimientos_municipales"]), (20, 400))
        self.assertEqual((fila["porcentaje_municipal"], fila["lq"]), (5, 3))
        self.assertAlmostEqual(fila["porcentaje_estatal"], 100 * 200 / 12000)

    def test_cohuecan_devuelve_especializaciones_multiples_ordenadas(self):
        """Verifica cohuecan devuelve especializaciones multiples ordenadas."""
        resultado = self.peticion("21033", 4).json()
        self.assertEqual(resultado["municipio"]["nombre"], "Cohuecan")
        filas = resultado["especializaciones"]
        self.assertEqual([f["subsector"] for f in filas], ["311", "327"])
        self.assertEqual([f["lq"] for f in filas], [60, 12])

    def test_huitzilan_no_alcanza_la_cantidad_y_tlanepantla_no_alcanza_los_otros_umbrales(self):
        """Verifica huitzilan no alcanza la cantidad y tlanepantla no alcanza los otros umbrales."""
        for clave, nombre in [("21078", "Huitzilan de Serdán"), ("21182", "Tlanepantla"), ("21180", "Tlahuapan")]:
            with self.subTest(clave=clave):
                respuesta = self.peticion(clave, 4)
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta.json()["municipio"]["nombre"], nombre)
                self.assertEqual(respuesta.json()["especializaciones"], [])

    def test_corte_vigente_y_rechazo_de_corte_no_publicado_o_municipio_invalido(self):
        """Comprueba la resolución del corte vigente y los estados HTTP de rechazo."""
        vigente = self.peticion("21005").json()
        self.assertEqual(vigente["corte_id"], 5)
        self.assertEqual(vigente["especializaciones"], [])
        self.assertEqual(self.peticion("21005", 6).status_code, 404)
        self.assertEqual(self.peticion("21999", 4).status_code, 404)
        self.assertEqual(self.peticion("22005", 4).status_code, 422)
