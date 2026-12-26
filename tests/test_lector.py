import sys
import unittest
import zipfile
from unittest.mock import patch

from apoyo import ConCarpeta
from vision import herramientas, lector

ESPACIOS = 'xmlns:w="w" xmlns:a="a" xmlns:mc="mc"'


def parrafo(texto, letra="w"):
    return f"<{letra}:p><{letra}:r><{letra}:t>{texto}</{letra}:t></{letra}:r></{letra}:p>"


def pdf(*paginas):
    """Un PDF mínimo, armado a mano, con un texto por página."""
    objetos = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(paginas)} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(paginas)))}] >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, texto in enumerate(paginas):
        dibujo = f"BT /F1 12 Tf 50 700 Td ({texto}) Tj ET" if texto else ""
        objetos += [
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * i} 0 R >>",
            f"<< /Length {len(dibujo)} >>\nstream\n{dibujo}\nendstream",
        ]
    archivo, tabla = "%PDF-1.4\n", ""
    for numero, objeto in enumerate(objetos, 1):
        tabla += f"{len(archivo):010d} 00000 n \n"
        archivo += f"{numero} 0 obj\n{objeto}\nendobj\n"
    cuantos = len(objetos) + 1
    return (
        f"{archivo}xref\n0 {cuantos}\n0000000000 65535 f \n{tabla}"
        f"trailer\n<< /Size {cuantos} /Root 1 0 R >>\nstartxref\n{len(archivo)}\n%%EOF"
    ).encode("cp1252")


