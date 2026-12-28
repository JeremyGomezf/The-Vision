import unittest

from vision import fonemas, mi_voz


def dicho(texto):
    """Los sonidos en una línea, con un acento después de la vocal fuerte: «guardé» es _gwarDe'_"""
    return "".join(s.letra + "'" * (s.letra in fonemas.VOCALES and s.fuerza) for s in fonemas.sonidos(texto))


class Sonidos(unittest.TestCase):
    def test_como_suena_cada_palabra(self):
        casos = {
            "guerra": "_ge'Ra_", "pingüino": "_pingwi'no_", "huevo": "_we'Bo_", "ñandú": "_Nandu'_", "rey": "_Re'j_",
            "exacto": "_eksa'kto_", "México": "_me'xiko_", "psicología": "_sikoloxi'a_", "ciudad": "_sjuDa'D_", "chévere": "_Ce'Bere_",
            "guarde": "_gwa'rDe_", "guardé": "_gwarDe'_", "hacia": "_a'sja_", "hacía": "_asi'a_", "Vision": "_bi'Son_",
        }
        for escrito, sonidos in casos.items():
            with self.subTest(escrito):
                self.assertEqual(dicho(escrito), sonidos)

    def test_lo_que_cambia_al_juntar_palabras(self):
        """Por eso se graban frases y no el abecedario: la n de «un beso» suena m, y «los siete» tiene una sola s."""
        self.assertEqual(dicho("un beso"), "_umbe'so_")
        self.assertEqual(dicho("los siete"), "_losje'te_")
        self.assertEqual(dicho("un dedo, el lobo"), "_unde'Do_elo'Bo_")

    def test_lo_que_se_escribe_distinto_de_como_se_dice(self):
        casos = {
            "21 páginas": "veintiuna páginas", "21": "veintiuno", "$1,234.50": "mil doscientos treinta y cuatro dólares con cincuenta",
            "$1": "un dólar", "15:00": "quince en punto", "3:05": "tres cero cinco", "25 °C": "veinticinco grados", "1 h": "una hora",
            "10-15 min": "diez a quince minutos", "siglo XXI": "siglo veintiuno", "1 000 000": "un millón", "100 %": "cien por ciento",
            "0991234567": "cero nueve nueve uno dos tres cuatro cinco seis siete", "3.14": "tres punto catorce",
            "1.º lugar": "primero lugar", "-5": "menos cinco", "notas.txt": "notas punto txt", "300 personas": "trescientas personas",
        }
        for escrito, leido in casos.items():
            with self.subTest(escrito):
                self.assertEqual(" ".join(fonemas.normal(escrito).split()), leido)

    def test_solo_sube_al_final_si_se_contesta_con_si_o_no(self):
        for texto, final in (
            ("¿Vienes?", fonemas.PREGUNTA), ("Listo. ¿Quieres que siga?", fonemas.PREGUNTA), ("vienes?", fonemas.PREGUNTA),
            ("¿Qué hora es?", fonemas.PUNTO), ("¿Y a qué hora?", fonemas.PUNTO), ("Vienes.", fonemas.PUNTO), ("Vienes", fonemas.PUNTO),
        ):
            with self.subTest(texto):
                self.assertEqual(fonemas.sonidos(texto)[-1].fuerza, final)

    def test_con_cualquier_cosa_escrita_devuelve_sonidos_que_existen(self):
        for texto in "", "😀", "...", "¿?", "x² + 1 = ½", "C++", "https", "a", "y", "USB", "straße", "日本", "\n\n", "1" * 40, "-", "ü", "''":
            with self.subTest(texto):
                letras = [s.letra for s in fonemas.sonidos(texto)]
                self.assertLessEqual(set(letras), fonemas.SONIDOS)
                self.assertEqual((letras[0], letras[-1]), ("_", "_"))


class Frases(unittest.TestCase):
    """Las que se leen para prestarle la voz."""

    def test_traen_todos_los_sonidos_desde_las_primeras(self):
        self.assertEqual({s.letra for frase in mi_voz.FRASES[: mi_voz.MINIMO] for s in fonemas.sonidos(frase)}, fonemas.SONIDOS)

    def test_se_leen_de_corrido(self):
        self.assertEqual(len(mi_voz.FRASES), len(set(mi_voz.FRASES)))
        for frase in mi_voz.FRASES:
            with self.subTest(frase):
                self.assertTrue(1 < mi_voz.duracion(frase) < 8)
                self.assertEqual(frase, frase.strip())
                self.assertNotRegex(frase, r"\d")  # en letras: cada quien leería una cifra a su manera
