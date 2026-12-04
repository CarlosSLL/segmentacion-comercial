"""Pruebas ASGI del asistente y compatibilidad OpenAPI. Usa agregados ficticios y sustituye el cliente Gemini para no consumir cuota."""

import asyncio
import json
import os
import unittest
from unittest.mock import Mock, patch

import httpx
import httpx2
from fastapi import FastAPI, HTTPException
from google import genai
from google.genai import errors

import api_puebla_v2 as api
import asistente_ia as ia
from asistente_datos import Contexto, recuperar


CORTE = {"id": 4, "periodo": "captura_api_20261130"}


def perfil(clave, corte, limite):
    """Devuelve un perfil sintético con proporción distinta para cada municipio de prueba."""
    nombre = "Puebla" if clave == "21114" else "Cholula"
    proporcion = 10.0 if clave == "21114" else 15.0
    return {
        "corte": CORTE, "municipio": {"clave": clave, "nombre": nombre},
        "total_establecimientos": 200, "actividades": [
            {"codigo_scian": "461110", "descripcion": "Abarrotes", "cantidad": int(proporcion * 2),
             "porcentaje": proporcion},
        ],
    }


def pedir(app, ruta, **argumentos):
    """Ejecuta un POST al asistente en memoria usando el transporte ASGI de httpx."""
    async def peticion():
        """Ejecuta una solicitud ASGI en memoria contra el endpoint de prueba."""
        transporte = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transporte, base_url="http://test") as cliente:
            return await cliente.post(f"/api/v1/ia/{ruta}", **argumentos)
    return asyncio.run(peticion())


