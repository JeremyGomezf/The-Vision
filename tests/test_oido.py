import base64
import unittest
from unittest.mock import patch

from vision import config, oido


class Transcribir(unittest.TestCase):
    def test_usa_el_mismo_contexto_que_la_conversacion(self):
        """Con otro, Ollama vuelve a cargar el modelo entero cada vez que pasa de escuchar a responder."""
        with patch("vision.ollama._post", return_value={"message": {"content": " ¿Qué hora es?\n"}}) as enviar:
            self.assertEqual(oido.transcribir(b"RIFF..."), "¿Qué hora es?")
        ruta, datos = enviar.call_args.args
        self.assertEqual((ruta, datos["model"]), ("/api/chat", config.MODELOS["oido"]))
        self.assertEqual((datos["options"]["num_ctx"], datos["options"]["temperature"]), (config.CONTEXTO, 0))
        self.assertIs(datos["think"], False)
        self.assertEqual(base64.b64decode(datos["messages"][-1]["images"][0]), b"RIFF...")


class Llamado(unittest.TestCase):
    def test_reconoce_su_nombre_y_devuelve_el_resto(self):
        casos = {
            "Vision, ¿qué hora es?": "¿qué hora es?",
            "Visión abre la calculadora.": "abre la calculadora.",
            "Oye, visión: ¿cómo estás?": "¿cómo estás?",
            "¡Hola, The Vision! Pon música": "Pon música",
            "Bición, cuánto es 5 + 5": "cuánto es 5 + 5",
            "Lisión, pausa la música": "pausa la música",
            "La Vision, abre Word": "abre Word",
            "Hola, La Visión. ¿Estás ahí?": "¿Estás ahí?",
            "Vision.": "",
        }
        for dicho, pedido in casos.items():
            with self.subTest(dicho):
                self.assertEqual(oido.llamado(dicho), pedido)

    def test_no_se_mete_en_otras_conversaciones(self):
        for dicho in "¿Qué hora es?", "La visión del proyecto", "Televisión", "Visiones raras", "", "...":
            with self.subTest(dicho):
                self.assertIsNone(oido.llamado(dicho))
