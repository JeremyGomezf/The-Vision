import json
import os
import unittest
import zipfile
from unittest.mock import patch

from apoyo import ConCarpeta, Permisos, no, si
from vision import config, ejecucion, herramientas
from vision.herramientas import SIN_PERMISO
from vision.texto import normalizar


class ConHerramientas(ConCarpeta):
    def usar(self, nombre, permiso=si, **argumentos):
        return herramientas.usar(nombre, argumentos, permiso)

    def leido(self, nombre):
        return (self.carpeta / nombre).read_text(encoding="utf-8")


class Rutas(ConHerramientas):
    def test_nada_sale_de_la_carpeta(self):
        (self.carpeta.parent / "vecino.txt").write_text("secreto")
        self.addCleanup((self.carpeta.parent / "vecino.txt").unlink)
        self.archivo("x", "a.txt")
        permisos = Permisos()
        for ruta in ("../vecino.txt", "sub/../../vecino.txt", str(self.carpeta.parent / "vecino.txt"),
                     "..", "/etc/passwd", "C:\\Windows\\win.ini", "\\\\servidor\\x", "NUL", "sub/aux.txt"):
            for nombre, argumentos in (
                ("leer", {"archivo": ruta}), ("escribir", {"archivo": ruta, "contenido": "x"}),
                ("borrar", {"archivo": ruta}), ("mover", {"origen": "a.txt", "destino": ruta}),
                ("restaurar", {"archivo": ruta}), ("listar", {"carpeta": ruta}), ("buscar", {"texto": "s", "carpeta": ruta}),
                ("ejecutar_python", {"archivo": ruta}),
            ):
                with self.subTest(ruta=ruta, herramienta=nombre):
                    self.assertTrue(herramientas.usar(nombre, argumentos, permisos).startswith("error"))
        self.assertEqual(permisos.pedidos, [])
        self.assertEqual((self.carpeta.parent / "vecino.txt").read_text(), "secreto")

    def test_una_ruta_de_red_no_llega_a_conectarse(self):
        """Comprobar «\\\\servidor\\x» bastaría para que Windows le mande tus credenciales a ese servidor."""
        comprobadas = []

        def resolve(ruta, *_, **__):
            comprobadas.append(str(ruta))
            return ruta

        with patch("pathlib.Path.resolve", autospec=True, side_effect=resolve):
            for ruta in ("\\\\servidor\\x", "//servidor/x", "\\\\?\\UNC\\servidor\\x"):
                self.assertTrue(self.usar("leer", archivo=ruta).startswith("error"))
        self.assertFalse([r for r in comprobadas if "servidor" in r])

    def test_no_toca_respaldos_ni_registro(self):
        self.usar("escribir", archivo="a.txt", contenido="1")
        nombres = [".vision/registro.jsonl", ".VISION/registro.jsonl", "sub/../.vision/registro.jsonl"]
        if os.name == "nt":
            nombres += [".vision./registro.jsonl", ".vision /registro.jsonl", "a.txt:oculto"]
        for nombre in nombres:
            with self.subTest(nombre=nombre):
                self.assertTrue(self.usar("leer", archivo=nombre).startswith("error"))
                self.assertTrue(self.usar("escribir", archivo=nombre, contenido="x").startswith("error"))
        self.assertEqual(herramientas.nombres(), ["a.txt"])
        self.assertIn("no está", self.usar("buscar", texto="permitido"))

    def test_no_sigue_enlaces_que_salen(self):
        fuera, enlace = self.carpeta / "fuera", self.carpeta / "trabajo" / "enlace"
        self.archivo("clave secreta", "fuera/s.txt")
        enlace.parent.mkdir()
        if os.name == "nt":  # los otros enlaces piden permisos de administrador
            import _winapi

            _winapi.CreateJunction(str(fuera), str(enlace))
            self.addCleanup(os.rmdir, enlace)
        else:
            enlace.symlink_to(fuera, target_is_directory=True)
        self.assertEqual((enlace / "s.txt").read_text(), "clave secreta")
        with patch.object(config, "TRABAJO", enlace.parent):
            self.assertIn("fuera de la carpeta", self.usar("leer", archivo="enlace/s.txt"))
            self.assertIn("fuera de la carpeta", self.usar("escribir", archivo="enlace/n.txt", contenido="x"))
            self.assertIn("no está", self.usar("buscar", texto="clave"))
            self.assertEqual(herramientas.nombres(), [])

    def test_entiende_el_nombre_de_la_carpeta(self):
        trabajo = self.carpeta / "trabajo"
        trabajo.mkdir()
        with patch.object(config, "TRABAJO", trabajo):
            self.usar("escribir", archivo="trabajo/a.txt", contenido="x")
            self.assertEqual(herramientas.nombres(), ["a.txt"])


