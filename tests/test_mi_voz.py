import json
import math
import sys
import tempfile
import unittest
from array import array
from pathlib import Path
from unittest.mock import patch

import boca
from vision import config, cortes, fonemas, mi_voz, senal, voz, voz_propia

FRASES = (
    "La mesa del niño está limpia.", "Mi perro come pan con queso.", "¿Quieres una taza de café?", "El gato duerme en la silla.",
    "Tengo mucho sueño, me voy.", "Pasa por la tienda de Rosa.",
)


def grabacion(frase, **como):
    return senal.escribir(boca.decir(frase, **como)[0])


class Senal(unittest.TestCase):
    def test_mide_que_tan_aguda_es_la_voz(self):
        for hercios in 90, 180, 300:
            muestras = array("h", (int(6000 * math.sin(2 * math.pi * hercios * i / senal.HERCIOS) ** 9) for i in range(senal.HERCIOS // 4)))
            tonos = senal.tonos(muestras)[5:-15]
            with self.subTest(hercios):
                self.assertTrue(all(abs(tono - hercios) < 4 for tono in tonos), tonos)

    def test_el_silencio_no_tiene_tono(self):
        self.assertEqual(set(senal.tonos(array("h", [0, 1] * 4000))), {0})

    def test_guarda_y_lee_igual(self):
        muestras = array("h", [0, 1, -2, 32767, -32768])
        self.assertEqual(senal.leer(senal.escribir(muestras)), muestras)

    def test_no_acepta_otra_clase_de_sonido(self):
        with patch.object(senal, "HERCIOS", 16000):
            otro = senal.escribir(array("h", [0] * 100))
        for datos in otro, b"", b"esto no es sonido":
            with self.subTest(datos[:20]), self.assertRaises(ValueError):
                senal.leer(datos)


class Voces(unittest.TestCase):
    """Seis frases dichas por una boca de mentira. Se arma la voz una sola vez: tarda unos segundos."""

    @classmethod
    def setUpClass(cls):
        parche = patch.object(cortes, "VUELTAS", 4)  # con tan pocas frases alcanza
        parche.start()
        cls.addClassCleanup(parche.stop)
        cls.dichas = [boca.decir(frase, semilla=n) for n, frase in enumerate(FRASES)]
        cls.tomas = [voz_propia.preparar(frase, senal.escribir(muestras)) for frase, (muestras, _) in zip(FRASES, cls.dichas)]
        cls.guardado = voz_propia.armar(cls.tomas)
        cls.voz = voz_propia.VozPropia(*cls.guardado)

    def test_encuentra_donde_empieza_cada_sonido(self):
        lejos = [
            abs(pieza[2] - desde) / senal.HERCIOS
            for toma, (_, lugares) in zip(self.guardado[0]["grabadas"], self.dichas) if len(toma["piezas"]) == len(lugares)
            for pieza, (_, desde, _) in list(zip(toma["piezas"], lugares))[1:]
        ]
        self.assertGreater(len(lejos), 100)
        self.assertLess(sorted(lejos)[len(lejos) * 9 // 10], 0.03)  # 9 de cada 10, a menos de 30 milisegundos

    def test_lo_que_grabo_entero_suena_entero(self):
        pedidos, elegidos = self.voz.elegir(FRASES[1])
        self.assertEqual(len(self.voz._tramos(pedidos, elegidos)), 1)
        lugares = self.dichas[1][1]
        dura = lugares[-1][1] - lugares[0][2] + 2 * voz_propia.ORILLA  # del primer sonido al último, con su orilla de silencio
        self.assertAlmostEqual(len(self.voz.decir(FRASES[1])), dura, delta=0.05 * senal.HERCIOS)

    def test_dice_frases_que_nunca_grabo(self):
        for frase, sonidos in (("El perro de la tienda duerme.", 24), ("¿Rosa quiere queso?", 14), ("Zapato, kiwi, 25 % y whisky.", 45)):
            with self.subTest(frase):
                dicha = self.voz.decir(frase)
                self.assertTrue(0.04 * sonidos < len(dicha) / senal.HERCIOS < 0.2 * sonidos)
                self.assertGreater(voz_propia.fuerza(dicha), 300)
        self.assertEqual(len(self.voz.decir("😀 ...")), 0)

    def test_mas_rapido_y_mas_lento(self):
        lenta, normal, rapida = (len(self.voz.decir("Mi perro duerme en la mesa.", velocidad)) for velocidad in (-10, 0, 10))
        self.assertLess(rapida * 1.4, normal)
        self.assertLess(normal * 1.4, lenta)

    def test_guardada_y_abierta_suena_igual(self):
        with tempfile.TemporaryDirectory() as carpeta:
            voz_propia.guardar(Path(carpeta), *self.guardado)
            self.assertEqual(voz_propia.abrir(Path(carpeta)).decir("Rosa come pan."), self.voz.decir("Rosa come pan."))

    def test_no_usa_lo_que_leyo_mal(self):
        """Si al leer se saltó una palabra o dijo otra, esos sonidos no son lo que dice la frase."""
        otra = "Las nueve chicas juegan fútbol siempre."
        cambiada = "El gato come queso en la silla."  # decía «duerme»
        mal = {2: otra, 3: cambiada}
        tomas = [
            voz_propia.preparar(FRASES[n], grabacion(mal[n], semilla=n)) if n in mal else toma for n, toma in enumerate(self.tomas)
        ]
        datos, _ = voz_propia.armar(tomas)
        usadas = {toma["frase"]: "".join(pieza[0] for pieza in toma["piezas"]) for toma in datos["grabadas"]}
        self.assertNotIn(FRASES[2], usadas)
        self.assertIn(voz_propia.AJENO, usadas[FRASES[3]])
        self.assertTrue(usadas[FRASES[3]].startswith("_elGato"), usadas[FRASES[3]])  # lo que sí dijo, sirve
        self.assertEqual(sum(voz_propia.AJENO in sonidos for sonidos in usadas.values()), 1)


class Grabaciones(unittest.TestCase):
    FRASE = "Hola, ¿en qué te ayudo?"

    def setUp(self):
        temporal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name) / "mi-voz"
        parche = patch.object(config, "MI_VOZ", self.carpeta)
        parche.start()
        self.addCleanup(parche.stop)

    def test_guarda_solo_lo_que_sirve_y_dice_por_que_no(self):
        limpia, _ = boca.decir(self.FRASE)
        for grabada, problema in (
            (array("h", [3, -3] * 3000), "No alcancé"),
            (array("h", [3, -3] * 30000), "muy bajito"),
            (boca.decir(self.FRASE, fuerza=120, ruido=2)[0], "muy bajito"),
            (boca.decir(self.FRASE, ruido=900)[0], "ruido de fondo"),
            (array("h", (max(-32768, min(32767, m * 9)) for m in limpia)), "demasiado fuerte"),
            (limpia[: len(limpia) // 3], "completa"),
            (limpia * 4, "Duró demasiado"),
        ):
            with self.subTest(problema):
                self.assertIn(problema, mi_voz.guardar("Ana", self.FRASE, senal.escribir(grabada)))
        self.assertFalse(self.carpeta.exists())
        self.assertEqual(mi_voz.guardar("Ana", self.FRASE, senal.escribir(limpia)), "")
        self.assertEqual(mi_voz.estado("Ana")["hechas"], [mi_voz.FRASES.index(self.FRASE)])

    def test_quita_el_silencio_que_sobra(self):
        limpia, _ = boca.decir(self.FRASE)
        larga = array("h", [0] * 40000) + limpia + array("h", [0] * 40000)
        self.assertEqual(mi_voz.guardar("Ana", self.FRASE, senal.escribir(larga)), "")
        self.assertLess(len(senal.leer(mi_voz.grabadas(self.carpeta / "Ana")[self.FRASE].read_bytes())), len(limpia) + 2400)

    def test_repetir_una_frase_no_pisa_otra(self):
        datos = grabacion(self.FRASE)
        otra = mi_voz.FRASES[1]
        with patch.object(mi_voz, "revisar", return_value=("", 0, 24000)):
            for frase in self.FRASE, otra, self.FRASE:
                mi_voz.guardar("Ana", frase, datos)
        self.assertEqual({frase: ruta.name for frase, ruta in mi_voz.grabadas(self.carpeta / "Ana").items()}, {self.FRASE: "001.wav", otra: "002.wav"})

    def test_la_voz_de_uno_no_pisa_la_de_otro(self):
        """La primera quedó suelta en `mi-voz/`, de antes de que hubiera varias."""
        self.carpeta.mkdir()
        (self.carpeta / "001.wav").write_bytes(b"la de Ana")
        (self.carpeta / "001.txt").write_text(self.FRASE, encoding="utf-8")
        self.assertEqual(mi_voz.voces(), {voz_propia.NOMBRE: self.carpeta})
        (self.carpeta / "nombre.txt").write_text("Ana\n", encoding="utf-8")
        with patch.object(mi_voz, "revisar", return_value=("", 0, 24000)):
            mi_voz.guardar("José Luis", self.FRASE, grabacion(self.FRASE))
            mi_voz.guardar(" jose  luis ", mi_voz.FRASES[1], grabacion(self.FRASE))  # es él mismo, escrito distinto
        self.assertEqual(mi_voz.voces(), {"Ana": self.carpeta, "José Luis": self.carpeta / "José Luis"})
        self.assertEqual((self.carpeta / "001.wav").read_bytes(), b"la de Ana")
        self.assertEqual((len(mi_voz.estado("ana")["hechas"]), len(mi_voz.estado("José Luis")["hechas"])), (1, 2))
        self.assertEqual((mi_voz.estado("ANA")["nombre"], mi_voz.estado("Eva")["nombre"], mi_voz.estado("Eva")["hechas"]), ("Ana", "Eva", []))
        self.assertEqual(mi_voz.listas(), {})  # ninguna está armada

    def test_sigue_con_la_que_quedo_a_medias(self):
        self.assertEqual((mi_voz.estado()["nombre"], mi_voz.estado()["hechas"]), ("", []))
        with patch.object(mi_voz, "FRASES", mi_voz.FRASES[:2]), patch.object(mi_voz, "revisar", return_value=("", 0, 24000)):
            mi_voz.guardar("Ana", self.FRASE, grabacion(self.FRASE))
            self.assertEqual((mi_voz.estado()["nombre"], mi_voz.estado()["hechas"]), ("Ana", [0]))
            mi_voz.guardar("Ana", mi_voz.FRASES[1], grabacion(self.FRASE))
            self.assertEqual((mi_voz.estado()["nombre"], mi_voz.estado()["hechas"]), ("", []))  # completa: lo que sigue es otra

    def test_el_nombre_no_sale_de_su_carpeta(self):
        for nombre in "", "..", "../fuera", "a/b", "a\\b", "C:", "con", "NUL", "x" * 21, ".oculta", "Ana.", "¿quién?":
            with self.subTest(nombre), self.assertRaisesRegex(ValueError, "sin signos"):
                mi_voz.guardar(nombre, self.FRASE, grabacion(self.FRASE))
        self.assertFalse(self.carpeta.exists())
        for nombre in "Ñandú", "Ana 2", "Connie", "J":
            with self.subTest(nombre):
                self.assertEqual(mi_voz.buscar(nombre), (nombre, self.carpeta / nombre))

    def test_cada_quien_suma_las_suyas(self):
        self.assertEqual(mi_voz.frases(self.carpeta), mi_voz.FRASES)
        self.carpeta.mkdir()
        (self.carpeta / "frases.txt").write_text(f"\nuy no, eso no\n{self.FRASE}\nuy no, eso no\n...\nqué cool\n", encoding="utf-8")
        todas = mi_voz.frases(self.carpeta)
        self.assertEqual(todas[mi_voz.BASTANTE : mi_voz.BASTANTE + 2], ["uy no, eso no", "qué cool"])
        self.assertEqual(len(todas), len(mi_voz.FRASES) + 2)
        with self.assertRaises(ValueError):
            mi_voz.guardar("Ana", "una que nadie pidió", grabacion(self.FRASE))

    def test_de_las_grabaciones_a_hablar(self):
        suya = self.carpeta / "Ana"
        suya.mkdir(parents=True)
        for n, frase in enumerate(FRASES[:4]):
            (suya / f"{n + 1:03}.wav").write_bytes(grabacion(frase, semilla=n))
            (suya / f"{n + 1:03}.txt").write_text(frase, encoding="utf-8")
        (suya / "009.wav").write_bytes(b"a medias")  # sin su texto, no cuenta
        avance = list(mi_voz.armar("ana"))
        self.assertEqual((avance, avance[-1]), (sorted(avance), 1.0))
        with patch.object(sys, "platform", "linux"):  # aunque no haya ninguna voz de Windows
            esta = voz.Voz()
            self.assertEqual(esta.preparar(), ["Ana"])
            muestras = senal.leer(esta.sintetizar("El perro come.", "Ana", 0))
            self.assertGreater(len(muestras), senal.HERCIOS // 2)
            datos = json.loads((suya / "voz.json").read_text(encoding="utf-8"))
            (suya / "voz.json").write_text(json.dumps(datos | {"grabadas": datos["grabadas"][:2]}), encoding="utf-8")
            esta.sintetizar("El perro come.")
            self.assertEqual(len(esta._propia("Ana").tomas), 2)  # la armó otra vez: usa la nueva

    def test_sin_grabaciones_lo_explica(self):
        with self.assertRaisesRegex(ValueError, "No pude armar la voz"):
            list(mi_voz.armar("Ana"))


class Cortes(unittest.TestCase):
    def test_una_pausa_que_no_hizo_no_estorba(self):
        """Dice «hola en qué te ayudo», de corrido, y la frase tiene una coma."""
        corrida, _ = boca.decir("Hola en qué te ayudo")
        frase, _, medida = voz_propia.preparar("Hola, en qué te ayudo", senal.escribir(corrida))
        sonidos = fonemas.sonidos(frase)
        ((partes, *_),) = cortes.cortar([(medida, sonidos)])
        pausa = next(i for i, s in enumerate(sonidos) if i and s.letra == "_")
        desde, hasta = partes.get(pausa, (0, 0))
        self.assertLess((hasta - desde) * senal.PASO / senal.HERCIOS, 0.06)
