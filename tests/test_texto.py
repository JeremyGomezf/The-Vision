import unittest
from datetime import date

from vision import texto


class Texto(unittest.TestCase):
    def test_muestra(self):
        casos = [
            ("Total: 8.0", "8", True),
            ("Total: 8.4", "8", False),
            ("Total: 80", "8", False),
            ("Promedio 3.3333333", "3.33", True),
            ("Promedio 3,33", "3.33", True),
            ("Promedio 3.34", "3.33", False),
            ("Son 1,000 pesos", "1000", True),
            ("Son 1000 pesos", "1.000", True),
            ("Da -5", "5", False),
            ("Da -5", "-5", True),
            ("Páginas 3-5", "5", True),
            ("Pesa 5kg.", "5", True),
            ("Es impar", "par", False),
            ("¡HÓLA,   ana!", "hola, Ana", True),
            ("", "8", False),
        ]
        for salida, esperado, resultado in casos:
            with self.subTest(salida=salida, esperado=esperado):
                self.assertEqual(texto.muestra(salida, esperado), resultado)

    def test_fecha_larga(self):
        self.assertEqual(texto.fecha_larga(date(2026, 12, 23)), "miércoles 23 de diciembre de 2026")


class Codigo(unittest.TestCase):
    def test_extrae_el_bloque_mas_largo(self):
        respuesta = f"Instala nada:\n```\npip\n```\n```python\nprint(1)  # programa\n```\nListo"
        self.assertEqual(texto.extraer_codigo(respuesta), "print(1)  # programa\n")

    def test_acepta_las_formas_en_que_responden_los_modelos(self):
        for respuesta in (
            "print(1)", "```python\nprint(1)", "```python\nprint(1)```", "``` python\nprint(1)\n```",
            '```python title="p.py"\nprint(1)\n```', "```python:p.py\nprint(1)\n```", "Va: ```py\nprint(1)\n```",
            "Usa ```esto``` así:\n```python\nprint(1)\n```\nListo",
        ):
            with self.subTest(respuesta=respuesta):
                self.assertEqual(texto.extraer_codigo(respuesta), "print(1)\n")

    def test_no_corta_un_programa_que_escribe_markdown(self):
        codigo = "print('```python')\nprint('```')"
        self.assertEqual(texto.extraer_codigo(f"```python\n{codigo}\n```"), codigo + "\n")
