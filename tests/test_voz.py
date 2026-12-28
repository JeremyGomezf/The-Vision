import io
import os
import sys
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import Mock, patch

import apoyo  # noqa: F401  (que no use la voz de nadie)
from vision import config, voz, voz_propia
from vision.voz import Frases, para_decir


class ParaDecir(unittest.TestCase):
    def test_quita_lo_que_se_escribe_pero_no_se_dice(self):
        casos = {
            "**Hola**, soy _The Vision_.": "Hola, soy The Vision.",
            "## Lista\n- uno\n* dos": "Lista. uno. dos.",
            "Mira `print(1)`:\n```python\nx = 1\n```\nListo.": "Mira print(1): Listo.",
            "| a | b |\n|---|---|\n| 1 | 2 |\nFin": "Fin.",
            "Ve a [Ollama](https://ollama.com) o https://x.y/z": "Ve a Ollama o el enlace que ves en pantalla.",
            "¡Claro! 😀👍🏽 Vamos 🚀": "¡Claro! Vamos.",
            "Pesa 940 kg (observatorio.pdf, página 1). ¿Algo (más)?": "Pesa 940 kg. ¿Algo (más)?",
            "(`redes_2026.pdf`, página 3)": "",
        }
        for escrito, dicho in casos.items():
            with self.subTest(escrito):
                self.assertEqual(para_decir(escrito), dicho)

    def test_las_cuentas_se_entienden(self):
        self.assertEqual(para_decir("5 * 3 = 15"), "5 por 3 = 15.")
        self.assertEqual(para_decir("nombre_de_archivo.txt"), "nombre de archivo.txt.")

    def test_las_formulas_se_dicen_como_las_diria_un_profesor(self):
        casos = {
            "x = (−b ± √(b² − 4ac)) / (2a)": "x = ( menos b más menos raíz de (b al cuadrado menos 4ac)) entre (2a).",
            "f'(x) = 3x² + 1": "f prima de x = 3x al cuadrado más 1.",
            "Vale 2π y cae a 9.8 m/s².": "Vale 2 pi y cae a 9.8 metros por segundo al cuadrado.",
            "Son 20 m², 3 km/s y 25°C.": "Son 20 metros cuadrados, 3 kilómetros por segundo y 25°C.",
            "El H₂O, xᵢ y x₁": "El H2O, x sub i y x1.",
            "P(A|B) ≤ 0.5": "P de A dado B menor o igual que 0.5.",
            "|x| = 10⁻³": "valor absoluto de x = 10 a la menos 3.",
            "8 - 3 = 5, de 10-15 minutos": "8 menos 3 = 5, de 10-15 minutos.",
            "Uso C++ y sé + de lo que crees": "Uso C++ y sé más de lo que crees.",
        }
        for escrito, dicho in casos.items():
            with self.subTest(escrito):
                self.assertEqual(para_decir(escrito), dicho)

    def test_sin_palabras_no_dice_nada(self):
        for texto in "", "   \n", "***", "---", "🚀", "```\nx = 1\n```":
            self.assertEqual(para_decir(texto), "")


class EnVivo(unittest.TestCase):
    def partir(self, texto, tamano):
        frases, salida = Frases(), []
        for i in range(0, len(texto), tamano):
            salida += frases.agregar(texto[i : i + tamano])
        return salida + frases.terminar()

    def test_entrega_cada_frase_apenas_termina(self):
        frases = Frases()
        self.assertEqual(frases.agregar("Quito es la capital"), [])
        self.assertEqual(frases.agregar(". Guayaquil"), ["Quito es la capital."])
        self.assertEqual(frases.terminar(), ["Guayaquil."])

    def test_da_igual_en_cuantos_pedazos_llegue(self):
        texto = "¡Hola! El Sr. Pérez tiene 3.5 millones. Va el código:\n```py\nx = 1.\n\nprint(x)\n```\nEso es todo. ¿Algo más?"
        esperado = ["¡Hola! El Sr. Pérez tiene 3.5 millones.", "Va el código:", "Eso es todo. ¿Algo más?"]
        for tamano in 1, 3, 7, len(texto):
            with self.subTest(tamano):
                self.assertEqual(self.partir(texto, tamano), esperado)

    def test_un_codigo_sin_cerrar_no_se_lee(self):
        self.assertEqual(self.partir("Aquí lo tienes:\n```py\nborrar_todo()", 4), ["Aquí lo tienes:"])


