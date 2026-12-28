import contextlib
import http.client
import io
import json
import re
import socket
import threading
import time
from array import array
from datetime import date
from unittest.mock import Mock, patch
from urllib.parse import quote

from apoyo import ConCarpeta, sin_apertura
from vision import agente, app, averiguar, certeza, computadora, config, lector, mi_voz, motor, oido, ollama, programador, senal, tablas
from vision.memoria import Memoria
from vision.texto import normalizar, palabras
from vision.voz import ErrorVoz


def escribe(archivo, contenido="hola"):
    return {"content": "", "tool_calls": [
        {"function": {"name": "escribir", "arguments": {"archivo": archivo, "contenido": contenido}}}
    ]}


class Modelo:
    """Hace de Ollama: contesta lo que se le indicó, pedazo a pedazo."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.recibido, self.con_herramientas = [], []

    def __call__(self, modelo, mensajes, herramientas=None, al_token=None, pensar=None, **opciones):
        self.recibido.append(sin_apertura(mensajes))
        self.con_herramientas.append(bool(herramientas))
        self.pensar = pensar
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        mensaje = {"role": "assistant", **(respuesta if isinstance(respuesta, dict) else {"content": respuesta})}
        for pedazo in re.findall(r"\S+\s*", mensaje["content"]) if al_token else ():
            al_token(pedazo)
        return mensaje


class Ventana(ConCarpeta):
    """Le habla al servidor como lo hace la página."""

    instalados = frozenset(config.MODELOS.values())

    def setUp(self):
        super().setUp()
        for objeto, nombre, valor in (
            (config, "BASE_DATOS", self.carpeta / ".vision" / "prueba.db"),
            (config, "DOCUMENTOS", self.carpeta / ".vision"), (config, "MI_VOZ", self.carpeta / ".vision" / "mi-voz"),
            (app, "LATIDO", 0.05),
            (motor, "instalados", lambda: self.instalados), (motor, "encender", Mock(return_value=None)),
            (motor, "cargar", Mock()), (motor, "soltar", Mock()), (motor, "hacer_propio", Mock()), (computadora, "memoria", lambda: None),
            (certeza, "comprobar", lambda *_: ("eso", True)),
            (computadora, "webbrowser", Mock()),  # que una prueba que falla no te abra una página
        ):
            parche = patch.object(objeto, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        config.DOCUMENTOS.mkdir()
        self.servidor, direccion = app.crear_servidor(0)
        self.puerto, self.clave = self.servidor.server_port, direccion.split("#")[1]
        self.voz = self.servidor.cabina.voz = Mock(**{"preparar.return_value": ["Raul", "Sabina"], "sintetizar.return_value": b"RIFF"})
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.addCleanup(self.servidor.cabina.cerrar)

    def pedir(self, ruta, cuerpo=None, metodo=None, **cabeceras):
        conexion = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        self.addCleanup(conexion.close)
        if isinstance(cuerpo, (dict, list)):
            cuerpo = json.dumps(cuerpo).encode()
        cabeceras = {"X-Vision": self.clave, **{c.replace("_", "-"): v for c, v in cabeceras.items()}}
        conexion.request(metodo or ("GET" if cuerpo is None else "POST"), ruta, cuerpo,
                         {c: v for c, v in cabeceras.items() if v is not None})
        return conexion.getresponse()

    def mandar(self, texto, *respuestas, voz=False, pensar=False, al_permiso=None, **datos):
        """Devuelve lo que va recibiendo la página. `al_permiso` decide qué hacer cuando aparece uno."""
        self.modelo, eventos = Modelo(*respuestas), []
        with patch.object(ollama, "chat", self.modelo):
            for linea in self.pedir("/mensaje", {"texto": texto, "voz": voz, "pensar": pensar, **datos}):
                evento = json.loads(linea)
                if evento["tipo"] != "sigo":
                    eventos.append(evento)
                if evento["tipo"] == "permiso":
                    al_permiso(evento)
        return eventos

    def hoy(self):
        """Hace que hoy sea viernes 25 de diciembre de 2026."""
        return patch.object(app, "date", Mock(**{"today.return_value": date(2026, 12, 25)}))

    def responder(self, permitir):
        return lambda evento: self.pedir("/permiso", {"id": evento["id"], "permitir": permitir}).read()


def de(tipo, eventos, dato="texto"):
    return [e[dato] for e in eventos if e["tipo"] == tipo]


class Seguridad(Ventana):
    def test_solo_atiende_a_su_ventana(self):
        self.assertEqual(self.pedir("/estado").status, 200)
        for intrusa in (
            {"X_Vision": None}, {"X_Vision": "otra"}, {"X_Vision": "ñ".encode("latin-1")},
            {"Host": "malo.com"}, {"Host": f"malo.com:{self.puerto}"},
        ):
            with self.subTest(intrusa):
                self.assertEqual((self.pedir("/estado", **intrusa).status, self.pedir("/frases", **intrusa).status), (404, 404))
                for ruta in (
                    "/mensaje", "/oir", "/voz", "/permiso", "/detener", "/descargar", "/cargar", "/documento", "/abrir", "/enlace", "/grabacion", "/armar",
                ):
                    self.assertEqual(self.pedir(ruta, {"texto": "/olvidar"}, **intrusa).status, 403)
        self.assertEqual(self.pedir("/", Host="malo.com").status, 404)
        self.assertGreaterEqual(self.pedir("/mensaje", metodo="OPTIONS").status, 400)  # otra página no puede ni preguntar

    def test_no_entrega_otros_archivos(self):
        self.assertEqual(self.pedir("/").status, 200)
        for ruta in "/../config.py", "/..\\config.py", "//config.py", "/C:/Windows/win.ini", "/web", "/.", "/%2e%2e/app.py":
            with self.subTest(ruta):
                self.assertEqual(self.pedir(ruta).status, 404)

    def test_la_ventana_no_hace_zoom(self):
        """Ni la grande ni la flotante, ni con los dedos: se agrandaba sin querer."""
        for archivo in "app.js", "flotante.js":
            with self.subTest(archivo):
                self.assertIn("sinZoom(", self.pedir(f"/{archivo}").read().decode())
        self.assertIn("touch-action: pan-x pan-y", self.pedir("/estilo.css").read().decode())

    def test_la_pagina_no_usa_nada_de_internet(self):
        self.assertIn("default-src 'none'", self.pedir("/").getheader("Content-Security-Policy"))
        for archivo in app.WEB.iterdir():
            texto = archivo.read_bytes().decode("utf-8", "ignore").replace("http://www.w3.org/2000/svg", "")  # el ícono no es texto
            with self.subTest(archivo.name):
                self.assertNotRegex(texto, r"https?:|src=\"//|@import|(inner|outer)HTML\s*\+?=|SpeechRecognition")

    def test_pedidos_que_no_se_entienden(self):
        for ruta, cuerpo in (
            ("/mensaje", b"{"), ("/mensaje", []), ("/mensaje", {"texto": 5}), ("/voz", {}), ("/permiso", {}),
            ("/mensaje", {"texto": "¿qué es?", "imagenes": ["esto no es base64"]}), ("/mensaje", {"texto": "¿qué es?", "franjas": [5]}),
        ):
            with self.subTest(cuerpo):
                self.servidor.cabina.actual = Mock()
                self.assertEqual(self.pedir(ruta, cuerpo).status, 400)
        self.assertEqual(self.pedir("/oir", b"", Content_Length=str(app.MAX_CUERPO + 1)).status, 403)


    def test_se_abre_con_chrome(self):
        """Edge solo si no hay otro. Cada uno con su carpeta."""
        chrome, edge = (self.carpeta / ruta for ruta in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"))
        with (
            patch.dict(app.os.environ, {"ProgramFiles(x86)": "", "ProgramFiles": str(self.carpeta), "LOCALAPPDATA": ""}),
            patch.object(app.shutil, "which", return_value=None), patch.object(app.subprocess, "run") as abrir,
        ):
            for programa, carpeta in (edge, "edge"), (chrome, "chrome"):
                programa.parent.mkdir(parents=True)
                programa.touch()
                self.assertTrue(app._abrir_ventana("http://127.0.0.1:1/#clave"))
                orden = abrir.call_args[0][0]
                self.assertEqual(orden[0], str(programa))
                self.assertIn(f"--user-data-dir={app.PERFIL / carpeta}", orden)

    def test_edge_no_avisa_de_una_opcion_que_no_admite(self):
        """Con --host-resolver-rules mostraba «riesgos de estabilidad y seguridad» encima de la conversación."""
        with patch.object(app.subprocess, "run") as abrir, patch.object(app, "_navegador", return_value="msedge"):
            app._abrir_ventana("http://127.0.0.1:1/#clave")
        self.assertNotIn("host-resolver-rules", " ".join(abrir.call_args[0][0]))
        self.assertIn("default-src 'none'", app.CABECERAS["Content-Security-Policy"])  # la página sigue sin salir a internet


class Apagar(Ventana):
    def test_siempre_hace_falta_un_clic(self):
        for permitir in True, False:
            with (
                self.subTest(permitir=permitir), patch.object(computadora.sys, "platform", "win32"), patch.object(computadora, "despierta"),
                patch.object(computadora, "energia", return_value="Apago la PC.") as energia,
            ):
                eventos = self.mandar("Apaga la PC", voz=True, al_permiso=self.responder(permitir))
                self.assertEqual(de("permiso", eventos, "pregunta"), ["¿Puedo apagar la PC?"])
                self.assertEqual(energia.call_count, permitir)
                self.assertEqual(de("texto", eventos), ["Apago la PC." if permitir else "De acuerdo, no la toco."])
                self.assertEqual(self.modelo.recibido, [])


class Conversar(Ventana):
    def test_la_respuesta_llega_por_pedazos_y_se_recuerda(self):
        eventos = self.mandar("hola", "Hola, soy Vision.")
        self.assertEqual([e["tipo"] for e in eventos], ["modelo", "texto", "texto", "texto", "frase", "fin"])
        self.assertEqual("".join(de("texto", eventos)), "Hola, soy Vision.")
        self.assertEqual(de("modelo", eventos, "nombre"), [config.MODELOS["general"]])
        self.mandar("¿y tú?", "Bien.")
        self.assertEqual([m["content"] for m in self.modelo.recibido[0][1:]], ["hola", "Hola, soy Vision.", "¿y tú?"])

    def test_recuerda_las_formulas_como_se_vieron(self):
        self.mandar("¿cuánto mide el círculo?", r"Mide $\pi r^2$.")
        self.mandar("gracias", "De nada.")
        self.assertEqual(self.modelo.recibido[0][2]["content"], "Mide πr².")

    def test_con_voz_responde_corto_y_manda_frases(self):
        texto = "Es una región del espacio. Mira:\n```py\nx = 1\n```\nY nada escapa de ella."
        eventos = self.mandar("¿qué es un agujero negro?", texto, voz=True)
        self.assertEqual(de("frase", eventos), ["Es una región del espacio.", "Mira:", "Y nada escapa de ella."])
        self.assertIn(agente.HABLADO, self.modelo.recibido[0][0]["content"])
        self.mandar("hola", "Hola. ¿Qué tal?")
        self.assertNotIn(agente.HABLADO, self.modelo.recibido[0][0]["content"])

    def test_borra_lo_que_dijo_si_no_era_verdad(self):
        eventos = self.mandar(
            "crea la nota", "Listo, creé la nota en a.txt.", escribe("a.txt"), "Listo.", al_permiso=self.responder(True),
        )
        hasta = [e["tipo"] for e in eventos].index("borra")
        self.assertEqual("".join(de("texto", eventos[:hasta])), "Listo, creé la nota en a.txt.")
        self.assertEqual("".join(de("texto", eventos[hasta:])), "Listo.")
        self.assertEqual(de("frase", eventos[hasta:]), ["¿Puedo guardar a.txt?", "Listo."])  # ni la dice a medias
        self.mandar("gracias", "De nada.")
        self.assertNotIn("creé la nota", str(self.modelo.recibido[0]))

    def test_piensa_solo_si_se_lo_piden(self):
        self.mandar("hola", "Hola.")
        self.assertIs(self.modelo.pensar, False)
        self.mandar("hola", "Hola.", pensar=True)
        self.assertIsNone(self.modelo.pensar)  # decide cada modelo: no todos saben

    def test_libera_memoria_cuando_no_le_hablan(self):
        """Volver a cargar el modelo puede tardar medio minuto: en plena conversación se notaría."""
        libero = threading.Event()

        def aliviar(turnos, en_pausa):
            if en_pausa and turnos == 2:
                libero.set()
            return en_pausa and turnos == 2

        with patch.object(app, "PAUSA", 0.05), patch.object(motor, "aliviar", side_effect=aliviar) as llamadas:
            for texto in "uno", "dos":
                self.mandar(texto, "Ajá.")
            self.assertTrue(libero.wait(5))
            self.mandar("tres", "Ajá.")
            self.mandar("cuatro", "Ajá.")
            self.assertIn(((1,), {"en_pausa": False}), [tuple(c) for c in llamadas.call_args_list[-4:]])  # volvió a contar desde cero

    def test_los_errores_se_ven_y_la_ventana_sigue_viva(self):
        self.assertEqual(de("error", self.mandar("hola", ollama.ErrorModelo("Falta memoria"))), ["Falta memoria"])
        with contextlib.redirect_stderr(io.StringIO()):
            [error] = de("error", self.mandar("hola", TypeError("'NoneType' object is not subscriptable")))
        self.assertNotIn("NoneType", error)  # lo de adentro no le sirve a quien conversa
        with patch.object(app.traceback, "print_exc"):
            self.assertIn("por dentro", de("error", self.mandar("hola", ZeroDivisionError("uy")))[0])
        self.assertEqual(de("texto", self.mandar("hola", "Sigo.")), ["Sigo."])

    def test_ordenes(self):
        self.assertEqual(de("texto", self.mandar("/recordar uso Godot")), ["Anotado: uso Godot."])
        self.mandar("¿Cómo va mi juego?", "Bien.")
        self.assertIn("uso Godot", self.modelo.recibido[0][-1]["content"])
        self.assertEqual(de("texto", self.mandar("/indexar")), ["Listo: 0 fragmentos."])
        self.assertIn("No conozco", "".join(de("texto", self.mandar("/volar"))))
        self.assertIn("/programar", "".join(de("texto", self.mandar("/ayuda"))))
        self.assertIn("Uso:", de("texto", self.mandar("/programar"))[0])
        self.assertIn("olvidado", [evento["tipo"] for evento in self.mandar("/olvidar")])  # la página borra lo que cuenta ella
        self.mandar("¿Cómo va mi juego?", "Bien.")
        self.assertNotIn("uso Godot", str(self.modelo.recibido[0]))

    def test_lo_sencillo_no_pasa_por_el_modelo(self):
        with patch.object(computadora, "orden_directa", return_value="Abriendo Word."):
            eventos = self.mandar("abre word", voz=True)
        self.assertEqual((de("texto", eventos), de("frase", eventos)), (["Abriendo Word."], ["Abriendo Word."]))
        self.mandar("¿qué abriste?", "Word.")
        self.assertIn("Abriendo Word.", str(self.modelo.recibido[0]))

    def test_dice_todo_lo_que_puede_hacer(self):
        """Contado por el modelo, se dejaba la mitad."""
        for pregunta in "¿Qué puedes hacer?", "Hola, ¿en qué me puedes ayudar?", "¿para qué sirves?":
            with self.subTest(pregunta):
                eventos = self.mandar(pregunta)
                self.assertEqual(de("texto", eventos), [app.AYUDA])
                self.assertEqual(de("frase", eventos), [app.AYUDA_HABLADA])
        self.assertEqual("".join(de("texto", self.mandar("¿Qué puedes hacer con a.txt?", "Leerlo."))), "Leerlo.")

    def test_lo_de_la_privacidad_no_lo_contesta_el_modelo(self):
        """Una vez contestó que quienes la crearon podían ver lo que le contaban."""
        for pregunta in (
            "¿Quién más puede ver lo que te cuento?", "¿Alguien más ve lo que te digo?", "¿Jeremy puede leer mis mensajes?",
            "¿Mis compañeros pueden ver esta conversación?", "¿Y quién más lo ve?",
        ):
            with self.subTest(pregunta):
                self.assertEqual("".join(de("texto", self.mandar(pregunta))), app.NADIE_MAS)
        for pregunta in "¿Guardas lo que te digo?", "¿Dónde guardas mis conversaciones?", "¿Se guarda esta conversación?", "¿Qué guardas de mí?":
            with self.subTest(pregunta):  # contestó que no, y sí la guarda en esta PC
                self.assertEqual("".join(de("texto", self.mandar(pregunta))), app.SOLO_AQUI)
        for pregunta in "¿Quién sabe la respuesta?", "¿Guardas el archivo en Word?":
            self.assertEqual("".join(de("texto", self.mandar(pregunta, "Yo."))), "Yo.")

    HALLADO = "Eloy Alfaro\nhttps://es.wikipedia.org/wiki/Eloy_Alfaro\nJosé Eloy Alfaro Delgado (Montecristi, 25 de junio de 1842 - Quito, 1912)."

    def test_lo_que_no_sabe_lo_busca_y_dice_donde_lo_leyo(self):
        """Antes ofrecía abrir Google. Ahora lo averigua él, y la ventana solo puede abrir las páginas que nombró."""
        with (
            patch.object(config, "INTERNET", True), patch.object(certeza, "de_una", return_value=("1850", 0.3)),
            patch.object(app.buscador, "buscar", return_value=self.HALLADO) as buscar, patch.object(app.rastreador, "al_dia"),
            patch.object(app.webbrowser, "open") as abrir,
        ):
            eventos = self.mandar("¿Cuándo nació Eloy Alfaro?", "25 de junio de 1842", "Nació el 25 de junio de 1842.", al_permiso=self.responder(True))
            buscar.assert_called_once_with("Cuándo nació Eloy Alfaro")
            self.assertEqual(de("permiso", eventos, "pregunta"), ["¿Puedo buscar «Cuándo nació Eloy Alfaro» en internet?"])
            self.assertEqual("".join(de("texto", eventos)), "Nació el 25 de junio de 1842.")
            [[pagina]] = de("fuentes", eventos, "paginas")
            self.assertEqual((pagina["titulo"], pagina["sitio"]), ("Eloy Alfaro", "wikipedia.org"))
            for direccion, estado in ("https://otra.com/", 400), (pagina["direccion"], 200):
                self.assertEqual(self.pedir("/enlace", {"direccion": direccion}).status, estado)
            abrir.assert_called_once_with(pagina["direccion"])
            # «¿De dónde sacaste eso?» lo contesta el programa: queda en el historial.
            self.assertEqual("".join(de("texto", self.mandar("¿De dónde lo sacaste?"))), "Lo leí en wikipedia.org.")

    def test_si_no_lo_encuentra_ofrece_google(self):
        with patch.object(certeza, "comprobar", return_value=(None, False)):  # sin internet, le pregunta varias veces a ver si lo sabe
            eventos = self.mandar("¿Cuándo nació Eloy Alfaro?")
        self.assertEqual("".join(de("texto", eventos)), averiguar.NO_INVENTO)
        self.assertEqual(self.modelo.recibido, [])  # lo contesta el programa
        [[(boton, pedido)]] = [opciones.items() for opciones in de("ideas", eventos, "opciones")]
        self.assertEqual((boton, pedido), ("Verlo en Google", "Busca en Google Cuándo nació Eloy Alfaro"))
        for dicho in pedido, "Búscalo en Google", "sí, ábrelo en google":
            with (
                self.subTest(dicho), patch.object(computadora.sys, "platform", "win32"), patch.object(computadora, "despierta"),
                patch.object(computadora.webbrowser, "open") as abrir,
            ):
                self.mandar(dicho)
                abrir.assert_called_once()
                self.assertIn("/search?q=", abrir.call_args.args[0])
                self.assertIn("naci%C3%B3+Eloy+Alfaro", abrir.call_args.args[0])

    def test_repite_lo_que_dijo(self):
        """Sin haber dicho nada todavía, el modelo se lo inventaba."""
        self.assertEqual(de("texto", self.mandar("¿Qué dijiste?")), ["Todavía no te he dicho nada."])
        self.mandar("/nueva")
        self.mandar("¿Cuál es la capital de Perú?", "Lima.")
        for pedido in "Repite", "¿Me lo puedes repetir, por favor?", "No te escuché, ¿qué dijiste?", "Dímelo otra vez":
            with self.subTest(pedido):
                self.assertEqual(de("texto", self.mandar(pedido)), ["Lima."])
        self.assertEqual("".join(de("texto", self.mandar("Repítelo en inglés", "Lima, in English."))), "Lima, in English.")

    def test_abre_lo_que_acaba_de_guardar(self):
        """Decía que no podía, o abría un programa con un nombre parecido."""
        self.mandar("Crea un Excel con mis gastos", escribe("gastos.xlsx", "|gasto|monto|\n|luz|20|"), "Guardé gastos.xlsx.", al_permiso=self.responder(True))
        with patch.object(app.sys, "platform", "win32"), patch.object(computadora, "despierta"), patch.object(computadora, "mostrar") as mostrar:
            self.assertEqual(self.mandar("Ábrelo")[0]["texto"], "Abriendo gastos.xlsx.")
            mostrar.assert_called_once_with((self.carpeta / "gastos.xlsx").resolve())
            self.archivo("print(1)", "juego.py")
            self.assertIn("Te enseño dónde está juego.py", self.mandar("abre juego.py")[0]["texto"])
            mostrar.side_effect = OSError("no hay con qué")
            self.assertEqual(self.mandar("abre el excel")[0]["texto"], "No pude abrirlo: no hay con qué.")

    def test_recuerda_lo_que_le_piden(self):
        self.assertEqual(de("texto", self.mandar("Recuerda que uso Godot."))[0], "Listo, lo voy a recordar: uso Godot.")
        with self.hoy():
            self.mandar("Recuerda que mi examen es el viernes")
        self.mandar("/nueva")
        self.mandar("¿Recuerdas que me hablaste de Unity?", "No.")  # esto es una pregunta
        pedido = self.modelo.recibido[0][-1]["content"]
        self.assertIn("- uso Godot\n- mi examen es el viernes 1 de enero de 2027\n\nMi pedido: ", pedido)
        self.assertEqual(pedido.count("Unity"), 1)

    def test_no_promete_avisar(self):
        """Pero lo de hoy y lo de mañana es lo primero que se ve al abrir la ventana."""
        with self.hoy():
            for pedido, promete in (
                ("Recuérdame mañana llamar al dentista", "te lo digo ese día, cuando me abras"),
                ("Recuérdame comprar pan", "pregúntame qué tienes pendiente"),
            ):
                self.assertIn(f"No sueno como una alarma: {promete}", "".join(de("texto", self.mandar(pedido))))
            self.assertIn("- mañana llamar al dentista\n- comprar pan", "".join(de("texto", self.mandar("¿Qué tengo pendiente?"))))
            self.assertEqual(json.load(self.pedir("/estado"))["agenda"], ["mañana llamar al dentista"])
        self.assertEqual("".join(de("texto", self.mandar("Recuérdame qué tengo mañana", "El dentista."))), "El dentista.")
        self.assertEqual("".join(de("texto", self.mandar("Recuérdame la fórmula del área", "πr²."))), "πr².")

    def test_olvida_solo_si_la_persona_acepta(self):
        for nota in "el dentista atiende en la tarde", "uso Godot":
            self.mandar(f"/recordar {nota}")
        self.assertEqual("".join(de("texto", self.mandar("Olvídalo", "Está bien."))), "Está bien.")  # solo cambia de tema
        for pedido, permitir, quedan in (
            ("Olvida lo del dentista", False, 2), ("Olvida lo del dentista", True, 1), ("Olvida todo lo que sabes de mí", False, 1),
            ("Olvida todo lo que sabes de mí", True, 0),
        ):
            with self.subTest(pedido, permitir=permitir):
                [detalle] = de("permiso", self.mandar(pedido, al_permiso=self.responder(permitir)), "detalle")
                self.assertTrue(detalle["notas"])
                memoria = Memoria()
                self.addCleanup(memoria.cerrar)
                self.assertEqual(len(memoria.notas()), quedan)
        self.assertEqual(memoria.recientes(), [])  # ni siquiera queda que lo pidió

    def test_los_ajustes_tambien_se_piden_hablando(self):
        for pedido, cambio in (
            ("Habla más despacio", {"velocidad": -2}), ("¡Cambia tu voz!", {"otra": True}), ("Cállate", {"voz": False}),
            ("Pon la letra más grande", {"letra": 10}), ("Apágate", {}),
            ("Activa Infinity", {"pensar": True}), ("Modo Infinity", {"pensar": True}), ("Apaga el modo infinity", {"pensar": False}),
        ):
            with self.subTest(pedido):
                [gusto] = [e for e in self.mandar(pedido) if e["tipo"] == "gusto"]
                self.assertEqual(gusto, {"tipo": "gusto", **cambio})
        self.assertEqual(de("gusto", self.mandar("Habla más de eso", "Claro."), "tipo"), [])

    def test_mira_lo_que_le_muestran(self):
        with patch.dict(config.MODELOS, codigo="uno-que-no-ve"), patch.object(app.Charla, "buscar") as buscar:
            eventos = self.mandar("¿Qué dice este código?", "Hay un error.", imagenes=["Zm90bw=="], franjas=["YQ==", "Yg=="])
            buscar.assert_not_called()  # la respuesta está en la imagen
            self.assertEqual(de("modelo", eventos, "nombre"), [config.MODELOS["general"]])
            pedido = self.modelo.recibido[0][-1]
            self.assertEqual(pedido["images"], ["Zm90bw==", "YQ==", "Yg=="])
            self.assertIn("¿Qué dice este código?", pedido["content"])
            buscar.return_value = []
            eventos = self.mandar("¿Y cómo arreglo ese código?", "Así.")  # se sigue hablando de la misma
            self.assertEqual(de("modelo", eventos, "nombre"), [config.MODELOS["general"]])
            self.assertEqual(self.modelo.recibido[0][1]["images"], ["Zm90bw==", "YQ==", "Yg=="])
            self.mandar("/nueva")
            self.assertEqual(de("modelo", self.mandar("Arregla este código", "Ya."), "nombre"), ["uno-que-no-ve"])
        memoria = Memoria()
        self.addCleanup(memoria.cerrar)
        self.assertEqual(memoria.recientes()[0]["content"], "[con una imagen] ¿Qué dice este código?")  # en el disco, solo el texto

    def test_no_finge_que_ve_la_pantalla(self):
        for pedido in "Mira mi pantalla y dime qué error hay", "¿Puedes ver mi pantalla?", "¿Qué hay en mi pantalla?", "lee lo que dice en la pantalla":
            with self.subTest(pedido):
                self.assertIn("toca el botón de la pantalla", "".join(de("texto", self.mandar(pedido))))
        for pregunta in "¿Por qué se ve la pantalla azul?", "¿Qué hay en la pantalla de un celular?", "mira esto":
            with self.subTest(pregunta):
                self.assertEqual("".join(de("texto", self.mandar(pregunta, "Ajá."))), "Ajá.")
        self.mandar("¿Qué es esto?", "Una foto de tu pantalla.", imagenes=["Zm90bw=="])
        self.assertEqual("".join(de("texto", self.mandar("¿Y qué dice en la pantalla?", "Hola."))), "Hola.")  # ya se la mostró

    def test_un_modelo_que_solo_conversa_tambien_sirve(self):
        error = ollama.ErrorModelo('Ollama respondió 400: {"error":"m does not support tools"}')
        self.assertEqual(de("texto", self.mandar("Organiza mi carpeta", error, "Hola.")), ["Hola."])
        self.assertEqual(self.modelo.con_herramientas, [True, False])
        self.mandar("Lee a.txt", "Bien.")
        self.assertEqual(self.modelo.con_herramientas, [False])  # ya lo sabe: no vuelve a probar

    def test_programar_cuenta_cada_paso(self):
        def crear(archivo, pedido, aprobar, avisar):
            avisar("1/3 planificando")
            return f"guardado {archivo}: {pedido}"

        with patch.object(programador, "crear", crear):
            eventos = self.mandar("/programar juego.py adivinar un número")
            pedido = self.mandar("Hazme un juego de la serpiente", voz=True)
        self.assertEqual(de("paso", eventos), ["1/3 planificando"])
        self.assertEqual(de("texto", eventos)[-1], "Guardado juego.py: adivinar un número")
        self.assertEqual(de("texto", pedido)[-1], "Guardado juego_serpiente.py: Hazme un juego de la serpiente")
        self.assertIn("Guardado juego serpiente.py:", de("frase", pedido))


class Documentos(Ventana):
    """Basta con dejar los archivos en la carpeta `documentos`."""

    def preguntar(self, vectores=lambda textos: [[1.0]] * len(textos)):
        with patch.object(ollama, "embeddings", side_effect=vectores) as self.embeddings:
            eventos = self.mandar("¿Cuándo es el examen?", "El lunes.")
        self.pregunta = str(self.modelo.recibido[0])
        return de("paso", eventos)

    def test_los_lee_solo_cuando_cambian(self):
        self.assertEqual(self.preguntar(), [])
        self.embeddings.assert_not_called()  # sin documentos no se carga ese modelo
        documento = config.DOCUMENTOS / "clases" / "apuntes.md"
        documento.parent.mkdir()
        documento.write_text("El examen es el lunes.", encoding="utf-8")
        self.assertEqual(self.preguntar(), ["leyendo clases/apuntes.md"])
        self.assertIn("El examen es el lunes.", self.pregunta)
        self.assertEqual(self.preguntar(), [])
        self.assertIn("El examen es el lunes.", self.pregunta)
        documento.unlink()
        self.assertEqual(self.preguntar(), [])
        self.assertNotIn("es el lunes", self.pregunta)

    def test_si_no_se_pueden_leer_igual_contesta(self):
        (config.DOCUMENTOS / "a.txt").write_text("hola", encoding="utf-8")
        falla = ollama.ErrorModelo("falta embeddinggemma")
        self.assertEqual(self.preguntar(falla)[-1], "no pude leer tus documentos: falta embeddinggemma")
        self.assertEqual(self.preguntar(), ["leyendo a.txt"])  # la próxima lo intenta otra vez

    def soltar(self, nombre, datos=b"El examen de redes es el lunes."):
        respuesta = self.pedir("/documento", datos, X_Nombre=quote(nombre))
        return respuesta.status, json.load(respuesta)

    def test_se_pueden_soltar_en_la_ventana(self):
        self.assertEqual(self.soltar("Física: clase 1.txt"), (200, {"nombre": "Física- clase 1.txt"}))
        self.assertEqual(self.soltar("Física: clase 1.txt"), (200, {"nombre": "Física- clase 1.txt"}))  # es el mismo
        self.assertEqual(self.soltar("Física: clase 1.txt", b"otro"), (200, {"nombre": "Física- clase 1-2.txt"}))
        self.assertEqual(self.soltar("../../fuera.md"), (200, {"nombre": "-..-fuera.md"}))
        for nombre, datos, motivo in (
            ("foto.png", b"x", "solo sé leer"), ("nul.txt", b"x", "solo sé leer"), ("", b"x", "solo sé leer"),
            ("roto.docx", b"x", "dañado"), ("binario.txt", b"\0\1", "no es un archivo de texto"),
        ):
            with self.subTest(nombre):
                codigo, cuerpo = self.soltar(nombre, datos)
                self.assertEqual(codigo, 422)
                self.assertIn(motivo, cuerpo["error"])
        guardados = {r.name for r in config.DOCUMENTOS.iterdir() if not r.name.startswith("prueba.db")}
        self.assertEqual(guardados, {"Física- clase 1.txt", "Física- clase 1-2.txt", "-..-fuera.md"})

    def test_sigue_hablando_del_ultimo_documento(self):
        def vectores(textos):  # las preguntas no se parecen a nada de lo que dicen los documentos
            return [[0.0, 1.0] if texto.startswith("task") else [1.0, 0.0] for texto in textos]

        self.soltar("redes.txt")
        with patch.object(ollama, "embeddings", side_effect=vectores):
            eventos = self.mandar("/documento redes.txt")
            self.assertEqual(de("paso", eventos), ["leyendo redes.txt"])
            self.assertEqual("".join(de("texto", eventos)), "Ya leí redes.txt. Pregúntame lo que quieras.")
            self.assertEqual(de("ideas", eventos, "opciones")[0]["Resúmelo"], "Resúmeme redes.txt")
            for pregunta, lo_recibe in (
                ("¿Y qué día es?", True), ("ahora explícamelo", True), ("¿Qué dice del examen?", True),
                ("gracias", False), ("¿Qué es una célula?", False), ("¿Cómo está mi PC?", False),
            ):
                with self.subTest(pregunta):
                    self.mandar(pregunta, "Ajá.")
                    self.assertEqual("es el lunes" in str(self.modelo.recibido[0]), lo_recibe)
            self.mandar("¿Qué pasa en redes.txt con el examen?", "Es el lunes.")
            self.mandar("¿Y eso por qué?", "No lo dice.")
            [busco] = ollama.embeddings.call_args.args  # sola no dice nada: se busca junto con la anterior
            self.assertIn("¿Qué pasa en redes.txt con el examen? ¿Y eso por qué?", busco[0])
            self.mandar("/nueva")
            self.mandar("¿Y qué día es?", "No lo sé.")
            self.assertNotIn("es el lunes", str(self.modelo.recibido[0]))

    def test_esas_tareas_son_las_que_acaban_de_ver(self):
        """Después de una foto, «crea una nota con esas tareas» las buscaba en un Excel donde también decía «tareas»."""
        def vectores(textos):
            return [[1.0, 0.0] if "tarea" in texto.lower() else [0.0, 1.0] for texto in textos]

        self.soltar("redes.txt", "Tareas de redes: armar el cable el lunes.".encode())
        foto, fiesta = ("¿Qué dice aquí?", ["Zm90bw=="]), ("¿Qué me falta para la fiesta?", [])
        with patch.object(ollama, "embeddings", side_effect=vectores):
            for antes, pregunta, lo_recibe in (
                (foto, "Crea una nota con esas tareas", False), (foto, "Crea una nota con las tareas", False),
                (foto, "Haz una presentación con esas tareas", False), (foto, "¿Cuántas son esas tareas?", False),
                (foto, "¿Qué tareas tengo de redes?", True), (foto, "¿Son esas tareas las del documento?", True),
                (foto, "Junta esas tareas con las de redes.txt", True),
                (fiesta, "Crea una nota con esas tareas", False), (fiesta, "Dime las tareas de redes", True),
            ):
                with self.subTest(pregunta, foto=antes is foto):
                    self.mandar("/nueva")
                    self.mandar(antes[0], "Pintar y barrer.", imagenes=antes[1])
                    self.mandar(pregunta, "Ajá.", "Ajá.")
                    self.assertEqual("armar el cable" in str(self.modelo.recibido[0]), lo_recibe)
            self.mandar("/nueva")
            self.mandar("¿Qué tareas tengo de redes?", "Armar el cable.")
            self.mandar("Crea una nota con esas tareas", "Ajá.")  # aquí sí habla de las del documento
            self.assertIn("armar el cable", str(self.modelo.recibido[0]))

    def test_de_un_excel_contesta_con_la_consulta(self):
        fila = "Vendedor: Ana | Enero: 5"
        with (
            patch.dict(lector._LECTORES, {".xlsx": lambda _: [("hoja Ventas", fila)]}), patch.object(tablas, "consultar") as consultar,
            patch.object(ollama, "embeddings", side_effect=lambda textos: [[1.0]] * len(textos)),
        ):
            self.soltar("ventas.xlsx", b"PK")
            hojas = [("Ventas", ["Quién", "Enero"], [["Ana", 5]], True)]
            with patch.object(tablas, "_hojas", return_value=hojas):  # de una tabla no se estudia
                [ideas] = de("ideas", self.mandar("/documento ventas.xlsx"), "opciones")
            self.assertEqual([*ideas], ["¿Qué datos hay?", "¿Cuál es el más alto en Enero?", "¿Cuál es el promedio de Enero?"])
            for pregunta, resultado, con_trozos in (
                ("¿Quién vendió más?", "Ya se calculó: Ana, 5", False), ("¿Y en febrero?", f"{tablas.NINGUNA} cumple", True),
                ("¿De qué trata?", "", True),
            ):
                consultar.return_value = resultado
                with self.subTest(pregunta):
                    self.assertEqual(de("paso", self.mandar(pregunta, "Ajá.")), ["busco en la tabla de ventas.xlsx"])
                    pedido = str(self.modelo.recibido[0])
                    self.assertIn(resultado, pedido)
                    self.assertEqual(fila in pedido, con_trozos)
            for pedido in "Crea un Excel con los cinco mejores", "Hazme un documento de Word sobre los peores":
                self.mandar(pedido, "Ajá.", "Ajá.")
        ruta = config.DOCUMENTOS / "ventas.xlsx"
        self.assertEqual([tuple(llamada.args) for llamada in consultar.call_args_list], [
            ("¿Quién vendió más?", ruta, ""), ("¿Y en febrero?", ruta, "¿Quién vendió más?"), ("¿De qué trata?", ruta, "¿Quién vendió más?"),
            ("Dame los cinco mejores, con sus números", ruta, ""), ("Dame los peores, con sus números", ruta, ""),
        ])

    def test_para_resumir_lee_el_documento_entero(self):
        self.soltar("redes.txt", "\n\n".join(f"Idea {i}. {'Detalle. ' * 80}" for i in range(12)).encode())
        with patch.object(ollama, "embeddings", side_effect=lambda textos: [[1.0]] * len(textos)):
            self.mandar("/documento redes.txt")
            eventos = self.mandar("Resúmelo", "Trata de doce ideas.", voz=True)
        _, documento, _, pedido = self.modelo.recibido[0]
        self.assertTrue(all(f"Idea {i}." in documento["content"] for i in range(12)))
        self.assertIn("Se va a escuchar", pedido["content"])
        self.assertEqual(de("frase", eventos), ["Trata de doce ideas."])


class Permisos(Ventana):
    def test_solo_escribe_si_la_persona_acepta(self):
        eventos = self.mandar("/agente crea a.txt", escribe("a.txt"), "Listo.", al_permiso=self.responder(True), voz=True)
        self.assertEqual((self.carpeta / "a.txt").read_text(encoding="utf-8"), "hola")
        self.assertEqual(de("permiso", eventos, "pregunta"), ["¿Puedo guardar a.txt?"])
        self.assertEqual(de("permiso", eventos, "detalle"), [{"archivo": "a.txt", "contenido": "hola"}])
        self.assertEqual(de("paso", eventos), ["guardado a.txt (4 caracteres)"])
        self.assertEqual(de("frase", eventos), ["¿Puedo guardar a.txt?", "Listo."])

        [permiso] = de("permiso", eventos, "id")
        with patch.object(computadora, "mostrar") as mostrar:
            self.assertEqual(self.pedir("/abrir", {"id": permiso}).status, 200)
            mostrar.assert_called_once_with((self.carpeta / "a.txt").resolve())
            mostrar.side_effect = ValueError("a.txt ya no está ahí")
            respuesta = self.pedir("/abrir", {"id": permiso})
        self.assertEqual((respuesta.status, json.load(respuesta)), (422, {"error": "No pude abrirlo: a.txt ya no está ahí"}))

        eventos = self.mandar("/agente crea b.txt", escribe("b.txt"), "No lo hice.", al_permiso=self.responder(False))
        self.assertEqual(self.pedir("/abrir", {"id": de("permiso", eventos, "id")[0]}).status, 400)
        self.assertFalse((self.carpeta / "b.txt").exists())
        self.assertEqual(de("paso", eventos), ["no me diste permiso para guardar b.txt"])

    def test_la_pc_no_se_suspende_mientras_trabaja(self):
        veces = []

        def al_permiso(evento):
            veces.append("pregunta")
            self.responder(True)(evento)

        with patch.object(computadora, "despierta", veces.append):
            self.mandar("/agente crea a.txt", escribe("a.txt"), "Listo.", al_permiso=al_permiso)
            self.mandar("hola", "Hola.")
        # Mientras espera un permiso sí se puede suspender: quizá la persona se fue.
        sin_pregunta = [v for v in veces if v != "pregunta"]
        self.assertEqual(sin_pregunta[:5], [True, False, True, False, True])

    def test_solo_un_si_claro_cuenta(self):
        for valor in "false", 1, "si", None:
            with self.subTest(valor):
                self.mandar("/agente crea a.txt", escribe("a.txt"), "No la guardé.", al_permiso=self.responder(valor))
                self.assertFalse((self.carpeta / "a.txt").exists())

    def test_una_respuesta_atrasada_no_aprueba_otro_permiso(self):
        vistos = []

        def al_permiso(evento):
            vistos.append(evento)
            if len(vistos) == 1:
                self.responder(True)(evento)
            else:
                self.responder(True)(vistos[0])  # llega repetida la anterior
                time.sleep(0.2)
                self.assertFalse((self.carpeta / "b.txt").exists())
                self.responder(False)(evento)

        self.mandar("/agente crea dos", escribe("a.txt"), escribe("b.txt"), "Listo.", al_permiso=al_permiso)
        self.assertTrue((self.carpeta / "a.txt").exists())
        self.assertFalse((self.carpeta / "b.txt").exists())


    def test_un_solo_si_para_toda_la_tarea(self):
        """Los cambios en `trabajo` se aprueban de una vez, pero borrar se pregunta siempre, y la tarea siguiente también."""
        esperados = []

        def al_permiso(evento):
            if not evento["dado"]:
                esperados.append(evento["pregunta"])
                self.pedir("/permiso", {"id": evento["id"], "permitir": True, "toda": True}).read()

        borra = {"content": "", "tool_calls": [{"function": {"name": "borrar", "arguments": {"archivo": "a.txt"}}}]}
        eventos = self.mandar("crea tres notas", *map(escribe, ("a.txt", "b.txt", "c.txt")), borra, "Listo.", al_permiso=al_permiso, voz=True)
        self.assertEqual(esperados, ["¿Puedo guardar a.txt?", "¿Puedo borrar a.txt?"])
        self.assertEqual(de("permiso", eventos, "dado"), [False, True, True, False])
        self.assertEqual(de("permiso", eventos, "tarea"), [True, True, True, False])
        self.assertEqual(de("frase", eventos), [*esperados, "Listo."])  # lo ya aprobado no se pregunta en voz alta
        self.assertTrue((self.carpeta / "c.txt").exists())
        with patch.object(computadora, "mostrar") as mostrar:
            self.assertEqual(self.pedir("/abrir", {"id": de("permiso", eventos, "id")[2]}).status, 200)
        mostrar.assert_called_once()
        self.mandar("crea otra", escribe("d.txt"), "No.", al_permiso=self.responder(False))
        self.assertFalse((self.carpeta / "d.txt").exists())

    def test_la_direccion_se_lee_y_no_se_escucha(self):
        lee = {"content": "", "tool_calls": [{"function": {"name": "leer_pagina", "arguments": {"direccion": "https://a.com/x?y=1"}}}]}
        eventos = self.mandar("lee https://a.com/x?y=1", lee, "Dice hola.", al_permiso=self.responder(True), voz=True)
        self.pedir_pagina.assert_called_once()
        self.assertEqual(self.pedir_pagina.call_args.args[0], "https://a.com/x?y=1")
        self.assertEqual(de("permiso", eventos, "pregunta"), ["¿Puedo entrar a https://a.com/x?y=1?"])
        self.assertEqual(de("frase", eventos)[0], "¿Puedo entrar a a.com?")

    def test_en_el_historial_queda_lo_que_hizo(self):
        """Si solo viera «Listo.», aprendería a decirlo sin hacerlo."""
        self.mandar("crea a.txt", escribe("a.txt"), "Listo.", al_permiso=self.responder(True))
        self.mandar("gracias", "De nada.")
        antes = self.modelo.recibido[0][1:-1]
        self.assertEqual([m["role"] for m in antes], ["user", "assistant", "tool", "assistant"])
        self.assertEqual(antes[1]["tool_calls"][0]["function"]["name"], "escribir")
        self.assertIn("guardado a.txt", antes[2]["content"])


class Detener(Ventana):
    def test_mientras_pregunta(self):
        eventos = self.mandar("/agente crea a.txt", escribe("a.txt"), "Listo.",
                              al_permiso=lambda _: self.pedir("/detener", {}).read())
        self.assertEqual(eventos[-1]["tipo"], "fin")
        self.assertFalse((self.carpeta / "a.txt").exists())
        self.assertEqual(de("texto", self.mandar("hola", "Sigo aquí.")), ["Sigo ", "aquí."])
        self.assertEqual(self.modelo.recibido[0][-2]["content"], agente.DETENIDO)  # sabe que quedó a medias

    def test_mientras_responde_o_piensa(self):
        def sin_fin(*_, al_token, **opciones):
            al_token("Empiezo. ")
            while True:
                time.sleep(0.01)
                al_token("")  # así llega lo que piensa

        with patch.object(ollama, "chat", sin_fin):
            respuesta = self.pedir("/mensaje", {"texto": "hola"})
            while json.loads(respuesta.readline())["tipo"] != "texto":
                pass
            self.pedir("/detener", {}).read()
            tipos = {json.loads(linea)["tipo"] for linea in respuesta}
        self.assertLessEqual(tipos, {"sigo", "frase", "fin"})

    def test_si_cierran_la_ventana_no_se_aprueba_nada(self):
        self.modelo = Modelo(escribe("a.txt"), "Listo.")
        with patch.object(ollama, "chat", self.modelo):
            respuesta = self.pedir("/mensaje", {"texto": "/agente crea a.txt"})
            while json.loads(respuesta.readline())["tipo"] != "permiso":
                pass
            respuesta.close()
            turno, limite = self.servidor.cabina.actual, time.monotonic() + 5
            while not turno._detenido.is_set() and time.monotonic() < limite:
                time.sleep(0.02)
        self.assertTrue(turno._detenido.is_set())
        self.assertFalse((self.carpeta / "a.txt").exists())


class Audio(Ventana):
    def test_oir_y_hablar(self):
        with patch.object(oido, "transcribir", return_value="Vision, ¿qué hora es?") as transcribir:
            oido_ = json.load(self.pedir("/oir", b"RIFF"))
        transcribir.assert_called_once_with(b"RIFF")
        self.assertEqual(oido_, {"texto": "Vision, ¿qué hora es?", "llamado": "¿qué hora es?"})
        respuesta = self.pedir("/voz", {"texto": "Hola."})
        self.assertEqual((respuesta.getheader("Content-Type"), respuesta.read()), ("audio/wav", b"RIFF"))
        self.voz.sintetizar.assert_called_with("Hola.", "", 0)
        self.pedir("/voz", {"texto": "Hola.", "voz": "Sabina", "velocidad": 2}).read()
        self.voz.sintetizar.assert_called_with("Hola.", "Sabina", 2)

    def test_los_fallos_se_explican(self):
        self.voz.sintetizar.side_effect = ErrorVoz("No hay voz en español")
        respuesta = self.pedir("/voz", {"texto": "Hola."})
        self.assertEqual((respuesta.status, json.load(respuesta)), (503, {"error": "No hay voz en español"}))

    def test_graba_su_voz_frase_por_frase(self):
        datos = json.load(self.pedir("/frases"))
        self.assertEqual((datos["frases"], datos["hechas"], len(datos["segundos"])), (mi_voz.FRASES, [], len(mi_voz.FRASES)))
        self.assertLess(datos["minimo"], datos["bastante"])
        frase, ana = quote("Hola, ¿en qué te ayudo?"), quote("Ana María")
        callada = senal.escribir(array("h", [0] * 48000))
        self.assertIn("muy bajito", json.load(self.pedir("/grabacion", callada, X_Voz=ana, X_Frase=frase))["problema"])
        with patch.object(mi_voz, "revisar", return_value=("", 0, 48000)):
            self.assertEqual(json.load(self.pedir("/grabacion", callada, X_Voz=ana, X_Frase=frase)), {"problema": ""})
        for de_quien, nombre, hechas in ({}, "Ana María", [0]), ({"X_Voz": quote("ana maria")}, "Ana María", [0]), ({"X_Voz": "Luis"}, "Luis", []):
            with self.subTest(de_quien):
                datos = json.load(self.pedir("/frases", **de_quien))
                self.assertEqual((datos["nombre"], datos["hechas"]), (nombre, hechas))
        respuesta = self.pedir("/frases", X_Voz=quote("../fuera"))
        self.assertEqual((respuesta.status, json.load(respuesta)), (422, {"error": "Escribe solo el nombre, sin signos."}))
        for cuerpo, voz, cual in (
            (callada, ana, quote("una que nadie pidió")), (b"cualquier cosa", ana, frase), (callada, ana, None), (callada, None, frase),
            (callada, quote("../fuera"), frase),
        ):
            with self.subTest(cual, voz=voz, largo=len(cuerpo)):
                self.assertEqual(self.pedir("/grabacion", cuerpo, X_Voz=voz, X_Frase=cual).status, 400)

    def test_arma_su_voz_y_dice_cuanto_lleva(self):
        def falla():
            yield 0.5
            raise ValueError("No pude armar la voz con estas grabaciones")

        with patch.object(computadora, "despierta") as despierta:
            for avance, eventos in (
                (iter([0.5, 1.0]), [{"tipo": "avance", "parte": 0.5}, {"tipo": "avance", "parte": 1.0}, {"tipo": "voces", "voces": ["Ana", "Luis"]}]),
                (falla(), [{"tipo": "avance", "parte": 0.5}, {"tipo": "error", "texto": "No pude armar la voz con estas grabaciones."}]),
            ):
                with self.subTest(eventos[-1]["tipo"]), patch.object(mi_voz, "armar", return_value=avance) as armar, \
                        patch.object(mi_voz, "listas", return_value={"Ana": None, "Luis": None}):
                    self.assertEqual([evento for renglon in self.pedir("/armar", {"voz": "Luis"}) if (evento := json.loads(renglon))["tipo"] != "sigo"], eventos)
                    armar.assert_called_once_with("Luis")
        self.assertEqual([uno.args[0] for uno in despierta.call_args_list], [True, False] * 2)  # que la PC no se duerma a la mitad

    def test_se_pide_hablando(self):
        for pedido, nombre in (
            ("Graba mi voz", ""), ("quiero grabar mi voz", ""), ("¿Puedes aprender mi voz?", ""), ("habla con mi voz", ""),
            ("Vision, graba mi voz para que hables como yo", ""), ("agrega otra voz", ""), ("Quiero añadir una voz nueva", ""),
            ("Agrega la voz de Ana María", "Ana Maria"),
        ):
            with self.subTest(pedido):
                eventos = self.mandar(pedido, voz=True)
                self.assertEqual([evento["tipo"] for evento in eventos][:2], ["texto", "grabar"])
                self.assertEqual(de("grabar", eventos, "nombre"), [nombre])
        self.assertEqual(de("grabar", self.mandar("¿Cómo grabo un video?", "Con la cámara."), "tipo"), [])

    def test_elige_entre_las_grabadas(self):
        def agregar(nombre):
            (config.MI_VOZ / nombre).mkdir(parents=True)
            (config.MI_VOZ / nombre / "voz.json").write_text("{}", encoding="utf-8")

        agregar("Ana")
        self.assertEqual(de("gusto", self.mandar("habla con mi voz"), "quien"), ["Ana"])
        eventos = self.mandar("cambia tu voz")
        self.assertEqual(de("gusto", eventos, "tipo"), [])
        self.assertIn("solo tengo esta voz", "".join(de("texto", eventos)))
        agregar("José Luis")
        for pedido, cual in ("usa la voz de Ana", "Ana"), ("Cambia a la voz de José Luis", "José Luis"), ("habla con la voz de jose luis", "José Luis"):
            with self.subTest(pedido):
                self.assertEqual(de("gusto", self.mandar(pedido), "quien"), [cual])
        self.assertEqual(de("gusto", self.mandar("cambia tu voz"), "otra"), [True])
        for pedido, contesta in ("habla con mi voz", "¿Cuál es la tuya? Tengo estas: Ana, José Luis."), ("usa la voz de Eva", "No tengo esa voz. Tengo estas"):
            with self.subTest(pedido):
                eventos = self.mandar(pedido)
                self.assertEqual(de("gusto", eventos, "tipo"), [])
                self.assertIn(contesta, "".join(de("texto", eventos)))
        self.assertEqual(de("grabar", self.mandar("graba mi voz"), "tipo"), ["grabar"])


class Estado(Ventana):
    def test_abre_aunque_la_pc_este_ocupada(self):
        servidor, _ = app.crear_servidor(0)  # todavía sin atender a nadie, como con el procesador lleno
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.cabina.cerrar)
        for _ in range(len(list(app.WEB.iterdir())) + 1):  # todos los archivos de la página, y /estado
            self.addCleanup(socket.create_connection(servidor.server_address, timeout=3).close)

    def test_dice_que_falta(self):
        self.instalados = {"a"}
        modelos = {"general": "a:latest", "codigo": "enorme:20b", "revisor": "a", "oido": "b:1", "embeddings": "e"}
        with patch.object(config, "MODELOS", modelos):
            estado = json.load(self.pedir("/estado"))
        self.assertEqual(estado, {
            "ollama": True, "faltan": [], "voces": ["Raul", "Sabina"], "grabadas": False, "anterior": False, "modelo": "a:latest",
            "agenda": [], "repetidos": [],
        })
        self.assertEqual(modelos["codigo"], "a:latest")  # programa el que ya está, sin bajar otro enorme
        motor.encender.assert_not_called()

    def test_no_pide_descargar_si_ya_hay_un_modelo_que_sirve(self):
        """Con gemma4:e2b instalado pedía gemma4:e4b, y a «hola» contestaba con el error de Ollama."""
        self.instalados = {"embeddinggemma", "gemma4:e2b"}
        modelos = {"general": "gemma4:e4b", "codigo": "gpt-oss:20b", "oido": "gemma4:e4b", "embeddings": "embeddinggemma"}
        with patch.object(config, "MODELOS", modelos):
            estado = json.load(self.pedir("/estado"))
        self.assertEqual((estado["faltan"], estado["modelo"]), ([], "gemma4:e2b"))
        self.assertEqual(modelos["oido"], "gemma4:e2b")

    def test_en_una_pc_nueva_si_ofrece_descargarlos(self):
        self.instalados = set()
        modelos = {"general": "a", "codigo": "enorme:20b", "oido": "a", "embeddings": "e"}
        with patch.object(config, "MODELOS", modelos):
            self.assertEqual(json.load(self.pedir("/estado"))["faltan"], ["a", "e"])  # y no los tres: programa el mismo

    def test_al_abrir_lee_por_adelantado_lo_que_va_siempre(self):
        """Tiene que ser igual, letra por letra, a lo que recibe con la primera pregunta: si no, no sirve de nada."""
        for voz in False, True:
            modelo = Modelo("H", "H")
            with self.subTest(voz=voz), patch.object(ollama, "chat", modelo), patch.object(ollama, "embeddings") as comparar:
                self.assertEqual(self.pedir("/cargar", {"voz": voz}).status, 200)
                fin = time.monotonic() + 5
                while not comparar.called and time.monotonic() < fin:
                    time.sleep(0.01)
                comparar.assert_called_once()
            motor.cargar.assert_called_with(config.MODELOS["general"])
            self.assertEqual((modelo.con_herramientas, modelo.pensar), ([False, True], False))
            for pregunta, cual in ("¿Qué es un átomo?", 0), ("Organiza mi carpeta", 1):  # sin herramientas y con ellas
                with patch.object(certeza, "conoce", return_value=True):
                    self.mandar(pregunta, "Claro.", voz=voz)
                self.assertEqual(modelo.recibido[cual][0], self.modelo.recibido[0][0])

    def test_sin_ollama_ni_voz_tambien_abre(self):
        self.instalados, self.voz.preparar.side_effect = None, ErrorVoz("no hay")
        estado = json.load(self.pedir("/estado"))
        self.assertEqual((estado["ollama"], estado["voces"]), (False, []))
        motor.encender.assert_called_once()

    def test_arma_su_propio_modelo_cuando_ya_hay_con_que(self):
        for instalados, veces in ({"embeddinggemma"}, 0), (None, 0), (frozenset(config.MODELOS.values()), 1):
            with self.subTest(instalados), patch.object(config, "MODELOS", dict(config.MODELOS)):
                self.instalados = instalados
                json.load(self.pedir("/estado"))
                self.assertEqual(motor.hacer_propio.call_count, veces)

    def test_la_pagina_no_nombra_el_modelo_de_base(self):
        """Tiene su propio nombre. De quién es el de base lo dicen los créditos del README."""
        for ruta in app.WEB.iterdir():
            self.assertNotRegex(ruta.read_bytes().decode("utf-8", "ignore").lower(), r"gemma|qwen|gpt-oss|llama3")

    def test_descarga_solo_los_modelos_del_equipo(self):
        self.assertEqual(self.pedir("/descargar", {"modelo": "otro"}).status, 400)
        avance = {"tipo": "avance", "hecho": 1, "total": 2}
        with patch.object(motor, "descargar", return_value=iter([avance])) as descargar:
            respuesta = self.pedir("/descargar", {"modelo": config.MODELOS["general"]}).read()
        self.assertEqual(json.loads(respuesta), avance)
        descargar.assert_called_once_with(config.MODELOS["general"])

    def test_al_cerrar_libera_la_tarjeta_grafica(self):
        self.servidor.cabina.cerrar()
        motor.soltar.assert_called_with(None)


    def test_cada_boton_de_la_bandeja_hace_lo_que_dice(self):
        """Los que no pasan por el modelo tienen que cumplirse con esas mismas palabras."""
        pagina = (app.WEB / "bandeja.js").read_text(encoding="utf-8")
        ejemplos = {
            "Pon música de …": "Karol G", "¿Qué clima hace en …?": "Quito", "Busca en internet …": "recetas", "Abre …": "Word", "¿Qué noticias hay hoy?": "",
            "Pon el volumen al …": "40", "Toma una captura de pantalla": "", "¿Cuánto es …?": "12 * 8", "¿Cuánto es el 15 % de …?": "80",
            "¿Cuántos días faltan para el …?": "14 de enero", "¿Qué día cae el …?": "14 de enero", "¿Cuántas libras son … kilos?": "70",
            "Recuerda que …": "tengo examen", "¿Qué tengo pendiente?": "", "¿Qué documentos tengo?": "",
            "Hazme una guía de estudio sobre …": "el agua", "Hazme un programa que …": "sume dos números",
        }
        for pedido, ejemplo in ejemplos.items():
            with self.subTest(pedido):
                self.assertIn(f'"{pedido}"', pagina)
                dicho = pedido.replace("…", ejemplo)
                orden = normalizar(computadora._sin_adornos(dicho))
                self.assertTrue(
                    any(re.fullmatch(patron, orden) for patron in computadora.ORDENES) or app.cuenta_directa(dicho)
                    or app.medida_directa(dicho) or app.agenda.fecha_directa(dicho, date(2026, 12, 25))
                    or app.agenda.notas_directas(dicho, [], date(2026, 12, 25)) or app.RECORDAR.fullmatch(dicho)
                    or app.MIS_DOCUMENTOS.fullmatch(palabras(dicho)) or app.estudio.tema_de(dicho) or programador.archivo_para(dicho)
                    or averiguar.motivo(dicho) in ("momento", "noticias") or averiguar.PIDE.fullmatch(normalizar(dicho))
                )

    def test_dice_que_documentos_le_dio(self):
        self.assertIn("Todavía no me diste ninguno", "".join(de("texto", self.mandar("¿Qué documentos tengo?"))))
        with patch.object(app.rag.Indice, "_nombres", return_value=["conocimientos/python.md", "redes.pdf"]):
            respuesta = "".join(de("texto", self.mandar("¿Qué documentos has leído?")))
        self.assertIn("redes.pdf", respuesta)
        self.assertNotIn("python.md", respuesta)


class Memorias(Ventana):
    def test_tiene_a_mano_lo_que_mas_pide(self):
        memoria = Memoria()
        self.addCleanup(memoria.cerrar)
        for pedido in (
            "Abre Word", "hola", "¿Qué hora es?", "abre word", "hola", "Ábrelo", "ábrelo", "/nueva", "/nueva", "¿y eso?", "¿y eso?",
            "[con una imagen] ¿Qué dice?", "[con una imagen] ¿Qué dice?", "Pon música de Karol G", "Una sola vez", "Pon música de Karol G",
        ):
            memoria.guardar("user", pedido)
        self.assertEqual(json.load(self.pedir("/estado"))["repetidos"], ["Pon música de Karol G", "abre word"])

    def test_comparte_la_memoria_de_la_consola(self):
        self.mandar("hola", "Hola.")
        memoria = Memoria()
        self.addCleanup(memoria.cerrar)
        self.assertEqual([m["content"] for m in memoria.recientes()], ["hola", "Hola."])

    def test_una_conversacion_larga_se_recorta_de_golpe(self):
        with patch.object(config, "TURNOS_EN_MEMORIA", 4):
            principios = []
            for i in range(12):
                self.mandar(f"pregunta {i}", "Ajá.")
                principios.append(self.modelo.recibido[0][1]["content"])
        self.assertEqual(self.modelo.recibido[0][-1]["content"], "pregunta 11")
        self.assertLessEqual(len(self.modelo.recibido[0]), 2 * 4 + 2)
        self.assertLess(len(set(principios)), 6)  # mientras no cambia, Ollama no relee la conversación

    def test_empieza_de_cero_y_puede_seguir_la_conversacion_anterior(self):
        self.mandar("me llamo Ana", "Hola, Ana.")
        self.mandar("/nueva")
        self.mandar("¿cómo me llamo?", "No lo sé.")
        self.assertNotIn("Ana", str(self.modelo.recibido[0]))
        self.mandar("/nueva")
        self.assertTrue(json.load(self.pedir("/estado"))["anterior"])
        [mensajes] = de("anterior", self.mandar("/seguir"), "mensajes")
        self.assertEqual([m["content"] for m in mensajes], ["me llamo Ana", "Hola, Ana.", "¿cómo me llamo?", "No lo sé."])
        self.mandar("¿y ahora?", "Ana.")
        self.assertIn("me llamo Ana", str(self.modelo.recibido[0]))
