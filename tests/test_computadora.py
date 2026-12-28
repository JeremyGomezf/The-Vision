import sys
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from apoyo import ConCarpeta, Permisos, sin_apertura
from vision import agente, computadora, herramientas, ollama
from vision.texto import fecha_larga

MENU = {
    "Word": "word", "WordPad": "wordpad", "Calculadora": "calc", "Visual Studio": "vs", "Visual Studio Code": "code",
    "Símbolo del sistema": "cmd", "Microsoft Edge": "edge", "EA": "ea", "Documentation": "vlc",
}


class SinTocarNada(ConCarpeta):
    """Anota lo que se abriría y las teclas que se pulsarían, sin hacerlo."""

    def setUp(self):
        super().setUp()
        self.hecho = []
        for objeto, nombre, sustituto in (
            (computadora, "_programas", lambda: MENU),
            (computadora, "_registrado", {"chrome": "C:\\Archivos\\chrome.exe"}.get),
            (computadora, "_pulsar", lambda tecla, veces=1: self.hecho.append((tecla, veces))),
            (computadora.subprocess, "Popen", lambda orden: self.hecho.append(orden[1])),
            (computadora.webbrowser, "open", self.hecho.append),
            (computadora, "_ventanas", lambda: []),  # que una prueba no cierre lo que tienes abierto
        ):
            parche = patch.object(objeto, nombre, sustituto)
            parche.start()
            self.addCleanup(parche.stop)


class Abrir(SinTocarNada):
    def test_entiende_como_habla_la_gente(self):
        for dicho, claro in (
            ("Calculadora", "Calculadora"), ("la calculadora", "Calculadora"), ("calculadra", "Calculadora"),
            ("word", "Word"), ("el programa Word", "Word"), ("visual studio", "Visual Studio"),
            ("VS Code", "Visual Studio Code"), ("visual estudio code", "Visual Studio Code"), ("edge", "Microsoft Edge"),
            ("cmd", "Símbolo del sistema"), ("ea", "EA"), ("mis descargas", "la carpeta descargas"),
            ("la carpeta de imágenes", "la carpeta imagenes"), ("wikipedia.org", "https://wikipedia.org"),
            ("http://sitio.py/a?b=1", "https://sitio.py/a?b=1"), ("Google Chrome", "Chrome"),
            ("el navegador", "https://www.google.com"), ("Netflix", "https://www.netflix.com"), ("el wasap", "https://web.whatsapp.com"),
        ):
            with self.subTest(dicho):
                self.assertEqual(computadora.encontrar(dicho)[0], claro)

    def test_solo_abre_lo_que_ya_esta_instalado(self):
        for dicho in (
            "", "la", "e", "photoshop", "powershell -c algo", "cmd.exe", "C:\\Windows\\System32\\cmd.exe", "calc & del *",
            "\\\\servidor\\programa", "tarea.py", "file:///C:/", "https://google.com@malo.com/", "shell:Startup", "el documento",
        ):
            with self.subTest(dicho), self.assertRaises(ValueError):
                computadora.abrir(dicho)
        self.assertEqual(self.hecho, [])

    def test_abre_lo_que_corresponde(self):
        for dicho in "word", "descargas", "wikipedia.org", "chrome":
            computadora.abrir(dicho)
        self.assertEqual(self.hecho, [
            "shell:AppsFolder\\word", "shell:Downloads", "https://wikipedia.org", "C:\\Archivos\\chrome.exe",
        ])


class Mostrar(SinTocarNada):
    """El botón que aparece cuando guarda algo."""

    def test_solo_abre_lo_que_es_para_leer(self):
        with (
            patch.object(computadora.os, "startfile", self.hecho.append, create=True),
            patch.object(computadora.subprocess, "Popen", self.hecho.append),
            patch.object(computadora.sys, "platform", "win32"),
        ):
            for nombre, boton in ("guía.docx", "Abrir"), ("Notas.TXT", "Abrir"), ("juego.py", "Ver en su carpeta"):
                ruta = self.carpeta / nombre
                self.assertEqual(computadora.boton_para(ruta), boton)
                with self.assertRaisesRegex(ValueError, "ya no está"):
                    computadora.mostrar(ruta)
                ruta.touch()
                computadora.mostrar(ruta)
        # Un programa solo se enseña: abrirlo lo ejecutaría sin haber visto el código.
        self.assertEqual(self.hecho, [
            self.carpeta / "guía.docx", self.carpeta / "Notas.TXT", f'explorer.exe /select,"{self.carpeta / "juego.py"}"',
        ])

    def test_fuera_de_windows_no_hay_boton(self):
        with patch.object(computadora.sys, "platform", "linux"):
            self.assertIsNone(computadora.boton_para(self.carpeta / "a.txt"))


