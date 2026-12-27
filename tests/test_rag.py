import math
import os
import re
import unittest
from array import array
from pathlib import Path
from unittest.mock import Mock, patch

from apoyo import ConCarpeta
from vision import config, conocimientos, lector, ollama, rag
from vision.texto import normalizar

TEMAS = "examen gato puerto celula receta".split()


def vectores(textos):
    """Hace de modelo: dos textos se parecen si hablan de los mismos temas."""
    return [[1.0 + 9 * (tema in normalizar(texto)) for tema in TEMAS] for texto in textos]


class Trocear(unittest.TestCase):
    def test_no_corta_frases_ni_palabras(self):
        trozos = rag.trocear("La clase empieza temprano. " * 100)
        self.assertGreater(len(trozos), 4)
        for trozo in trozos:
            self.assertLessEqual(len(trozo), rag.TAMANO * 4 // 3)
            self.assertTrue(trozo.startswith("La clase"))
            self.assertTrue(trozo.endswith("temprano. "))

    def test_no_pierde_ni_repite_nada(self):
        for texto in ("palabra", "x" * 5000, "\n\n".join(f"Punto {i}." for i in range(900)), "corto. " * 80 + "fin"):
            trozos = rag.trocear(texto)
            self.assertEqual("".join(trozos), texto)
            self.assertGreater(min(map(len, trozos)), min(len(texto), rag.TAMANO // 3) - 1)  # ni una sobra suelta
        self.assertEqual(rag.trocear(" \n "), [])


class ConIndice(ConCarpeta):
    """Un índice con documentos inventados y sin Ollama."""

    def setUp(self):
        super().setUp()
        for objeto, nombre, valor in (
            (config, "DOCUMENTOS", self.carpeta), (config, "BASE_DATOS", self.carpeta / "v.db"),
            (ollama, "embeddings", Mock(side_effect=vectores)),
        ):
            parche = patch.object(objeto, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.indice = self.abrir()

    def abrir(self):
        indice = rag.Indice()
        self.addCleanup(indice.cerrar)
        return indice

    def al_dia(self, indice=None):
        """Lo que avisa al ponerse al día."""
        avisos = []
        self.cuantos = (indice or self.indice).indexar(avisar=avisos.append)
        return avisos

    def cambiar(self, contenido, nombre):
        ruta = self.archivo(contenido, nombre)
        self.reloj = getattr(self, "reloj", 1_700_000_000) + 10
        os.utime(ruta, (self.reloj, self.reloj))


class Indice(ConIndice):
    def test_solo_lee_lo_que_cambia(self):
        self.cambiar("El examen es el lunes.", "a.md")
        self.cambiar("El gato duerme.", "clases/b.txt")
        self.cambiar("ignorar", "foto.jpg")
        self.cambiar("ignorar", "~$a.docx")
        self.assertEqual(self.al_dia(), ["leyendo a.md", "leyendo clases/b.txt"])
        self.assertEqual(self.cuantos, 2)
        otra = self.abrir()  # como al volver a abrir The Vision
        self.assertEqual(self.al_dia(otra), [])
        self.assertEqual(otra.buscar("¿Cuándo es el examen?", k=1), [("a.md", "El examen es el lunes.")])
        self.cambiar("El examen es el martes.", "a.md")
        self.assertEqual(self.al_dia(), ["leyendo a.md"])
        self.assertEqual(self.indice.buscar("examen", k=1), [("a.md", "El examen es el martes.")])
        (self.carpeta / "a.md").unlink()
        self.assertEqual(self.al_dia(), [])
        self.assertEqual(self.cuantos, 1)
        self.assertNotIn("a.md", dict(self.indice.buscar("examen")))

    def test_otro_modelo_obliga_a_leer_todo(self):
        self.cambiar("El gato duerme.", "a.md")
        self.al_dia()
        with patch.dict(config.MODELOS, embeddings="otro"):
            self.assertEqual(self.al_dia(), ["leyendo a.md"])

    def test_sin_documentos_no_usa_el_modelo(self):
        self.assertEqual((self.al_dia(), self.indice.buscar("hola")), ([], []))
        ollama.embeddings.assert_not_called()

    def test_uno_malo_no_impide_leer_los_demas(self):
        self.cambiar("no es un Word", "a.docx")
        self.cambiar("El gato duerme.", "b.md")
        self.assertEqual(self.al_dia(), [
            "leyendo a.docx", "no pude leer a.docx: está dañado o tiene contraseña", "leyendo b.md",
        ])
        self.assertEqual(self.al_dia(), [])  # no lo repite en cada pregunta
        self.cambiar("sigue sin serlo", "a.docx")
        self.assertEqual(len(self.al_dia()), 2)

    def test_uno_ocupado_se_intenta_otra_vez(self):
        self.cambiar("El gato duerme.", "a.md")
        with patch.object(lector, "paginas", side_effect=PermissionError(13, "lo usa otro programa")):
            self.assertEqual(self.al_dia()[-1], "no pude leer a.md: lo usa otro programa")
        self.assertEqual(self.al_dia(), ["leyendo a.md"])

    def test_si_lo_detienen_no_queda_a_medias(self):
        self.cambiar("El examen es el lunes.", "a.md")
        self.al_dia()
        self.cambiar("El examen es el martes. " * 200, "a.md")
        with patch.object(ollama, "embeddings", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.indice.indexar(avisar=Mock())
        self.assertEqual(self.indice.buscar("examen"), [("a.md", "El examen es el lunes.")])
        self.assertEqual(self.al_dia(), ["leyendo a.md"])

    def test_dice_en_que_pagina_esta(self):
        self.cambiar("", "a.pdf")
        with patch.object(lector, "paginas", return_value=[("página 1", ""), ("página 2", "El examen es el lunes.")]):
            self.al_dia()
        self.assertEqual(self.indice.buscar("examen"), [("a.pdf, página 2", "El examen es el lunes.")])
        for lugar, documento in {
            "a.pdf, página 2": "a.pdf", "mi, hoja de vida.docx": "mi, hoja de vida.docx", "2026/Ventas.XLSX, hoja Enero, norte": "2026/Ventas.XLSX",
        }.items():
            self.assertEqual(rag.documento_de(lugar), documento)

    def test_si_nombra_un_documento_lo_da_entero(self):
        self.cambiar("El gato.\n\n" + "La célula tiene núcleo. " * 60, "Biología_2026.md")
        self.cambiar("La célula, según otro.", "redes.md")
        self.al_dia()
        for pregunta in ("Resume Biología_2026.md", "¿De qué tratan los apuntes de biología?"):
            encontrado = self.indice.buscar(pregunta)
            self.assertEqual({nombre for nombre, _ in encontrado}, {"Biología_2026.md"}, pregunta)
            self.assertTrue(encontrado[0][1].startswith("El gato."))
            self.assertEqual("".join(texto for _, texto in encontrado).count("núcleo"), 60)

    def test_de_uno_largo_da_el_comienzo_y_lo_mas_parecido(self):
        hojas = [f"Hoja {i}. " + ("El puerto 22 es SSH." if i == 40 else "Nada.") for i in range(60)]
        self.cambiar("", "manual.pdf")
        with patch.object(lector, "paginas", return_value=[(f"página {i}", t) for i, t in enumerate(hojas)]):
            self.al_dia()
        lugares = [int(nombre.split()[-1]) for nombre, _ in self.indice.buscar("¿Qué puerto dice manual.pdf?")]
        self.assertEqual(lugares, sorted(lugares))
        self.assertLessEqual({0, 1, 40}, set(lugares))
        self.assertLessEqual(len(lugares), 2 + rag.MAX_TROZOS)

    def test_lo_que_encuentra_llega_sin_cortes(self):
        """«El proceso dura cuatro días» no dice nada sin la frase de antes."""
        partes = [f"{clave} ".ljust(rag.TAMANO - 40, "x") + ". " for clave in ("inicio", "antes", "examen", "luego", "fin")]
        self.cambiar("", "a.pdf")
        with patch.object(lector, "paginas", return_value=[("página 1", "".join(partes)), ("página 2", "Otra.")]):
            self.al_dia()
        encontrado = self.indice.buscar("¿Cuándo es el examen?", k=1)
        self.assertEqual(encontrado, [("a.pdf, página 1", "".join(partes[1:4]).strip())])

    def test_cuanto_se_tiene_que_parecer(self):
        self.cambiar("Apuntes.", "a.md")
        self.cambiar("Otros.", "b.md")
        a = b = 0.0

        def vectores(textos):
            def lado(parecido):
                return [parecido, math.sqrt(1 - parecido**2)]

            return [lado(a) if "a.md" in t else lado(b) if "b.md" in t else [1.0, 0.0] for t in textos]

        for a, b, pregunta, abierto, esperado in (
            (0.34, 0.1, "¿Cuánto dura?", None, ["a.md", "b.md"]), (0.34, 0.1, "Borra eso", None, []),
            (0.28, 0.1, "¿Cuánto dura?", None, []), (0.28, 0.1, "¿Cuánto dura?", "a.md", ["a.md"]),
            (0.2, 0.1, "¿Cuánto dura?", "a.md", []),
            (0.28, 0.5, "¿Cuánto dura?", "a.md", ["b.md", "a.md"]),  # quizá ya habla de otro: van los dos
            (0.5, 0.4, "¿Cuánto dura?", "a.md", ["a.md"]),
        ):
            with self.subTest(a=a, b=b, pregunta=pregunta, abierto=abierto):
                ollama.embeddings.side_effect = vectores
                indice = rag.Indice(":memory:")
                self.addCleanup(indice.cerrar)
                indice.indexar(avisar=Mock())
                self.assertEqual([nombre for nombre, _ in indice.buscar(pregunta, abierto)], esperado)

    def test_sabe_que_documentos_hay(self):
        self.cambiar("El gato duerme.", "a.md")
        self.cambiar("El puerto 22.", "b.md")
        self.al_dia()
        self.assertEqual(self.indice.buscar("¿Qué documentos tengo?")[-1], ("lista de documentos", "a.md\nb.md"))
        for pregunta in "¿Dónde duerme el gato?", "¿Qué archivos hay en la carpeta de trabajo?":
            self.assertNotIn("lista de documentos", dict(self.indice.buscar(pregunta)))

    def test_lo_que_pide_crear_no_es_uno_de_los_suyos(self):
        """«Una presentación» la tomaba por una que ya tenía, y la dejaba llena de «[Se necesitan datos]»."""
        for pedido, esperado in {
            "Haz una presentación corta sobre el agua": "el agua", "Hazme un documento de Word sobre el reciclaje": "el reciclaje",
            "Crea un Excel con mis gastos: luz 20 y agua 10": "mis gastos: luz 20 y agua 10", "Haz una presentación con eso": "eso",
            "Necesito una presentación de 5 diapositivas sobre el sol": "el sol", "Hazme un horario en Excel": "Hazme un horario",
            "Haz una presentación con lo del PDF": None, "Haz una presentación": None, "¿Qué documentos tengo?": None,
            "Quiero ver qué documentos tengo": None,
        }.items():
            with self.subTest(pedido):
                self.assertEqual(rag.de_que_trata(pedido), esperado or pedido)
        self.cambiar("El gato duerme.", "a.md")
        self.al_dia()
        for pedido, con_lista in ("Haz una presentación sobre el agua", False), ("Haz una presentación con mis documentos", True):
            self.assertEqual("lista de documentos" in dict(self.indice.buscar(pedido)), con_lista)

    def test_cual_nombra(self):
        nombres = ["redes.pdf", "clases/Guia de subredes_2026.docx", "biologia-celula.pptx", "Apuntes.md"]
        for pregunta, esperado in {
            "resume redes.pdf": 0, "¿de qué trata la guía de subredes?": 1, "¿qué dicen mis apuntes de biología?": 2,
            "resume apuntes.md": 3, "¿qué son las redes sociales?": None, "¿qué documentos tengo?": None,
            "compara el pdf de redes con el de subredes": None,
        }.items():
            with self.subTest(pregunta):
                self.assertEqual(rag._nombrado(pregunta, nombres), None if esperado is None else nombres[esperado])


class SinSumprod(unittest.TestCase):
    def test_python_antiguo(self):
        """Antes de Python 3.12 no existe `math.sumprod`."""
        codigo = re.sub(r"from math import sumprod", "raise ImportError", Path(rag.__file__).read_text(encoding="utf-8"))
        modulo = {"__name__": "vision.rag", "__package__": "vision"}
        exec(compile(codigo, "rag", "exec"), modulo)  # noqa: S102 - es nuestro propio archivo
        self.assertEqual(modulo["sumprod"]([1.0, 2.0], [3.0, 4.0]), 11.0)


class YaLeidos(ConIndice):
    """Los vectores que van en Git: nadie espera a que su PC lea lo que ya leyó otra."""

    def setUp(self):
        super().setUp()
        parche = patch.object(conocimientos, "ARCHIVO", self.carpeta / "conocimientos" / "vectores.json")
        parche.start()
        self.addCleanup(parche.stop)
        self.addCleanup(conocimientos._guardados.cache_clear)
        self.cambiar("El gato duerme.", "conocimientos/gatos.md")
        self.cambiar("El examen es el lunes.", "conocimientos/examen.md")
        self.al_dia()
        conocimientos.guardar(self.indice, rag.para_leer)
        conocimientos._guardados.cache_clear()
        ollama.embeddings.reset_mock()

    def test_no_se_vuelven_a_leer(self):
        otra = rag.Indice(":memory:")
        self.addCleanup(otra.cerrar)
        self.assertEqual(self.al_dia(otra), [])
        ollama.embeddings.assert_not_called()
        self.assertEqual(self.cuantos, 2)
        for pregunta in "¿Dónde está el gato?", "¿Cuándo es el examen?":
            self.assertEqual(otra.buscar(pregunta), self.indice.buscar(pregunta))

    def test_si_cambian_si_se_leen(self):
        self.cambiar("El gato come.", "conocimientos/gatos.md")
        una, dos = rag.Indice(":memory:"), rag.Indice(":memory:")
        self.addCleanup(una.cerrar)
        self.addCleanup(dos.cerrar)
        self.assertEqual(self.al_dia(una), ["leyendo conocimientos/gatos.md"])
        with patch.dict(config.MODELOS, embeddings="otro"):  # los de otro modelo no se pueden comparar
            self.assertEqual(len(self.al_dia(dos)), 2)

    def test_cuando_se_usan(self):
        """Lo que dejó la persona va primero si dice más, y para conversar no se arrastra ninguno."""
        cuanto = {"gatos.md": 0.0, "examen.md": 0.0, "mio.md": 0.0}

        def vectores(textos):
            return [next(([c, math.sqrt(1 - c**2)] for nombre, c in cuanto.items() if nombre in t), [1.0, 0.0]) for t in textos]

        self.cambiar("El puerto 22.", "mio.md")
        conocimientos.ARCHIVO.unlink()
        conocimientos._guardados.cache_clear()
        ollama.embeddings.side_effect = vectores
        for gatos, mio, abierto, esperado in (
            (0.6, 0.1, None, ["conocimientos/gatos.md"]), (0.4, 0.1, None, []), (0.6, 0.4, None, ["conocimientos/gatos.md"]),
            (0.5, 0.6, None, ["mio.md"]), (0.6, 0.4, "mio.md", ["mio.md", "conocimientos/gatos.md"]),
        ):
            with self.subTest(gatos=gatos, mio=mio, abierto=abierto):
                cuanto |= {"gatos.md": gatos, "mio.md": mio}
                indice = rag.Indice(":memory:")
                self.addCleanup(indice.cerrar)
                indice.indexar(avisar=Mock())
                self.assertEqual([nombre for nombre, _ in indice.buscar("¿Dónde está?", abierto, k=1)], esperado)

    def test_una_palabra_rara_ayuda(self):
        """«Fanesca» casi no se parece a nada, pero solo sale donde se explica."""
        self.cambiar("La fanesca es una sopa.", "conocimientos/sopas.md")
        self.al_dia()
        ollama.embeddings.side_effect = lambda textos: [[0.33, math.sqrt(1 - 0.33**2)] + [0.0] * (len(TEMAS) - 2) for _ in textos]
        self.indice.db.execute("UPDATE trozos SET vector = ?", (array("f", [1.0] + [0.0] * (len(TEMAS) - 1)).tobytes(),))
        self.assertEqual(self.indice.buscar("¿Qué es la fanesca?", k=1), [("conocimientos/sopas.md", "La fanesca es una sopa.")])
        self.assertEqual(self.indice.buscar("¿Qué es la chicha?"), [])

    def test_no_se_confunden_con_los_suyos(self):
        self.assertEqual(self.indice.buscar("¿Qué documentos tengo?")[-1], ("lista de documentos", "(ninguno todavía)"))
        self.cambiar("El puerto 22.", "mio.md")
        self.al_dia()
        self.assertEqual(self.indice.buscar("¿Qué documentos tengo?")[-1], ("lista de documentos", "mio.md"))


class Conocimientos(unittest.TestCase):
    def test_los_vectores_estan_al_dia(self):
        """Si falla: python -m vision.conocimientos, y sube también vectores.json."""
        for ruta in sorted((config.RAIZ / "documentos" / "conocimientos").rglob("*.*")):
            if ruta.suffix in lector.EXTENSIONES:
                nombre = ruta.relative_to(config.RAIZ / "documentos").as_posix()
                textos = [rag.para_leer(nombre, trozo) for _, texto in lector.paginas(ruta) for trozo in rag.trocear(texto)]
                with self.subTest(nombre):
                    self.assertEqual(len(conocimientos.vectores(nombre, textos) or ()), len(textos))

    def test_cada_texto_dice_de_donde_sale(self):
        """Van en Git, así que tienen que poder compartirse. Y lo que un modelo escribió de memoria no enseña nada."""
        for ruta in (config.RAIZ / "documentos" / "conocimientos").rglob("*.*"):
            if ruta.suffix in lector.EXTENSIONES:
                with self.subTest(ruta.name):
                    self.assertRegex(ruta.read_text(encoding="utf-8")[:600], r"Fuente: \S.*\n+Licencia: \S")


if __name__ == "__main__":
    unittest.main()
