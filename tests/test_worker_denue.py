"""Pruebas del worker y su señal FastAPI con servicios simulados. Evalúa recuperación, publicación, expiración de credenciales y orden ASGI sin importar datos reales."""

import asyncio
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg
import requests
from botocore.exceptions import ClientError, EndpointConnectionError
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import denue_solicitud
import denue_bloqueo
import worker_denue as worker
import api_puebla_v2 as api


def portada(texto):
    """Construye un PDF sintético para que la prueba verifique el reconocimiento de ediciones."""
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
    """Agrupa las comprobaciones automatizadas de este módulo."""
    def setUp(self):
        """Prepara datos y dependencias simuladas para aislar cada caso."""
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
        """Prepara una respuesta HTTP simulada con una portada y devuelve el documento de prueba."""
        documento = portada(titulo)
        respuesta = self.sesion.get.return_value.__enter__.return_value
        respuesta.iter_content.side_effect = lambda *_: iter([documento])
        return documento

    def test_sin_novedad_consulta_solo_el_documento(self):
        """Comprueba que una edición conocida solo provoca la lectura de metadatos."""
        self.respuesta_inegi("DENUE 05/2025 DOCUMENTO METODOLOGICO")
        with patch.object(worker, "extraer_municipio") as extraer:
            self.assertEqual(worker.actualizar(self.con, self.sesion, self.resultado), "sin_novedad")
        extraer.assert_not_called()
        worker.boto3.client.assert_not_called()
        self.sesion.get.assert_called_once()
        self.assertNotIn("corte_id", self.resultado)

    def test_edicion_anterior_a_referencia_configurada_no_importa(self):
        """Verifica edicion anterior a referencia configurada no importa."""
        self.respuesta_inegi("DENUE 05/2026")
        with patch.dict(os.environ, {"DENUE_EDICION_BASE": "2026-11"}), patch.object(worker, "extraer_municipio") as extraer:
            self.assertEqual(worker.actualizar(self.con, self.sesion, self.resultado), "sin_novedad")
        extraer.assert_not_called()
        worker.boto3.client.assert_not_called()
        self.assertNotIn("corte_id", self.resultado)

    def test_portada_sin_edicion_falla_sin_descargar_establecimientos(self):
        """Verifica portada sin edicion falla sin descargar establecimientos."""
        self.respuesta_inegi("DOCUMENTO METODOLOGICO 2026")
        with self.assertRaisesRegex(ValueError, "inequívoca"):
            worker.actualizar(self.con, self.sesion, self.resultado)
        worker.boto3.client.assert_not_called()

    def test_simulacion_de_actualizacion_217_municipios(self):
        """Verifica simulacion de actualizacion 217 municipios."""
        documento = self.respuesta_inegi("DENUE 05/2026 DOCUMENTO METODOLOGICO")
        def municipio(_sesion, clave, _clases):
            """Proporciona una operación simulada con datos de prueba controlados."""
            return [(clave, "Muestra", clave, "461110", "Abarrotes")], [], [{"Id": clave}]

        with (
            patch.object(worker, "extraer_municipio", side_effect=municipio) as extraer,
            patch.object(worker, "entrenar_y_publicar") as publicar,
            patch.object(worker.denue, "guardar_json", wraps=worker.denue.guardar_json) as escritor,
        ):
            self.assertEqual(worker.actualizar(self.con, self.sesion, self.resultado), "publicado")
        self.assertEqual(self.resultado["edicion_referencia"], "2026-05")
        self.assertEqual(self.resultado["corte_id"], 10)
        self.assertEqual(self.resultado["registros"], 217)
        fecha = self.resultado["captura_iniciada_utc"][:10].replace("-", "")
        prefijo = f"raw/denue/ediciones/2026-05/capturas/{fecha}/rev-1"
        self.assertEqual([llamada.args[1] for llamada in extraer.call_args_list], self.municipios)
        self.assertEqual(escritor.call_count, 435)
        self.assertEqual(escritor.call_args_list[0].args, (self.s3, prefijo, "21001/cuantificar", []))
        self.assertEqual(escritor.call_args.args[:3], (self.s3, prefijo, "captura"))
        self.assertEqual(self.s3.put_object.call_count, 436)
        self.s3.put_object.assert_any_call(
            Bucket="bucket-simulado", Key=f"{prefijo}/metodologia.pdf",
            Body=documento, ContentType="application/pdf",
        )
        manifiesto = self.s3.put_object.call_args.kwargs
        self.assertEqual(manifiesto["Key"], f"{prefijo}/captura.json.gz")
        datos = json.loads(gzip.decompress(manifiesto["Body"]))
        self.assertEqual(datos["tipo"], "captura_api_vigente")
        self.assertEqual(datos["edicion_oficial_referencia"], "2026-05")
        self.assertEqual(datos["inicio_utc"], self.resultado["captura_iniciada_utc"])
        parametros_sql = [c.args[1] for c in self.cur.execute.call_args_list if len(c.args) == 2]
        self.assertIn((f"CAP_2026-05_{fecha}",), parametros_sql)
        self.assertEqual(self.cur.executemany.call_count, 434)
        publicar.assert_called_once_with(self.con, 10, "2026-05", 217)

    def test_cambio_de_edicion_impide_publicar(self):
        """Verifica cambio de edicion impide publicar."""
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
        """Verifica error en entrenamiento detallado no publica."""
        self.cur.fetchone.side_effect = [(217, 217)]
        with patch.object(worker.denue, "preparar_indicadores"), \
                patch.object(worker.general, "cargar_y_validar", return_value=([], [], [], "DENUE_2026-05")), \
                patch.object(worker.general, "evaluar", return_value=(2, 0.5, None, [])), \
                patch.object(worker.general, "guardar") as guardar, \
                patch.object(worker.detalle, "cargar", return_value=(1, 0, [], [], [])), \
                patch.object(worker.detalle, "evaluar", side_effect=ValueError("entrenamiento")):
            with self.assertRaisesRegex(ValueError, "entrenamiento"):
                worker.entrenar_y_publicar(self.con, 10, "2026-05", 217)
        self.assertEqual(guardar.call_args.kwargs, {"conn": self.con, "estado_requerido": "procesando"})
        self.cur.execute.assert_called_once()
        self.assertIs(self.con.transaction.return_value.__exit__.call_args.args[0], ValueError)

    def test_error_al_guardar_submodelo_revierte_sin_actualizar_estado(self):
        self.cur.fetchone.side_effect = [(217, 217)]
        error = psycopg.OperationalError("fallo simulado de persistencia")
        with (
            patch.object(worker.denue, "preparar_indicadores"),
            patch.object(worker.general, "cargar_y_validar", return_value=([], [], [], "CAP")),
            patch.object(worker.general, "evaluar", return_value=(2, 0.5, None, [])),
            patch.object(worker.general, "guardar") as guardar_general,
            patch.object(worker.detalle, "cargar", return_value=(1, 0, [], [], [])),
            patch.object(worker.detalle, "evaluar", return_value=((2, 0.4, None, [], True, []), 5)),
            patch.object(worker.detalle, "guardar", side_effect=error) as guardar_detalle,
        ):
            with self.assertRaises(psycopg.OperationalError):
                worker.entrenar_y_publicar(self.con, 10, "2026-05", 217)
        guardar_general.assert_called_once()
        guardar_detalle.assert_called_once()
        self.assertIs(guardar_detalle.call_args.kwargs["conn"], self.con)
        self.cur.execute.assert_called_once()
        self.assertIn("SELECT COUNT", self.cur.execute.call_args.args[0])
        self.assertIs(self.con.transaction.return_value.__exit__.call_args.args[1], error)

    def test_catalogo_rechaza_217_filas_con_un_municipio_repetido(self):
        repetidos = [*self.municipios[:-1], self.municipios[0]]
        self.cur.fetchall.side_effect = [[(clave,) for clave in repetidos], []]
        with self.assertRaisesRegex(ValueError, "217 municipios distintos"):
            worker.catalogos(self.con)

    def test_cobertura_incompleta_no_genera_indicadores_ni_modelos(self):
        """Verifica cobertura incompleta no genera indicadores ni modelos."""
        self.cur.fetchone.side_effect = [(217, 216)]
        with patch.object(worker.denue, "preparar_indicadores") as preparar:
            with self.assertRaisesRegex(ValueError, "217 municipios"):
                worker.entrenar_y_publicar(self.con, 10, "2026-05", 217)
        preparar.assert_not_called()
        self.cur.execute.assert_called_once()

    def test_recuperacion_marca_revisiones_interrumpidas_y_referencia_publicada_se_conserva(self):
        """Verifica recuperacion marca revisiones interrumpidas y referencia publicada se conserva."""
        self.cur.fetchall.side_effect = [[(7,), (9,)]]
        worker.recuperar_interrupciones(self.con)
        consulta, parametros = self.cur.execute.call_args_list[0].args
        self.assertIn("estado='procesando'", consulta)
        self.assertIn("CAP_", consulta)
        self.assertEqual(parametros, (worker.FUENTE,))
        self.assertEqual(self.cur.execute.call_args.args[1], ([7, 9],))
        self.assertEqual(worker.ultima_edicion(self.con), "2025-05")

    def test_publica_solo_despues_de_guardar_ambos_modelos(self):
        """Verifica publica solo despues de guardar ambos modelos."""
        pasos = []
        self.cur.fetchone.side_effect = [(217, 217)]
        self.cur.rowcount = 1
        self.cur.execute.side_effect = lambda consulta, *_: pasos.append(
            "publicar" if "estado='publicado'" in consulta else "sql"
        )
        with (
            patch.object(worker.denue, "preparar_indicadores"),
            patch.object(worker.general, "cargar_y_validar", return_value=([], [], [], "CAP")),
            patch.object(worker.general, "evaluar", return_value=(2, 0.5, None, [])),
            patch.object(worker.general, "guardar", side_effect=lambda *_a, **_kw: pasos.append("general")),
            patch.object(worker.detalle, "cargar", return_value=(1, 0, [], [], [])),
            patch.object(worker.detalle, "evaluar", return_value=((2, 0.4, None, [], True, []), 5)),
            patch.object(worker.detalle, "guardar", side_effect=lambda *_a, **_kw: pasos.append("detallado")),
        ):
            worker.entrenar_y_publicar(self.con, 10, "2026-05", 217)
        self.assertEqual(pasos, ["sql", "general", "detallado", "publicar", "sql"])
        self.assertIsNone(self.con.transaction.return_value.__exit__.call_args.args[0])

    def test_error_s3_registra_el_corte_y_no_entrena(self):
        """Verifica error s3 registra el corte y no entrena."""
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

    def test_token_aws_expirado_antes_y_durante_la_captura(self):
        """Verifica token aws expirado antes y durante la captura."""
        self.respuesta_inegi("DENUE 05/2026")
        expirado = ClientError({"Error": {"Code": "ExpiredToken", "Message": "token-secreto"}}, "ListObjectsV2")
        with (
            patch.object(worker.general, "conexion") as conexion,
            patch.object(worker.denue, "sesion_http") as sesion,
            patch.object(worker.denue, "marcar_error") as marcar,
            patch.object(worker, "entrenar_y_publicar") as publicar,
        ):
            conexion.return_value.__enter__.return_value = self.con
            sesion.return_value.__enter__.return_value = self.sesion
            self.s3.list_objects_v2.side_effect = expirado
            previo = worker.comprobar()
            self.assertEqual(previo["tipo_error"], "aws_credenciales")
            self.assertNotIn("corte_id", previo)
            self.s3.put_object.assert_not_called()
            marcar.assert_not_called()
            self.cur.fetchall.side_effect = [[], [(clave,) for clave in self.municipios], [("461110",)]]
            self.cur.fetchone.side_effect = [("2025-05",), ("tablas", "tablas"), None, (0,), (10,)]
            self.s3.list_objects_v2.side_effect = None
            self.s3.put_object.side_effect = [None, None, None, expirado]
            def municipio(_sesion, clave, _clases):
                """Proporciona una operación simulada con datos de prueba controlados."""
                return [(clave, "Muestra", clave, "461110", "Abarrotes")], [], [{"Id": clave}]
            with patch.object(worker, "extraer_municipio", side_effect=municipio):
                durante = worker.comprobar()
        self.assertEqual(durante["tipo_error"], "aws_credenciales")
        self.assertEqual(durante["registros"], 1)
        self.assertNotIn("token-secreto", durante["error"])
        marcar.assert_called_once_with(self.con, 10, durante["error"], solo_procesando=True)
        publicar.assert_not_called()

    def test_verificar_consulta_en_solo_lectura(self):
        """Comprueba que la verificación no descarga establecimientos ni escribe objetos."""
        self.respuesta_inegi("DENUE 05/2026")
        self.cur.fetchall.side_effect = [[(clave,) for clave in self.municipios], [("461110",)]]
        with (
            patch.object(worker.general, "conexion") as conexion,
            patch.object(worker.denue, "sesion_http") as sesion,
            patch.object(worker, "extraer_municipio") as extraer,
            patch.object(worker, "entrenar_y_publicar") as publicar,
        ):
            conexion.return_value.__enter__.return_value = self.con
            sesion.return_value.__enter__.return_value = self.sesion
            resultado = worker.verificar()
        self.assertTrue(self.con.read_only)
        self.assertTrue(resultado["hay_edicion_posterior"])
        self.assertTrue(all(c.args[0].lstrip().startswith("SELECT") for c in self.cur.execute.call_args_list))
        self.s3.list_objects_v2.assert_called_once()
        self.cur.executemany.assert_not_called()
        self.s3.put_object.assert_not_called()
        extraer.assert_not_called()
        publicar.assert_not_called()

    def test_backoff_persistente_y_ultimo_error_independiente_del_exito(self):
        """Comprueba las esperas persistidas y la separación entre último error y último éxito."""
        fallas = [requests.Timeout(), EndpointConnectionError(endpoint_url="https://s3.invalid"),
                  psycopg.OperationalError("conexión interrumpida"), psycopg.OperationalError("sin conexión")]
        tipos = ["inegi_transitorio", "s3_transitorio", "postgres_transitorio", "postgres_transitorio"]
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as carpeta, patch.dict(os.environ, {
            "DENUE_DIRECTORIO_ESTADO": carpeta, "DENUE_INTERVALO_SEGUNDOS": "7200",
        }):
            ruta = Path(carpeta)
            exitoso = {"estado": "sin_novedad", "fecha": "previa"}
            estado = {"ultima_comprobacion_exitosa": exitoso}
            for error, tipo, espera in zip(fallas, tipos, (900, 1800, 3600, 7200)):
                fallo = {"estado": "error", "tipo_error": worker.clasificar_error(error)}
                self.assertEqual(fallo["tipo_error"], tipo)
                worker.programar_resultado(estado, fallo, 100)
                denue_solicitud.guardar_estado(ruta, estado)
                estado = denue_solicitud.leer_estado(ruta)
                self.assertEqual(estado["ultima_comprobacion_exitosa"], exitoso)
                self.assertEqual(estado["ultimo_error"], fallo)
                self.assertFalse(denue_solicitud.toca_comprobar(ruta, 100 + espera - 1))
                self.assertTrue(denue_solicitud.toca_comprobar(ruta, 100 + espera))
            vencido = {"estado": "error", "tipo_error": "aws_credenciales"}
            worker.programar_resultado(estado, vencido, 100)
            self.assertEqual(estado["proxima_comprobacion"], 7300)
            worker.programar_resultado(estado, {"estado": "publicado", "fecha": "nueva"}, 200)
            self.assertEqual(estado["ultimo_error"], vencido)
            self.assertEqual(estado["ultima_comprobacion_exitosa"]["fecha"], "nueva")

    def test_error_inegi_clasifica_sin_exponer_la_url_con_token(self):
        """Verifica error inegi clasifica sin exponer la url con token."""
        self.sesion.get.side_effect = requests.Timeout("https://inegi.invalid/simulado")
        with self.assertRaises(worker.denue.ErrorConsultaDenue) as cm:
            worker.denue.api(self.sesion, "Cuantificar")
        self.assertEqual(worker.clasificar_error(cm.exception), "inegi_transitorio")
        self.assertNotIn("simulado", worker.mensaje_error(cm.exception))
        self.assertTrue(cm.exception.__suppress_context__)

    def test_worker_respeta_candado_compartido_con_importador(self):
        """Verifica worker respeta candado compartido con importador."""
        fcntl = MagicMock(LOCK_EX=2, LOCK_NB=4)
        fcntl.flock.side_effect = [None, BlockingIOError()]
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as carpeta, patch.dict(os.environ, {
            "DENUE_DIRECTORIO_ESTADO": carpeta,
        }), patch.dict(sys.modules, {"fcntl": fcntl}), patch.object(worker, "comprobar") as comprobar:
            with denue_bloqueo.bloqueo_importacion():
                self.assertEqual(worker.ejecutar_programado(), 0)
            comprobar.assert_not_called()
            self.assertTrue((Path(carpeta) / "worker.lock").exists())

    def test_fallo_de_conexion_postgres_reprograma_sin_esperar_en_el_proceso(self):
        """Verifica fallo de conexion postgres reprograma sin esperar en el proceso."""
        fcntl = MagicMock(LOCK_EX=2, LOCK_NB=4)
        with (
            tempfile.TemporaryDirectory(dir=Path.cwd()) as carpeta,
            patch.dict(os.environ, {"DENUE_DIRECTORIO_ESTADO": carpeta}),
            patch.dict(sys.modules, {"fcntl": fcntl}),
            patch.object(worker.general, "conexion", side_effect=psycopg.OperationalError("sin conexión")) as conexion,
            patch.object(worker.time, "time", return_value=100),
        ):
            self.assertEqual(worker.ejecutar_programado(), 1)
            estado = denue_solicitud.leer_estado(Path(carpeta))
            self.assertEqual(estado["proxima_comprobacion"], 1000)
            self.assertEqual(estado["ultimo_error"]["tipo_error"], "postgres_transitorio")
            self.assertNotIn("ultima_comprobacion_exitosa", estado)
            self.assertEqual(worker.ejecutar_programado(), 0)
            conexion.assert_called_once()

    def test_visitas_agrupan_la_solicitud_y_respetan_el_intervalo(self):
        """Verifica visitas agrupan la solicitud y respetan el intervalo."""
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


