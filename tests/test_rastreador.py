import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vision import config, internet, rastreador
from vision.catalogo import Catalogo

ROBOTS = """User-agent: OtroRobot
Disallow: /

User-agent: *
Crawl-delay: 2
Disallow: /privado/
Allow: /privado/aviso
Disallow: /*.pdf$
Sitemap: https://a.com/mapa.xml
"""
INDICE = "<sitemapindex>{}</sitemapindex>"
MAPA = "<urlset>{}</urlset>"


def loc(direccion, fecha="", etiqueta="url"):
    return f"<{etiqueta}><loc>{direccion}</loc>{f'<lastmod>{fecha}</lastmod>' if fecha else ''}</{etiqueta}>"


class Reglas(unittest.TestCase):
    def test_hace_caso_a_lo_que_pide_cada_sitio(self):
        reglas = rastreador.Reglas(ROBOTS)
        for ruta, deja in ("/", True), ("/recetas/bolon", True), ("/privado/x", False), ("/privado/aviso-1", True), ("/a/b.pdf", False), ("/a/b.pdf.html", True):
            with self.subTest(ruta):
                self.assertEqual(reglas.permite(f"https://a.com{ruta}"), deja)
        self.assertEqual((reglas.pausa, reglas.mapas), (2, ["https://a.com/mapa.xml"]))

    def test_si_lo_nombran_a_el_vale_lo_suyo(self):
        reglas = rastreador.Reglas(f"User-agent: *\nDisallow:\n\nUser-agent: x\nUser-agent: {rastreador.NUESTRO}\nDisallow: /")
        self.assertFalse(reglas.permite("https://a.com/"))
        self.assertTrue(rastreador.Reglas("").permite("https://a.com/lo-que-sea"))


class Mapas(unittest.TestCase):
    def test_los_tres_que_publican_los_sitios(self):
        self.assertEqual(rastreador.leer_mapa(INDICE.format(loc("https://a.com/1.xml", "2026-12-01", "sitemap"))), ([("https://a.com/1.xml", "2026-12-01")], []))
        self.assertEqual(rastreador.leer_mapa(MAPA.format(loc("https://a.com/x?a=1&amp;b=2")))[1], [("https://a.com/x?a=1&b=2", "", "", "")])
        rss = (
            "<rss><channel><item><title><![CDATA[Llueve en Machala]]></title><link>https://a.com/llueve</link><pubDate>Sun, 27 Dec 2026 12:00:00 GMT</pubDate>"
            "<description>&lt;p&gt;Mucho.&lt;/p&gt;</description></item></channel></rss>"
        )
        [(direccion, fecha, titulo, resumen)] = rastreador.leer_mapa(rss)[1]
        self.assertEqual((direccion, titulo, resumen), ("https://a.com/llueve", "Llueve en Machala", "Mucho."))
        self.assertRegex(fecha, r"^2026-12-2[678] \d\d:\d\d$")  # en la hora de esta PC

    def test_solo_anota_lo_que_se_puede_leer(self):
        cualquiera = rastreador.re.compile("")
        for direccion, titulo, vale in (
            ("https://a.com/recetas/bolon-de-verde", "", True), ("https://a.com/tag/bolon", "", False), ("https://a.com/fotos/bolon", "", False),
            ("https://a.com/bolon.jpg", "", False), ("https://a.com/articles/cx2l8y1ee0po", "", False), ("https://a.com/articles/cx2l8y1ee0po", "Llueve", True),
        ):
            with self.subTest(direccion, titulo=titulo):
                self.assertEqual(rastreador.sirve(direccion, titulo, cualquiera), vale)

    def test_la_lista_de_sitios_se_entiende(self):
        sitios = rastreador.sitios()
        self.assertGreater(len(sitios), 20)
        for sitio, tema, titulares, encaja in sitios:
            with self.subTest(sitio):
                self.assertRegex(sitio, r"^[a-z\d.-]+\.[a-z]{2,}$")
                self.assertTrue(tema and (not titulares or titulares.startswith("https://")))
                rastreador.re.compile(encaja)


class UnaVuelta(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporal.cleanup)
        self.catalogo = Catalogo(Path(temporal.name) / "prueba.db")
        self.addCleanup(self.catalogo.cerrar)
        self.pedidas = []

    def recorrer(self, paginas):
        def bajar(direccion, *_):
            self.pedidas.append(direccion)
            if direccion not in paginas:
                raise ValueError("esa página no se puede leer: contestó 404")
            return paginas[direccion]

        with (
            patch.object(internet, "bajar", bajar), patch.object(rastreador, "PAUSA", 0), patch.object(rastreador, "sitios", return_value=[("a.com", "recetas", "", "")]),
            patch.object(rastreador.time, "sleep"),
        ):
            return rastreador.recorrer(self.catalogo, lambda _: None, dura=5)

    def test_sigue_los_mapas_y_no_repite_los_que_no_cambiaron(self):
        paginas = {
            "https://a.com/robots.txt": ROBOTS, "https://a.com/mapa.xml": INDICE.format(loc("https://a.com/1.xml", "2026-12-01", "sitemap")),
            "https://a.com/1.xml": MAPA.format(
                loc("https://a.com/bolon-de-verde", "2026-11-30") + loc("https://a.com/privado/secreto") + loc("https://otra.com/ajena") + loc("https://a.com/tag/verde")
            ),
        }
        self.assertEqual(self.recorrer(paginas), 1)  # ni lo prohibido, ni lo de otro sitio, ni lo que solo junta otras
        self.assertEqual([fila[0] for fila in self.catalogo.buscar(["bolon"])], ["https://a.com/bolon-de-verde"])
        self.assertFalse(rastreador.hace_falta(self.catalogo))
        self.pedidas.clear()
        self.recorrer(paginas)
        self.assertNotIn("https://a.com/1.xml", self.pedidas)

    def test_si_no_se_sabe_que_permite_no_entra(self):
        with patch.object(internet, "bajar", side_effect=ValueError("no hay internet")), patch.object(rastreador, "sitios", return_value=[("a.com", "x", "", "")]):
            self.assertEqual(rastreador.recorrer(self.catalogo, lambda _: None, dura=5), 0)
        self.assertTrue(rastreador.hace_falta(self.catalogo))

    def test_sin_internet_ni_lo_intenta(self):
        with patch.object(config, "INTERNET", False), patch.object(rastreador, "en_segundo_plano") as empezar:
            rastreador.al_dia()
        empezar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
