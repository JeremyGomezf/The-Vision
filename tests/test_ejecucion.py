import _thread
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

from apoyo import ConCarpeta
from vision import config, ejecucion


class Correr(ConCarpeta):
    def correr(self, codigo, entrada=""):
        return ejecucion.correr(self.archivo(codigo), entrada)

    def test_recibe_datos_y_devuelve_lo_que_muestra(self):
        resultado = self.correr("print('Hola', input('¿Nombre? '), '🚀')", "Ana\n")
        self.assertEqual((resultado.salida, resultado.fallo), ("¿Nombre? Hola Ana 🚀\n", ""))

    def test_se_ve_la_pregunta_antes_de_responder(self):
        """El caso que parecía congelado: un programa que pide el nombre."""
        ruta = self.archivo("nombre = input('¿Nombre? ')\nprint('Hola', nombre)")
        lanzador = (
            "import sys; from pathlib import Path; from vision import config, ejecucion; "
            "config.TRABAJO = Path(sys.argv[1]).parent; ejecucion.correr(Path(sys.argv[1]))"
        )
        proceso = subprocess.Popen(
            [sys.executable, "-c", lanzador, str(ruta)], cwd=config.RAIZ,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, "PYTHONUTF8": "1"},
        )
        reloj = threading.Timer(20, proceso.kill)
        reloj.start()
        try:
            visto = b""
            while not visto.endswith(b"? "):  # todavía no se ha escrito ninguna respuesta
                letra = proceso.stdout.read(1)
                self.assertTrue(letra, "terminó sin mostrar la pregunta")
                visto += letra
            resto, _ = proceso.communicate("Ana\n".encode())
        finally:
            reloj.cancel()
        self.assertIn("Hola Ana", resto.decode())

    def test_los_archivos_que_crea_quedan_en_utf8(self):
        self.correr("open('a.txt', 'w').write('ñ🚀')")
        self.assertEqual((self.carpeta / "a.txt").read_text(encoding="utf-8"), "ñ🚀")

    def test_el_error_llega_completo(self):
        resultado = self.correr("print('antes')\n1 / 0")
        self.assertIn("código 1", resultado.fallo)
        self.assertTrue(resultado.salida.startswith("antes\n"))
        self.assertIn("ZeroDivisionError", resultado.salida)

    def test_corta_lo_que_no_termina(self):
        with patch.object(ejecucion, "LIMITE_DE_PRUEBA", 1):
            self.assertIn("no terminó en 1 segundos", self.correr("while True: pass").fallo)

    def test_corta_lo_que_imprime_sin_parar(self):
        resultado = self.correr("while True: print('x' * 1000)")
        self.assertIn("sin parar", resultado.fallo)
        self.assertLess(len(resultado.salida), 2 * ejecucion.LIMITE_CARACTERES)

    def test_ctrl_c_detiene_el_programa_y_no_a_vision(self):
        reloj = threading.Timer(0.5, _thread.interrupt_main)
        reloj.start()
        inicio = time.monotonic()
        resultado = self.correr("import time; time.sleep(30)")
        self.assertTrue(resultado.cancelada)
        self.assertLess(time.monotonic() - inicio, 10)

    def test_no_recibe_las_claves_del_entorno(self):
        with patch.dict(os.environ, {"MI_API_KEY": "secreto"}):
            resultado = self.correr("import os; print(sorted(os.environ))")
        self.assertNotIn("MI_API_KEY", resultado.salida)
        self.assertEqual(resultado.fallo, "")

    @unittest.skipUnless(os.name == "nt", "solo en Windows se cierran también los programas hijos")
    def test_al_cortarlo_cierra_lo_que_haya_abierto(self):
        hijo = "import time; from pathlib import Path; time.sleep(4); Path('sigue_vivo.txt').touch()"
        with patch.object(ejecucion, "LIMITE_DE_PRUEBA", 1):
            self.correr(f"import subprocess, sys; subprocess.run([sys.executable, '-c', {hijo!r}])")
        time.sleep(4)
        self.assertFalse((self.carpeta / "sigue_vivo.txt").exists())


class Riesgos(unittest.TestCase):
    def test_avisa(self):
        casos = {
            "from os import remove as r\nr('x')": "borra",
            "import os as o\no.remove('x')": "borra",
            "from pathlib import Path\nPath('x').unlink()": "borra",
            "import shutil\nshutil.rmtree('x')": "borra",
            "from os import *\nremove('x')": "borra",
            "open('a.txt', 'w')": "crea",
            "open('a.txt', mode='a+')": "crea",
            "from pathlib import Path\nPath('a').open('w')": "crea",
            "open('C:/Users/x')": "rutas fuera",
            r"open('..\\x')": "rutas fuera",
            "from urllib import request": "internet",
            "import http.client": "internet",
            "import subprocess": "otros programas",
            "import os\nos.environ['A']": "variables",
            "eval('1')": "no se ve",
        }
        for codigo, esperado in casos.items():
            with self.subTest(codigo=codigo):
                self.assertIn(esperado, ", ".join(ejecucion.riesgos(codigo)))

    def test_no_alarma_con_lo_normal(self):
        for codigo in (
            "print(input('¿Nombre? '))",
            "numeros = [1]\nnumeros.remove(1)\n'a'.replace('a', 'b')",
            "import re\nre.compile('x')",
            "mouse = keyboard = requests = 1\nprint(mouse)",
            "print(open('datos.txt').read(), open('w'))",
            "import urllib.parse\nurllib.parse.quote('a')",
            "print('~~~ menú ~~~', '/salir', 'a/b')",
            "print(",
        ):
            with self.subTest(codigo=codigo):
                self.assertEqual(ejecucion.riesgos(codigo), [])


if __name__ == "__main__":
    unittest.main()