class FastAPISenalTest(unittest.TestCase):
    """Agrupa las comprobaciones automatizadas de este módulo."""
    def test_estado_crea_la_senal_real_solo_al_ejecutar_la_tarea_pendiente(self):
        with tempfile.TemporaryDirectory() as carpeta, patch.dict(os.environ, {
            "DENUE_DIRECTORIO_ESTADO": carpeta, "DENUE_INTERVALO_SEGUNDOS": "120",
        }), patch.object(api, "db") as db:
            cur = db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchone.side_effect = [{"id": 4}, {"total": 3}, {"total": 2}, {"total": 1}, None]
            tareas = api.BackgroundTasks()
            respuesta = api.estado(tareas)
            pendiente = Path(carpeta) / "pendiente"
            self.assertEqual(respuesta["corte"]["id"], 4)
            self.assertFalse(pendiente.exists())
            asyncio.run(tareas())
            self.assertTrue(pendiente.is_file())
            self.assertFalse((Path(carpeta) / "estado.json").exists())

    def test_estado_envia_el_cuerpo_antes_de_solicitar_y_otros_get_no_solicitan(self):
        """Comprueba el orden de los mensajes ASGI y que otros GET no activan la señal."""
        async def consultar(ruta, eventos):
            """Envía un GET ASGI y recoge los eventos de respuesta y de señal en orden."""
            async def recibir():
                """Simula el cuerpo HTTP vacío de la solicitud GET de prueba."""
                return {"type": "http.request", "body": b"", "more_body": False}

            async def enviar(mensaje):
                """Registra un mensaje de respuesta emitido por el servidor ASGI."""
                eventos.append(mensaje)

            await api.app({
                "type": "http", "http_version": "1.1", "scheme": "http",
                "method": "GET", "path": ruta, "raw_path": ruta.encode(),
                "root_path": "", "query_string": b"", "headers": [],
                "client": ("127.0.0.1", 1234), "server": ("localhost", 80),
            }, recibir, enviar)

        with patch.object(api, "db") as db:
            cur = db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchall.return_value = [{"clave": "21114", "nombre": "Puebla"}]
            for corte, codigo in [({"id": 4}, 200), (None, 404)]:
                cur.fetchone.side_effect = [corte, {"total": 3}, {"total": 2}, {"total": 1}, None]
                eventos = []
                with patch.object(api, "solicitar", side_effect=lambda: eventos.append({"type": "senal"})) as senal:
                    asyncio.run(consultar("/api/v1/estado", eventos))
                    self.assertEqual([e["type"] for e in eventos], ["http.response.start", "http.response.body", "senal"])
                    self.assertEqual(eventos[0]["status"], codigo)
                    senal.assert_called_once_with()
                    if codigo == 200:
                        self.assertEqual(json.loads(eventos[1]["body"])["establecimientos"], 3)
                    asyncio.run(consultar("/api/v1/municipios", []))
                    senal.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