class Mirar(ConHerramientas):
    def test_listar(self):
        self.assertEqual(herramientas.nombres(), [])
        self.archivo("", "b/c.txt")
        self.archivo("", "a.txt")
        self.assertEqual(herramientas.nombres(), ["a.txt", "b/", "b/c.txt"])
        self.archivo("x" * 3000, "b/c.txt")
        self.assertRegex(self.usar("listar"), r"^a\.txt — 0 bytes, \d{4}-\d\d-\d\d \d\d:\d\d\nb/\nb/c\.txt — 2\.9 KB, .+$")
        self.archivo("pan", "a.txt")  # con «0.0 KB» decía que todos pesaban lo mismo
        self.assertIn("a.txt — 3 bytes", self.usar("listar"))
        self.assertRegex(self.usar("listar", carpeta="b"), r"^b/c\.txt — [^\n]+$")

    def test_encuentra_lo_que_le_piden_abrir(self):
        """«Abre el documento» abría el manual de VLC, que se llama Documentation."""
        rutas = {n: self.archivo("x", f"trabajo/{n}") for n in ("gastos.xlsx", "agua.pptx", "carta_renuncia.docx", "notas_reunion.txt", "juego.py")}
        rutas |= {n: self.archivo("x", f"documentos/{n}") for n in ("guias/redes.md", "redes.pdf")}
        for i, ruta in enumerate(rutas.values()):
            os.utime(ruta, (i + 1e9, i + 1e9))
        ultimo = rutas["gastos.xlsx"]

        def encontrar(nombre):
            if normalizar(nombre).split()[-1] not in ("word", "excel", "calculadora"):
                raise ValueError(nombre)

        with patch.object(config, "TRABAJO", self.carpeta / "trabajo"), patch.object(config, "DOCUMENTOS", self.carpeta / "documentos"), \
                patch.object(herramientas.computadora, "encontrar", encontrar):
            for pedido, esperado in (
                ("ábrelo", "gastos.xlsx"), ("¿Puedes abrirlo?", "gastos.xlsx"), ("abre eso", "gastos.xlsx"), ("ábreme el excel", "gastos.xlsx"),
                ("abre la presentación", "agua.pptx"), ("Abre la presentación del agua", "agua.pptx"), ("abre la presentación de los perros", None),
                ("abre carta_renuncia.docx", "carta_renuncia.docx"), ("abre la carta", "carta_renuncia.docx"), ("abre el archivo de notas", "notas_reunion.txt"),
                ("abre el documento", "redes.pdf"), ("abre el documento de la renuncia", "carta_renuncia.docx"), ("abre redes.pdf", "redes.pdf"),
                ("abre la guía", "redes.md"), ("abre el juego", "juego.py"), ("abre word", None), ("abre la calculadora", None), ("abre", None),
                ("¿cómo abro un archivo?", None), ("abre facebook", None), ("abre la", "gastos.xlsx"), ("abre el que hiciste", "gastos.xlsx"),
                ("abre el último archivo que hiciste", "gastos.xlsx"), ("abre la última presentación", "agua.pptx"),
            ):
                with self.subTest(pedido):
                    encontrado = herramientas.para_abrir(pedido, ultimo)
                    self.assertEqual(encontrado and encontrado.name, esperado)
            self.assertIsNone(herramientas.para_abrir("ábrelo"))
            self.assertEqual(herramientas.para_abrir("Abre el último archivo que hiciste").name, "redes.pdf")  # al empezar, el más reciente

    def test_dice_que_hay_sin_pasar_por_el_modelo(self):
        self.assertEqual(herramientas.lista_directa("¿Qué archivos hay en la carpeta de trabajo?"), "La carpeta de trabajo está vacía.")
        self.archivo("x", "a.txt")
        self.assertEqual(herramientas.lista_directa("muéstrame mis archivos"), "Hay un archivo: a.txt.")
        for i in range(11):
            self.archivo("x", f"notas/b{i:02}.txt")
        dicho = herramientas.lista_directa("¿Qué hay en tu carpeta?")
        self.assertTrue(dicho.startswith("Hay 12 archivos: a.txt, notas/b00.txt, ") and dicho.endswith(" y 2 más."), dicho)
        for otra in "¿Qué hay de nuevo?", "¿Qué archivos hay que entregar?", "¿Qué hay en la carpeta descargas?", "¿Qué tengo?":
            self.assertIsNone(herramientas.lista_directa(otra))

    def test_leer_por_partes_llega_a_todo(self):
        lineas = [f"línea {i} " + "x" * 80 for i in range(1, 301)]
        self.archivo("\n".join(lineas), "largo.txt")
        visto, desde = [], "1"
        while desde:
            parte = self.usar("leer", archivo="largo.txt", desde=desde)
            self.assertLess(len(parte), herramientas.MAX_LECTURA + 100)
            visto += [linea for linea in parte.split("\n") if linea.startswith("línea")]
            desde = parte.rsplit("desde=", 1)[1].rstrip("]") if "[faltan" in parte else None
        self.assertEqual(visto, lineas)

    def test_leer_avisa_de_lo_que_no_puede(self):
        (self.carpeta / "foto.png").write_bytes(b"\x89PNG\0\0")
        self.archivo("a", "notas.txt")
        self.assertIn("no es un archivo de texto", self.usar("leer", archivo="foto.png"))
        self.assertIn("¿quisiste decir notas.txt?", self.usar("leer", archivo="nota.txt"))
        self.assertIn("número de línea", self.usar("leer", archivo="notas.txt", desde="hola"))
        self.assertIn("solo tiene 1", self.usar("leer", archivo="notas.txt", desde="9"))

    def test_buscar_sin_tildes(self):
        self.archivo("Hola\nTeléfono: 099", "x/contactos.txt")
        (self.carpeta / "foto.png").write_bytes(b"telefono\0")
        self.usar("escribir", archivo="agenda.docx", contenido="# Agenda\nTeléfono de Ana")
        self.assertEqual(
            self.usar("buscar", texto="TELEFONO"),
            "agenda.docx:2: Teléfono de Ana\nx/contactos.txt:2: Teléfono: 099\n[no pude mirar dentro de foto.png]",
        )
        self.archivo("eco\n" * 90, "eco.txt")
        self.assertIn("hay más", self.usar("buscar", texto="eco"))


