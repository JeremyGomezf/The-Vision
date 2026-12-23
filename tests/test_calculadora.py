import unittest

from vision.calculadora import calcular


class Calculadora(unittest.TestCase):
    def test_cuentas(self):
        for cuenta, resultado in (
            ("48271 * 396", "19115316"), ("(3 + 4) * 2.5", "17.5"), ("0.1 + 0.2", "0.3"), ("7 / 2", "3.5"),
            ("7 // 2", "3"), ("10 % 3", "1"), ("25% de 40", "10"), ("40 * 25%", "10"), ("2^10", "1024"),
            ("6 × 7 ÷ 2 =", "21"), ("sqrt(16) + abs(-1)", "5"), ("round(2.567, 2)", "2.57"), ("-3 ** 2", "-9"),
            ("200 + 10% de 200", "220"), ("200 * (1 + 10%)", "220"), ("10% + 5%", "0.15"), ("100 + 10 % 3", "101"),
            ("2**2000", str(2**2000)),
        ):
            with self.subTest(cuenta=cuenta):
                self.assertEqual(calcular(cuenta).rsplit(" = ", 1)[1], resultado)

    def test_pregunta_de_que_es_un_porcentaje(self):
        """«200 + 10%» es 220 en una calculadora de bolsillo y 200.1 en matemáticas: mejor no adivinar."""
        for cuenta in ("200 + 10%", "(100 + 20) - 5.5%", "sqrt(16) + 10%"):
            with self.subTest(cuenta=cuenta), self.assertRaisesRegex(ValueError, "no queda claro"):
                calcular(cuenta)

    def test_rechaza_sin_colgarse_ni_ejecutar_codigo(self):
        for cuenta in (
            "", "hola", "1 / 0", "1 +", "3,5 * 2", "9**9**9", "10**99999", "1e999", "sqrt(-1)", "(-8) ** 0.5",
            "__import__('os').getcwd()", "'a' * 9", "[1] * 9", "(1).real", "True + 1", "x" * 1000, "(" * 200,
            "max", "round(1, 2, 3)", "lambda: 1", "1 if 1 else 2",
        ):
            with self.subTest(cuenta=cuenta[:20]), self.assertRaises(ValueError):
                calcular(cuenta)


if __name__ == "__main__":
    unittest.main()
