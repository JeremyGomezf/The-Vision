import unittest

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
