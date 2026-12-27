import json
import unittest
from unittest.mock import patch

from apoyo import ConCarpeta, Permisos
from vision import ejecucion, ollama, programador
from vision.programador import Ejemplo, leer_ejemplos

SUMA = [{"entrada": ["5", "3"], "debe_mostrar": ["8"]}]
SUMA_BIEN = "print(int(input('a: ')) + int(input('b: ')))"
SUMA_MAL = "print(int(input('a: ')) - int(input('b: ')))"


def bloque(codigo):
    return f"```python\n{codigo}\n```"


class Ejemplos(unittest.TestCase):
    def test_lee_lo_que_responde_un_modelo(self):
        esperado = [Ejemplo(("5", "3"), ("8",))]
        for respuesta in (
            json.dumps(SUMA),
            f"Claro:\n```json\n{json.dumps(SUMA, indent=2)}\n```\nEspero que sirva.",
            json.dumps({"ejemplos": SUMA}),
            '[{"entrada": [5, 3], "debe_mostrar": 8}]',
            '[{"entrada": "5\\n3", "debe_mostrar": "8"}]',
            f'<think>quizá [{{"entrada": ["1"], "debe_mostrar": ["9"]}}]</think>{json.dumps(SUMA)}',
        ):
            with self.subTest(respuesta=respuesta):
                self.assertEqual(leer_ejemplos(respuesta), esperado)

    def test_ignora_lo_que_no_sirve(self):
        for respuesta in (
            "", "[]", "No se me ocurre ninguno", "[1, 2]", '["a"]', "[" * 5000, '[{"entrada": ["1"]}]',
            '[{"entrada": ["1"], "debe_mostrar": []}]', '[{"entrada": {"a": 1}, "debe_mostrar": ["1"]}]',
            '[{"entrada": ["1"], "debe_mostrar": [true]}]', '[{"entrada": ["1"], "debe_mostrar": ["2"',
        ):
            with self.subTest(respuesta=respuesta[:40]):
                self.assertEqual(leer_ejemplos(respuesta), [])

    def test_descarta_lo_que_un_programa_bueno_no_cumpliria(self):
        base, filas = "Pedido: lee notas.csv y dime si pasa cada alumno", {"alumno,nota", "Ana,9", "Luis,7"}
        for entrada, debe, queda in (
            (["alumno,nota", "Ana,9", "Luis,7"], ["9", "7"], ([], ["9", "7"])),  # es lo que ya tiene el archivo
            (["alumno,nota", "Eva,3"], ["3"], None), (["Eva,3"], ["3"], None),  # son otras filas
            (["Ana"], ["9"], (["Ana"], ["9"])),  # el programa pregunta de quién
            (["Eva"], ["Not found", "Eva", "pasa"], (["Eva"], ["Eva", "pasa"])), (["Eva"], ["Error", "0.6..."], None),  # se inventa los mensajes
        ):
            with self.subTest(entrada=entrada, debe=debe):
                ejemplo = programador._creible(Ejemplo(tuple(entrada), tuple(debe)), base, filas)
                self.assertEqual(ejemplo, queda and Ejemplo(*map(tuple, queda)))
        suma = Ejemplo(("1,5", "2"), ("3.5",))
        self.assertEqual(programador._creible(suma, "Pedido: una calculadora", set()), suma)

    def test_no_mas_de_tres(self):
        self.assertEqual(len(leer_ejemplos(json.dumps(SUMA * 5))), 3)


class Pedidos(ConCarpeta):
    def test_entiende_cuando_le_piden_un_programa(self):
        for frase, archivo in (
            ("Hazme un juego de adivinar un número.", "juego_adivinar_numero.py"),
            ("¿Me puedes hacer un programa en Python que convierta dólares a euros?", "convierta_dolares_euros.py"),
            ("Quiero que crees un script para renombrar fotos", "script_renombrar_fotos.py"),
            ("Prográmame una calculadora", "calculadora.py"), ("crea un programa", "programa.py"),
            ("Hazme una lista de tareas en la consola donde pueda agregar y borrar", "lista_tareas_agregar.py"),
        ):
            with self.subTest(frase):
                self.assertEqual(programador.archivo_para(frase), archivo)

    def test_lo_demas_no_es_un_programa(self):
        for frase in (
            "crea un archivo con mi lista", "escribe un poema", "¿qué programa me recomiendas?", "programa", "",
            "hazme un resumen de las listas en python", "hazme una tabla de la consola de git", "¿qué es la consola?",
        ):
            with self.subTest(frase):
                self.assertIsNone(programador.archivo_para(frase))

    def test_no_pisa_uno_que_ya_existe(self):
        self.archivo("", "calculadora.py")
        self.assertEqual(programador.archivo_para("hazme una calculadora"), "calculadora_2.py")


