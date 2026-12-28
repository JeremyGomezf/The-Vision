import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from vision import agente, config, herramientas, ollama, programador, rag, router
from vision.memoria import Memoria


class Pruebas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.parche = patch.multiple(config, TRABAJO=Path(self.tmp.name), BASE_DATOS=":memory:")
        self.parche.start()

    def tearDown(self):
        self.parche.stop()
        self.tmp.cleanup()

    def test_router(self):
        self.assertEqual(router.elegir("tengo un error en C# con Godot"), "codigo")
        self.assertEqual(router.elegir("resume este cuento"), "general")

    def test_memoria(self):
        memoria = Memoria(":memory:")
        memoria.guardar("user", "hola")
        memoria.anotar("uso Godot")
        self.assertEqual(memoria.recientes(), [{"role": "user", "content": "hola"}])
        self.assertEqual(memoria.notas(), ["uso Godot"])

    def test_no_sale_de_la_carpeta(self):
        salida = herramientas.usar("leer", {"archivo": "../../secreto.txt"}, lambda *_: True)
        self.assertIn("fuera", salida)

    def test_sin_permiso_no_escribe(self):
        herramientas.usar("escribir", {"archivo": "a.txt", "contenido": "x"}, lambda *_: False)
        self.assertFalse((config.TRABAJO / "a.txt").exists())

    def test_ciclo_del_agente(self):
        llamada = {"function": {"name": "escribir", "arguments": {"archivo": "a.txt", "contenido": "hola"}}}
        respuestas = [{"role": "assistant", "content": "", "tool_calls": [llamada]},
                      {"role": "assistant", "content": "listo"}]
        with patch("vision.ollama.chat", side_effect=respuestas):
            final = agente.responder("m", "crea a.txt", [], "s", lambda *_: True, True)
        self.assertEqual(final, "listo")
        self.assertEqual((config.TRABAJO / "a.txt").read_text(), "hola")

    def test_equipo_programador(self):
        respuestas = [{"content": t} for t in (
            "plan", "[]", "```python\nprint(1)\n```", "falta imprimir 2", "```python\nprint(2)\n```", "APROBADO")]
        with patch("vision.ollama.chat", side_effect=respuestas):
            final = programador.crear("p.py", "imprime 2", lambda *_: True, lambda *_: None)
        self.assertIn("Terminó sin errores", final)
        self.assertEqual((config.TRABAJO / "p.py").read_text(), "print(2)\n")

    def test_respuesta_por_pedazos(self):
        falso = io.BytesIO(
            b'{"message": {"content": "Ho"}}\n{"message": {"content": "la"}}\n{"done": true}\n')
        pedazos = []
        with patch("urllib.request.urlopen", return_value=falso):
            mensaje = ollama.chat("m", [], al_token=pedazos.append)
        self.assertEqual(pedazos, ["Ho", "la"])
        self.assertEqual(mensaje["content"], "Hola")

    def test_rescata_lo_que_pidio_mientras_pensaba(self):
        pensado = (
            'Tengo que verlo. call:leer{archivo:<|"|>a.txt<|"|>,desde:3}<tool_call|>'
            'call:escribir{archivo:<|"|>b.json<|"|>,contenido:<|"|>{"x": {"y": 1}}\n<|"|>}<tool_call|><|tool_response>'
        )
        falso = io.BytesIO(json.dumps({"message": {"thinking": pensado}}).encode() + b'\n{"done": true}\n')
        with patch("urllib.request.urlopen", return_value=falso):
            mensaje = ollama.chat("m", [], al_token=lambda _: None)
        self.assertEqual([c["function"] for c in mensaje["tool_calls"]], [
            {"name": "leer", "arguments": {"archivo": "a.txt", "desde": "3"}},
            {"name": "escribir", "arguments": {"archivo": "b.json", "contenido": '{"x": {"y": 1}}\n'}},
        ])
        self.assertEqual(mensaje["thinking"], "Tengo que verlo.")

    def test_si_el_motor_se_cayo_lo_pide_otra_vez(self):
        def falla(detalle):
            return urllib.error.HTTPError("", 500, "", {}, io.BytesIO(detalle))

        bien = io.BytesIO(b'{"message": {"content": "Hola"}}\n')
        caido = b'{"error": "Post \\"http://127.0.0.1:58336/tokenize\\": dial tcp 127.0.0.1:58336: connectex: refused"}'
        with patch("urllib.request.urlopen", side_effect=[falla(caido), bien]):
            self.assertEqual(ollama.chat("m", [], al_token=lambda _: None)["content"], "Hola")
        for respuestas in ([falla(caido), falla(caido)], [falla(b"model requires more system memory")]):
            with (
                patch("urllib.request.urlopen", side_effect=respuestas) as pedido,
                self.assertRaises(ollama.ErrorModelo) as error,
            ):
                ollama.chat("m", [])
            self.assertIn("respondió 500", error.exception.detalle)
            self.assertEqual(pedido.call_count, len(respuestas))

    def test_los_errores_se_entienden(self):
        """A la persona nunca le llega el JSON de Ollama. Lo que dijo de verdad queda en `detalle`."""
        for codigo, dicho, dice in (
            (404, """{"error":"model 'gemma4:e4b' not found"}""", "instalarla"),
            (500, '{"error":"model requires more system memory (9 GiB) than is available (3 GiB)"}', "memoria"),
            (500, '{"error":"algo raro"}', "otra vez"),
        ):
            falla = urllib.error.HTTPError("", codigo, "", {}, io.BytesIO(dicho.encode()))
            with (
                self.subTest(dicho), patch("urllib.request.urlopen", side_effect=falla),
                self.assertRaises(ollama.ErrorModelo) as error,
            ):
                ollama.chat("m", [])
            self.assertIn(dice, str(error.exception))
            self.assertNotRegex(str(error.exception), r"[{}]|respondió \d")
            self.assertIn(dicho, error.exception.detalle)
        with patch("urllib.request.urlopen", side_effect=ConnectionRefusedError(10061, "denegó")), self.assertRaises(ollama.ErrorModelo) as error:
            ollama.chat("m", [])
        self.assertNotIn("10061", str(error.exception))

    def test_busqueda_en_documentos(self):
        def falso(textos):
            return [[1.0, 0.0] if "gato" in t else [0.0, 1.0] for t in textos]

        (config.TRABAJO / "g.txt").write_text("el gato duerme")
        (config.TRABAJO / "p.txt").write_text("el perro ladra")
        with patch("vision.ollama.embeddings", side_effect=falso):
            indice = rag.Indice()
            self.addCleanup(indice.cerrar)
            indice.indexar(config.TRABAJO)
            self.assertEqual(indice.buscar("gato")[0][0], "g.txt")


if __name__ == "__main__":
    unittest.main()