class Sonido(SinTocarNada):
    def test_volumen_exacto(self):
        self.assertEqual(computadora.sonido("30 %"), "Volumen al 30 %.")
        self.assertEqual(self.hecho, [(0xAE, 50), (0xAF, 15)])

    def test_cuenta_justo_lo_que_hizo(self):
        """Con «Listo.», el modelo decía que había puesto la canción que le pidieron."""
        self.assertEqual(computadora.sonido("bajar"), "Bajé el volumen.")
        self.assertEqual(computadora.sonido("Siguiente"), "Pasé a la siguiente canción.")

    def test_no_acepta_otra_cosa(self):
        for accion in "", "101", "-5", "apagar":
            with self.subTest(accion), self.assertRaises(ValueError):
                computadora.sonido(accion)
        self.assertEqual(self.hecho, [])


class Brillo(unittest.TestCase):
    def test_solo_llegan_a_powershell_numeros_y_palabras_conocidas(self):
        with patch.object(computadora, "_powershell", return_value=b"40\r\n") as orden:
            self.assertEqual(computadora.brillo("Bajar"), "Brillo al 40 %.")
            self.assertIn("$actual - 20", orden.call_args.args[0])
            for cuanto in "", "101", "-5", "50; calc", "$(calc)":
                with self.subTest(cuanto), self.assertRaises(ValueError):
                    computadora.brillo(cuanto)
            self.assertEqual(orden.call_count, 1)

    def test_si_la_pantalla_no_se_deja_lo_dice(self):
        with patch.object(computadora, "_powershell", side_effect=OSError), self.assertRaisesRegex(ValueError, "no deja"):
            computadora.brillo("50")


class AlFrente(SinTocarNada):
    def test_no_abre_el_menu_de_la_ventana(self):
        """Con la tecla Alt quedaba abierto, y la ventana ya no se cerraba: 7 de 7 veces."""
        with patch.object(computadora.ctypes, "windll", create=True):
            computadora._a_la_ventana(1, "traer")
        self.assertEqual(self.hecho, [(0xE8, 1)])


class Ventanas(SinTocarNada):
    """Con ventanas de mentira: anota lo que les haría. Las dos últimas son las suyas, y esas no se tocan."""

    ABIERTAS = [
        (1, "Carta - Word", "WINWORD"), (2, "Notas: Bloc de notas", "Notepad"), (3, "receta de word - Google Chrome", "chrome"),
        (4, "Correo - Google Chrome", "chrome"), (5, "Bad Bunny - Tití", "Spotify"), (6, "Inicio - Personal: Microsoft\u200b Edge", "msedge"),
        (7, "Calculadora", "ApplicationFrameHost"), (8, "Vision", "chrome"), (9, "Necesito tu permiso · Vision", "chrome"),
    ]

    def setUp(self):
        super().setUp()
        for nombre, sustituto in (
            ("_ventanas", lambda: self.ABIERTAS), ("_a_la_ventana", lambda cual, accion: self.hecho.append((cual, accion)) or True),
        ):
            parche = patch.object(computadora, nombre, sustituto)
            parche.start()
            self.addCleanup(parche.stop)

    def test_encuentra_la_que_dicen(self):
        for dicho, cuales in (
            ("Word", [1]), ("el bloc de notas", [2]), ("Chrome", [3, 4]), ("Google Chrome", [3, 4]), ("spotify", [5]),
            ("edge", [6]), ("la calculadra", [7]),
        ):
            with self.subTest(dicho):
                self.hecho.clear()
                computadora.ventana("cerrar", dicho)
                self.assertEqual(self.hecho, [(cual, "cerrar") for cual in cuales])

    def test_si_no_esta_abierta_no_toca_otra(self):
        for dicho in "", "la", "photoshop", "receta", "la puerta", "todo", "Vision", "The Vision":
            with self.subTest(dicho), self.assertRaisesRegex(ValueError, "no veo"):
                computadora.ventana("cerrar", dicho)
        with self.assertRaisesRegex(ValueError, "no conozco"):
            computadora.ventana("romper", "word")
        self.assertEqual(self.hecho, [])

    def test_cuenta_justo_lo_que_hizo(self):
        """Pedirle que se cierre no es cerrarla: Word pregunta si quieres guardar."""
        self.assertRegex(computadora.ventana("cerrar", "word"), "^Le pedí a Word que se cierre.*sin guardar")
        self.assertIn("sus 2 ventanas", computadora.ventana("cerrar", "chrome"))
        self.assertEqual(computadora.ventana("minimizar", "word"), "Minimicé Word.")
        self.assertEqual(computadora.ventana("traer", "word"), "Traje Word al frente.")
        with patch.object(computadora, "_a_la_ventana", return_value=False), self.assertRaisesRegex(ValueError, "Windows no me dejó"):
            computadora.ventana("cerrar", "word")

    def test_el_agente_pide_permiso_y_muestra_cual_es(self):
        if sys.platform != "win32":
            self.skipTest("por ahora solo controla Windows")
        permisos = Permisos()
        self.assertIn("Le pedí a Word", herramientas.usar("ventana", {"accion": "cerrar", "nombre": "word"}, permisos))
        self.assertEqual(permisos.pedidos, [("ventana", {"accion": "cerrar", "nombre": "Word"})])
        self.assertEqual(herramientas.en_palabras(*permisos.pedidos[0]), "cerrar Word")
        self.assertIn("no veo", herramientas.usar("ventana", {"accion": "cerrar", "nombre": "photoshop"}, permisos))
        self.assertEqual(len(permisos.pedidos), 1)


