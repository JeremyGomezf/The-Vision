import tempfile
import time
import unittest
from datetime import datetime, timedelta
from email.utils import formatdate
from pathlib import Path
from unittest.mock import patch

from tests import apoyo  # noqa: F401  (que las pruebas no toquen el índice de nadie)
from vision import buscador, config, internet, rastreador
from vision.buscador import Pregunta, limpia, tema
from vision.catalogo import Catalogo

WIKI = "https://es.wikipedia.org/wiki/"
SITIOS = [("uno.com", "noticias", "https://uno.com/rss", ""), ("dos.com", "noticias", "https://dos.com/rss", ""), ("recetas.com", "recetas", "", "")]
LARGO = "Es un texto largo que cuenta muchas otras cosas de lo mismo, para que se parezca al primer párrafo de una página de verdad, de las que se leen enteras."


class LaPregunta(unittest.TestCase):
    def test_se_queda_con_la_parte_que_pregunta(self):
        for dicho, queda in (
            ("no no, en que año fue creado sql server, no pierdas el hilo", "en que año fue creado sql server"), ("oye vision, ¿quién escribió Huasipungo?", "quién escribió Huasipungo"),
            ("búscame en internet los mejores celulares por favor", "los mejores celulares"), ("Hola. ¿Cuándo nació Messi? Gracias.", "Cuándo nació Messi"),
        ):
            with self.subTest(dicho):
                self.assertEqual(limpia(dicho), queda)

    def test_sabe_de_que_trata(self):
        for dicho, trata in (
            ("¿Cuándo fue creado SQL Server?", "SQL Server"), ("SQL Server fue creado en 2026?", "SQL Server"), ("¿cuántos habitantes tiene Machala?", "Machala"),
            ("¿Quién fue Machado?", "Machado"), ("¿En qué año se independizó Ecuador?", "Ecuador"), ("en que año GTA 6 salió", "GTA 6"), ("Barcelona hoy", "Barcelona"),
            ("¿Cuál es la capital de Mongolia?", "capital de Mongolia"), ("¿y en qué año?", ""), ("¿quién lo creó?", ""), ("¿cuándo?", ""),
        ):
            with self.subTest(dicho):
                self.assertEqual(tema(dicho), trata)

    def test_que_busca_y_como_se_podria_llamar_su_articulo(self):
        self.assertEqual(Pregunta("¿quién inventó la bombilla?").con_todo(), "bombilla invención")
        self.assertEqual(Pregunta("¿quién dirigió El Padrino?").nombres(), ["Padrino", "El Padrino"])
        self.assertIn("Manabí", Pregunta("¿cuál es la capital de Manabí?").nombres())
        for dicho, articulo in ("¿cuál es la capital de Los Ríos?", "Provincia de Los Ríos"), ("capital de bolivar", "Provincia de Bolívar (Ecuador)"):  # las de aquí
            with self.subTest(dicho):
                self.assertEqual(Pregunta(dicho).nombres()[0], articulo)
        for dicho, cargo in ("¿quién es el alcalde de Machala?", True), ("¿quién es Messi?", False), ("¿quién es el que canta?", False):
            with self.subTest(dicho):
                self.assertEqual(Pregunta(dicho).cargo, cargo)

    def test_sabe_si_puede_haber_cambiado(self):
        for dicho, cambia in (
            ("¿quién es el papa?", True), ("¿cuánto cuesta un iPhone 17?", True), ("¿cuántos habitantes tiene Ecuador?", True), ("¿quién ganó hoy?", True),
            ("¿quién fue Bolívar?", False), ("¿cuándo nació el papa Francisco?", False),
        ):
            with self.subTest(dicho):
                self.assertEqual(Pregunta(dicho).de_ahora, cambia)


class LaPagina(unittest.TestCase):
    def test_la_ficha_y_las_listas_quedan_en_un_renglon(self):
        """Sueltos, «• Total | 288 072 hab.» no dice de qué, y «- fiebre», tampoco."""
        texto = f"Tipo | Ciudad\nPoblación (2022)\n• Total | 288 072 hab.\nAlcalde; Capital de | Darío Macas; El Oro\n{LARGO}\n\n# Historia\n\nLos síntomas son:\n- fiebre\n- tos\nFoto: Juan"
        self.assertEqual(buscador._trozos(texto), [
            ("", "Tipo: Ciudad", True), ("", "Población (2022): Total: 288 072 hab.", True), ("", "Alcalde: Darío Macas", True),
            ("", "Capital de: El Oro", True), ("", LARGO, False),
            ("Historia", "Los síntomas son: fiebre; tos", False),
        ])

    def test_de_un_parrafo_largo_salen_varios(self):
        trozos = [trozo for _, trozo, _ in buscador._trozos(" ".join([LARGO] * 8))]
        self.assertGreater(len(trozos), 2)
        self.assertLessEqual(max(map(len, trozos)), 450)


