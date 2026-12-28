import unittest

from vision.estilo import DeChat, de_chat, es_de_chat


class Estilo(unittest.TestCase):
    def test_sabe_si_escribe_como_en_un_chat(self):
        self.assertTrue(es_de_chat(["dime, qué toca", "de una", "Buenos días, profesor."]))
        for respuestas in ["Hola, ¿qué hacemos?", "Sí."], ["dime, ¿qué toca?"], []:
            with self.subTest(respuestas):
                self.assertFalse(es_de_chat(respuestas))

    def test_quita_lo_que_se_le_escapa(self):
        for dicho, queda in (
            ("¿sí? dale.", "sí? dale"), ("ya está. ahora prueba.", "ya está. ahora prueba"), ("espera...", "espera..."), ("mide 3.5 cm.", "mide 3.5 cm"),
            ("- primero esto.\n- luego lo otro.", "- primero esto\n- luego lo otro"), ("42.", "42."),
        ):
            with self.subTest(dicho):
                self.assertEqual(de_chat(dicho), queda)

    def test_un_correo_y_el_codigo_quedan_como_estan(self):
        correo = "Buenos días, profesor. ¿Podría darme más plazo? Gracias."
        codigo = "```python\nprint('¿hola?').\n```"
        self.assertEqual(de_chat(f"ahí va.\n\n{correo}\n\n{codigo}\nlisto."), f"ahí va\n\n{correo}\n\n{codigo}\nlisto")

    def test_da_lo_mismo_como_lleguen_los_pedazos(self):
        texto = "¿listo? ya quedó.\nEstimada Ana: gracias.\n¿algo más?"
        for largo in 1, 3, 100:
            with self.subTest(largo):
                pasa = DeChat()
                sale = "".join(pasa(texto[i : i + largo]) for i in range(0, len(texto), largo)) + pasa.terminar()
                self.assertEqual(sale, "listo? ya quedó\nEstimada Ana: gracias.\nalgo más?")


if __name__ == "__main__":
    unittest.main()