class Cambiar(ConHerramientas):
    def test_sin_permiso_no_cambia_nada(self):
        self.archivo("uno", "a.txt")
        for nombre, argumentos in (
            ("escribir", {"archivo": "a.txt", "contenido": "x"}), ("borrar", {"archivo": "a.txt"}),
            ("reemplazar", {"archivo": "a.txt", "antes": "uno", "despues": "dos"}),
            ("mover", {"origen": "a.txt", "destino": "b.txt"}),
        ):
            with self.subTest(nombre):
                self.assertEqual(self.usar(nombre, no, **argumentos), SIN_PERMISO)
                self.assertEqual(herramientas.nombres(), ["a.txt"])
                self.assertEqual(self.leido("a.txt"), "uno")

    def test_reemplazar_conserva_el_resto(self):
        for original in ("año=1\r\npuerto=8080\r\n".encode("cp1252"), "año=1\npuerto=8080\n".encode(),
                         "año=1\r\npuerto=8080".encode("utf-8-sig")):
            with self.subTest(original=original):
                (self.carpeta / "c.ini").write_bytes(original)
                self.usar("reemplazar", archivo="c.ini", antes="puerto=8080", despues="puerto=9090")
                self.assertEqual((self.carpeta / "c.ini").read_bytes(), original.replace(b"8080", b"9090"))

    def test_entiende_los_saltos_de_linea_con_barra(self):
        """Pidió cambiar «ana\\nluis», con la barra y la ene, y no lo encontraba."""
        for archivo, original, antes, despues, queda in (
            ("lista.txt", "ana\nluis\n", "ana\\nluis", "ANA\\nLUIS", "ANA\nLUIS\n"),
            ("a.py", 'print("a\\nb")\n', '"a\\nb"', '"a\\nc"', 'print("a\\nc")\n'),  # en un programa sí van así
        ):
            with self.subTest(archivo):
                self.archivo(original, archivo)
                self.usar("reemplazar", archivo=archivo, antes=antes, despues=despues)
                self.assertEqual((self.carpeta / archivo).read_text(encoding="utf-8"), queda)

    def test_quitar_un_renglon_no_deja_un_hueco(self):
        """«Quita la leche» dejaba vacío el primer renglón, y en una tabla la partía en dos."""
        for quita, queda in ("leche", "pan\nté\n"), ("pan", "leche\nté\n"), ("té", "leche\npan\n"), ("leche\n", "pan\nté\n"), ("che", "le\npan\nté\n"):
            with self.subTest(quita):
                self.archivo("leche\npan\nté\n", "lista.txt")
                self.usar("reemplazar", archivo="lista.txt", antes=quita, despues="")
                self.assertEqual((self.carpeta / "lista.txt").read_text(encoding="utf-8"), queda)

    def test_un_cambio_imposible_no_molesta_a_la_persona(self):
        self.archivo("color = rojo\ncolor = azul\n", "a.txt")
        permisos = Permisos()
        for antes, esperado in (("color", "aparece 2 veces"), ("color = roja", "parecida es «color = rojo»"),
                                ("", "no está"), ("color = rojo", "igual")):
            with self.subTest(antes=antes):
                resultado = self.usar("reemplazar", permisos, archivo="a.txt", antes=antes, despues="color = rojo")
                self.assertIn(esperado, resultado)
        self.assertIn("ya existe", self.usar("mover", permisos, origen="a.txt", destino="a.txt"))
        self.assertIn("no hay una versión anterior", self.usar("restaurar", permisos, archivo="a.txt"))
        self.assertIn("faltan datos: contenido", self.usar("escribir", permisos, archivo="a.txt"))
        self.assertEqual(permisos.pedidos, [])

    def test_un_word_propio_se_puede_corregir(self):
        self.usar("escribir", archivo="informe.docx", contenido="# Redes\n**TCP** confirma cada paquete.")
        self.assertEqual(self.usar("leer", archivo="informe.docx"), "# Redes\n**TCP** confirma cada paquete.")
        vistos = []
        cambio = {"archivo": "informe.docx", "antes": "cada paquete", "despues": "lo que llega"}
        self.usar("reemplazar", lambda _, detalle: vistos.append(detalle) or True, **cambio)
        self.assertIn("+**TCP** confirma lo que llega.", vistos[0]["cambios"])
        with zipfile.ZipFile(self.carpeta / "informe.docx") as documento:
            self.assertIn("confirma lo que llega.", documento.read("word/document.xml").decode())
        self.usar("restaurar", archivo="informe.docx")
        self.assertIn("cada paquete", self.usar("leer", archivo="informe.docx"))

    def test_un_word_de_la_persona_no_se_toca(self):
        self.usar("escribir", archivo="tesis.docx", contenido="Hola")
        with zipfile.ZipFile(self.carpeta / "tesis.docx") as documento:
            partes = {n: documento.read(n) for n in documento.namelist() if n != "vision.md"}
        with zipfile.ZipFile(self.carpeta / "tesis.docx", "w") as documento:  # así queda cuando se guarda con Word
            for nombre, contenido in partes.items():
                documento.writestr(nombre, contenido)
        antes, permisos = (self.carpeta / "tesis.docx").read_bytes(), Permisos()
        self.assertEqual(self.usar("leer", archivo="tesis.docx"), "Hola")
        for resultado in (
            self.usar("escribir", permisos, archivo="tesis.docx", contenido="x"),
            self.usar("reemplazar", permisos, archivo="tesis.docx", antes="Hola", despues="x"),
        ):
            self.assertIn("perdería su formato", resultado)
        self.assertEqual((permisos.pedidos, (self.carpeta / "tesis.docx").read_bytes()), ([], antes))

    def test_lo_que_se_va_a_leer_no_lleva_ordenes_de_latex(self):
        formula = r"El área es $\pi r^2$."
        for archivo, esperado in ("guia.md", "El área es πr²."), ("Tarea.DOCX", "El área es πr²."), ("area.py", formula):
            with self.subTest(archivo):
                self.usar("escribir", archivo=archivo, contenido=formula)
                self.assertEqual(self.usar("leer", archivo=archivo), esperado)
        self.usar("reemplazar", archivo="guia.md", antes=r"$\pi r^2$", despues=r"$\frac{b \times h}{2}$")
        self.assertEqual(self.usar("leer", archivo="guia.md"), "El área es b × h / 2.")

    def test_no_crea_archivos_que_no_abririan(self):
        permisos = Permisos()
        for archivo, mejor in (("informe.pdf", ".docx"), ("notas.XLS", ".xlsx"), ("logo.png", ".svg")):
            with self.subTest(archivo):
                self.assertIn(f"usa {mejor}", self.usar("escribir", permisos, archivo=archivo, contenido="x"))
        self.assertEqual((permisos.pedidos, herramientas.nombres()), ([], []))

    def test_hace_archivos_de_office_y_cuenta_lo_que_dieron_las_cuentas(self):
        tabla = "| Gasto | Monto |\n|---|---|\n| Luz | 20 |\n| Agua | 10 |\n| Total | 99 |"
        self.assertTrue(self.usar("escribir", archivo="gastos.xlsx", contenido=tabla).endswith("| Total | =SUM(B2:B3) → 30 |"))
        self.assertTrue(self.usar("reemplazar", archivo="gastos.xlsx", antes="Luz | 20", despues="Luz | 25").endswith("→ 35 |"))
        self.usar("escribir", archivo="agua.pptx", contenido="# El agua\n## $H_2O$\n- Vida")
        self.assertEqual(self.usar("leer", archivo="agua.pptx"), "# El agua\n## H₂O\n- Vida")
        with zipfile.ZipFile(config.TRABAJO / "agua.pptx") as archivo:  # la persona lo guarda desde PowerPoint
            partes = {parte: archivo.read(parte) for parte in archivo.namelist() if parte != "vision.md"}
        with zipfile.ZipFile(config.TRABAJO / "agua.pptx", "w") as archivo:
            for parte, contenido in partes.items():
                archivo.writestr(parte, contenido)
        self.assertIn("perdería su formato", self.usar("escribir", archivo="agua.pptx", contenido="# Otra"))

    def test_restaurar_deshace_y_rehace(self):
        self.usar("escribir", archivo="a.txt", contenido="uno")
        self.usar("escribir", archivo="a.txt", contenido="dos")
        self.usar("restaurar", archivo="a.txt")
        self.assertEqual(self.leido("a.txt"), "uno")
        self.usar("restaurar", archivo="a.txt")
        self.assertEqual(self.leido("a.txt"), "dos")
        self.usar("borrar", archivo="a.txt")
        self.assertEqual(herramientas.nombres(), [])
        self.usar("restaurar", archivo="a.txt")
        self.assertEqual(self.leido("a.txt"), "dos")

    def test_si_esta_abierto_en_otro_programa_no_se_pierde_nada(self):
        self.usar("escribir", archivo="a.txt", contenido="uno")
        self.usar("escribir", archivo="a.txt", contenido="dos")
        with patch("pathlib.Path.write_bytes", side_effect=PermissionError("en uso")):
            for _ in range(25):  # más veces que respaldos se guardan: un modelo puede insistir
                self.assertIn("en uso", self.usar("escribir", archivo="a.txt", contenido="tres"))
                self.assertIn("en uso", self.usar("restaurar", archivo="a.txt"))
        self.assertEqual(self.leido("a.txt"), "dos")
        self.usar("restaurar", archivo="a.txt")
        self.assertEqual(self.leido("a.txt"), "uno")

    def test_lo_que_no_se_puede_guardar_no_vacia_el_archivo(self):
        self.archivo("importante", "a.txt")
        self.assertTrue(self.usar("escribir", archivo="a.txt", contenido="medio emoji \ud83d").startswith("error"))
        self.assertEqual(self.leido("a.txt"), "importante")

    def test_los_saltos_de_windows_no_se_duplican(self):
        self.usar("escribir", archivo="a.txt", contenido="a\r\nb\n")
        self.assertEqual((self.carpeta / "a.txt").read_bytes(), f"a{os.linesep}b{os.linesep}".encode())

    def test_guarda_los_ultimos_respaldos(self):
        for i in range(30):
            self.usar("escribir", archivo="a.txt", contenido=str(i))
        copias = sorted((self.carpeta / ".vision/respaldos/a.txt").iterdir())
        self.assertEqual([c.read_text() for c in copias], [str(i) for i in range(9, 29)])

    def test_mover(self):
        self.archivo("x", "a.txt")
        self.archivo("y", "viejos/b.txt")
        self.assertEqual(self.usar("mover", origen="a.txt", destino="viejos"), "movido a.txt a viejos/a.txt")
        self.usar("mover", origen="viejos/a.txt", destino="nuevo/sub/c.txt")
        self.assertEqual(self.leido("nuevo/sub/c.txt"), "x")

    def test_copiar(self):
        permisos = Permisos()
        self.archivo("x", "a.docx")
        self.assertEqual(self.usar("copiar", permisos, origen="a.docx", destino="copias/"), "copiado a.docx a copias/a.docx")
        self.assertEqual(permisos.pedidos, [("copiar", {"origen": "a.docx", "destino": "copias/a.docx"})])
        self.assertEqual((self.leido("a.docx"), self.leido("copias/a.docx")), ("x", "x"))
        self.assertIn("ya existe", self.usar("copiar", origen="a.docx", destino="copias"))

    def test_carpetas(self):
        permisos = Permisos()
        self.archivo("x", "a.txt")
        self.assertEqual(self.usar("crear_carpeta", permisos, carpeta="universidad/redes"), "creada la carpeta universidad/redes")
        self.assertEqual(self.usar("mover", origen="a.txt", destino="universidad"), "movido a.txt a universidad/a.txt")
        self.assertIn("ya existe", self.usar("crear_carpeta", permisos, carpeta="universidad"))
        for nombre in "universidad", ".":  # solo borra las vacías, y nunca la de trabajo
            self.assertIn("no está vacía", self.usar("borrar", permisos, archivo=nombre))
        self.assertEqual(self.usar("borrar", permisos, archivo="universidad/redes"), "borrada la carpeta universidad/redes")
        self.assertEqual(permisos.pedidos, [
            ("crear_carpeta", {"carpeta": "universidad/redes"}), ("borrar", {"archivo": "universidad/redes"}),
        ])
        self.usar("borrar", archivo="universidad/a.txt"), self.usar("borrar", archivo="universidad")
        self.assertIn("no está vacía", self.usar("borrar", archivo="."))
        self.assertTrue(self.carpeta.is_dir())

    def test_acepta_un_json_sin_convertir(self):
        self.usar("escribir", archivo="a.json", contenido={"ñ": [1]})
        self.assertEqual(json.loads(self.leido("a.json")), {"ñ": [1]})


