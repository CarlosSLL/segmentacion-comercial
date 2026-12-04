"""Caracteriza la extracción municipal con respuestas INEGI sintéticas."""

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import call, patch

import reanudar_denue_jerarquia_corregida as recuperacion
import worker_denue as worker
from denue import extraccion
from reanudar_denue_jerarquia_corregida import denue, extraer_municipio


MUNICIPIO = "21005"


def conteo(codigo, total, municipio=MUNICIPIO):
    return {"AG": municipio, "AE": codigo, "Total": str(total)}


def establecimiento(ident, clase, municipio=MUNICIPIO):
    return {
        "Id": ident, "AreaGeo": municipio + "0001", "CLASE_ACTIVIDAD_ID": clase,
        "Clase_actividad": "Actividad sintética", "Nombre": "Negocio sintético",
    }


class CompatibilidadExtraccionTest(unittest.TestCase):
    def test_las_rutas_exportan_las_mismas_funciones_y_constantes(self):
        nombres = (
            "mapa_conteos", "comprobar_suma", "consultar_clases", "particiones",
            "obtener_pagina_filtrada", "extraer_municipio",
        )
        for nombre in nombres:
            with self.subTest(nombre=nombre):
                self.assertIs(getattr(recuperacion, nombre), getattr(extraccion, nombre))
        for nombre, valor in (
            ("MAX_POR_BLOQUE", 10000), ("TAMANO", 100), ("DIRECTO_RAMA_HASTA", 1000),
        ):
            with self.subTest(nombre=nombre):
                self.assertEqual(getattr(recuperacion, nombre), valor)
                self.assertEqual(getattr(extraccion, nombre), valor)

    def test_worker_y_mocks_historicos_usan_las_mismas_dependencias(self):
        self.assertIs(worker.extraer_municipio, extraccion.extraer_municipio)
        self.assertIs(denue, extraccion.denue)
        sesion = object()
        with patch.object(denue, "api", return_value=[conteo("46", 0)]) as consulta:
            self.assertEqual(
                worker.extraer_municipio(sesion, MUNICIPIO, set()),
                ([], [conteo("46", 0)], []),
            )
        consulta.assert_called_once_with(sesion, "Cuantificar", "0", MUNICIPIO, "0")


class ExtraccionMunicipalTest(unittest.TestCase):
    def setUp(self):
        self.sesion = object()
        self.resumen = [conteo("44-45", 1), conteo("441", 1), conteo("461", 1), conteo("46", 1)]
        self.paginas = [[establecimiento("A", "441110")], [establecimiento("B", "461110")]]
        api = patch.object(denue, "api")
        self.consulta = api.start()
        self.addCleanup(api.stop)

    def extraer(self, catalogo=()):
        self.consulta.side_effect = [self.resumen, *self.paginas]
        with redirect_stdout(io.StringIO()):
            return extraer_municipio(self.sesion, MUNICIPIO, catalogo)

    def test_consolida_sectores_sin_sumar_dos_veces_la_jerarquia(self):
        registros, cuantificar, originales = self.extraer()
        self.assertEqual(registros, [
            ("A", "Negocio sintético", MUNICIPIO, "441110", "Actividad sintética"),
            ("B", "Negocio sintético", MUNICIPIO, "461110", "Actividad sintética"),
        ])
        self.assertEqual(cuantificar, self.resumen)
        self.assertEqual(originales, [*self.paginas[0], *self.paginas[1]])
        self.assertEqual(self.consulta.call_args_list, [
            call(self.sesion, "Cuantificar", "0", MUNICIPIO, "0"),
            call(self.sesion, "BuscarAreaAct", "21", "005", "0", "0", "0", "0", "441",
                 "0", "0", "0", "1", "1", "0"),
            call(self.sesion, "BuscarAreaAct", "21", "005", "0", "0", "0", "0", "461",
                 "0", "0", "0", "1", "1", "0"),
        ])

    def test_recurre_a_rama_completa_cuando_catalogo_parcial_no_cuadra(self):
        self.resumen = [conteo(codigo, 1001) for codigo in ("46", "461", "4611")]
        originales = [establecimiento(str(i), "461110") for i in range(1001)]
        self.paginas = [[conteo("461110", 1000)], originales]
        registros, _, recibidos = self.extraer({"461110"})
        self.assertEqual(len(registros), 1001)
        self.assertEqual(recibidos, originales)
        self.assertEqual(self.consulta.call_args_list[1],
                         call(self.sesion, "Cuantificar", "461110", MUNICIPIO, "0"))
        self.consulta.assert_called_with(self.sesion, "BuscarAreaAct", "21", "005", "0",
                                         "0", "0", "0", "0", "4611", "0", "0",
                                         "1", "1001", "0")

    def test_rechaza_cuantificar_de_otro_municipio(self):
        self.resumen[1] = conteo("441", 1, "21033")
        with self.assertRaisesRegex(ValueError, "otro municipio|municipio diferente"):
            self.extraer()
        self.consulta.assert_called_once()

    def test_rechaza_establecimiento_de_otro_municipio(self):
        self.paginas[0] = [establecimiento("A", "441110", "21033")]
        with self.assertRaisesRegex(ValueError, "Área geográfica inválida"):
            self.extraer()

    def test_rechaza_sectores_superpuestos(self):
        self.resumen.append(conteo("44", 1))
        with self.assertRaisesRegex(ValueError, "sectores superpuestos"):
            self.extraer()
        self.consulta.assert_called_once()

    def test_rechaza_subsectores_que_no_suman_el_sector(self):
        self.resumen[0] = conteo("44-45", 3)
        with self.assertRaisesRegex(ValueError, "Jerarquía SCIAN incompleta en 44-45"):
            self.extraer()
        self.consulta.assert_called_once()

    def test_rechaza_bloque_incompleto(self):
        self.paginas[0] = []
        with self.assertRaisesRegex(ValueError, "esperados 1, recibidos 0"):
            self.extraer()

    def test_rechaza_clase_fuera_del_filtro(self):
        self.paginas[0] = [establecimiento("A", "461110")]
        with self.assertRaisesRegex(ValueError, "fuera del filtro"):
            self.extraer()

    def test_rechaza_id_repetido_en_un_bloque(self):
        self.resumen[0] = conteo("44-45", 2)
        self.resumen[1] = conteo("441", 2)
        self.paginas[0] = [establecimiento("A", "441110"), establecimiento("A", "441120")]
        with self.assertRaisesRegex(ValueError, "ID ausente o duplicado"):
            self.extraer()

    def test_rechaza_id_repetido_entre_bloques(self):
        self.paginas[1] = [establecimiento("A", "461110")]
        with self.assertRaisesRegex(ValueError, "ID ausente o duplicado"):
            self.extraer()