class Energia(unittest.TestCase):
    def test_entiende_lo_que_le_piden(self):
        for dicho, accion in (
            ("Apaga la PC", "apagar"), ("¿Puedes apagar la computadora, por favor?", "apagar"), ("reinicia mi laptop", "reiniciar"),
            ("Suspende el equipo.", "suspender"), ("pon la compu a dormir", "suspender"),
            ("apaga la música", None), ("apaga la luz", None), ("¿cómo apago la PC?", None), ("no apagues la PC", None),
            ("apaga la PC en 10 minutos", None), ("reinicia", None), ("mi PC se apaga sola", None),
        ):
            with self.subTest(dicho), patch.object(computadora.sys, "platform", "win32"):
                self.assertEqual(computadora.energia_pedida(dicho), accion)

    def test_no_cierra_nada_a_la_fuerza(self):
        """Con un tiempo de espera, Windows cierra los programas sin preguntar si quieres guardar."""
        with patch.object(computadora.threading, "Timer") as reloj, patch.object(computadora.subprocess, "Popen") as abrir:
            for accion, opcion in ("apagar", "/s"), ("reiniciar", "/r"):
                self.assertIn("sin guardar", computadora.energia(accion))
                self.assertEqual(abrir.call_count, 0)  # primero lo dice, después lo hace
                reloj.call_args.args[1]()
                self.assertEqual(abrir.call_args.args[0], ["shutdown.exe", opcion, "/t", "0"])
                abrir.reset_mock()
            with self.assertRaises(ValueError):
                computadora.energia("explotar")

    def test_el_modelo_no_puede_pedirlo(self):
        """Un documento con órdenes escondidas no debe ni llegar a preguntarlo."""
        self.assertNotIn("energia", herramientas.HERRAMIENTAS)


class Hora(unittest.TestCase):
    def test_se_dice_como_en_una_conversacion(self):
        for hora, minuto, dicho in (
            (0, 5, "Son las 12:05 de la madrugada."), (1, 0, "Es la 1:00 de la madrugada."),
            (9, 30, "Son las 9:30 de la mañana."), (13, 7, "Es la 1:07 de la tarde."), (23, 59, "Son las 11:59 de la noche."),
        ):
            with self.subTest(dicho), patch.object(computadora, "datetime") as reloj:
                reloj.now.return_value = datetime(2026, 12, 23, hora, minuto)
                self.assertEqual(computadora.hora(), dicho)

    def test_dentro_de_un_rato(self):
        with patch.object(computadora, "datetime") as reloj, patch.object(computadora, "date") as dia:
            reloj.now.return_value, dia.today.return_value = datetime(2026, 12, 25, 21, 4), date(2026, 12, 25)
            for rato, dicho in (
                ("media hora", "Serán las 9:34 de la noche."), ("un cuarto de hora", "Serán las 9:19 de la noche."), ("90 minutos", "Serán las 10:34 de la noche."),
                ("hora y media", "Serán las 10:34 de la noche."), ("dos horas y 20", "Serán las 11:24 de la noche."),
                ("3 horas y media", "Serán las 12:34 de la madrugada del sábado 26."), ("dieciséis horas", "Será la 1:04 de la tarde del sábado 26."),
            ):
                with self.subTest(rato):
                    self.assertEqual(computadora.hora_dentro_de(rato), dicho)

    @unittest.skipUnless(sys.platform == "win32", "usa una biblioteca de Windows")
    def test_en_otra_ciudad(self):
        for zona, horas in ("Asia/Tokyo", 9), ("America/Guayaquil", -5), ("Asia/Kolkata", 5.5):  # sin horario de verano
            self.assertEqual(computadora._diferencia(zona), timedelta(hours=horas))
        for zona in "Madrid", "", "Marte/Olimpo", "UTC+2":
            with self.subTest(zona), self.assertRaisesRegex(ValueError, "Europe/Madrid"):
                computadora.hora_en(zona)
        with patch.object(computadora, "_diferencia", return_value=timedelta(hours=1)), patch.object(computadora, "datetime") as reloj:
            reloj.now.return_value = datetime(2026, 12, 26, 1, 28)
            self.assertEqual(computadora.hora_en("Europe/Madrid"), "Allá es la 1:28 de la madrugada del sábado 26.")

    def test_el_modelo_la_recibe_solo_si_hace_falta(self):
        for pregunta, esperada in ("¿A qué hora cierran si falta una hora?", True), ("Hola, ¿y ahora?", False), ("¿A qué hora llega el tren?", False):
            with self.subTest(pregunta), patch.object(ollama, "chat", return_value={"content": "ok"}) as chat:
                agente.responder("m", pregunta, [], agente.contexto([], []), None)
                reglas, usuario = (m["content"] for m in sin_apertura(chat.call_args.args[1]))
                self.assertEqual(" de la " in usuario, esperada)
                self.assertNotRegex(reglas, r"\d:\d\d")


