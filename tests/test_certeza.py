import math
import unittest
from unittest.mock import patch

from vision import certeza, ollama


class Certeza(unittest.TestCase):
    def comprobar(self, *datos, historial=()):
        """Devuelve (dato, seguro, cuántas veces se lo preguntó)."""
        with patch.object(ollama, "chat", side_effect=[{"content": dato} for dato in datos]) as self.chat:
            return (*certeza.comprobar("m", "¿Cuándo fue?", historial), self.chat.call_count)

    def test_lo_que_sabe_lo_repite_igual(self):
        self.assertEqual(self.comprobar("1820", "1820", "En 1820."), ("1820", True, 3))
        self.assertEqual(self.comprobar("1939", "1 de septiembre de 1939", "1939")[1:], (True, 3))
        self.assertEqual(self.comprobar("Miguel de Cervantes", "Cervantes", " Miguel de\nCervantes.")[1:], (True, 3))

    def test_lo_que_inventa_cambia_cada_vez(self):
        for datos in ("1937", "1947", "1962"), ("Luis Dubón", "no sé", "Carlos Mejía"), ("No sé.",), ("",), ("No lo sé con exactitud",):
            with self.subTest(datos):
                self.assertEqual(self.comprobar(*datos), (None, False, len(datos)))

    def test_si_duda_se_lo_pregunta_dos_veces_mas(self):
        self.assertEqual(self.comprobar("1925", "1907", "1925", "1925", "1925"), ("1925", False, 5))
        self.assertEqual(self.comprobar("1868", "1868", "1848", "1868", "1856"), (None, False, 5))

    def test_sabe_de_quien_venian_hablando(self):
        """«¿Y cuándo murió?», a secas, no se entiende."""
        antes = [
            {"role": "user", "content": "Hola"}, {"role": "assistant", "content": "¡Hola!"}, {"role": "user", "content": "¿Quién fue Bolívar?"},
            {"role": "assistant", "content": "", "tool_calls": []}, {"role": "tool", "content": "nada"}, {"role": "assistant", "content": "a" * 900},
        ]
        self.comprobar("1830", "1830", "1830", historial=antes)
        mensajes = self.chat.call_args.args[1]
        self.assertEqual([m["content"] for m in mensajes], [certeza.SOLO_EL_DATO, "¿Quién fue Bolívar?", "a" * 300, "¿Cuándo fue?"])
        self.assertIs(self.chat.call_args.kwargs["pensar"], False)

    def test_con_una_sola_consulta_se_le_nota_si_dudo(self):
        """La palabra que menos segura le salió dice cuánto creerle a todo el dato."""
        def dice(*pedazos):
            return {"content": "".join(palabra for palabra, _ in pedazos), "logprobs": [{"token": palabra, "logprob": math.log(cuanto)} for palabra, cuanto in pedazos]}

        for mensaje, dato, seguro in (
            (dice(("Jorge", 0.99), (" Icaza", 1.0), (".", 0.1)), "Jorge Icaza", 0.99), (dice(("19", 1.0), ("37", 0.31)), "1937", 0.31), (dice(("No", 1.0), (" sé", 1.0)), "", 0.0),
            ({"content": "1820"}, "1820", 0.0),
        ):
            with self.subTest(mensaje["content"]), patch.object(ollama, "chat", return_value=mensaje):
                hallado = certeza.de_una("m", "¿Cuándo fue?")
                self.assertEqual(hallado[0], dato)
                self.assertAlmostEqual(hallado[1], seguro)
        for cuanto, conoce in (0.99, True), (0.4, False):
            with self.subTest(cuanto), patch.object(ollama, "chat", return_value=dice(("el", cuanto), (" proceso", cuanto))):
                self.assertEqual(certeza.conoce("m", "la fotosíntesis"), conoce)


if __name__ == "__main__":
    unittest.main()
