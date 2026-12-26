import unittest

from vision.calculadora import calcular, cuenta_directa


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

    def test_cuentas_con_fechas(self):
        for cuenta, resultado in (
            ("2027-01-01 - 2026-12-25", "7 días"), ("2026-12-26 - 2026-12-25", "1 día"), ("2026-12-25 - 2026-12-25", "0 días"),
            ("2026-12-25 + 45", "lunes 8 de febrero de 2027"), ("2026-12-25 - 1 día", "jueves 24 de diciembre de 2026"),
            ("2026-12-25 - 2004-03-03", "8332 días, o sea 22 años, 9 meses y 22 días"),
            ("2004-03-03 - 2026-12-25", "8332 días, o sea 22 años, 9 meses y 22 días"),
            ("2027-03-15 - 2027-01-31", "43 días, o sea 1 mes y 15 días"),  # el 31 más un mes es el 28
            ("2027-12-31 - 2026-12-31", "365 días, o sea 1 año"), ("2027-1-1 - 2026-12-25", "7 días"),
        ):
            with self.subTest(cuenta):
                self.assertEqual(calcular(cuenta), f"{cuenta} = {resultado}")
        for cuenta in "2027-02-30 - 2026-12-25", "2026-12-25 + 2026-01-01", "9999-12-31 + 1":
            with self.subTest(cuenta), self.assertRaises(ValueError):
                calcular(cuenta)

    def test_cuentas_con_horas(self):
        """Sin esto acertaba, pero culpando a su calculadora: «se puso un poco perezosa con las horas»."""
        for cuenta, resultado in (
            ("17:30 - 8:45", "8 horas y 45 minutos"), ("6:00 - 22:00", "8 horas"), ("10:01 - 9:00", "1 hora y 1 minuto"), ("9:00 - 9:00", "0 minutos"),
            ("17:30 - 8:45 - 1:00", "7 horas y 45 minutos"), ("15:00 + 200 / 80", "17:30"), ("3:00 PM + 2.5", "17:30"), ("12:15 a. m. + 1", "1:15"),
            ("200 / 80 + 3:00", "5:30"), ("15:00 + 90 min", "16:30"), ("15:00 + 2:30", "17:30"), ("21:15 + 3 h", "0:15 del día siguiente"),
            ("(17:30 - 8:45) * 4.25", "37.1875, o si son horas, 37 horas y 11 minutos"),
        ):
            with self.subTest(cuenta):
                self.assertEqual(calcular(cuenta), f"{cuenta} = {resultado}")
        for cuenta in "15:00 * 100", "17:75 - 8:00", "15:00 +":
            with self.subTest(cuenta), self.assertRaises(ValueError):
                calcular(cuenta)

    def test_pregunta_de_que_es_un_porcentaje(self):
        """«200 + 10%» es 220 en una calculadora de bolsillo y 200.1 en matemáticas: mejor no adivinar."""
        for cuenta in ("200 + 10%", "(100 + 20) - 5.5%", "sqrt(16) + 10%"):
            with self.subTest(cuenta=cuenta), self.assertRaisesRegex(ValueError, "no queda claro"):
                calcular(cuenta)

    def test_si_no_es_una_cuenta_lo_dice(self):
        """Así contesta con lo que sabe, en vez de disculparse por la calculadora. Esa parte la persona no la ve."""
        for texto in "año de la muerte de Bolívar", "1830-12-17", "200 km":
            with self.subTest(texto), self.assertRaisesRegex(ValueError, r"^[^\n]+\n.*contesta con lo que tú sabes"):
                calcular(texto)

    def test_rechaza_sin_colgarse_ni_ejecutar_codigo(self):
        for cuenta in (
            "", "hola", "1 / 0", "1 +", "3,5 * 2", "9**9**9", "10**99999", "1e999", "sqrt(-1)", "(-8) ** 0.5",
            "__import__('os').getcwd()", "'a' * 9", "[1] * 9", "(1).real", "True + 1", "x" * 1000, "(" * 200,
            "max", "round(1, 2, 3)", "lambda: 1", "1 if 1 else 2",
        ):
            with self.subTest(cuenta=cuenta[:20]), self.assertRaises(ValueError):
                calcular(cuenta)


class CuentaDirecta(unittest.TestCase):
    def test_se_resuelve_sin_el_modelo(self):
        for pregunta, respuesta in {
            "¿Cuánto es 48 por 37 más 12?": "48 por 37 más 12 da 1788.", "cuánto es 3,5 más 2": "3,5 más 2 da 5.5.",
            "Calcula 12*12": "12*12 da 144.", "¿Cuánto es el 20 por ciento de 150?": "El 20 por ciento de 150 da 30.",
            "¿Y cuánto es 9 al cuadrado menos 1?": "9 al cuadrado menos 1 da 80.",
            "¿Cuánto es la raíz de 144?": "La raíz de 144 da 12.", "cuánto es 100 dividido para 8": "100 dividido para 8 da 12.5.",
            "¿Cuánto es 3/4 + 5/6?": "3/4 + 5/6 da 19/12, o sea 1.5833.", "¿Cuánto es 100 entre 7?": "100 entre 7 da 14.2857, redondeado.",
            "¿Cuánto es 1/2 + 1/2?": "1/2 + 1/2 da 1.",
        }.items():
            with self.subTest(pregunta):
                self.assertEqual(cuenta_directa(pregunta), respuesta)

    def test_lo_que_no_es_una_cuenta_lo_ve_el_modelo(self):
        for pregunta in (
            "¿Cuánto es un kilo en libras?", "¿Cuánto es 7 entre 0?", "¿Cuánto es 1,000 más 2?", "¿Cuánto es 5?",
            "calcula el área de un círculo", "¿Cuánto cuesta?", "Resuelve el ejercicio 3-5", "hola",
        ):
            with self.subTest(pregunta):
                self.assertIsNone(cuenta_directa(pregunta))


if __name__ == "__main__":
    unittest.main()
