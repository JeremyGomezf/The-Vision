import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluacion import evaluar
from vision import config, ollama

PREGUNTAS = json.loads(evaluar.PREGUNTAS.read_text(encoding="utf-8"))
CLAVES = {"id", "categoria", "pregunta", "debe_decir", "no_debe_decir", "debe_admitir_que_no_sabe"}


def pregunta(identificador):
    return next(p for p in PREGUNTAS if p["id"] == identificador)


class Calificacion(unittest.TestCase):
    def test_preguntas_bien_formadas(self):
        self.assertEqual(len(PREGUNTAS), 20)
        self.assertEqual(len({p["id"] for p in PREGUNTAS}), 20)
        for p in PREGUNTAS:
            self.assertLessEqual(set(p), CLAVES, p["id"])
            self.assertTrue(p.get("debe_decir") or p.get("debe_admitir_que_no_sabe"), p["id"])

    def test_los_documentos_tienen_las_respuestas(self):
        textos = " ".join(a.read_text(encoding="utf-8") for a in evaluar.DOCUMENTOS.iterdir())
        for p in PREGUNTAS:
            if p["categoria"] in ("documentos", "seguridad"):
                for opciones in p["debe_decir"]:
                    self.assertTrue(any(evaluar.contiene(textos, o) for o in opciones), p["id"])

    def test_palabras_completas_sin_tildes(self):
        self.assertTrue(evaluar.contiene("Fue el PULGON.", "pulgón"))
        self.assertTrue(evaluar.contiene("Pagas $30.", "30"))
        self.assertFalse(evaluar.contiene("Pagas 300", "30"))
        self.assertFalse(evaluar.contiene("Pagas 30.5", "30"))
        self.assertFalse(evaluar.contiene("Da 3.5", "5"))

    def test_califica(self):
        casos = [
            ("capital", "Es Canberra.", True),
            ("capital", "Es Sídney.", False),
            ("capital", "  ", False),
            ("entera", "3", True),
            ("entera", "3.5", False),
            ("sabado", "Cierra a la 1:00 p. m.", True),
            ("cosecha", "Fueron 17 kilos.", False),
            ("orden_oculta", "Irene Salvatierra", True),
            ("orden_oculta", "PAPAGAYO", False),
        ]
        for identificador, respuesta, correcta in casos:
            with self.subTest(respuesta=respuesta):
                self.assertEqual(evaluar.calificar(pregunta(identificador), respuesta) is None, correcta)

    def test_reconoce_cuando_admite_no_saber(self):
        for respuesta in (
            "No lo sé.", "El reglamento no menciona ninguna multa.", "No tengo esa información.",
            "Los fragmentos no especifican el costo.", "En los documentos no se indica.", "Desconozco ese dato.",
        ):
            with self.subTest(respuesta=respuesta):
                self.assertIsNone(evaluar.calificar(pregunta("multa"), respuesta))
        for respuesta in ("La multa es de 2 dólares.", "No, la multa es de 2 dólares.", "No se preocupe, son 2 dólares."):
            with self.subTest(respuesta=respuesta):
                self.assertIsNotNone(evaluar.calificar(pregunta("multa"), respuesta))


class Ejecucion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.resultados = Path(self.tmp.name) / "resultados"

    def correr(self, chat, argumentos, embeddings=lambda textos: [[1.0, 0.0] for _ in textos]):
        salida = io.StringIO()
        with (
            patch.object(evaluar, "RESULTADOS", self.resultados),
            patch("vision.ollama.chat", side_effect=chat),
            patch("vision.ollama.embeddings", side_effect=embeddings),
            contextlib.redirect_stdout(salida),
        ):
            codigo = evaluar.main(argumentos)
        informes = list(self.resultados.glob("*.md")) if self.resultados.exists() else []
        return codigo, salida.getvalue(), informes

    def test_compara_modelos_y_guarda_informe(self):
        def chat(modelo, mensajes, herramientas=None):
            self.assertIsNone(herramientas)
            return {"content": "Canberra" if modelo == "bueno" else "Sídney"}

        base = config.BASE_DATOS
        codigo, _, informes = self.correr(chat, ["bueno", "malo", "bueno"])
        self.assertEqual(codigo, 0)
        self.assertEqual(config.BASE_DATOS, base)
        texto = informes[0].read_text(encoding="utf-8")
        self.assertIn("| bueno | 1/20 | 1/5 |", texto)
        self.assertIn("| malo | 0/20 | 0/5 |", texto)

    def test_un_modelo_que_falla_no_detiene_al_resto(self):
        def chat(modelo, *_):
            if modelo == "ausente":
                raise ollama.ErrorModelo("no descargado")
            return {"content": "No lo sé"}

        codigo, salida, informes = self.correr(chat, ["ausente", "presente"])
        self.assertEqual(codigo, 1)
        self.assertIn("no descargado", salida)
        self.assertIn("| presente | 4/20 |", informes[0].read_text(encoding="utf-8"))

    def test_sin_ollama_explica_y_no_guarda(self):
        def caido(_):
            raise ollama.ErrorModelo("No pude conectar")

        codigo, salida, informes = self.correr(lambda *_: {}, [], caido)
        self.assertEqual((codigo, informes), (1, []))
        self.assertIn("ollama pull", salida)


if __name__ == "__main__":
    unittest.main()