@unittest.skipUnless(sys.platform == "win32", "por ahora solo controla Windows")
class EnWindows(SinTocarNada):
    def test_ordenes_directas(self):
        for dicho, hecho in (
            ("Abre la calculadora.", "shell:AppsFolder\\calc"), ("¿Me puedes abrir Word, por favor?", "shell:AppsFolder\\word"),
            ("Ábreme wikipedia.org", "https://wikipedia.org"), ("Súbele un poco al volumen", (0xAF, 5)),
            ("baja la música", (0xAE, 5)), ("Volumen al 0%", (0xAE, 50)), ("Silencio.", (0xAD, 1)),
            ("pausa la canción", (0xB3, 1)), ("Siguiente canción", (0xB0, 1)), ("Pon música", (0xB3, 1)),
            # Se busca con las mismas letras que dijo la persona: «este año», no «este ano».
            ("Busca en Google los mejores celulares de este año", "https://www.google.com/search?q=los+mejores+celulares+de+este+a%C3%B1o"),
            ("¿Me puedes buscar el clima de Quito en Google?", "https://www.google.com/search?q=el+clima+de+Quito"),
            ("googlea laptops baratas", "https://www.google.com/search?q=laptops+baratas"),
            ("Pon una canción de Bad Bunny", "https://www.youtube.com/results?search_query=una+canci%C3%B3n+de+Bad+Bunny"),
            ("Pon Despacito en YouTube", "https://www.youtube.com/results?search_query=Despacito"),
            ("Pon la canción Despacito", "https://www.youtube.com/results?search_query=la+canci%C3%B3n+Despacito"),
            ("Reproduce algo tranquilo para estudiar", "https://www.youtube.com/results?search_query=algo+tranquilo+para+estudiar"),
            ("Pon la música", (0xB3, 1)), ("Pon la música más alto", (0xAF, 5)), ("Quita la música", (0xB3, 1)), ("Quita el sonido", (0xAD, 1)),
            ("Otra canción", (0xB0, 1)), ("Sube el volumen al máximo", (0xAE, 50)), ("Toma una captura de pantalla", "ms-screenclip:"),
            ("Ponme una alarma a las 7", "ms-clock:"), ("Avísame en 10 minutos que saque la pizza", "ms-clock:"),
            ("¿Me puedes despertar mañana a las seis?", "ms-clock:"),
            ("Cierra Word", (1, "cerrar")), ("¿Puedes cerrar la ventana de Word?", (1, "cerrar")),
            ("Minimiza Word", (1, "minimizar")), ("Trae Word al frente", (1, "traer")), ("Bloquea la PC", "bloqueada"),
        ):
            with self.subTest(dicho):
                self.hecho.clear()
                with (
                    patch.object(computadora, "_ventanas", lambda: Ventanas.ABIERTAS),
                    patch.object(computadora, "_a_la_ventana", lambda *cual: self.hecho.append(cual) or True),
                    patch.object(computadora, "_bloquear", lambda: self.hecho.append("bloqueada") or True),
                ):
                    self.assertTrue(computadora.orden_directa(dicho))
                self.assertEqual(self.hecho[0], hecho)
        self.assertRegex(computadora.orden_directa("¿Qué hora es?"), r"\d:\d\d de la ")
        self.assertRegex(computadora.orden_directa("¿Qué hora será en 3 horas y media?"), r"^Será.* \d\d?:\d\d de la ")
        for dicho in "¿Qué día es hoy?", "¿A qué fecha estamos?", "Dime la fecha":
            with self.subTest(dicho):
                self.assertEqual(computadora.orden_directa(dicho), f"Hoy es {fecha_larga(date.today())}.")

    def test_brillo(self):
        for dicho, nuevo in (
            ("Baja un poco el brillo de la pantalla", "$actual - 20"), ("Súbele al brillo", "$actual + 20"),
            ("pon el brillo al 40%", "40"), ("Sube el brillo al máximo", "100"), ("el brillo a la mitad", "50"),
        ):
            with self.subTest(dicho), patch.object(computadora, "_powershell", return_value=b"40") as orden:
                self.assertEqual(computadora.orden_directa(dicho), "Brillo al 40 %.")
                self.assertIn(f", {nuevo}));", orden.call_args.args[0])

    def test_lo_demas_le_toca_al_modelo(self):
        for dicho in (
            "hola", "abre el archivo notas.txt", "abre la calculadora y suma 3 más 4", "¿qué hora es en Tokio?",
            "baja la canción que te dije", "¿para qué sirve el volumen?", "volumen al 200", "no abras Word",
            "busca pan en la lista", "cierra la puerta", "cierra el tema", "apaga la PC", "pon la canción en la lista", "¿para qué sirve el brillo?",
            "busca la clave en mis notas", "busca suma en tarea.py", "busca eso", "busca en Wikipedia Quito",
            "busca recetas de pan y guárdame una", "busca dónde dice examen", "busca el archivo de redes",
            "Busca en internet los mejores celulares", "Búscame laptops baratas en Quito", "Busca quién ganó el mundial",  # lo busca Vision
            "¿qué día es navidad?", "ponle algo de humor", "ponme a prueba", "recuérdame mañana llamar al dentista",
            "avísame si algo falla", "¿cómo pongo una alarma?", "reproduce el video de la clase", "reproduce clase.mp3",
        ):
            with self.subTest(dicho):
                self.assertIsNone(computadora.orden_directa(dicho))
        self.assertEqual(self.hecho, [])

    def test_el_agente_pide_permiso_para_abrir_y_muestra_que_es(self):
        permisos = Permisos()
        self.assertEqual(herramientas.usar("abrir", {"nombre": "la calculadra"}, permisos), "Abriendo Calculadora.")
        self.assertEqual(permisos.pedidos, [("abrir", {"nombre": "Calculadora"})])
        self.assertIn("no encuentro «photoshop»", herramientas.usar("abrir", {"nombre": "photoshop"}, permisos))
        self.assertEqual(len(permisos.pedidos), 1)  # no se pregunta por algo que no se puede hacer