class LoQueVeLaPersona(ConHerramientas):
    def detalle(self, nombre, **argumentos):
        permisos = Permisos(negar=[nombre])
        self.usar(nombre, permisos, **argumentos)
        return permisos.pedidos[0][1]

    def test_muestra_solo_lo_que_cambia(self):
        self.archivo("a\nb\nc\n", "a.txt")
        self.assertIn("-b\n+B\n c", self.detalle("escribir", archivo="a.txt", contenido="a\nB\nc\n")["cambios"])
        self.assertIn("-b\n+B\n c", self.detalle("reemplazar", archivo="a.txt", antes="b", despues="B")["cambios"])
        self.assertEqual(self.detalle("mover", origen="a.txt", destino="x/")["destino"], "x/a.txt")

    def test_muestra_el_codigo_sin_trucos(self):
        self.archivo("import os\nos.remove('a') # \x1b[2K\u202e oculto")
        detalle = self.detalle("ejecutar_python", archivo="p.py")
        self.assertIn("os.remove('a') # ?[2K? oculto", detalle["código"])
        self.assertIn("borra", detalle["OJO, este programa"])

    def test_solo_ejecuta_python(self):
        self.archivo("hola", "a.txt")
        self.assertIn("solo se pueden ejecutar", self.usar("ejecutar_python", archivo="a.txt"))

    def test_ejecutar_devuelve_el_error(self):
        self.archivo("1 / 0")
        real = ejecucion.correr
        with patch.object(ejecucion, "correr", side_effect=lambda ruta: real(ruta, "")):
            resultado = self.usar("ejecutar_python", archivo="p.py")
        self.assertIn("ZeroDivisionError", resultado)
        self.assertTrue(resultado.endswith("[terminó con error (código 1)]"))

    def test_queda_anotado_lo_que_decidio(self):
        self.usar("escribir", archivo="ñ.txt", contenido="x")
        self.usar("borrar", no, archivo="ñ.txt")
        self.usar("leer", archivo="ñ.txt")
        lineas = self.leido(".vision/registro.jsonl").splitlines()
        apuntes = [(a["accion"], a["sobre"], a["permitido"]) for a in map(json.loads, lineas)]
        self.assertEqual(apuntes, [("escribir", "ñ.txt", True), ("borrar", "ñ.txt", False)])

    def test_si_no_se_puede_anotar_no_lo_hace(self):
        self.archivo("", ".vision")  # un archivo donde debería ir la carpeta
        self.assertTrue(self.usar("escribir", archivo="a.txt", contenido="x").startswith("error"))
        self.assertFalse((self.carpeta / "a.txt").exists())


