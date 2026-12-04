"""Prueba la carga de configuración en una copia sin archivos ni secretos reales."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


class ConfiguracionDenueTest(unittest.TestCase):
    def test_importador_resuelve_dotenv_desde_su_archivo_y_sobrescribe_entorno(self):
        with tempfile.TemporaryDirectory() as carpeta:
            raiz = Path(carpeta) / "repo"
            externa = Path(carpeta) / "otro-directorio"
            raiz.mkdir()
            externa.mkdir()
            for nombre in (
                "importar_denue.py", "denue_bloqueo.py", "denue/__init__.py",
                "denue/persistencia/__init__.py", "denue/persistencia/s3.py",
            ):
                destino = raiz / nombre
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(RAIZ / nombre, destino)
            (raiz / ".env").write_text("DENUE_TOKEN=token-raiz\nS3_BUCKET=bucket-raiz\n", encoding="utf-8")
            (externa / ".env").write_text("DENUE_TOKEN=token-externo\n", encoding="utf-8")
            entorno = {
                clave: valor for clave, valor in os.environ.items()
                if clave.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}
            }
            entorno.update(DENUE_TOKEN="token-proceso", S3_BUCKET="bucket-proceso",
                           DENUE_DIRECTORIO_ESTADO="estado-relativo")
            codigo = """
import json
import sys
sys.path.insert(0, sys.argv[1])
import importar_denue
from denue_bloqueo import directorio_estado
print(json.dumps([importar_denue.TOKEN, importar_denue.BUCKET, str(directorio_estado().resolve())]))
"""
            lanzador = raiz / "comprobar_config.py"
            lanzador.write_text(codigo, encoding="utf-8")
            for cwd in (raiz, externa):
                with self.subTest(cwd=cwd.name):
                    resultado = subprocess.check_output(
                        [sys.executable, "-IB", str(lanzador), str(raiz)],
                        cwd=cwd, env=entorno, text=True, timeout=20,
                    )
                    self.assertEqual(json.loads(resultado), [
                        "token-raiz", "bucket-raiz", str((cwd / "estado-relativo").resolve()),
                    ])


            interactivo = subprocess.check_output(
                [sys.executable, "-IB", "-c", codigo, str(raiz)],
                cwd=externa, env=entorno, text=True, timeout=20,
            )
            self.assertEqual(json.loads(interactivo), [
                "token-externo", "bucket-proceso", str((externa / "estado-relativo").resolve()),
            ])
