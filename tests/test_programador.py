import contextlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from vision import config, herramientas, programador


def bloque(codigo):
    return {"content": f"```python\n{codigo}\n```"}


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        parche = patch.object(config, "TRABAJO", Path(tmp.name))
        parche.start()
        self.addCleanup(parche.stop)

    def archivo(self, codigo, nombre="p.py"):
        (config.TRABAJO / nombre).write_text(codigo, encoding="utf-8")
        return nombre


class Autocorreccion(ConCarpeta):
    def crear(self, *versiones, aprobar=lambda *_: True):
        """La primera versión pasa la revisión; las demás son correcciones."""
        respuestas = [{"content": "plan"}, bloque(versiones[0]), {"content": "APROBADO"}]
        respuestas += [bloque(v) for v in versiones[1:]]
        with (
            patch("vision.ollama.chat", side_effect=respuestas) as self.chat,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return programador.crear("p.py", "algo", aprobar, lambda *_: None)

    def test_corrige_con_el_error_real(self):
        final = self.crear("print(1 / 0)", "print('ya')")
        self.assertIn("Terminó sin errores", final)
        pedido = self.chat.call_args.args[1][-1]["content"]
        self.assertIn("ZeroDivisionError", pedido)
        self.assertIn("print(1 / 0)", pedido)

    def test_sintaxis_mala_no_se_guarda_ni_pide_permiso(self):
        permisos = []
        self.crear("print(", "print(1)", aprobar=lambda n, a: permisos.append(n) or True)
        self.assertEqual(permisos, ["escribir", "ejecutar_python"])
        self.assertIn("SyntaxError", self.chat.call_args.args[1][-1]["content"])

    def test_se_rinde_tras_tres_versiones(self):
        final = self.crear("1/0", "2/0", "3/0")
        self.assertIn("3 intentos", final)
        self.assertEqual(self.chat.call_count, 5)

    def test_se_detiene_si_repite_el_codigo(self):
        self.assertIn("repitió", self.crear("1/0", "1/0"))

    def test_cada_version_pide_permiso_de_nuevo(self):
        permisos = []
        self.crear("1/0", "print(2)", aprobar=lambda n, a: permisos.append((n, a.get("contenido"))) or True)
        self.assertEqual([n for n, _ in permisos], ["escribir", "ejecutar_python"] * 2)
        self.assertEqual(permisos[2][1], "print(2)\n")

    def test_sin_permiso_no_ejecuta(self):
        with patch.object(herramientas, "correr") as correr:
            final = self.crear("print(1)", aprobar=lambda nombre, _: nombre == "escribir")
            self.assertIn("No se ejecutó", final)
            self.crear("print(1)", aprobar=lambda *_: False)
        correr.assert_not_called()

    def test_ctrl_c_no_intenta_corregir(self):
        with patch.object(herramientas, "correr", return_value=herramientas.Ejecucion("", "x", True)):
            self.assertIn("Lo detuviste", self.crear("print(1)"))
        self.assertEqual(self.chat.call_count, 3)


class Ejecutar(ConCarpeta):
    def test_se_ve_la_pregunta_antes_de_responder(self):
        """El caso que parecía congelado: un programa que pide el nombre."""
        self.archivo("nombre = input('¿Nombre? ')\nprint('Hola', nombre)")
        lanzador = (
            "import sys; from pathlib import Path; from vision import config, herramientas; "
            "config.TRABAJO = Path(sys.argv[1]); herramientas.correr('p.py')"
        )
        proceso = subprocess.Popen(
            [sys.executable, "-c", lanzador, str(config.TRABAJO)], cwd=config.RAIZ,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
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

    def test_salida_con_tildes_y_emojis(self):
        resultado = herramientas.correr(self.archivo("print('año 🚀')"), lambda _: None)
        self.assertEqual((resultado.salida, resultado.fallo), ("año 🚀\n", ""))

    def test_corta_lo_que_no_termina(self):
        with patch.object(herramientas, "LIMITE_SEGUNDOS", 1):
            resultado = herramientas.correr(self.archivo("while True: pass"), lambda _: None)
        self.assertIn("no terminó", resultado.fallo)

    def test_corta_lo_que_imprime_sin_parar(self):
        resultado = herramientas.correr(self.archivo("while True: print('x' * 1000)"), lambda _: None)
        self.assertIn("sin parar", resultado.fallo)
        self.assertLessEqual(len(resultado.salida), 4000)

    def test_el_permiso_muestra_el_codigo(self):
        vistos = []
        self.archivo("print(1) # \x1b[2K oculto")
        herramientas.usar("ejecutar_python", {"archivo": "p.py"}, lambda n, a: vistos.append(a))
        self.assertIn("print(1)", vistos[0]["código"])
        self.assertNotIn("\x1b", vistos[0]["código"])

    def test_no_ejecuta_fuera_de_la_carpeta(self):
        permisos = []
        salida = herramientas.usar("ejecutar_python", {"archivo": "../x.py"}, lambda *a: permisos.append(a) or True)
        self.assertIn("fuera", salida)
        self.assertEqual(permisos, [])


if __name__ == "__main__":
    unittest.main()