class Catalogo(unittest.TestCase):
    def test_todo_lo_que_cambia_algo_pide_permiso(self):
        libres = {n for n, h in herramientas.HERRAMIENTAS.items() if not h.pide_permiso}
        self.assertEqual(libres - {"sonido", "brillo", "hora_en", "estado_pc"}, {"listar", "leer", "buscar", "calcular"})

    def test_cada_permiso_se_pregunta_en_palabras(self):
        con_permiso = {n for n, h in herramientas.HERRAMIENTAS.items() if h.pide_permiso}
        self.assertLessEqual(con_permiso, set(herramientas.EN_PALABRAS))
        self.assertEqual(herramientas.en_palabras("mover", {"origen": "a.txt", "destino": "b/"}), "mover a.txt a b/")

    def test_cuenta_lo_que_hizo_con_palabras_de_todos(self):
        for accion, datos, resultado, dice in (
            ("leer", {"archivo": "a.txt"}, "leche\npan", "leí a.txt"),
            ("listar", {}, "a.txt — 90 bytes, 2026-12-25 10:00", "miré qué hay en la carpeta"),
            ("escribir", {"archivo": "a.txt"}, "guardado a.txt (4 caracteres)", "guardado a.txt (4 caracteres)"),
            ("borrar", {"archivo": "a.txt"}, SIN_PERMISO, "no me diste permiso para borrar a.txt"),
            ("borrar", {"archivo": "a.txt"}, "error: no existe", "no pude borrar a.txt: no existe"),
            ("volar", {}, "error: no existe la herramienta volar", "no pude volar: no existe la herramienta volar"),
            ("calcular", {}, "1 + 1 = 2\notra línea\x1b", "1 + 1 = 2"),
        ):
            with self.subTest(accion, resultado=resultado):
                self.assertEqual(herramientas.contar(accion, datos, resultado), dice)

    def test_que_archivo_queda_despues_de_cada_permiso(self):
        trabajo = config.TRABAJO.resolve()
        for accion, datos, ruta in (
            ("escribir", {"archivo": "a.txt"}, trabajo / "a.txt"),
            ("mover", {"origen": "a.txt", "destino": "b/a.txt"}, trabajo / "b" / "a.txt"),
            ("copiar", {"origen": "a.txt", "destino": "b/a.txt"}, trabajo / "b" / "a.txt"),
            ("guardar_guia", {"archivo": "documentos/guias/redes.docx"}, config.DOCUMENTOS / "guias" / "redes.docx"),
            ("borrar", {"archivo": "a.txt"}, None),
            ("abrir", {"nombre": "Word"}, None),
        ):
            with self.subTest(accion):
                self.assertEqual(herramientas.ruta_de(accion, datos), ruta)

    def test_el_esquema_coincide_con_las_funciones(self):
        for esquema in herramientas.esquemas():
            funcion = esquema["function"]
            with self.subTest(funcion["name"]):
                codigo = herramientas.HERRAMIENTAS[funcion["name"]].funcion.__code__
                parametros = codigo.co_varnames[: codigo.co_argcount]
                self.assertEqual(tuple(funcion["parameters"]["properties"]), parametros)

    def test_herramienta_desconocida(self):
        self.assertIn("listar", herramientas.usar("volar", {}, si))


if __name__ == "__main__":
    unittest.main()
