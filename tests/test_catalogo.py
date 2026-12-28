import tempfile
import unittest
from pathlib import Path

from vision.catalogo import Catalogo, palabras_de


class ElIndice(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporal.cleanup)
        self.catalogo = Catalogo(Path(temporal.name) / "prueba.db")
        self.addCleanup(self.catalogo.cerrar)

    def direcciones(self, *datos, **mas):
        return [fila[0] for fila in self.catalogo.buscar(*datos, **mas)]

    def test_de_que_trata_se_saca_de_la_direccion(self):
        self.assertEqual(palabras_de("https://a.com/recetas/bolon-de-verde.html?x=1").split(), ["recetas", "bolon", "de", "verde"])
        self.catalogo.anotar("a.com", "recetas", [("https://a.com/bolon-de-verde", "", "", ""), ("https://a.com/seco-de-pollo", "", "", "")])
        self.assertEqual(self.direcciones(["bolon"]), ["https://a.com/bolon-de-verde"])

    def test_no_anota_dos_veces_y_se_queda_con_la_que_trae_titulo(self):
        pagina = "https://a.com/nota-uno"
        for titulo in "", "El volcán despierta", "":
            self.catalogo.anotar("a.com", "noticias", [(pagina, "2026-12-27", titulo, "")])
        self.assertEqual([(fila[0], fila[1]) for fila in self.catalogo.buscar(["volcan"])], [(pagina, "El volcán despierta")])
        self.assertEqual(self.catalogo.cuantas(), 1)
        self.catalogo.quitar(pagina)
        self.assertEqual(self.catalogo.cuantas(), 0)
        self.catalogo.anotar("a.com", "noticias", [(pagina, "2026-12-27", titulo, "") for titulo in ("", "El volcán despierta", "")])  # juntas
        self.assertEqual([fila[1] for fila in self.catalogo.buscar(["nota"])], ["El volcán despierta"])

    def test_primero_lo_que_mas_coincide_o_lo_mas_nuevo(self):
        self.catalogo.anotar("a.com", "", [("https://a.com/lluvia", "2026-12-01", "", ""), ("https://a.com/lluvia-en-machala", "2026-12-20", "", "")])
        self.catalogo.anotar("b.com", "", [("https://b.com/lluvia-ayer", "2026-12-26", "", "")])
        self.assertEqual(self.direcciones(["lluvi", "machal"])[0], "https://a.com/lluvia-en-machala")
        self.assertEqual(self.direcciones(["lluvi"], desde="2026-12-10"), ["https://b.com/lluvia-ayer", "https://a.com/lluvia-en-machala"])
        self.assertEqual(self.direcciones(["lluvi"], desde="2026-12-10", sitios=["a.com"]), ["https://a.com/lluvia-en-machala"])

    def test_pesa_mas_la_palabra_que_sale_menos(self):
        self.catalogo.anotar("a.com", "", [(f"https://a.com/ecuador-{i}", "", "", "") for i in range(30)] + [("https://a.com/encebollado", "", "", "")])
        rareza = self.catalogo.rareza(["ecuador", "encebollad"])
        self.assertGreater(rareza["encebollad"], rareza["ecuador"])

    def test_guarda_lo_leido_y_lo_olvida_si_se_lo_piden(self):
        self.catalogo.anotar("a.com", "", [("https://a.com/uno", "", "", "")])
        self.catalogo.guardar_leida("https://a.com/uno", "Uno", "texto")
        self.catalogo.guardar_pedida("Manuela Sáenz", [[["Manuela", "https://…", "", True]], ""])
        self.assertEqual(self.catalogo.leida("https://a.com/uno", 1), ("Uno", "texto"))
        self.assertIsNone(self.catalogo.leida("https://a.com/uno", 0))  # ya pasó el rato
        self.assertEqual(self.catalogo.pedida("manuela sáenz")[1], "")
        self.catalogo.olvidar()  # qué leyó dice de qué hablaban; el índice de los sitios, no
        self.assertEqual((self.catalogo.ya_leidas(), self.catalogo.pedida("Manuela Sáenz"), self.catalogo.cuantas()), ([], None, 1))


if __name__ == "__main__":
    unittest.main()
