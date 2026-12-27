import unittest
from datetime import date

from vision import agenda

HOY = date(2026, 12, 25)  # viernes
MANANA = "sábado 26 de diciembre de 2026"
EXAMEN = "mi examen es el jueves 14 de enero de 2027"


class Anotar(unittest.TestCase):
    def test_guarda_la_fecha_entera(self):
        """Dentro de un mes, «mañana» ya no querría decir lo mismo."""
        for dicho, guardado in (
            ("mi examen es el 14 de enero", EXAMEN), ("Mañana llamar al dentista", f"el {MANANA} llamar al dentista"),
            ("el viernes tengo dentista", "el viernes 1 de enero de 2027 tengo dentista"),
            ("pago la luz el lunes 4 de enero a las 8", "pago la luz el lunes 4 de enero de 2027 a las 8"),
            ("la fiesta de mañana es en mi casa", f"la fiesta del {MANANA} es en mi casa"),
            ("traje para la boda del 26 de diciembre", f"traje para la boda del {MANANA}"),
            ("reunión el próximo miércoles que viene", "reunión el miércoles 30 de diciembre de 2026"),
            ("pasado   mañana es la entrega", "el domingo 27 de diciembre de 2026 es la entrega"),
            ("viajo el 3 de mayo del 2028", "viajo el miércoles 3 de mayo de 2028"),
        ):
            with self.subTest(dicho):
                self.assertEqual(agenda.con_fecha(dicho, HOY), guardado)

    def test_si_no_sabe_que_dia_es_anota_cuando_lo_dijo(self):
        for nota in "la próxima semana viajo", "tengo cita el viernes 15", "el 5 vence el arriendo", "el viernes pasado perdí la llave", "es el 31 de febrero, creo que ese día":
            with self.subTest(nota):
                self.assertEqual(agenda.con_fecha(nota, HOY), f"{nota} (lo dijo el viernes 25 de diciembre de 2026)")

    def test_lo_demas_queda_igual(self):
        for nota in "soy alérgico al maní", "me gusta estudiar en la mañana", "mi cumpleaños es el 3 de marzo", "nací el 3 de marzo de 2004":
            with self.subTest(nota):
                self.assertEqual(agenda.con_fecha(nota, HOY), nota)
        self.assertEqual(agenda.con_fecha("mi cumpleaños es mañana", HOY), "mi cumpleaños es el 26 de diciembre")  # de todos los años


class CuantoFalta(unittest.TestCase):
    def test_sin_el_ano_es_la_proxima(self):
        for texto, dia in (
            ("¿Qué día cae el 10 de agosto?", date(2027, 8, 10)), ("el 25 de diciembre", HOY), ("el 29 de febrero", date(2028, 2, 29)),
            ("¿qué pasó el 10 de agosto de 1809?", date(1809, 8, 10)),
        ):
            with self.subTest(texto):
                self.assertEqual(agenda.fechas(texto, HOY), [dia])
        self.assertEqual(agenda.fechas("¿el 31 de abril? los viernes no, y hoy en día menos", HOY), [])

    def test_las_preguntas_sencillas_no_pasan_por_el_modelo(self):
        """Teniendo la respuesta delante, decía que el próximo miércoles es 7 de enero."""
        for pregunta, respuesta in (
            ("¿Qué fecha es el próximo miércoles?", "El miércoles 30 de diciembre de 2026: faltan 5 días."),
            ("¿Qué día cae el 10 de agosto?", "El martes 10 de agosto de 2027: faltan 228 días, o sea 7 meses y 16 días."),
            ("¿Qué día fue el 24 de mayo de 1822?", "El viernes 24 de mayo de 1822: fue hace 74725 días, o sea 204 años, 7 meses y 1 día."),
            ("¿Cuánto falta para año nuevo?", "El viernes 1 de enero de 2027: faltan 7 días."), ("¿Cuánto falta para navidad?", "Es hoy, viernes 25 de diciembre de 2026."),
            ("¿Y qué día es mañana?", "Mañana es sábado 26 de diciembre de 2026."), ("¿Cuánto falta para mi examen?", None),
            ("¿Cuándo es el día de la madre?", "El domingo 9 de mayo de 2027: faltan 135 días, o sea 4 meses y 14 días."),
            ("¿Qué día cae carnaval este año?", "El lunes 8 de febrero de 2027: faltan 45 días, o sea 1 mes y 14 días."),
            ("¿Qué día es bueno para sembrar?", None), ("¿Cuánto falta para el 31 de abril?", None), ("¿Qué día fue el terremoto del 16 de abril de 2016?", None),
        ):
            with self.subTest(pregunta):
                self.assertEqual(agenda.fecha_directa(pregunta, HOY), respuesta)

    def test_cuanto_hay_entre_dos_dias(self):
        """El modelo intentaba sumar las fechas, y luego decía que eran 150 días."""
        for pregunta, respuesta in (
            ("¿Cuántos días hay entre el 3 de marzo y el 10 de agosto?",
             "Del miércoles 3 de marzo de 2027 al martes 10 de agosto de 2027 hay 160 días, o sea 5 meses y 7 días."),
            ("¿Cuántos días hay del 20 de diciembre al 5 de enero?", "Del lunes 20 de diciembre de 2027 al miércoles 5 de enero de 2028 hay 16 días."),
            ("¿Cuántas semanas hay desde hoy hasta el 14 de enero?", "Del viernes 25 de diciembre de 2026 al jueves 14 de enero de 2027 hay 2 semanas y 6 días."),
            ("¿Cuántos días han pasado desde el 24 de diciembre?", "Del jueves 24 de diciembre de 2026 al viernes 25 de diciembre de 2026 hay 1 día."),
            ("¿Cuántos días hay entre navidad y año nuevo?", "Del viernes 25 de diciembre de 2026 al viernes 1 de enero de 2027 hay 7 días."),
            ("¿Cuántos días hay de vacaciones?", None), ("¿Cuántos días hay en marzo?", None), ("¿Cuántos días hay desde mi examen?", None),
        ):
            with self.subTest(pregunta):
                self.assertEqual(agenda.fecha_directa(pregunta, HOY), respuesta)

    def test_dentro_de_un_tiempo(self):
        for pregunta, respuesta in (
            ("¿Qué fecha será dentro de dos semanas?", "El viernes 8 de enero de 2027."), ("¿Qué día cae en 45 días?", "El lunes 8 de febrero de 2027."),
            ("¿Qué fecha era hace un mes?", "El miércoles 25 de noviembre de 2026."), ("¿Qué día será en 9000 años?", None),
        ):
            with self.subTest(pregunta):
                self.assertEqual(agenda.fecha_directa(pregunta, HOY), respuesta)

    def test_se_dice_como_en_una_conversacion(self):
        for dia, dicho in (
            (HOY, "es hoy"), (date(2026, 12, 26), "es mañana"), (date(2027, 1, 14), "faltan 20 días"),
            (date(2027, 6, 20), "faltan 177 días, o sea 5 meses y 26 días"), (date(2026, 12, 24), "fue hace 1 día"),
            (date(2004, 3, 3), "fue hace 8332 días, o sea 22 años, 9 meses y 22 días"),
        ):
            with self.subTest(dia):
                self.assertEqual(agenda.falta(dia, HOY), dicho)