class Crear(ConCarpeta):
    def crear(self, *versiones, ejemplos="[]", permisos=None, pedido="algo", plan="plan"):
        """La primera versión pasa la revisión; las demás son correcciones. Al final «prueba» la persona."""
        respuestas = [plan]
        if ejemplos is not None:  # None: no debe ni pedirlos
            respuestas.append(ejemplos if isinstance(ejemplos, str) else json.dumps(ejemplos))
        respuestas += [bloque(versiones[0]), "APROBADO", *(bloque(v) for v in versiones[1:])]
        self.permisos = permisos or Permisos()
        self.avisos = []
        real = ejecucion.correr

        def correr(ruta, entrada=None):  # sin teclado en las pruebas: escribe 5 y 3
            return real(ruta, "5\n3\n" if entrada is None else entrada)

        with (
            patch.object(ollama, "chat", side_effect=[{"content": r} for r in respuestas]) as self.chat,
            patch.object(ejecucion, "correr", side_effect=correr) as self.correr,
        ):
            return programador.crear("p.py", pedido, self.permisos, self.avisos.append)

    def ultimo_pedido(self):
        return self.chat.call_args.args[1][-1]["content"]

    def test_corrige_con_el_error_real(self):
        final = self.crear("print(1 / 0)", "print('ya')")
        self.assertIn("Terminó sin errores", final)
        self.assertIn("ZeroDivisionError", self.ultimo_pedido())
        self.assertIn("print(1 / 0)", self.ultimo_pedido())

    def test_detecta_un_resultado_malo_aunque_no_falle(self):
        final = self.crear(SUMA_MAL, SUMA_BIEN, ejemplos=SUMA)
        self.assertIn("Cumplió los ejemplos (1). Terminó sin errores.", final)
        self.assertIn("no apareció «8»", self.ultimo_pedido())
        self.assertIn("a: b: 2", self.ultimo_pedido())

    def test_los_ejemplos_llegan_al_que_programa(self):
        self.crear(SUMA_BIEN, ejemplos=SUMA)
        self.assertIn("si escribes «5», «3», muestra «8»", self.chat.call_args_list[2].args[1][-1]["content"])

    def test_no_usa_ejemplos_que_la_persona_rechaza(self):
        final = self.crear(SUMA_MAL, ejemplos=SUMA, permisos=Permisos(negar=["probar_con_ejemplos"]))
        self.assertIn("Terminó sin errores", final)
        self.assertEqual(self.correr.call_count, 1)

    def test_con_azar_no_hay_ejemplos_que_valgan(self):
        final = self.crear("print('ya')", ejemplos=None, pedido="un juego", plan="1. Elige un número al azar.")
        self.assertIn("Terminó sin errores", final)
        self.assertNotIn("probar_con_ejemplos", self.permisos.nombres)

    def test_ve_como_son_los_archivos_que_nombra_el_pedido(self):
        self.archivo("alumno,nota\nAna,9\n" + "x" * 5000, "clase/notas.csv")
        self.archivo("otra cosa", "privado.txt")
        self.crear("print('ya')", pedido="un programa que lea notas.csv")
        for llamada in self.chat.call_args_list:  # quien planifica, quien propone ejemplos, quien programa y quien revisa
            texto = llamada.args[1][-1]["content"]
            self.assertRegex(texto, r"clase/notas\.csv ya existe[\s\S]*alumno,nota\nAna,9")
            self.assertLess(len(texto), 2000)
            self.assertNotIn("otra cosa", texto)

    def test_lo_que_tiene_el_archivo_no_se_escribe_con_el_teclado(self):
        self.archivo("Ana,8\nLuis,6\n", "notas.csv")
        ejemplos = [
            {"entrada": ["Ana,8", "Luis,6"], "debe_mostrar": ["7"]}, {"entrada": ["Eva,1", "Leo,2"], "debe_mostrar": ["1.5"]},
        ]
        self.assertIn("Cumplió los ejemplos (1)", self.crear("print(7)", ejemplos=ejemplos, pedido="un programa que lea notas.csv"))
        self.assertEqual(self.permisos.pedidos[0][1], {"ejemplo 1": "sin escribir nada, muestra «7»"})

    def test_un_menu_que_espera_mas_datos_cumple(self):
        menu = "while True:\n    print('doble:', int(input('> ')) * 2)"
        self.crear(menu, "x", "x", ejemplos=[{"entrada": ["4"], "debe_mostrar": ["8"]}])
        self.assertTrue(any("Cumplió los ejemplos" in a for a in self.avisos))

    def test_sintaxis_mala_no_se_guarda_ni_pide_permiso(self):
        self.crear("print(", "print(1)")
        self.assertEqual(self.permisos.nombres, ["escribir", "ejecutar_python"])
        self.assertIn("SyntaxError", self.ultimo_pedido())

    def test_un_programa_vacio_no_cuenta_como_bueno(self):
        self.assertIn("Terminó", self.crear("", "print(1)"))
        self.assertIn("vacío", self.ultimo_pedido())

    def test_se_rinde_tras_tres_versiones(self):
        final = self.crear("1/0", "2/0", "3/0")
        self.assertIn("3 intentos. Lo último quedó en p.py", final)
        self.assertEqual(self.correr.call_count, 3)

    def test_si_no_quedo_nada_guardado_no_lo_dice(self):
        final = self.crear("(", "((", "(((")
        self.assertIn("3 intentos", final)
        self.assertNotIn("quedó", final)

    def test_se_detiene_si_repite_el_codigo(self):
        self.assertIn("repitió", self.crear("1/0", "1/0"))

    def test_cada_version_pide_permiso_y_muestra_lo_que_cambia(self):
        self.crear("1/0", "print(2)")
        self.assertEqual(self.permisos.nombres, ["escribir", "ejecutar_python"] * 2)
        self.assertEqual(self.permisos.pedidos[0][1]["contenido"], "1/0\n")
        self.assertIn("-1/0\n+print(2)", self.permisos.pedidos[2][1]["cambios"])

    def test_avisa_si_el_programa_es_delicado(self):
        self.crear("import os\nprint(os.remove)")
        self.assertIn("borra", self.permisos.pedidos[1][1]["OJO, este programa"])

    def test_sin_permiso_no_ejecuta(self):
        for negar, esperado in (("ejecutar_python", "No se ejecutó"), ("escribir", "no dio permiso")):
            with self.subTest(negar=negar):
                self.assertIn(esperado, self.crear("print(1)", ejemplos=SUMA, permisos=Permisos(negar=[negar])))
                self.correr.assert_not_called()

    def test_ctrl_c_no_intenta_corregir(self):
        with patch.object(ejecucion, "correr", return_value=ejecucion.Ejecucion("", "x", True)):
            respuestas = [{"content": c} for c in ("plan", json.dumps(SUMA), bloque("print(1)"), "APROBADO")]
            with patch.object(ollama, "chat", side_effect=respuestas):
                self.assertIn("Lo detuviste", programador.crear("p.py", "x", Permisos(), lambda _: None))

    def test_un_juego_que_sigue_abierto_no_se_corrige(self):
        abierto = ejecucion.Ejecucion("", "se detuvo: no terminó en 300 segundos", cancelada=True)
        respuestas = [{"content": c} for c in ("plan", "[]", bloque("print(1)"), "APROBADO")]
        with patch.object(ejecucion, "correr", return_value=abierto), patch.object(ollama, "chat", side_effect=respuestas):
            self.assertIn("no terminó en 300", programador.crear("p.py", "x", Permisos(), lambda _: None))

    def test_modifica_un_programa_que_ya_existe(self):
        (self.carpeta / "p.py").write_bytes("print('año')\r\n".encode("cp1252"))
        self.crear("print('nuevo')", pedido="cambia el saludo")
        self.assertTrue(self.chat.call_args_list[0].args[1][-1]["content"].endswith("print('año')\n"))
        self.assertEqual((self.carpeta / "p.py").read_text(), "print('nuevo')\n")

    def test_si_no_lo_logra_devuelve_el_original(self):
        original = "print('funcionaba')\r\n".encode() + b"# \xf1"
        (self.carpeta / "p.py").write_bytes(original)
        self.assertIn("quedó como estaba", self.crear("1/0", "2/0", "3/0"))
        self.assertEqual((self.carpeta / "p.py").read_bytes(), original)

    def test_si_ollama_se_cae_a_medias_devuelve_el_original(self):
        self.archivo("print('funcionaba')\n")
        respuestas = [{"content": c} for c in ("plan", "[]", bloque("1/0"), "APROBADO")]
        with patch.object(ollama, "chat", side_effect=[*respuestas, ollama.ErrorModelo("se cayó")]):
            final = programador.crear("p.py", "x", Permisos(), lambda _: None)
        self.assertIn("quedó como estaba", final)
        self.assertIn("funcionaba", (self.carpeta / "p.py").read_text())

    def test_ctrl_c_en_cualquier_momento_no_cierra_vision(self):
        with patch.object(ollama, "chat", side_effect=KeyboardInterrupt):
            self.assertEqual(programador.crear("p.py", "x", Permisos(), lambda _: None), "Lo detuviste.")

    def test_no_sale_de_la_carpeta(self):
        with patch.object(ollama, "chat") as chat:
            self.assertIn("fuera", programador.crear("../p.py", "x", Permisos(), lambda _: None))
        chat.assert_not_called()


if __name__ == "__main__":
    unittest.main()
