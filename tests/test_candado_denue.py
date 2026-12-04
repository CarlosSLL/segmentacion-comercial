"""Comprueba el flock real con procesos aislados en Linux."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "linux", "requiere flock entre procesos Linux")
class CandadoDenueTest(unittest.TestCase):
    def test_excluye_otro_proceso_y_libera_el_candado_al_salir(self):
        titular = """
import sys
from pathlib import Path
from denue_bloqueo import bloqueo_importacion

with bloqueo_importacion():
    Path(sys.argv[1]).touch()
    sys.stdin.read()
"""
        competidor = """
from denue_bloqueo import ImportacionOcupada, bloqueo_importacion

try:
    with bloqueo_importacion():
        print("libre")
except ImportacionOcupada:
    print("ocupado")
"""
        with tempfile.TemporaryDirectory() as carpeta:
            entorno = dict(os.environ, DENUE_DIRECTORIO_ESTADO=carpeta)
            listo = Path(carpeta) / "listo"
            with subprocess.Popen(
                [sys.executable, "-B", "-c", titular, str(listo)],
                cwd=RAIZ, env=entorno, stdin=subprocess.PIPE,
            ) as proceso:
                try:
                    limite = time.monotonic() + 10
                    while not listo.exists() and proceso.poll() is None and time.monotonic() < limite:
                        time.sleep(0.02)
                    self.assertTrue(listo.exists(), "El titular no adquirió el candado")
                    ocupado = subprocess.check_output(
                        [sys.executable, "-B", "-c", competidor],
                        cwd=RAIZ, env=entorno, text=True, timeout=10,
                    )
                    self.assertEqual(ocupado.strip(), "ocupado")
                finally:
                    proceso.stdin.close()
                    try:
                        proceso.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proceso.kill()
                        proceso.wait()
                self.assertEqual(proceso.returncode, 0)
            libre = subprocess.check_output(
                [sys.executable, "-B", "-c", competidor],
                cwd=RAIZ, env=entorno, text=True, timeout=10,
            )
            self.assertEqual(libre.strip(), "libre")
            self.assertTrue((Path(carpeta) / "worker.lock").is_file())