@unittest.skipUnless(sys.platform == "win32", "por ahora solo controla Windows")
class EstadoDeLaPC(unittest.TestCase):
    def test_se_lee_de_verdad(self):
        estado = herramientas.usar("estado_pc", {}, None)
        self.assertRegex(estado, r"procesador: \d+% ocupado\nmemoria: [\d.]+ GB libres de \d+.*\ndisco C: ")

    def test_dice_que_programas_usan_la_memoria(self):
        lista = '"chrome.exe","10","Console","1","1.048.576 K"\r\n"chrome.exe","11","Console","1","524,288 K"\r\n' \
                '"svchost.exe","4","Services","0","1,048,576 K"\r\n"llama-server.exe","9","Console","1","104.858 K"\r\n'
        with patch.object(computadora.subprocess, "run") as run:
            run.return_value.stdout = lista.encode()
            self.assertEqual(computadora.que_ocupa(), "lo que más memoria usa: chrome 1.5 GB, Windows 1.0 GB, yo mismo 0.1 GB")
            run.side_effect = OSError
            self.assertIn("No pude ver", computadora.que_ocupa())

    def test_avisa_si_queda_poco_espacio(self):
        gb = 2**30
        self.assertEqual(computadora._espacio("memoria", 1.1 * gb, 15.2 * gb), "memoria: 1.1 GB libres de 15, queda poco (7%)")
        self.assertEqual(computadora._espacio("disco C", 400 * gb, 932 * gb), "disco C: 400.0 GB libres de 932")


if __name__ == "__main__":
    unittest.main()
