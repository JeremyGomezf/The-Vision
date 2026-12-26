import _thread
import contextlib
import io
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
        return ejecucion.correr(self.archivo(codigo), entrada, mostrar=lambda _: None)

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

    def test_un_programa_que_no_lee_no_nos_deja_esperando(self):
        inicio = time.monotonic()
        with patch.object(ejecucion, "LIMITE_DE_PRUEBA", 1):
            self.assertIn("no terminó", self.correr("import time; time.sleep(30)", "x" * 500_000).fallo)
        self.assertLess(time.monotonic() - inicio, 10)

    def test_un_juego_que_sigue_abierto_no_cuenta_como_dañado(self):
        with patch.object(ejecucion, "LIMITE_EN_VIVO", 1):
            resultado = self.correr("import time; time.sleep(30)", None)
        self.assertIn("no terminó en 1 segundos", resultado.fallo)
        self.assertTrue(resultado.cancelada)

    def test_un_juego_puede_redibujar_mucho(self):
        dibujo = f"print('#' * {ejecucion.LIMITE_CARACTERES // 200})"
        resultado = self.correr(f"import time\nfor _ in range(300): {dibujo}\ntime.sleep(0.5)", None)
        self.assertEqual(resultado.fallo, "")
        self.assertGreater(len(resultado.salida), ejecucion.LIMITE_CARACTERES)

    @unittest.skipUnless(os.name == "nt", "en los demás sistemas la consola ya lo entiende")
    def test_un_juego_puede_limpiar_la_pantalla(self):
        salida = self.correr("import os; print('viejo'); os.system('cls'); print('nuevo')").salida
        with patch("os.system") as system, contextlib.redirect_stdout(io.StringIO()) as visto:
            ejecucion.mostrar_en_consola(salida)
        system.assert_called_once_with("cls")
        self.assertEqual(visto.getvalue(), "nuevo\n")

    def test_ctrl_c_detiene_el_programa_y_no_a_vision(self):
        reloj = threading.Timer(1.5, _thread.interrupt_main)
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



class EnSuConsola(ConCarpeta):
    """Lo que hace la ventana: el programa corre en una consola nueva. Aquí se abre escondida."""

    def setUp(self):
        super().setUp()
        self.procesos, real = [], subprocess.Popen

        def abrir(*argumentos, **opciones):
            self.procesos.append(real(*argumentos, **opciones))
            return self.procesos[-1]

        for objeto, nombre, valor in (
            (ejecucion, "consola_aparte", True), (ejecucion, "EN_OTRA_CONSOLA", ejecucion.SIN_VENTANA),
            (subprocess, "Popen", abrir),
        ):
            parche = patch.object(objeto, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.addCleanup(self.cerrar)

    def cerrar(self):
        for proceso in self.procesos:
            if proceso.poll() is None:
                ejecucion.terminar(proceso)

    def test_llega_lo_que_mostro_y_si_fallo(self):
        resultado = ejecucion.correr(self.archivo("print('año 🚀')\n1 / 0"))
        self.assertTrue(resultado.salida.startswith("año 🚀\n"))
        self.assertIn("ZeroDivisionError", resultado.salida)
        self.assertEqual((resultado.fallo, resultado.cancelada), ("terminó con error (código 1)", False))

    def test_se_puede_detener_desde_la_ventana(self):
        ruta = self.archivo("while True: pass")
        with patch.object(ejecucion, "revisar", side_effect=[None, None, KeyboardInterrupt]):
            self.assertTrue(ejecucion.correr(ruta).cancelada)
        self.assertIsNotNone(self.procesos[0].poll())

    def test_cerrar_la_consola_no_cuenta_como_error_del_programa(self):
        ruta = self.archivo("while True: pass")
        with patch.object(ejecucion, "revisar", self.cerrar):  # se llama con la consola ya abierta
            resultado = ejecucion.correr(ruta)
        self.assertEqual((resultado.fallo, resultado.cancelada), ("se detuvo: cerraste su consola", True))

    @unittest.skipUnless(os.name == "nt", "solo en Windows se cierran también los programas hijos")
    def test_el_programa_no_queda_corriendo_solo(self):
        vivo = self.carpeta / "vivo.txt"
        ruta = self.archivo(f"import time\nwhile True:\n    open({str(vivo)!r}, 'a').write('x')\n    time.sleep(0.05)")
        limite = time.monotonic() + 30

        def se_cae():
            if vivo.exists() or time.monotonic() > limite:
                self.procesos[0].kill()  # solo su consola, sin avisar al programa

        with patch.object(ejecucion, "revisar", se_cae):
            ejecucion.correr(ruta)
        antes = vivo.stat().st_size
        time.sleep(0.6)
        self.assertEqual(vivo.stat().st_size, antes)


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
            "import os\nos.system('cls && del a.txt')": "otros programas",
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
            "import os\nos.system('cls' if os.name == 'nt' else 'clear')\nos.system('cls')",
            "mouse = keyboard = requests = 1\nprint(mouse)",
            "print(open('datos.txt').read(), open('w'))",
            "import urllib.parse\nurllib.parse.quote('a')",
            "print('~~~ menú ~~~', '/salir', 'a/b')",
            "print(",
        ):
            with self.subTest(codigo=codigo):
                self.assertEqual(ejecucion.riesgos(codigo), [])


class RiesgosDeLoQueImporta(ConCarpeta):
    def test_mira_los_archivos_de_la_carpeta(self):
        self.archivo("import limpieza", "ayuda.py")
        self.archivo("import ayuda, shutil\nshutil.rmtree('x')", "limpieza.py")
        self.assertEqual(
            ejecucion.riesgos("import ayuda", self.carpeta),
            ["borra o mueve archivos", "también ejecuta ayuda.py, limpieza.py"],
        )

    def test_mira_las_subcarpetas_y_los_que_suplantan_a_python(self):
        self.archivo("", "juego/__init__.py")
        self.archivo("eval('1')", "juego/mapa.py")
        self.archivo("", "random.py")
        avisos = ejecucion.riesgos("import random\nfrom juego.mapa import x", self.carpeta)
        self.assertIn("no se ve", avisos[0])
        self.assertEqual(avisos[1:], ["también ejecuta juego/__init__.py, juego/mapa.py, random.py"])

    def test_no_menciona_lo_que_no_se_usa(self):
        self.archivo("", "otro.py")
        self.assertEqual(ejecucion.riesgos("import random\notro = 1\nprint(otro)", self.carpeta), [])


if __name__ == "__main__":
    unittest.main()
