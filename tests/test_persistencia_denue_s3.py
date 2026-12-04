"""Contratos de los objetos JSON DENUE con clientes y servicios simulados."""

import gzip
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, Mock, call, patch

from botocore.exceptions import ClientError

import importar_denue
import reanudar_denue_jerarquia_corregida as recuperacion
import ubicaciones_denue
from denue.persistencia.s3 import guardar_json


class PersistenciaDenueS3Test(unittest.TestCase):
    def test_conserva_clave_encabezados_y_json_compacto_utf8(self):
        cliente = Mock()
        datos = [{"Nombre": "Café Ñandú ☕ 東京", "activo": True, "valores": [1, None]}]
        clave = guardar_json(cliente, "bucket-explicito", "raw/denue/rev-2", "21005/pagina_0000001_0000001", datos)
        self.assertEqual(clave, "raw/denue/rev-2/21005/pagina_0000001_0000001.json.gz")
        cuerpo = cliente.put_object.call_args.kwargs["Body"]
        cliente.put_object.assert_called_once_with(
            Bucket="bucket-explicito", Key=clave, Body=cuerpo,
            ContentType="application/json", ContentEncoding="gzip",
        )
        contenido = gzip.decompress(cuerpo)
        self.assertEqual(contenido, '[{"Nombre":"Café Ñandú ☕ 東京","activo":true,"valores":[1,null]}]'.encode("utf-8"))
        self.assertEqual(json.loads(contenido), datos)

    def test_importador_resuelve_el_bucket_en_cada_llamada(self):
        cliente = Mock()
        for bucket in ("bucket-primero", "bucket-segundo"):
            with self.subTest(bucket=bucket), patch.object(importar_denue, "BUCKET", bucket):
                self.assertEqual(
                    importar_denue.guardar_json(cliente, "raw/rev-1", "21005/cuantificar", []),
                    "raw/rev-1/21005/cuantificar.json.gz",
                )
                self.assertEqual(cliente.put_object.call_args.kwargs["Bucket"], bucket)

    def test_error_de_put_object_se_propaga_sin_envolverlo(self):
        error = ClientError({"Error": {"Code": "ExpiredToken", "Message": "simulado"}}, "PutObject")
        cliente = Mock()
        cliente.put_object.side_effect = error
        with patch.object(importar_denue, "BUCKET", "bucket-simulado"):
            with self.assertRaises(ClientError) as recibido:
                importar_denue.guardar_json(cliente, "raw/rev-1", "captura", {})
        self.assertIs(recibido.exception, error)
        cliente.put_object.assert_called_once()

    def test_el_lector_de_ubicaciones_puede_leer_el_objeto_escrito(self):
        cliente = Mock()
        fila = {"Id": "42", "AreaGeo": "210050001", "Latitud": "19.0", "Longitud": "-98.0"}
        clave = guardar_json(cliente, "bucket-simulado", "raw/rev-1", "21005/establecimientos", [fila])
        cliente.get_object.return_value = {"Body": io.BytesIO(cliente.put_object.call_args.kwargs["Body"])}
        with patch.object(ubicaciones_denue.boto3, "client", return_value=cliente):
            puntos = ubicaciones_denue.leer_ubicaciones(
                f"s3://bucket-simulado/{clave}", "21005", {"42": "Café"}, 1,
            )
        self.assertEqual(puntos, [{"id_denue": "42", "nombre": "Café", "latitud": 19.0, "longitud": -98.0}])
        cliente.get_object.assert_called_once_with(Bucket="bucket-simulado", Key=clave)

    def test_recuperacion_usa_la_funcion_historica_y_conserva_su_prefijo(self):
        conexion = MagicMock()
        cursor = conexion.cursor.return_value.__enter__.return_value
        municipios = [f"21{numero:03d}" for numero in range(1, 218)]
        cursor.fetchone.return_value = (True,)
        cursor.fetchall.side_effect = [[(clave,) for clave in municipios], [("461110",)]]
        cliente = Mock()
        registros = [("42", "Café", "21001", "461110", "Abarrotes")]
        resumen = [{"AG": "21001", "AE": "46", "Total": "1"}]
        originales = [{"Id": "42", "Nombre": "Café"}]
        ruta = "s3://bucket-simulado/raw/rev-2"

        with (
            patch.multiple(importar_denue, TOKEN="token-simulado", BUCKET="bucket-simulado", DB_PASSWORD="simulada"),
            patch.object(recuperacion.psycopg, "connect") as conectar,
            patch.object(recuperacion.boto3, "client", return_value=cliente),
            patch.object(recuperacion, "lectura_corte", return_value=(7, "CAP", "error", ruta)),
            patch.object(recuperacion, "actualizar_estado"),
            patch.object(recuperacion, "esta_validado", side_effect=[False] + [True] * 217),
            patch.object(recuperacion, "extraer_municipio", return_value=(registros, resumen, originales)),
            patch.object(recuperacion, "sustituir_municipio") as sustituir,
            patch.object(recuperacion, "datetime") as fecha,
            patch.object(importar_denue, "sesion_http"),
            patch.object(importar_denue, "totales_por_sector", return_value=(1, {}, resumen)),
            patch.object(importar_denue, "publicar"),
            patch.object(importar_denue, "guardar_json", wraps=importar_denue.guardar_json) as escritor,
            redirect_stdout(io.StringIO()),
        ):
            conectar.return_value.__enter__.return_value = conexion
            fecha.now.return_value.strftime.return_value = "20261128T120000Z"
            recuperacion.reanudar(7)

        prefijo = "raw/rev-2/recuperacion-20261128T120000Z"
        self.assertEqual(escritor.call_args_list, [
            call(cliente, prefijo, "21001/establecimientos", originales),
            call(cliente, prefijo, "21001/cuantificar", resumen),
        ])
        self.assertEqual([c.kwargs["Key"] for c in cliente.put_object.call_args_list], [
            f"{prefijo}/21001/establecimientos.json.gz", f"{prefijo}/21001/cuantificar.json.gz",
        ])
        sustituir.assert_called_once_with(conexion, 7, "21001", registros)
