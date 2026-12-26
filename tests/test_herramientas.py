import json
import os
import unittest
from unittest.mock import patch

from apoyo import ConCarpeta, Permisos, no, si
from vision import config, ejecucion, herramientas
from vision.herramientas import SIN_PERMISO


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
        self.assertEqual(self.usar("listar"), "a.txt")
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
            self.assertEqual(self.usar("listar"), "(vacía)")

    def test_entiende_el_nombre_de_la_carpeta(self):
        trabajo = self.carpeta / "trabajo"
        trabajo.mkdir()
        with patch.object(config, "TRABAJO", trabajo):
            self.usar("escribir", archivo="trabajo/a.txt", contenido="x")
            self.assertEqual(self.usar("listar"), "a.txt")


class Mirar(ConHerramientas):
    def test_listar(self):
        self.assertEqual(self.usar("listar"), "(vacía)")
        self.archivo("", "b/c.txt")
        self.archivo("", "a.txt")
        self.assertEqual(self.usar("listar"), "a.txt\nb/\nb/c.txt")
        self.assertEqual(self.usar("listar", carpeta="b"), "b/c.txt")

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
        self.assertEqual(
            self.usar("buscar", texto="TELEFONO"),
            "x/contactos.txt:2: Teléfono: 099\n[no pude mirar dentro de foto.png]",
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
                self.assertEqual(self.usar("listar"), "a.txt")
                self.assertEqual(self.leido("a.txt"), "uno")

    def test_reemplazar_conserva_el_resto(self):
        for original in ("año=1\r\npuerto=8080\r\n".encode("cp1252"), "año=1\npuerto=8080\n".encode(),
                         "año=1\r\npuerto=8080".encode("utf-8-sig")):
            with self.subTest(original=original):
                (self.carpeta / "c.ini").write_bytes(original)
                self.usar("reemplazar", archivo="c.ini", antes="puerto=8080", despues="puerto=9090")
                self.assertEqual((self.carpeta / "c.ini").read_bytes(), original.replace(b"8080", b"9090"))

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

    def test_restaurar_deshace_y_rehace(self):
        self.usar("escribir", archivo="a.txt", contenido="uno")
        self.usar("escribir", archivo="a.txt", contenido="dos")
        self.usar("restaurar", archivo="a.txt")
        self.assertEqual(self.leido("a.txt"), "uno")
        self.usar("restaurar", archivo="a.txt")
        self.assertEqual(self.leido("a.txt"), "dos")
        self.usar("borrar", archivo="a.txt")
        self.assertEqual(self.usar("listar"), "(vacía)")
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
        apuntes = [(a["accion"], a["archivo"], a["permitido"]) for a in map(json.loads, lineas)]
        self.assertEqual(apuntes, [("escribir", "ñ.txt", True), ("borrar", "ñ.txt", False)])

    def test_si_no_se_puede_anotar_no_lo_hace(self):
        self.archivo("", ".vision")  # un archivo donde debería ir la carpeta
        self.assertTrue(self.usar("escribir", archivo="a.txt", contenido="x").startswith("error"))
        self.assertFalse((self.carpeta / "a.txt").exists())


class Catalogo(unittest.TestCase):
    def test_todo_lo_que_cambia_algo_pide_permiso(self):
        libres = {n for n, h in herramientas.HERRAMIENTAS.items() if not h.pide_permiso}
        self.assertEqual(libres, {"listar", "leer", "buscar", "calcular"})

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
