import unittest

from vision.calculadora import calcular
from vision.medidas import medida_directa


class Medidas(unittest.TestCase):
    def test_pasa_de_una_medida_a_otra(self):
        for pregunta, respuesta in (
            ("¿Cuántas onzas son 250 gramos?", "250 gramos son 8.82 onzas."),
            ("¿Cuántos quintales son 300 libras?", "300 libras son 3 quintales."),  # el modelo decía 0.66
            ("¿Cuánto es un kilo en libras?", "Un kilo son 2.2 libras."),
            ("¿A cuánto equivale media libra en gramos?", "Media libra son 226.8 gramos."),
            ("¿Cuántos galones son 40 litros?", "40 litros son 10.57 galones."),
            ("Convierte 5 pies y 7 pulgadas a metros", "5 pies y 7 pulgadas son 1.7 metros."),
            ("¿Cuántos pies son 1.70 metros?", "1.70 metros son 5.58 pies, o sea 5 pies y 7 pulgadas."),
            ("Oye, ¿cuántas libras son 3 kilos y medio?", "3 kilos y medio son 7.72 libras."),
            ("¿Cuántos minutos son 3 horas y cuarto?", "3 horas y cuarto son 195 minutos."),
            ("¿Cuántos metros cuadrados tiene una hectárea?", "Una hectárea son 10000 metros cuadrados."),
            ("¿Cuánto es 90 kilómetros por hora en metros por segundo?", "90 kilómetros por hora son 25 metros por segundo."),
            ("¿Cuántos megas son 2 gigas?", "2 gigas son 2048 megas."),
        ):
            with self.subTest(pregunta):
                self.assertEqual(medida_directa(pregunta), respuesta)

    def test_los_grados_no_empiezan_en_el_mismo_cero(self):
        for pregunta, respuesta in (
            ("Convierte 30 grados Celsius a Fahrenheit", "30 grados Celsius son 86 Fahrenheit."),
            ("¿Cuánto es 100 grados Fahrenheit en Celsius?", "100 grados Fahrenheit son 37.78 Celsius."),
            ("-10 °C a °F", "-10 °C son 14 °F."), ("cero grados centígrados en fahrenheit", "Cero grados centígrados son 32 fahrenheit."),
        ):
            with self.subTest(pregunta):
                self.assertEqual(medida_directa(pregunta), respuesta)

    def test_lo_que_no_sabe_se_lo_deja_al_modelo(self):
        for pregunta in (
            "¿Cuántos metros tiene una cancha?", "¿Cuántos kilos son 5 metros?", "Convierte notas.txt a Word", "¿Cuántos días tiene febrero?",
            "¿Cuántos días hay entre el 3 de marzo y el 10 de agosto?", "¿Cuánto son 100 dólares en euros?", "Voy a casa en metro",
            "¿Cuántos kilos son 1,000 gramos?",  # ¿mil o uno?
        ):
            with self.subTest(pregunta):
                self.assertIsNone(medida_directa(pregunta))

    def test_la_calculadora_tambien_las_entiende(self):
        """Contestaba bien, pero se disculpaba: «mi calculadora se puso un poco dramática»."""
        self.assertEqual(calcular("250 gramos a onzas"), "250 gramos a onzas = 8.82 onzas")
