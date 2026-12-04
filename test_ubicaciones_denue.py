"""Pruebas con objetos S3 simulados para comprobar formatos, deduplicación y descarte de coordenadas inválidas."""

import gzip
import io
import json
import unittest
from unittest.mock import patch

from ubicaciones_denue import leer_ubicaciones


class UbicacionesDenueTest(unittest.TestCase):
    """Agrupa las comprobaciones automatizadas de este módulo."""
    @patch("ubicaciones_denue.boto3.client")
    def test_recuperacion_y_paginas_del_corte(self, cliente):
        """Verifica recuperacion y paginas del corte."""
        s3 = cliente.return_value
        recuperacion = "corte/recuperacion-20260101/21114/establecimientos.json.gz"
        pagina = "corte/21114/pagina_0000001_0000100.json.gz"
        s3.get_paginator.return_value.paginate.side_effect = [
            [{"CommonPrefixes": [{"Prefix": "corte/recuperacion-20260101/"}]}],
            [{"Contents": [{"Key": recuperacion}]}],
            [{"Contents": [{"Key": pagina}]}],
        ]
        fila = {"Id": "1", "AreaGeo": "211140001", "Latitud": "19.04", "Longitud": "-98.20"}
        originales = [
            [fila, dict(fila, Id="2", Latitud="NaN"), dict(fila, Id="3", AreaGeo="211150001")],
            [dict(fila, Latitud="19.99"), dict(fila, Id="9"), dict(fila, Id="4", Latitud="19.03")],
        ]
        s3.get_object.side_effect = [
            {"Body": io.BytesIO(gzip.compress(json.dumps(filas).encode()))}
            for filas in originales
        ]
        puntos = leer_ubicaciones("s3://denue/corte", "21114", dict.fromkeys("1234", "Comercio"), 2)
        self.assertEqual([(p["id_denue"], p["latitud"]) for p in puntos], [("1", 19.04), ("4", 19.03)])
        s3.close.assert_called_once()

    @patch("ubicaciones_denue.boto3.client")
    def test_muestra_json_y_coordenadas_ausentes(self, cliente):
        """Verifica muestra json y coordenadas ausentes."""
        s3 = cliente.return_value
        s3.get_object.return_value = {
            "Body": io.BytesIO(b'[{"Id":"1","AreaGeo":"211140001"},{"Id":"2","AreaGeo":"211140001","Latitud":0,"Longitud":0}]')
        }
        self.assertEqual(leer_ubicaciones("s3://denue/muestra.json", "21114", {"1": None, "2": None}, 10), [])
        s3.get_object.assert_called_once_with(Bucket="denue", Key="muestra.json")
        s3.get_paginator.assert_not_called()

    def test_sin_ruta_o_sin_establecimientos(self):
        """Verifica sin ruta o sin establecimientos."""
        self.assertEqual(leer_ubicaciones(None, "21114", {"1": "Comercio"}, 10), [])
        self.assertEqual(leer_ubicaciones("s3://denue/corte", "21114", {}, 10), [])


if __name__ == "__main__":
    unittest.main()