class Buscar(unittest.TestCase):
    """Con una Wikipedia y unos sitios de mentira."""

    def setUp(self):
        temporal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporal.cleanup)
        for objeto, nombre, valor in (
            (config, "BUSCADOR", Path(temporal.name) / "prueba.db"), (rastreador, "sitios", lambda: SITIOS), (buscador, "_pedidos", {}), (buscador, "BASTA", 0.5),
            (internet, "bajar", self.bajar), (internet, "texto_de", self.texto_de), (internet, "articulos", self.articulos), (buscador.time, "sleep", self.esperar),
        ):
            parche = patch.object(objeto, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.paginas, self.titulares, self.articulos_de, self.leyo, self.espero, self.fallan = {}, {}, {}, [], [], []

    def bajar(self, direccion, *_):
        return self.titulares.get(direccion, "")

    def esperar(self, segundos):
        self.espero.append(segundos)

    def texto_de(self, direccion, *_):
        self.leyo.append(direccion)
        if self.fallan:
            raise self.fallan.pop()
        if direccion not in self.paginas:
            raise ValueError("esa página no se puede leer: contestó 404")
        return (*self.paginas[direccion], {})

    def articulos(self, texto, nombres=(), **_):
        for palabra, titulos in self.articulos_de.items():
            if palabra in texto.lower():
                return [(titulo, WIKI + titulo.replace(" ", "_"), "", titulo.lower() in {uno.lower() for uno in nombres}) for titulo in titulos], ""
        return [], ""

    def anotar(self, sitio, *paginas):
        catalogo = Catalogo()
        catalogo.anotar(sitio, dict(uno[:2] for uno in SITIOS)[sitio], paginas)
        catalogo.cerrar()

    def wikipedia(self, titulo, texto):
        self.articulos_de.setdefault(titulo.split()[0].lower(), []).append(titulo)
        self.paginas[WIKI + titulo.replace(" ", "_")] = f"{titulo} - Wikipedia, la enciclopedia libre", texto

    def test_encuentra_el_dato_y_dice_de_donde(self):
        self.wikipedia("Metrovía", f"Inauguración | 30 de julio de 2006\nTipo | Autobús\nSede | Guayaquil\n{LARGO}\nTiene muchas estaciones.")
        hallado = buscador.buscar("¿en qué año se inauguró la Metrovía?")
        [(titulo, direccion, _, dice)] = buscador.partes(hallado)
        self.assertEqual((titulo, direccion), ("Metrovía", f"{WIKI}Metrovía"))
        self.assertTrue(dice.startswith("Inauguración: 30 de julio de 2006"), dice)
        self.assertEqual(buscador.sitio(direccion), "wikipedia.org")

    def test_no_lee_dos_veces_la_misma_pagina(self):
        self.wikipedia("Metrovía", f"La Metrovía es un sistema de autobuses que se inauguró en 2006. {LARGO}")
        for _ in range(2):
            self.assertIn("2006", buscador.buscar("¿en qué año se inauguró la Metrovía?"))
        self.assertEqual(len(self.leyo), 1)

    def test_quien_ocupa_un_cargo_lo_dice_la_ficha(self):
        """El texto nombra a todos los que lo fueron, y el modelo elegía a cualquiera."""
        self.wikipedia("Machala", (
            f"Tipo | Ciudad\nPaís | Ecuador\nAlcalde | Darío Macas\nMachala es una ciudad del Ecuador. {LARGO}\n\n# Historia\n\n"
            f"El alcalde de Machala fue por muchos años Mario Minuche, y el alcalde cambió la ciudad. {LARGO}"
        ))
        [(*_, dice)] = buscador.partes(buscador.buscar("¿quién es el alcalde de Machala?"))
        self.assertTrue(dice.startswith("Alcalde: Darío Macas"), dice)

    def test_la_edad_tambien(self):
        self.wikipedia("Shakira", (
            f"Nacimiento | 2 de febrero de 1977 (49 años)\nPaís | Colombia\nOcupación | Cantante\n{LARGO}\nShakira, a los diez años de edad, ya cantaba.\n"
            f"A los catorce años de edad, Shakira publicó su primer disco. {LARGO}"
        ))
        for pregunta in "¿qué edad tiene Shakira?", "cuantos años tiene Shakira":
            with self.subTest(pregunta):
                [(*_, dice)] = buscador.partes(buscador.buscar(pregunta))
                self.assertTrue(dice.startswith("Nacimiento: 2 de febrero de 1977 (49 años)"), dice)

    def test_tambien_lee_los_sitios_que_rastreo(self):
        self.anotar("recetas.com", ("https://recetas.com/bolon-de-verde", "", "", ""), ("https://recetas.com/seco-de-pollo", "", "", ""))
        self.paginas["https://recetas.com/bolon-de-verde"] = "Bolón de verde - Recetas", f"El bolón de verde se hace con plátano verde, queso y chicharrón. {LARGO}"
        hallado = buscador.partes(buscador.buscar("cómo se hace el bolón de verde"))
        self.assertEqual([(titulo, direccion) for titulo, direccion, *_ in hallado], [("Bolón de verde", "https://recetas.com/bolon-de-verde")])
        self.assertIn("chicharrón", hallado[0][3])

    def test_si_la_pagina_ya_no_existe_la_quita_del_indice(self):
        self.anotar("recetas.com", ("https://recetas.com/bolon-de-verde", "", "", ""))
        self.assertTrue(buscador.buscar("bolón de verde").startswith(buscador.NADA[:12]))
        catalogo = Catalogo()
        self.assertEqual(catalogo.cuantas(), 0)
        catalogo.cerrar()

    def test_si_esta_mal_escrito_busca_como_se_escribe(self):
        self.wikipedia("Microsoft SQL Server", f"Lanzamiento inicial | 1989\nAutor | Microsoft\nTipo | Base de datos\n{LARGO}")
        buenas = self.articulos_de.pop("microsoft")

        def articulos(texto, nombres=(), **_):
            return ([], "sql server") if "sever" in texto else ([(titulo, WIKI + titulo.replace(" ", "_"), "", False) for titulo in buenas], "")

        with patch.object(internet, "articulos", articulos):
            self.assertIn("Lanzamiento inicial: 1989", buscador.buscar("en que año salio sql sever"))

    def test_si_le_piden_esperar_poco_espera_y_si_no_lo_dice(self):
        self.wikipedia("Metrovía", f"La Metrovía es un sistema de autobuses que se inauguró en 2006. {LARGO}")
        self.fallan = [internet.Despacio(3)]
        self.assertIn("2006", buscador.buscar("¿en qué año se inauguró la Metrovía?"))
        self.assertEqual(self.espero, [3])
        catalogo = Catalogo()
        catalogo.olvidar()  # para que tenga que leerla otra vez
        catalogo.cerrar()
        self.fallan = [internet.Despacio(90)]
        with self.assertRaises(internet.Despacio):
            buscador.buscar("¿en qué año se inauguró la Metrovía?")

    def test_un_recuerdo_vale_si_esta_escrito_hablando_de_eso(self):
        self.wikipedia("Metrovía", f"La Metrovía es un sistema de autobuses que se inauguró en 2006. {LARGO}\nEn 1998 hubo otra cosa en la ciudad.")
        pregunta, pagina = "¿en qué año se inauguró la Metrovía?", [f"{WIKI}Metrovía"]
        buscador.buscar(pregunta)
        for dato, vale in ("2006", True), ("En 1998", False), ("2010", False), ("no sé", False):
            with self.subTest(dato):
                self.assertEqual(bool(buscador.respaldo(dato, pregunta, pagina)), vale)

    def test_las_noticias_que_cuentan_varios_van_primero(self):
        def hace(horas):
            return formatdate(time.time() - horas * 3600)

        nota = "<item><title>{}</title><link>https://{}/{}</link><pubDate>{}</pubDate></item>"
        self.titulares = {
            "https://uno.com/rss": "<rss>" + nota.format("Festival de cometas llena la playa", "uno.com", "cometas", hace(0)) + nota.format(
                "El volcán Cotopaxi emite ceniza sobre Quito", "uno.com", "volcan", hace(5)),
            "https://dos.com/rss": "<rss>" + nota.format("Ceniza del volcán Cotopaxi cae en Quito", "dos.com", "ceniza", hace(4)) + nota.format(
                "Una noticia de hace mucho", "dos.com", "vieja", hace(200)),
        }
        self.assertEqual([titulo for titulo, *_ in buscador.noticias("¿qué noticias hay hoy?")], ["Ceniza del volcán Cotopaxi cae en Quito", "Festival de cometas llena la playa"])
        self.assertEqual([titulo for titulo, *_ in buscador.noticias("noticias de cometas")], ["Festival de cometas llena la playa"])
        self.assertEqual(buscador.noticias("¿quién fue Bolívar?"), [])

    def test_dice_cuando_fue(self):
        hoy = datetime.now()
        for fecha, dice in (f"{hoy:%Y-%m-%d} 16:46", "hoy a las 16:46"), (f"{hoy - timedelta(days=1):%Y-%m-%d}", "ayer"), ("2024-12-25", "25 de diciembre"):
            with self.subTest(fecha):
                self.assertEqual(buscador.cuando(fecha), dice)


if __name__ == "__main__":
    unittest.main()