class DatosTest(unittest.TestCase):
    """Agrupa las comprobaciones automatizadas de este módulo."""
    def setUp(self):
        """Prepara datos y dependencias simuladas para aislar cada caso."""
        self.perfil = Mock(side_effect=perfil)
        self.comparar = Mock(return_value={"corte": CORTE, "municipios": [
            {"clave": "21114", "municipio": "Puebla", "cantidad": 20, "porcentaje": 2.0},
            {"clave": "21119", "municipio": "Cholula", "cantidad": 10, "porcentaje": 5.0},
        ]})
        self.segmentacion = Mock(return_value={
            "corte": CORTE, "total_municipios": 5,
            "grupos": [
                {"grupo": 0, "cantidad_municipios": 3, "sectores": [
                    {"nombre": "Comercio", "porcentaje_promedio": 30.0}],
                 "subgrupos": [{"subgrupo": 2, "cantidad_municipios": 2, "sectores": [
                     {"nombre": "Comercio", "porcentaje_promedio": 35.0}]}]},
                {"grupo": 1, "cantidad_municipios": 2, "sectores": [
                    {"nombre": "Servicios", "porcentaje_promedio": 40.0}], "subgrupos": []},
            ],
        })
        self.estado = Mock(return_value={"461110": 8.0})

    def contexto(self, **filtros):
        """Genera evidencia usando lectores simulados y filtros de prueba."""
        return recuperar(ia.Consulta(**filtros), perfil=self.perfil, comparar_giros=self.comparar,
                        similares=Mock(), segmentacion=self.segmentacion, participaciones_estatales=self.estado)

    def test_perfil_y_referencia_estatal(self):
        """Verifica perfil y referencia estatal."""
        datos = self.contexto(tipo="perfil", municipio="21114", limite=10)
        self.perfil.assert_called_once_with("21114", None, 6)
        self.estado.assert_called_once_with(4, ["461110"])
        brecha = next(dato for dato in datos.datos if "frente a Puebla" in dato.indicador)
        salida = ia.presentar(ia.Plan(suficiente=True, evidencia=[brecha.id], acciones=["demanda"]), datos)
        self.assertEqual(salida.corte_id, 4)
        self.assertEqual(salida.periodo, CORTE["periodo"])
        self.assertEqual(salida.datos_utilizados[0].valor, 2.0)
        self.assertIn("+2 puntos porcentuales", salida.hallazgos[0])
        self.assertIn("rentabilidad", salida.limitaciones[0])

    def test_comparacion_fija_el_corte_del_primer_municipio(self):
        """Comprueba que la comparación usa el corte resuelto para ambos municipios."""
        datos = self.contexto(tipo="comparacion", municipio="21114", municipio_comparar="21119")
        self.perfil.assert_called_with("21119", 4, 6)
        self.assertEqual(datos.datos[-1].valor, -5.0)
        self.assertIn("Puebla menos Cholula", datos.datos[-1].observacion)

    def test_nichos_y_competencia_usan_la_misma_consulta_controlada(self):
        """Verifica nichos y competencia usan la misma consulta controlada."""
        for tipo in ("nichos", "competencia"):
            datos = self.contexto(tipo=tipo, giros=["461110", "461110"], orden="porcentaje", corte_id=4)
            self.comparar.assert_called_with("461110", 4, "porcentaje")
            self.assertEqual(datos.datos[1].valor, 30)
            self.assertTrue(any(d.valor == 5.0 and "Cholula" in d.indicador for d in datos.datos))

    def test_kmeans_respeta_un_subgrupo_y_contrasta_con_otro_grupo(self):
        """Verifica kmeans respeta un subgrupo y contrasta con otro grupo."""
        datos = self.contexto(tipo="kmeans", corte_id=4, grupo=0, subgrupo=2)
        self.segmentacion.assert_called_once_with(4)
        self.assertTrue(any(d.valor == 35.0 and "Subgrupo 0.2" in d.indicador for d in datos.datos))
        self.assertTrue(any(d.valor == 40.0 and "Grupo 1" in d.indicador for d in datos.datos))
        with self.assertRaises(HTTPException) as error:
            self.contexto(tipo="kmeans", grupo=0, subgrupo=73)
        self.assertEqual(error.exception.status_code, 404)

    def test_consulta_estatal_parametriza_el_corte_y_codigos(self):
        """Verifica consulta estatal parametriza el corte y codigos."""
        with patch.object(api, "db") as db:
            cur = db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cur.fetchall.return_value = [{"codigo_scian": "461110", "porcentaje": 8.0}]
            self.assertEqual(api.participaciones_estatales(4, ["461110"]), {"461110": 8.0})
        self.assertEqual(cur.execute.call_args.args[1], (4, 4, ["461110"]))