class Lector(ConCarpeta):
    def comprimido(self, nombre, **partes):
        ruta = self.carpeta / nombre
        with zipfile.ZipFile(ruta, "w") as archivo:
            for parte, contenido in partes.items():
                archivo.writestr(parte, contenido)
        return ruta

    def bytes(self, nombre, datos):
        ruta = self.carpeta / nombre
        ruta.write_bytes(datos)
        return ruta

    def test_texto_antiguo_con_tildes(self):
        ruta = self.bytes("a.txt", "Física: mañana".encode("cp1252"))
        self.assertEqual(lector.paginas(ruta), [("", "Física: mañana")])

    def test_word(self):
        recuadro = "<w:txbxContent>" + parrafo("recuadro") + "</w:txbxContent>"
        ruta = self.comprimido("a.docx", **{"word/document.xml": f"""<w:document {ESPACIOS}><w:body>
            <w:p><w:pPr><w:tabs><w:tab/></w:tabs></w:pPr><w:r><w:t>El profesor </w:t><w:t>Núñez</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc>{parrafo("Puerto")}</w:tc><w:tc>{parrafo("Servicio")}</w:tc></w:tr>
            <w:tr><w:tc>{parrafo("22")}</w:tc><w:tc>{parrafo("SSH")}</w:tc></w:tr></w:tbl>
            <w:p><w:r><w:t>Fin</w:t></w:r><mc:AlternateContent><mc:Choice>{recuadro}</mc:Choice>
            <mc:Fallback>{recuadro}</mc:Fallback></mc:AlternateContent></w:p>
            </w:body></w:document>"""})
        self.assertEqual(lector.leer(ruta), "El profesor Núñez\nPuerto | Servicio\n22 | SSH\nFin\nrecuadro")

    def test_powerpoint(self):
        diapositivas = {
            f"ppt/slides/slide{i}.xml": f"<a:x {ESPACIOS}>{parrafo(f'Tema {i}', 'a')}</a:x>" for i in (10, 2, 1)
        }
        ruta = self.comprimido("a.pptx", **diapositivas, **{
            "ppt/slides/_rels/slide2.xml.rels": '<R><R Target="../notesSlides/notesSlide7.xml"/></R>',
            "ppt/notesSlides/notesSlide7.xml": f"<a:x {ESPACIOS}>{parrafo('decirlo despacio', 'a')}</a:x>",
        })
        self.assertEqual(lector.paginas(ruta), [
            ("diapositiva 1", "Tema 1"), ("diapositiva 2", "Tema 2\nNotas: decirlo despacio"), ("diapositiva 3", "Tema 10"),
        ])

    def excel(self, *hojas, textos=(), formatos=()):
        """Uno mínimo. Cada hoja es (nombre, filas), y cada fila, sus celdas en XML."""
        enlaces = "".join(f'<R:Relationship Id="r{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(len(hojas)))
        lista = "".join(f'<x:sheet name="{nombre}" r:id="r{i}"/>' for i, (nombre, _) in enumerate(hojas))
        estilos = "".join(f'<x:numFmt numFmtId="{200 + i}" formatCode="{f}"/>' for i, f in enumerate(formatos) if isinstance(f, str))
        usados = "".join(f'<x:xf numFmtId="{200 + i if isinstance(f, str) else f}"/>' for i, f in enumerate(formatos))
        return self.comprimido("a.xlsx", **{
            "xl/workbook.xml": f'<x:workbook xmlns:x="x" xmlns:r="r"><x:sheets>{lista}</x:sheets></x:workbook>',
            "xl/_rels/workbook.xml.rels": f'<R:Rels xmlns:R="R">{enlaces}</R:Rels>',
            "xl/styles.xml": f'<x:s xmlns:x="x"><x:numFmts>{estilos}</x:numFmts><x:cellXfs>{usados}</x:cellXfs></x:s>',
            "xl/sharedStrings.xml": f'<x:sst xmlns:x="x">{"".join(f"<x:si><x:r><x:t>{t}</x:t></x:r></x:si>" for t in textos)}</x:sst>',
            **{f"xl/worksheets/sheet{i}.xml": f'<x:h xmlns:x="x">{"".join(f"<x:row>{fila}</x:row>" for fila in filas)}</x:h>'
               for i, (_, filas) in enumerate(hojas)},
        })

    def test_excel(self):
        def celda(donde, valor, mas=""):
            return f'<x:c r="{donde}" {mas}><x:f>una fórmula</x:f><x:v>{valor}</x:v></x:c>'
        t = 't="s"'
        ruta = self.excel(
            ("Notas", [
                celda("A1", 0, t), celda("A2", 1, t) + celda("B2", 2, t) + celda("C2", 3, t), "",
                celda("A3", 4, t) + celda("C3", "46036", 's="1"'), celda("A4", 5, t) + celda("B4", "2.2999999999999998") + celda("C4", "0.5", 's="2"'),
            ]),
            ("Dos columnas", [celda("A1", 1, t) + celda("B1", 4, t), celda("A2", 2, t) + celda("B2", "0.07", 's="3"')]),
            ("Vacía", []),
            textos=["Paralelo C", "Alumno", "Nota", "Entrega", "Ana", "Luis\nVera"], formatos=[0, 'dd&quot; de &quot;mmmm', 20, 9, "[Red]#,##0"],
        )
        self.assertEqual(lector.paginas(ruta), [
            ("hoja Notas", "Paralelo C\nAlumno | Nota | Entrega\nAlumno: Ana | Entrega: 2026-01-14\nAlumno: Luis Vera | Nota: 2.3 | Entrega: 12:00"),
            ("hoja Dos columnas", "Alumno | Ana\nNota | 7%"), ("hoja Vacía", ""),
        ])
        with patch.object(lector, "MAX_FILAS", 2):
            self.assertTrue(lector.leer(ruta).startswith("[hoja Notas]\nParalelo C\nAlumno | Nota | Entrega\n[hay más filas]\n\n[hoja Dos"))

    def test_las_tablas_de_un_excel(self):
        def fila(*valores):
            """Los textos van dentro de la celda. Un número con formato se escribe (valor, formato)."""
            celdas = ""
            for letra, v in zip("ABCDE", valores):
                if isinstance(v, str):
                    celdas += f'<x:c r="{letra}1" t="inlineStr"><x:is><x:t>{v}</x:t></x:is></x:c>'
                elif v is not None:
                    valor, estilo = v if isinstance(v, tuple) else (v, 0)
                    celdas += f'<x:c r="{letra}1" s="{estilo}"><x:v>{valor}</x:v></x:c>'
            return celdas

        ruta = self.excel(
            ("Notas", [
                fila("Paralelo C"), fila("Alumno", "Nota", "Asistencia", "Entrega"),
                fila("Ana", 9.5, (0.35, 1), (46036, 2)), fila("Luis", "NP", (1, 1)), fila(None, None, None, None, 7),
            ]),
            ("Resultados", [fila("Cuenta", 2025, 2026), fila("Ventas", 10, 20)]),
            ("Montos", [fila("Concepto", "Monto"), fila("Luz", 30), fila("Agua", 12)]),
            ("Ficha", [fila("Nombre", "Ana"), fila("Ciudad", "Quito"), fila("Edad", 20)]),
            ("Solo números", [fila(1, 2, 3)]), ("Vacía", []),
            formatos=[0, 9, "yyyy-mm-dd"],
        )
        self.assertEqual([*lector.tablas(ruta)], [
            ("Notas", ["Alumno", "Nota", "Asistencia", "Entrega"], [
                ["Ana", 9.5, 35, "2026-01-14"], ["Luis", "NP", 100, None],  # la última fila está fuera de la tabla
            ], True),
            ("Resultados", ["Cuenta", "2025", "2026"], [["Ventas", 10, 20]], True),
            ("Montos", ["Concepto", "Monto"], [["Luz", 30], ["Agua", 12]], True),
        ])
        with patch.object(lector, "MAX_TABLA", 3):
            self.assertEqual([(nombre, len(filas), todas) for nombre, _, filas, todas in lector.tablas(ruta)], [
                ("Notas", 1, False), ("Resultados", 1, True), ("Montos", 2, True),
            ])
        self.assertIn("Cuenta: Ventas | 2025: 10 | 2026: 20", lector.leer(ruta))

    @unittest.skipUnless(sys.platform == "win32", "usa el lector de Windows")
    def test_pdf(self):
        ruta = self.bytes("a.pdf", pdf("El examen es mañana", "", "¿Dónde? En el aula 3"))
        self.assertEqual(lector.paginas(ruta), [
            ("página 1", "El examen es mañana"), ("página 2", ""), ("página 3", "¿Dónde? En el aula 3"),
        ])
        ruta.rename(self.carpeta / "b.pdf")  # no lo dejó abierto
        with self.assertRaisesRegex(ValueError, "escaneado"):
            lector.paginas(self.bytes("c.pdf", pdf("", "")))
        self.assertIn("[página 3]\n¿Dónde?", herramientas.usar("leer", {"archivo": "b.pdf"}, None))

    @patch("sys.platform", "linux")
    def test_pdf_fuera_de_windows(self):
        with self.assertRaisesRegex(ValueError, "solo se pueden leer en Windows"):
            lector.paginas(self.bytes("a.pdf", pdf("hola")))

    def test_archivos_que_no_se_pueden_leer(self):
        malos = [self.bytes(f"malo{tipo}", datos) for tipo in (".docx", ".xlsx", ".pptx") for datos in (b"", b"no soy eso")]
        if sys.platform == "win32":
            malos += [self.bytes("malo.pdf", b"no soy eso"), self.bytes("cortado.pdf", pdf("hola" * 99)[:300])]
        malos += [self.comprimido("otro.docx", nada="x"), self.comprimido("roto.docx", **{"word/document.xml": "<a><b>"})]
        for ruta in malos:
            with self.subTest(ruta.name), self.assertRaisesRegex(ValueError, "dañado"):
                lector.paginas(ruta)
        with self.assertRaisesRegex(ValueError, "no tiene texto"):
            lector.paginas(self.comprimido("fotos.pptx", nada="x"))
        with patch.object(lector, "MAX_XML", 10), self.assertRaisesRegex(ValueError, "demasiado grande"):
            lector.paginas(self.comprimido("bomba.docx", **{"word/document.xml": "<a>" + " " * 99 + "</a>"}))


if __name__ == "__main__":
    unittest.main()
