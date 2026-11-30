import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import denue_solicitud
import worker_denue as worker


def portada(texto):
    pdf = PdfWriter()
    pagina = pdf.add_blank_page(300, 300)
    pagina[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    contenido = DecodedStreamObject()
    contenido.set_data(f"BT /F1 12 Tf 20 200 Td ({texto}) Tj ET".encode("ascii"))
    pagina[NameObject("/Contents")] = contenido
    buffer = io.BytesIO()
    pdf.write(buffer)
    return buffer.getvalue()


class WorkerDenueTest(unittest.TestCase):
    def setUp(self):
        self.con = MagicMock()
        self.cur = self.con.cursor.return_value.__enter__.return_value
        self.sesion = MagicMock()
        self.s3 = MagicMock()
        self.resultado = {"registros": 0}
        self.municipios = [f"21{i:03}" for i in range(1, 218)]
        self.cur.fetchall.side_effect = [[], [(clave,) for clave in self.municipios], [("461110",)]]
        self.cur.fetchone.side_effect = [
            ("2025-05",), ("submodelos_ml", "subclusters_municipales"), None, (0,), (10,),
        ]
        env = patch.dict(os.environ, {"DENUE_EDICION_BASE": "2025-05"})
        credenciales = patch.multiple(worker.denue, TOKEN="simulado", BUCKET="bucket-simulado")
        for simulacion in (
            env, credenciales, patch.object(worker.boto3, "client", return_value=self.s3),
        ):
            simulacion.start()
            self.addCleanup(simulacion.stop)

    def respuesta_inegi(self, titulo):
        documento = portada(titulo)
        respuesta = self.sesion.get.return_value.__enter__.return_value
        respuesta.iter_content.side_effect = lambda *_: iter([documento])
        return documento

    def test_sin_novedad_consulta_solo_el_documento(self):
        self.respuesta_inegi("DENUE 05/2025 DOCUMENTO METODOLOGICO")
        with patch.object(worker, "extraer_municipio") as extraer:
            self.assertEqual(worker.actualizar(self.con, self.sesion, self.resultado), "sin_novedad")
        extraer.assert_not_called()
        worker.boto3.client.assert_not_called()
        self.sesion.get.assert_called_once()
        self.assertNotIn("corte_id", self.resultado)

    def test_portada_sin_edicion_falla_sin_descargar_establecimientos(self):
        self.respuesta_inegi("DOCUMENTO METODOLOGICO 2026")
        with self.assertRaisesRegex(ValueError, "inequívoca"):
            worker.actualizar(self.con, self.sesion, self.resultado)
        worker.boto3.client.assert_not_called()

    def test_simulacion_de_actualizacion_217_municipios(self):
        documento = self.respuesta_inegi("DENUE 05/2026 DOCUMENTO METODOLOGICO")
        def municipio(_sesion, clave, _clases):
            return [(clave, "Muestra", clave, "461110", "Abarrotes")], [], [{"Id": clave}]

        with patch.object(worker, "extraer_municipio", side_effect=municipio) as extraer, \
                patch.object(worker, "entrenar_y_publicar") as publicar:
            self.assertEqual(worker.actualizar(self.con, self.sesion, self.resultado), "publicado")
        self.assertEqual(self.resultado, {"edicion": "2026-05", "corte_id": 10, "registros": 217})
        self.assertEqual([llamada.args[1] for llamada in extraer.call_args_list], self.municipios)
        self.assertEqual(self.s3.put_object.call_count, 435)
        self.s3.put_object.assert_any_call(
            Bucket="bucket-simulado", Key="raw/denue/ediciones/2026-05/rev-1/metodologia.pdf",
            Body=documento, ContentType="application/pdf",
        )
        self.assertEqual(self.cur.executemany.call_count, 434)
        publicar.assert_called_once_with(self.con, 10, "2026-05", 217)

    def test_cambio_de_edicion_impide_publicar(self):
        self.respuesta_inegi("DENUE 05/2026")
        documentos = [portada("DENUE 05/2026"), portada("DENUE 11/2026")]
        respuesta = self.sesion.get.return_value.__enter__.return_value
        respuesta.iter_content.side_effect = [[documentos[0]], [documentos[1]]]
        with patch.object(worker, "catalogos", return_value=([], set())), \
                patch.object(worker.denue, "registrar_corte", return_value=(10, 1)), \
                patch.object(worker, "entrenar_y_publicar") as publicar:
            with self.assertRaisesRegex(RuntimeError, "cambió durante la captura"):
                worker.actualizar(self.con, self.sesion, self.resultado)
        publicar.assert_not_called()

    def test_error_en_entrenamiento_detallado_no_publica(self):
        with patch.object(worker.denue, "preparar_indicadores"), \
                patch.object(worker.general, "cargar_y_validar", return_value=([], [], [], "DENUE_2026-05")), \
                patch.object(worker.general, "evaluar", return_value=(2, 0.5, None, [])), \
                patch.object(worker.general, "guardar") as guardar, \
                patch.object(worker.detalle, "cargar", return_value=(1, 0, [], [], [])), \
                patch.object(worker.detalle, "evaluar", side_effect=ValueError("entrenamiento")):
            with self.assertRaisesRegex(ValueError, "entrenamiento"):
                worker.entrenar_y_publicar(self.con, 10, "2026-05", 217)
        self.assertEqual(guardar.call_args.kwargs, {"conn": self.con, "estado_requerido": "procesando"})
        self.cur.execute.assert_not_called()
        self.assertIs(self.con.transaction.return_value.__exit__.call_args.args[0], ValueError)

    def test_error_s3_registra_el_corte_y_no_entrena(self):
        self.respuesta_inegi("DENUE 05/2026")
        self.s3.put_object.side_effect = OSError("S3 no disponible")
        with patch.object(worker.general, "conexion") as conexion, \
                patch.object(worker.denue, "sesion_http") as sesion, \
                patch.object(worker.denue, "marcar_error") as marcar, \
                patch.object(worker, "entrenar_y_publicar") as publicar:
            conexion.return_value.__enter__.return_value = self.con
            sesion.return_value.__enter__.return_value = self.sesion
            resultado = worker.comprobar()
        self.assertEqual(resultado["estado"], "error")
        self.assertEqual(resultado["registros"], 0)
        self.assertIn("duracion_segundos", resultado)
        marcar.assert_called_once_with(self.con, 10, "OSError: S3 no disponible", solo_procesando=True)
        publicar.assert_not_called()

    def test_visitas_agrupan_la_solicitud_y_respetan_el_intervalo(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as carpeta, patch.dict(os.environ, {
            "DENUE_DIRECTORIO_ESTADO": carpeta, "DENUE_INTERVALO_SEGUNDOS": "120",
        }):
            pendiente = Path(carpeta) / "pendiente"
            denue_solicitud.solicitar()
            self.assertTrue(pendiente.is_file())
            anterior = pendiente.stat().st_mtime
            denue_solicitud.solicitar()
            self.assertEqual(pendiente.stat().st_mtime, anterior)
            pendiente.unlink()
            (Path(carpeta) / "ultima-comprobacion").touch()
            denue_solicitud.solicitar()
            self.assertFalse(pendiente.exists())


if __name__ == "__main__":
    unittest.main()