class EndpointsTest(unittest.TestCase):
    """Agrupa las comprobaciones automatizadas de este módulo."""
    def setUp(self):
        """Prepara datos y dependencias simuladas para aislar cada caso."""
        self.app = FastAPI()
        self.contexto = Contexto(CORTE["id"], CORTE["periodo"])
        self.contexto.agregar("Unidades registradas", 20, "Se registraron 20 unidades.")
        self.recuperar = Mock(return_value=self.contexto)
        self.app.include_router(ia.crear_router(self.recuperar))
        self.payload = {"tipo": "perfil", "municipio": "21114", "corte_id": 4}
        env = patch.dict(os.environ, {"GEMINI_API_KEY": "clave-de-prueba", "GEMINI_MODEL": "modelo-prueba",
                                     "IA_MAX_LLAMADAS_DIA": "10"})
        env.start()
        self.addCleanup(env.stop)

    def test_cache_mismo_corte_y_evidencia_actualizada(self):
        """Comprueba los aciertos de caché y la invalidación al cambiar la evidencia."""
        plan = ia.Plan(suficiente=True, evidencia=["D1"], acciones=[])
        with patch.object(ia, "seleccionar", return_value=plan) as proveedor:
            primera = pedir(self.app, "interpretar", json=self.payload)
            repetida = pedir(self.app, "interpretar", json=self.payload)
            self.contexto.corte_id = 5
            nueva = pedir(self.app, "interpretar", json={**self.payload, "corte_id": 5})
        self.assertEqual(primera.status_code, 200)
        self.assertEqual(repetida.json(), primera.json())
        self.assertEqual(nueva.json()["corte_id"], 5)
        self.assertEqual(proveedor.call_count, 2)

    def test_rechaza_ids_inventados_y_devuelve_insuficiencia_explicita(self):
        """Verifica rechaza ids inventados y devuelve insuficiencia explicita."""
        with patch.object(ia, "seleccionar", side_effect=[
            ia.Plan(suficiente=True, evidencia=["D99"], acciones=[]),
            ia.Plan(suficiente=False, evidencia=[], acciones=[]),
        ]):
            inventada = pedir(self.app, "interpretar", json=self.payload)
            insuficiente = pedir(self.app, "preguntar", json={**self.payload, "pregunta": "¿Cuánto venderé?"})
        self.assertEqual(inventada.status_code, 502)
        self.assertEqual(insuficiente.status_code, 200)
        self.assertIn("insuficientes", insuficiente.json()["resumen"])
        self.assertEqual(insuficiente.json()["datos_utilizados"], [])

    def test_no_devuelve_input_sensible_o_cuerpos_excesivos(self):
        """Verifica no devuelve input sensible o cuerpos excesivos."""
        secretos = ["sk-123456789011", "AIza-ejemplo-secreto", "privado@ejemplo.test", "clave-de-prueba"]
        with patch.object(ia, "seleccionar") as proveedor:
            for secreto in secretos:
                respuesta = pedir(self.app, "preguntar", json={**self.payload, "pregunta": secreto})
                self.assertEqual(respuesta.status_code, 422)
                self.assertNotIn(secreto, respuesta.text)
            exceso = pedir(self.app, "preguntar", content=b"a" * 4097,
                           headers={"Content-Type": "application/json"})
        self.assertEqual(exceso.status_code, 413)
        proveedor.assert_not_called()
        self.recuperar.assert_not_called()

    def test_fastapi_integrado_conecta_el_corte_y_no_cachea_preguntas(self):
        """Verifica fastapi integrado conecta el corte y no cachea preguntas."""
        pregunta = {**self.payload, "pregunta": "¿Qué actividad tiene mayor presencia?"}
        with (
            patch.object(api, "perfil", side_effect=perfil) as recuperar_perfil,
            patch.object(api, "participaciones_estatales", return_value={"461110": 8.0}),
            patch.object(ia, "seleccionar", return_value=ia.Plan(
                suficiente=True, evidencia=["D2"], acciones=["visitar"],
            )) as proveedor,
        ):
            respuestas = [pedir(api.app, "preguntar", json=pregunta) for _ in range(2)]
        self.assertTrue(all(r.status_code == 200 for r in respuestas))
        self.assertEqual(respuestas[0].json()["datos_utilizados"][0]["valor"], 20)
        self.assertEqual(proveedor.call_count, 2)
        recuperar_perfil.assert_called_with("21114", 4, 6)

    def test_no_configurado_y_limites(self):
        """Verifica no configurado y limites."""
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertEqual(pedir(self.app, "interpretar", json=self.payload).status_code, 503)
        with patch.dict(os.environ, {"IA_MAX_LLAMADAS_DIA": "1"}), patch.object(
            ia, "seleccionar", return_value=ia.Plan(suficiente=True, evidencia=["D1"], acciones=[]),
        ) as proveedor:
            self.assertEqual(pedir(self.app, "interpretar", json=self.payload).status_code, 200)
            self.assertEqual(pedir(self.app, "interpretar", json=self.payload).status_code, 200)
            for _ in range(4):
                respuesta = pedir(self.app, "preguntar", json={**self.payload, "pregunta": "¿Qué actividad predomina?"})
                self.assertEqual(respuesta.status_code, 429)
                self.assertIn("diario", respuesta.json()["detail"])
            respuesta = pedir(self.app, "interpretar", json=self.payload)
            self.assertIn("Retry-After", respuesta.headers)
            self.assertEqual(respuesta.status_code, 429)
            proveedor.assert_called_once()

    def test_proveedor_usa_gemini_y_nunca_reenvia_sus_errores(self):
        """Verifica proveedor usa gemini y nunca reenvia sus errores."""
        fallos = [
            (errors.ClientError(429, {"error": {"message": "clave-de-prueba"}}), 429),
            (httpx2.ConnectError("clave-de-prueba"), 503),
            (errors.ClientError(400, {"error": {"message": "clave-de-prueba"}}), 503),
            (httpx2.ReadTimeout("clave-de-prueba"), 504),
        ]
        with patch.object(genai, "Client") as sdk:
            generar = sdk.return_value.__enter__.return_value.models.generate_content
            generar.return_value.text = '{"suficiente":true,"evidencia":["D1"],"acciones":[]}'
            respuesta = pedir(self.app, "interpretar", json=self.payload)
            self.assertEqual(respuesta.status_code, 200)
            self.assertNotIn("clave-de-prueba", respuesta.text)
            opciones = sdk.call_args.kwargs
            self.assertEqual(opciones["api_key"], "clave-de-prueba")
            self.assertFalse(opciones["vertexai"])
            self.assertEqual(opciones["http_options"].timeout, 20000)
            self.assertEqual(opciones["http_options"].retry_options.attempts, 1)
            args = generar.call_args.kwargs
            self.assertEqual(args["model"], "modelo-prueba")
            self.assertEqual(args["config"].response_mime_type, "application/json")
            self.assertEqual(args["config"].max_output_tokens, 1024)
            self.assertEqual(args["config"].response_json_schema, ia.Plan.model_json_schema())
            self.assertNotIn("clave-de-prueba", args["contents"])
            self.assertEqual(json.loads(args["contents"])["corte_id"], 4)
            generar.return_value.text = '{"suficiente":true,"evidencia":["D1"],"acciones":[],"inventado":1}'
            self.assertEqual(pedir(self.app, "preguntar", json={
                **self.payload, "pregunta": "¿Qué actividad predomina?",
            }).status_code, 502)
            for error, codigo in fallos:
                generar.side_effect = error
                respuesta = pedir(self.app, "preguntar", json={**self.payload, "pregunta": "¿Qué actividad predomina?"})
                self.assertEqual(respuesta.status_code, codigo)
                self.assertNotIn("clave-de-prueba", respuesta.text)

    def test_openapi_anterior_se_conserva(self):
        """Verifica openapi anterior se conserva."""
        consultas = {
            "estado": [], "cortes": [], "municipios": [],
            "municipios/{clave}/perfil": ["clave", "corte_id", "limite"],
            "municipios/{clave}/especializaciones": ["clave", "corte_id"],
            "municipios/{clave}/ubicaciones": ["clave", "corte_id", "limite"],
            "nichos": ["giros", "corte_id", "orden"], "competencia": ["giros", "corte_id", "orden"],
            "municipios/{clave}/similares": ["clave", "giro", "corte_id", "nivel"],
            "historico": ["municipio", "giro"], "actividades": ["buscar", "corte_id", "sector", "limite"],
            "segmentacion": ["corte_id"], "sectores": ["corte_id"],
        }
        actuales = api.app.openapi()["paths"]
        for ruta, parametros in consultas.items():
            operacion = actuales[f"/api/v1/{ruta}"]["get"]
            self.assertEqual([p["name"] for p in operacion.get("parameters", [])], parametros, ruta)
        self.assertEqual(set(actuales) - {f"/api/v1/{ruta}" for ruta in consultas},
                         {"/api/v1/ia/interpretar", "/api/v1/ia/preguntar"})


if __name__ == "__main__":
    unittest.main()