class MisNotas(unittest.TestCase):
    NOTAS = "soy alérgico al maní", EXAMEN, "el domingo 20 de diciembre de 2026 fue la fiesta", f"el {MANANA} llamar al dentista"

    def test_las_cuenta_por_orden(self):
        """El modelo contestaba que no tenía «una lista mágica de eso»."""
        for pregunta in "¿Qué tengo pendiente?", "¿Tengo algo pendiente?", "mis notas", "¿Qué sabes de mí?", "¿Qué te pedí que recordaras?":
            with self.subTest(pregunta):
                self.assertEqual(agenda.notas_directas(pregunta, self.NOTAS, HOY).split("\n- ")[1:], [
                    "mañana llamar al dentista", f"{EXAMEN}: faltan 20 días",
                    "el domingo 20 de diciembre de 2026 fue la fiesta: fue hace 5 días", "soy alérgico al maní",
                ])
        self.assertIn("No tengo notas", agenda.notas_directas("¿Qué sabes de mí?", [], HOY))

    def test_las_de_un_dia(self):
        for pregunta, notas in (
            ("¿Qué tengo mañana?", ["mañana llamar al dentista"]), ("¿Tengo algo para esta semana?", ["mañana llamar al dentista"]),
            ("¿Y qué tengo que hacer el jueves?", None), ("¿Qué clase tengo mañana?", None), ("¿Qué hay para comer?", None),
            ("¿Qué tengo?", None), ("¿Qué sabes de redes?", None),  # quizá lo dice un documento
        ):
            with self.subTest(pregunta):
                respuesta = agenda.notas_directas(pregunta, self.NOTAS, HOY)
                self.assertEqual(respuesta and respuesta.split("\n- ")[1:], notas)

    def test_lo_primero_que_se_ve_es_lo_de_hoy_y_lo_de_manana(self):
        notas = [agenda.con_fecha(n, HOY) for n in ("mañana es la boda de Ana", "el informe es para hoy", "la fiesta del 26 de diciembre", "el lunes hay clase")]
        self.assertEqual(agenda.cercanas(notas, HOY), ["el informe es para hoy", "mañana es la boda de Ana", "la fiesta de mañana"])

    def test_encuentra_las_que_hablan_de_algo(self):
        for tema, cuantas in ("mi dentista", 1), ("mi examen", 1), ("soy alérgico al maní", 1), ("eso", 0), ("el examen de redes", 0):
            with self.subTest(tema):
                self.assertEqual(len(agenda.sobre(tema, self.NOTAS)), cuantas)


if __name__ == "__main__":
    unittest.main()