class VozDelSistema(unittest.TestCase):
    def test_fuera_de_windows_lo_explica(self):
        with patch.object(sys, "platform", "linux"), self.assertRaisesRegex(voz.ErrorVoz, "Windows"):
            voz.Voz().preparar()

    def test_habla_con_la_voz_que_se_elija(self):
        with tempfile.TemporaryDirectory() as carpeta, patch.object(config, "MI_VOZ", Path(carpeta)), patch.object(voz.Voz, "_abrir") as abrir:
            for nombre in "Ana", "Luis":
                (Path(carpeta) / nombre).mkdir()
                (Path(carpeta) / nombre / "voz.json").write_text("{}", encoding="utf-8")
            dicen = {nombre: Mock(**{"decir.return_value": array("h", [1] * 100)}) for nombre in ("Ana", "Luis")}
            esta = voz.Voz()
            with patch.object(voz_propia, "abrir", side_effect=lambda lugar: dicen[lugar.name]):
                self.assertEqual(esta.preparar(), ["Ana", "Luis"])
                for pedida, habla in ("Luis", "Luis"), ("Ana", "Ana"), ("Raul", "Ana"), ("", "Ana"):
                    with self.subTest(pedida):
                        esta.sintetizar(f"Hola, {pedida}.", pedida)
                        dicen[habla].decir.assert_called_with(f"Hola, {pedida}.", 0)
            os.utime(Path(carpeta) / "Luis" / "voz.json", (1, 1))
            with patch.object(voz_propia, "abrir", side_effect=ValueError):  # la de Luis se dañó: habla con la que sirve
                esta.sintetizar("Hola.", "Luis")
            dicen["Ana"].decir.assert_called_with("Hola.", 0)
            abrir.assert_not_called()

    def test_si_hay_una_grabada_no_ofrece_las_de_windows(self):
        with tempfile.TemporaryDirectory() as carpeta, patch.object(config, "MI_VOZ", Path(carpeta)), patch.object(voz.Voz, "_abrir") as abrir:
            esta, suya = voz.Voz(), Mock(**{"decir.return_value": array("h", [1] * 100)})
            esta._voces = {"Raul": 0, "Sabina": 1}
            self.assertEqual(esta.preparar(), ["Raul", "Sabina"])
            (Path(carpeta) / "voz.json").write_text("{}", encoding="utf-8")
            abrir.reset_mock()
            with patch.object(voz_propia, "abrir", return_value=suya) as leer:
                self.assertEqual(esta.preparar(), [voz_propia.NOMBRE])
                for _ in range(2):
                    self.assertTrue(esta.sintetizar("Hola.", "Sabina", 3).startswith(b"RIFF"))
            suya.decir.assert_called_with("Hola.", 3)
            leer.assert_called_once()  # se queda en memoria
            abrir.assert_not_called()  # la de Windows ya no hace falta
            os.utime(Path(carpeta) / "voz.json", (1, 1))  # cambió, y ahora está dañada: mejor la de Windows que quedarse mudo
            with patch.object(voz_propia, "abrir", side_effect=ValueError) as leer:
                self.assertEqual(esta.preparar(), ["Raul", "Sabina"])
                self.assertEqual(esta.preparar(), ["Raul", "Sabina"])
            leer.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "usa la voz de Windows")
    def test_habla_de_verdad(self):
        esta = voz.Voz()
        self.addCleanup(esta.cerrar)
        try:
            nombres = esta.preparar()
        except voz.ErrorVoz as error:
            self.skipTest(str(error))  # por ejemplo, las PC de GitHub no traen voz en español
        self.assertEqual(len(nombres), len(set(nombres)))
        with patch.object(config, "VOZ", nombres[-1].lower()):
            self.assertEqual(esta.preparar()[0], nombres[-1])

        def segundos(texto, **opciones):
            with wave.open(io.BytesIO(esta.sintetizar(texto, **opciones))) as audio:
                return audio.getnframes() / audio.getframerate()

        corta = segundos("Hola.")
        self.assertGreater(corta, 0.3)
        self.assertGreater(segundos("Mañana lloverá en Guayaquil, así que lleva paraguas."), 2 * corta)
        self.assertLess(segundos("Hola, ¿cómo estás?", velocidad=6), segundos("Hola, ¿cómo estás?", velocidad=-6))
        self.assertGreater(segundos("Hola.", voz="No existe"), 0.3)  # usa la de siempre
        esta._proceso.kill()  # si se cae, la siguiente frase la vuelve a abrir
        esta._proceso.wait()
        self.assertGreater(segundos("Sigo aquí."), 0.3)
