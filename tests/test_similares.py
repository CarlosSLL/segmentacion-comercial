"""Pruebas de referencia municipal, filtros y evidencias del asistente. Ejercita el SQL nuevo en SQLite de prueba y simula los demás resultados."""

import sqlite3
import unittest
from contextlib import closing
from unittest.mock import Mock, patch

import api_puebla_v2 as api
from asistente_datos import recuperar
from asistente_ia import Consulta


class SimilaresTest(unittest.TestCase):
    """Agrupa las comprobaciones automatizadas de este módulo."""
    def test_sql_indicadores_referencia_en_el_mismo_corte(self):
        """Verifica sql indicadores referencia en el mismo corte."""
        with closing(sqlite3.connect(":memory:")) as con:
            con.row_factory = sqlite3.Row
            con.executescript("""
                CREATE TABLE municipios (clave TEXT, nombre TEXT);
                CREATE TABLE indicadores_municipales (
                    clave_municipio TEXT, corte_id INT, codigo_scian TEXT, cantidad INT
                );
                INSERT INTO municipios VALUES ('21114','Puebla'), ('21154','Otro');
                INSERT INTO indicadores_municipales VALUES
                    ('21114',4,'461110',20), ('21114',4,'467111',60), ('21114',5,'461110',99),
                    ('21154',4,'461110',3);
            """)
            for nivel, clave, giro, corte, esperado in [
                ("general", "21114", "461110", 4, (20, 25.0)),
                ("detallado", "21114", "467111", 4, (60, 75.0)),
                ("general", "21114", "461110", 5, (99, 100.0)),
                ("general", "21114", "999999", 4, (0, 0.0)),
                ("general", "21154", "461110", 5, (0, 0.0)),
            ]:
                with self.subTest(nivel=nivel, clave=clave, giro=giro, corte=corte):
                    with patch.object(api, "db") as db, patch.object(api, "corte_publicado", return_value={"id": corte}):
                        cur = db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
                        filas = [{"clave": "21001", "municipio": "Acajete", "cantidad": 0, "porcentaje": 0}]
                        cur.fetchall.return_value = filas
                        previas = [{"id": 1}, {"numero_cluster": 2}]
                        if nivel == "detallado":
                            previas.extend([{"id": 3}, {"numero_cluster": 4}])
                        def ejecutar(sql, params):
                            """Proporciona una operación simulada con datos de prueba controlados."""
                            if "SUM(i.cantidad) FILTER" in sql:
                                cur.fetchone.return_value = dict(con.execute(sql.replace("%s","?"), params).fetchone())
                            elif previas:
                                cur.fetchone.return_value = previas.pop(0)
                        cur.execute.side_effect = ejecutar
                        resultado = api.similares(clave, giro, corte, nivel)
                    self.assertEqual((resultado["referencia"]["cantidad"], resultado["referencia"]["porcentaje"]), esperado)
                    self.assertEqual(resultado["nivel_aplicado"], nivel)
                    self.assertEqual(resultado["municipios"], filas)
                    self.assertFalse(resultado["hay_competidores"])
                    sql_comparables, params = cur.execute.call_args.args
                    self.assertIn("clave_municipio<>%s", sql_comparables)
                    self.assertEqual(params, (corte, giro, 3, 4, clave) if nivel == "detallado" else (corte, giro, 1, 2, clave))

    def test_gemini_recibe_conteos_del_universo_y_ejemplos_del_filtro(self):
        """Verifica gemini recibe conteos del universo y ejemplos del filtro."""
        origen = {
            "corte": {"id": 4, "periodo": "captura"}, "referencia": {"nombre": "Puebla", "cantidad": 20, "porcentaje": 25},
            "grupo": 2, "subgrupo": 4, "nivel_aplicado": "detallado", "nota_nivel": None,
            "municipios": [
                {"clave":"21001","municipio":"Acajete","cantidad":5,"porcentaje":5},
                {"clave":"21002","municipio":"Acateno","cantidad":0,"porcentaje":0},
            ],
        }
        for filtro, cantidad in [("con_actividad", 1), ("todos", 2), ("sin_actividad", 1)]:
            with self.subTest(filtro=filtro):
                consulta = Consulta(tipo="similares", municipio="21114", giros=["461110"], filtro_actividad=filtro, corte_id=4)
                similares = Mock(return_value=origen)
                contexto = recuperar(consulta, perfil=Mock(), comparar_giros=Mock(), similares=similares,
                                     segmentacion=Mock(), participaciones_estatales=Mock())
                similares.assert_called_once_with("21114", "461110", 4, "detallado")
                valores = {d.indicador: d.valor for d in contexto.datos}
                self.assertEqual(valores["Municipios comparables"], 2)
                self.assertEqual(valores["Municipios que cumplen el filtro"], cantidad)
                self.assertEqual(valores["Municipios con unidades registradas"], 1)
                self.assertEqual(valores["Comparables sin actividad registrada"], 1)
                self.assertEqual(valores["Establecimientos del giro en Puebla"], 20)
                self.assertEqual(valores["Participación municipal del giro (%) · Puebla"], 25)
                self.assertEqual(valores["Subgrupo K-Means de referencia"], 4)
                self.assertEqual("Unidades en los giros seleccionados · Acajete" in valores, filtro != "sin_actividad")
                self.assertEqual("Unidades en los giros seleccionados · Acateno" in valores, filtro != "con_actividad")
