"""La ventana de Vision: una página que vive solo en tu PC, con voz.

    python -m vision.app

El servidor escucha únicamente en 127.0.0.1 y en cada arranque crea una clave nueva: ni otra PC de la red ni otra
página abierta en tu navegador pueden darle órdenes.
"""
import base64
import contextlib
import ctypes
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from . import (
    agenda, agente, averiguar, buscador, computadora, config, ejecucion, estudio, herramientas, mi_voz, motor, oido, ollama, programador, rag,
    rastreador, router, tablas,
)
from .calculadora import cuenta_directa
from .formulas import en_simbolos
from .medidas import medida_directa
from .memoria import Memoria
from .texto import normalizar, palabras
from .voz import ErrorVoz, Frases, Voz

PUERTO = int(os.environ.get("VISION_PUERTO", "8420"))  # fijo: el permiso del micrófono se recuerda por dirección
WEB = Path(__file__).parent / "web"
PERFIL = config.RAIZ / ".ventana"  # navegador aparte: sin tus extensiones, cuentas ni historial
# Escritos aquí y no con `mimetypes`: en Windows, otro programa puede haber cambiado el de .js y la página no abriría.
TIPOS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".ico": "image/x-icon"}
MAX_CUERPO = 20_000_000  # bytes: más de un minuto de voz
MAX_DOCUMENTO = 100_000_000
LATIDO = 5  # segundos sin novedades antes de comprobar que la ventana sigue abierta
PAUSA = 20  # segundos sin que le hablen: buen momento para liberar memoria
ESPERA = 90  # segundos antes de poner al día el buscador: primero, que la ventana abra y conteste sin estorbos

AYUDA = """Pídeme lo que necesites, hablando o escribiendo. Por ejemplo:

- Resúmeme redes.pdf, o hazme una guía de estudio
- ¿Qué dicen mis apuntes sobre el examen?
- ¿Quién vendió más? (sobre un Excel)
- Hazme un juego de adivinar un número
- Escribe un correo para pedir una prórroga, y guárdalo
- Haz una presentación sobre el agua, o crea un Excel con mis gastos: luz 20, agua 10
- Abre la calculadora, cierra Word, baja el brillo o bloquea la PC
- Pon una canción de Karol G
- ¿Va a llover mañana en Quito? ¿A cuánto está el euro? ¿Qué noticias hay?
- Busca quién fue Manuela Sáenz y guárdame un resumen
- Recuerda que mi examen es el 14 de enero, o ¿qué tengo pendiente?
- Habla más despacio, cambia tu voz, o activa Infinity para que lo piense mejor

Para que lea un documento o mire una foto, suéltalo en esta ventana. Entiendo texto, Word, Excel, PowerPoint, PDF e
imágenes, y eso no sale de tu PC. También puedes pegar una captura (Win+Shift+S y después Ctrl+V).

Lo que no sé o quizá cambió lo busco en internet, leo varias páginas y te digo cuáles. Si me pides «búscalo en Google», te abro
Google en tu navegador. Sin internet uso lo que tengo en tu PC.

También entiendo estas órdenes escritas:

- `/programar juego.py que tenga cinco intentos`: cambia ese programa, o lo crea si no existe
- `/nueva`: empezamos otra conversación; `/seguir`: volvemos a la anterior
- `/olvidar`: borra el historial, las notas y lo que busqué en internet"""
OLVIDADO = "Borré el historial, tus notas y lo que busqué en internet."

AYUDA_HABLADA = (
    "Converso contigo, leo tus documentos y tus fotos, hago presentaciones, hojas de Excel y programas, y manejo tu PC. "
    "Te dejé ejemplos en la pantalla."
)
# «¿Qué puedes hacer?», «¿en qué me ayudas?». Contada por el modelo, se dejaba la mitad. Sobre el texto normalizado.
QUE_PUEDE = re.compile(
    r"\W*(?:(?:hola|oye|vision|y|a ver|dime|cuentame)\W+)*(?:(?:en |para )?que (?:mas |otras |cosas )*"
    r"(?:(?:me |nos )?(?:puedes|sabes)(?: hacer| ayudar(?:me|nos)?)|me ayudas|sirves|(?:te )?puedo pedir(?:te)?)"
    r"|como (?:te uso|me (?:puedes ayudar|ayudas))|ayuda)\W*"
)
# «¿Qué dijiste?», «repítelo, por favor». Si todavía no había dicho nada, el modelo se lo inventaba.
REPITE = re.compile(
    r"(?:(?:perdon|por favor|puedes|podrias|me lo|me|lo|no te (?:oi|escuche|entendi)|que) )*"
    r"(?:repit\w*|repet\w*|(?:dilo|dimelo|di eso) (?:otra vez|de nuevo)|que (?:me )?dijiste)"
    r"(?: (?:eso|todo|lo (?:que (?:me )?dijiste|ultimo|anterior|de antes)|la respuesta|otra vez|de nuevo|por favor))*"
)
# Lo que toca su privacidad no lo contesta el modelo. «¿Quién más puede ver lo que te cuento?»: dijo que quienes la crearon.
_LO_DICHO = (
    r"(?:(?:todo )?lo que (?:te |nos )?(?:cuento|digo|escribo|pregunto|hablamos|conversamos|decimos)"
    r"|(?:esta|la|mi|nuestra) (?:conversacion|charla)|(?:mis|las|nuestras) (?:conversaciones|charlas)"
    r"|(?:mis|estos) (?:mensajes|notas|datos|archivos|documentos)|esto)(?: aqui)?"
)
QUIEN_LO_VE = re.compile(
    r"(?:(?:y|oye) )*(?:quien(?:es)? mas lo (?:ven?|puede ver)|(?:quien(?:es)?|alguien|jeremy|donovan|mis \w+)(?: mas)?"
    r" (?:(?:puede|podria)n? )?(?:ven?|ver|leen?|leer|saben?|saber|escuchan?|escuchar"
    rf"|entera(?:n|r)?se de)(?: de)? {_LO_DICHO})"
)
NADIE_MAS = (
    "Nadie más. Lo que me cuentas se queda en esta PC y tampoco lo ven quienes me crearon. Si busco algo en internet, solo salen "
    "las palabras de esa búsqueda, nunca tus notas ni tus archivos. Si quieres que lo borre todo, dime «olvida todo»."
)
# «¿Guardas lo que te digo?»: contestó que no, y la conversación sí queda en `vision.db`.
SI_LO_GUARDA = re.compile(
    rf"(?:(?:y|oye) )*(?:donde )?(?:guardas|almacenas|registras|se guardan?|quedan? guardad[oa]s?) (?:{_LO_DICHO}|(?:el|un|mi) historial)"
    r"|(?:y )?que (?:cosas )?guardas(?: de mi)?"
)
# «¿Qué documentos tengo?»: está en el índice, y el modelo no lo mira.
MIS_DOCUMENTOS = re.compile(
    r"(?:(?:que|cuales|cuantos) (?:son )?(?:mis )?(?:documentos|apuntes)(?: (?:tengo|tienes|hay|has leido|leiste|te (?:di|he dado)))?"
    r"(?: (?:aqui|leidos|guardados))?|(?:dime|muestrame|lista) (?:cuales son )?mis (?:documentos|apuntes)|que has leido)"
)
SOLO_AQUI = (
    "Sí, pero solo en esta PC: lo que conversamos, tus notas y los documentos que me dejas. El sonido y las fotos no los "
    "guardo. «Olvida todo» borra la conversación y las notas. Los documentos los borras tú, de la carpeta documentos."
)
# «¿Y en qué página está?», «ahora explícamelo»: sigue hablando del último documento. Sobre el texto normalizado.
SIGUE = re.compile(
    r"\W*(?:y\b.*|(?:\w+ )?\w{4,}l[oa]s?\b.*|.*\b(?:es[oea]|est[oe]|ahi|dice|trata|tema|pagina|documento|pdf|guia)\b.*)",
    re.DOTALL,
)
# «Crea una nota con esas tareas», después de una foto: las buscaba en un Excel donde también decía «tareas».
DE_LO_HABLADO = re.compile(
    r"\bes[aeo]s?\b|\b(?:guarda|pon|pasa|anota|agrega|escribe|copia|convierte|mete|resume|traduce)(?:me|nos)?l[oa]s?\b"
)
DEL_DOCUMENTO = re.compile(
    r"\b(?:el|la|los|las|del|al|mis?|tus?|es[aeo]s?|est[aeo]s?|que|cual) "
    r"(?:documento|archivo|apunte|pdf|word|excel|libro|guia|pagina|capitulo|tabla|hoja)s?\b"
)
# «Mira mi pantalla y dime qué error hay»: no la ve si no se la muestran, y el modelo fingiría que sí.
PIDE_PANTALLA = re.compile(
    r"\W*(?:(?:oye|puedes|podrias)\W+)*(?:(?:mira|mirar|ve|ver|revisa|revisar|observa|lee|leer)|que (?:ves|hay|dice|sale) en)"
    r" (?:lo que (?:hay|tengo|sale|dice) en )?(?:mi|la|esta) pantalla\b(?! de)"
)
MUESTRAMELA = (
    "Muéstramela: toca el botón de la pantalla, debajo de donde escribes, y elige qué ventana quieres que mire. "
    "También puedes pegar una captura."
)
RECORDAR = re.compile(r"(?:recuerda|acu[eé]rdate de|no olvides) que\s+(.+)", re.IGNORECASE | re.DOTALL)
# «Recuérdame mañana llamar al dentista» o «recuérdame comprar pan», pero no «recuérdame qué dijiste».
RECUERDAME = re.compile(
    r"recu[eé]rdame\s+(?!qué\b|c[oó]mo\b|cu[aá]|d[oó]nde\b|qui[eé]n|lo que\b)(?:que\s+)?(.+)", re.IGNORECASE | re.DOTALL
)
POR_HACER = re.compile(r"\W*(?:tengo que |hay que )?\w+[aei]r(?:l[aeo]s?|les?|me|se)?\b")
# «Olvídalo» no pide borrar nada. Estas y las que siguen se comparan con las palabras, sin signos ni tildes.
OLVIDA_TODO = re.compile(
    r"(?:olvida(?:te)?|borra|elimina)(?: de)? (?:todo(?: lo que (?:sabes|recuerdas|te (?:dije|conte|he dicho)))?(?: de mi)?"
    r"|(?:todas )?(?:mis|las|tus) notas|(?:todo )?(?:el|mi|nuestro) historial(?: y (?:las|mis|tus) notas)?)"
)
OLVIDA_ESO = re.compile(r"(?:olvida(?:te)?(?: de)?|borra|elimina) (?:(?:la|esa|mi) nota|lo|que)(?: del?| sobre| que)? (.+)")
# Lo mismo que mover los Ajustes: qué cambia en la ventana y qué contesta.
GUSTOS = {
    r"(?:habla(?:me)?|lee)(?: un poco)? mas rapido|hablas muy (?:lento|lenta|despacio)": ({"velocidad": 2}, "¿Así está mejor?"),
    r"(?:habla(?:me)?|lee)(?: un poco)? mas (?:lento|despacio)|hablas muy rapido": ({"velocidad": -2}, "¿Así está mejor?"),
    r"cambia(?:te)?(?: de| la| tu)* voz|(?:usa|pon|quiero) otra voz": ({"otra": True}, "¿Te gusta más esta voz?"),
    r"(?:pon )?(?:la )?letra mas grande|agranda (?:la letra|el texto)": ({"letra": 10}, "Agrandé la letra."),
    r"(?:pon )?(?:la )?letra mas pequena|achica (?:la letra|el texto)": ({"letra": -10}, "Achiqué la letra."),
    r"callate|deja de hablar|ya no hables|(?:apaga|quita|desactiva) (?:la|tu) voz": ({"voz": False}, "Ya no leo en voz alta."),
    r"(?:activa|prende|enciende) (?:la|tu) voz|vuelve a hablar|habla otra vez": ({"voz": True}, "Aquí estoy otra vez."),
    r"(?:(?:activa|prende|enciende|usa|pon)(?: el)?(?: modo)?|modo) infinit[yio]": ({"pensar": True}, "Infinity encendido: lo pienso bien antes de contestar."),
    r"(?:apaga|quita|desactiva)(?: el)?(?: modo)? infinit[yio]": ({"pensar": False}, "Infinity apagado: contesto al momento."),
    r"apagate|cierrate|(?:apaga|cierra) (?:the )?vision":
        ({}, "Para apagarme, cierra esta ventana: ahí suelto la memoria de tu tarjeta gráfica."),
}
OTRA_VOZ = re.compile(next(patron for patron, (cambia, _) in GUSTOS.items() if "otra" in cambia))
# «Graba mi voz» y «agrega otra voz» abren la grabación. «Habla con mi voz» también, si todavía no hay ninguna.
GRABAR_VOZ = re.compile(
    r"(?:(?:quiero|vamos a|puedes|podrias|oye|vision) )*(?:vuelve a )?(?:"
    r"(?:graba(?:r|me)?|aprende(?:r|te)?|copia(?:r)?|clona(?:r)?|imita(?:r)?|agrega(?:r)?|anad(?:e|ir)|suma(?:r)?)"
    r" (?:otra vez |de nuevo )?mi voz(?: .{0,30})?"
    r"|(?:graba(?:r)?|agrega(?:r)?|anad(?:e|ir)|suma(?:r)?) (?:otra voz|una (?:nueva )?voz(?: nueva)?|la voz de (?P<quien>.{1,20})))"
)
CON_LA_VOZ = re.compile(
    r"(?:(?:quiero|que|puedes|podrias|oye|vision) )*(?:habla(?:me|r|s)?|hables|usa(?:r)?|uses|pon(?:te|er)?|responde(?:me)?|contesta(?:me)?|cambia(?:te)?)"
    r" (?:con |a |por )?(?:mi voz|la voz de (?P<quien>.{1,20}))"
)
FALLO = "Algo me falló por dentro. Inténtalo otra vez y, si vuelve a pasar, cierra esta ventana y ábrela de nuevo."
CABECERAS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def _anotar_fallo():
    """Lo técnico va a un archivo: quien conversa no lo necesita, y al abrirla con doble clic no hay consola donde verlo."""
    traceback.print_exc()
    with contextlib.suppress(OSError):
        ruta = config.TRABAJO / herramientas.RESERVADA / "errores.log"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with ruta.open("a", encoding="utf-8") as archivo:
            archivo.write(f"\n{datetime.now():%Y-%m-%d %H:%M:%S}\n{traceback.format_exc()}")


class Turno:
    """Un pedido en curso. Lo que va pasando se deja en `eventos` y la página lo recibe al momento."""

    def __init__(self, texto, con_voz=False, pensar=None, guardados=None, imagenes=(), franjas=(), citadas=None):
        self.texto = texto
        self.imagenes, self.franjas = imagenes, franjas  # en base64. Las franjas son una sola imagen, ampliada
        self.guardados = {} if guardados is None else guardados  # permiso: archivo que dejó, para poder abrirlo
        self.citadas = set() if citadas is None else citadas  # las páginas que nombró: son las únicas que la ventana puede abrir
        self.con_voz = con_voz
        self.pensar = pensar
        self.eventos = queue.SimpleQueue()
        self._detenido = threading.Event()
        self._decisiones = queue.SimpleQueue()
        self._permiso = None  # el que está en pantalla esperando respuesta
        self._toda = False  # si aprobó de una vez todos los cambios de esta tarea
        self._frases = Frases()

    # Lo que llama la página, desde otro hilo

    def leer(self):
        """Los eventos hasta que termina el turno, con una señal de vida si pasa un rato sin novedades."""
        evento = {}
        while evento.get("tipo") != "fin":
            try:
                evento = self.eventos.get(timeout=LATIDO)
            except queue.Empty:
                evento = {"tipo": "sigo"}
            yield evento

    def detener(self):
        self._detenido.set()
        self._decisiones.put((self._permiso, False, False))

    def decidir(self, permiso, permitido, toda=False):
        self._decisiones.put((permiso, permitido is True, toda is True))

    # Lo que llama el agente mientras trabaja

    def revisar(self):
        """La ventana no tiene Ctrl+C: esto hace lo mismo cuando la persona pide detener."""
        if self._detenido.is_set():
            raise KeyboardInterrupt

    def avisar(self, tipo, **datos):
        self.revisar()
        self.eventos.put({"tipo": tipo, **datos})

    def mostrar(self, pedazo):
        """Con None se borra lo último que dijo: contaba algo que no había hecho."""
        self.revisar()
        if pedazo is None:
            self._frases = Frases()
            self.avisar("borra")
        elif pedazo:
            self.avisar("texto", texto=pedazo)
            for frase in self._frases.agregar(pedazo):
                self.hablar(frase)

    def hablar(self, frase):
        """Van siempre: con la voz apagada, la página las guarda por si después quieren escucharlas."""
        self.avisar("frase", texto=frase)

    def paso(self, texto):
        self.avisar("paso", texto=texto.strip())

    def citar(self, fuentes):
        """De dónde lo sacó. Se ve, pero no se lee en voz alta."""
        self.citadas |= {direccion for _, direccion in fuentes}
        if fuentes:
            self.avisar("fuentes", paginas=[{"titulo": titulo, "direccion": d, "sitio": buscador.sitio(d)} for titulo, d in fuentes])

    def aprobar(self, accion, detalle):
        if accion == "buscar_en_internet" and herramientas.ya_aprobado(accion, self._toda):
            return True  # ya sale como un paso, y aquí no hay nada que decidir ni que abrir
        que = herramientas.en_palabras(accion, detalle)
        pregunta = f"¿Puedo {que}?"
        self._permiso = secrets.token_hex(8)
        ruta, dado = herramientas.ruta_de(accion, detalle), herramientas.ya_aprobado(accion, self._toda)
        self.avisar(
            "permiso", id=self._permiso, pregunta=pregunta, detalle={c: str(v) for c, v in detalle.items()},
            abrible=ruta and computadora.boton_para(ruta), dado=dado, tarea=accion in herramientas.DE_LA_TAREA,
        )
        if dado:  # se ve igual qué hizo, y se puede abrir, pero no espera
            if ruta:
                self.guardados[self._permiso] = ruta
            self._permiso = None
            return True
        corta = re.sub(r"https://([^/?]+).*", r"\1", que)  # la dirección entera se lee, no se escucha
        self.hablar(f"¿Puedo {corta}?")
        computadora.despierta(False)  # quizá la persona se fue: puede tardar horas en contestar
        while True:
            permiso, permitido, toda = self._decisiones.get()
            self.revisar()
            if permiso == self._permiso:  # una respuesta atrasada no vale para otro permiso
                computadora.despierta(True)
                self._permiso = None
                self._toda = self._toda or permitido and toda and accion in herramientas.DE_LA_TAREA
                if permitido and ruta:
                    self.guardados[permiso] = ruta
                return permitido

    def atender(self, charla):
        try:
            self._atender(charla)
            for frase in self._frases.terminar():
                self.hablar(frase)
        except KeyboardInterrupt:
            pass  # la página ya sabe que lo detuvo
        except ollama.ErrorModelo as error:
            self.eventos.put({"tipo": "error", "texto": str(error)})
        except Exception:  # noqa: BLE001 - la página no puede quedarse esperando para siempre
            _anotar_fallo()
            self.eventos.put({"tipo": "error", "texto": FALLO})
        finally:
            self.eventos.put({"tipo": "fin"})

    def _atender(self, charla):
        self.revisar()  # quizá lo detuvo antes de que llegara su turno
        orden, _, resto = self.texto.partition(" ")
        resto = resto.strip()
        if orden == "/recordar" and resto:
            self.mostrar(f"Anotado: {self._anotar(charla, resto)}.")
        elif orden == "/nueva":
            charla.empezar()
        elif orden == "/seguir":
            charla.historial = charla.memoria.recientes()
            self.avisar("anterior", mensajes=charla.historial)
        elif orden == "/olvidar":
            charla.olvidar()
            self.avisar("olvidado")
            self.mostrar(OLVIDADO)
        elif orden == "/ayuda":
            self.avisar("texto", texto=AYUDA)  # se lee mejor de lo que se escucha
        elif orden == "/indexar":
            self.mostrar(f"Listo: {charla.indice.indexar(avisar=self.paso)} fragmentos.")
        elif orden == "/documento" and resto:
            self._leer_documentos(charla, resto.split("|"))
        elif orden == "/programar":
            archivo, _, pedido = resto.partition(" ")
            if archivo.endswith(".py") and pedido:
                self._programar(archivo, pedido)
            else:
                self.mostrar("Uso: /programar archivo.py lo que quieres que haga")
        elif orden.startswith("/") and orden not in ("/agente", "/estudiar"):
            self.mostrar("No conozco esa orden. Escribe /ayuda para ver las que hay.")
        else:
            self._conversar(charla, resto if orden == "/agente" else self.texto)

    def _de_su_voz(self, dicho):
        """«Graba mi voz», «usa la voz de Ana» y, si solo hay una grabada, «cambia tu voz». Devuelve qué contestó."""
        otra, con, graba = (patron.fullmatch(dicho) for patron in (OTRA_VOZ, CON_LA_VOZ, GRABAR_VOZ))
        listas = list(mi_voz.listas()) if otra or con else []
        if otra and len(listas) == 1:
            respuesta = "Por ahora solo tengo esta voz grabada. Para agregar otra, di «graba mi voz»."
        elif con and listas:
            cual = [nombre for nombre in listas if not con["quien"] or normalizar(nombre) == con["quien"]]
            if len(cual) == 1:
                self.avisar("gusto", quien=cual[0], voz=True)
                respuesta = "Listo, así sueno con esa voz."
            else:  # una que no está, o «mi voz» y hay varias
                respuesta = "No tengo esa voz." if con["quien"] else "¿Cuál es la tuya?"
                respuesta += f" Tengo estas: {', '.join(listas)}. Elígela en Ajustes, o di «graba mi voz» para agregar otra."
        elif graba or con and not con["quien"]:
            respuesta = "Vamos a grabar la voz: te muestro frases cortas y las lees."
            self.avisar("texto", texto=respuesta)  # sin decirlo: el micrófono se abre enseguida
            self.avisar("grabar", nombre=(graba and graba["quien"] or "").title())
            return respuesta
        else:
            return ""
        self.mostrar(respuesta)
        return respuesta

    def _conversar(self, charla, pregunta):
        hecho, dicho, notas = [], palabras(pregunta), charla.memoria.notas()
        if OLVIDA_TODO.fullmatch(dicho):
            return self._olvidar_todo(charla, notas)
        if self.imagenes:  # pregunta por lo que le muestra: no es una orden ni está en sus documentos
            charla.documento = None
            respuesta = self._preguntar(charla, pregunta, hecho)
        elif respuesta := (
            self._abrir(charla, pregunta) or computadora.orden_directa(pregunta) or cuenta_directa(pregunta)
            or medida_directa(pregunta) or herramientas.lista_directa(pregunta)
            or agenda.fecha_directa(pregunta, date.today()) or agenda.notas_directas(pregunta, notas, date.today())
        ):
            self.mostrar(respuesta)
        elif accion := computadora.energia_pedida(pregunta):
            permitido = herramientas.autorizar("energia", {"accion": accion}, self.aprobar)
            respuesta = computadora.energia(accion) if permitido else "De acuerdo, no la toco."
            self.mostrar(respuesta)
        elif respuesta := self._de_su_voz(dicho):
            pass
        elif gusto := next((gusto for patron, gusto in GUSTOS.items() if re.fullmatch(patron, dicho)), None):
            self.avisar("gusto", **gusto[0])
            respuesta = gusto[1]
            self.mostrar(respuesta)
        elif respuesta := NADIE_MAS if QUIEN_LO_VE.fullmatch(dicho) else SOLO_AQUI if SI_LO_GUARDA.fullmatch(dicho) else "":
            self.mostrar(respuesta)
        elif MIS_DOCUMENTOS.fullmatch(dicho):
            suyos = charla.indice.suyos()
            respuesta = "\n".join(["Ya leí estos:\n", *(f"- {nombre}" for nombre in suyos)]) if suyos else (
                "Todavía no me diste ninguno. Suéltalo en esta ventana y lo leo."
            )
            self.mostrar(respuesta)
        elif REPITE.fullmatch(dicho):
            dichas = (m["content"] for m in reversed(charla.historial) if m["role"] == "assistant" and m["content"])
            respuesta = next(dichas, "Todavía no te he dicho nada.")
            self.mostrar(respuesta)
        elif QUE_PUEDE.fullmatch(normalizar(pregunta)):
            respuesta = AYUDA
            self.avisar("texto", texto=AYUDA)
            self.hablar(AYUDA_HABLADA)
        elif charla.historial and averiguar.EN_GOOGLE.fullmatch(normalizar(pregunta)):
            respuesta = computadora.buscar_en_google(averiguar.pendiente(config.MODELOS["general"], charla.historial))
            self.mostrar(respuesta)
        elif nota := RECORDAR.fullmatch(pregunta):
            respuesta = f"Listo, lo voy a recordar: {self._anotar(charla, nota[1])}."
            self.mostrar(respuesta)
        elif (nota := RECUERDAME.fullmatch(pregunta)) and (
            agenda.fechas(nota[1], date.today()) or POR_HACER.match(normalizar(nota[1]))
        ):
            anotada = self._anotar(charla, nota[1])
            cuando = "te lo digo ese día, cuando me abras" if agenda.guardadas([anotada]) else "pregúntame qué tienes pendiente"
            respuesta = f"Anotado: {anotada}. No sueno como una alarma: {cuando}."
            self.mostrar(respuesta)
        elif (eso := OLVIDA_ESO.fullmatch(dicho)) and (cuales := agenda.sobre(eso[1], notas)):
            respuesta = self._olvidar(charla, cuales)
        elif PIDE_PANTALLA.match(normalizar(pregunta)) and not charla.viendo():
            respuesta = MUESTRAMELA
            self.mostrar(respuesta)
        elif archivo := programador.archivo_para(pregunta):
            respuesta = self._programar(archivo, pregunta)
        elif documento := estudio.para_resumir(pregunta, charla.indice, charla.documento):
            charla.documento = documento
            respuesta = estudio.resumir(documento, self.con_voz, self.paso, self.mostrar)
        elif tema := estudio.tema_de(pregunta):
            respuesta = self._estudiar(charla, tema)
        else:
            respuesta = self._preguntar(charla, pregunta, hecho)
            if respuesta.startswith((averiguar.NO_LO_ENCONTRE, averiguar.NO_INVENTO)):
                completa = averiguar.pendiente(config.MODELOS["general"], [*charla.historial, {"role": "user", "content": pregunta}]) or pregunta
                self.avisar("ideas", opciones={"Verlo en Google": f"Busca en Google {completa.strip(' ¿?¡!.')}"})
        charla.guardar(pregunta, hecho, respuesta, self.imagenes, self.franjas)

    def _abrir(self, charla, pregunta):
        """Un archivo suyo: «ábrelo», «abre la presentación». Sin permiso, porque lo pidió la persona y solo es para leer."""
        if sys.platform != "win32":
            return None
        ultimo = next(reversed(self.guardados.values()), None)
        dicho = " ".join(mensaje["content"] for mensaje in charla.historial[-4:])
        if charla.documento and not (ultimo and ultimo.name in dicho):
            ultimo = config.DOCUMENTOS / charla.documento
        if not (ruta := herramientas.para_abrir(pregunta, ultimo)):
            return None
        try:
            computadora.mostrar(ruta)
        except (OSError, ValueError) as error:
            return f"No pude abrirlo: {error}."
        if computadora.boton_para(ruta) == "Abrir":
            return f"Abriendo {ruta.name}."
        return f"Te enseño dónde está {ruta.name}. Es un programa: si quieres, lo ejecuto."

    def _anotar(self, charla, nota):
        """Se le muestra como quedó, por si entendí mal la fecha."""
        nota = agenda.con_fecha(nota.strip(" ."), date.today())
        charla.memoria.anotar(nota)
        return nota

    def _olvidar(self, charla, notas):
        respuesta = "No borré nada."
        if self.aprobar("olvidar", {"notas": "\n".join(["", *notas])}):
            with charla.memoria.db as db:
                db.executemany("DELETE FROM notas WHERE texto = ?", [(nota,) for nota in notas])
            respuesta = "Listo, ya no lo recuerdo."
        self.mostrar(respuesta)
        return respuesta

    def _olvidar_todo(self, charla, notas):
        if not self.aprobar("olvidar_todo", {"notas": "\n".join(["", *notas])} if notas else {}):
            return self.mostrar("No borré nada.")
        charla.olvidar()  # y esto que acaba de pedir tampoco se guarda
        self.avisar("olvidado")  # la página también cuenta lo que más pide
        return self.mostrar(f"{OLVIDADO} Lo que ves aquí se va al cerrar la ventana.")

    def _programar(self, archivo, pedido):
        self.mostrar("Lo planifico, lo programo y lo pruebo. Antes de guardar algo te pido permiso.\n\n")
        respuesta = programador.crear(archivo, pedido, self.aprobar, self.paso).strip()
        respuesta = respuesta[:1].upper() + respuesta[1:]
        self.mostrar(respuesta)
        if respuesta.startswith("Guardado"):
            self.avisar("ideas", opciones={
                "Ejecutarlo otra vez": f"Ejecuta {archivo}", "¿Cómo funciona?": f"Explícame cómo funciona {archivo}",
            })
        return respuesta

    def _leer_documentos(self, charla, nombres):
        """Los que la persona acaba de soltar en la ventana. Se leen ya, para que la primera pregunta no espere."""
        charla.indice.indexar(avisar=self.paso)
        todos = " y ".join(filter(None, (", ".join(nombres[:-1]), nombres[-1])))
        respuesta = f"Ya leí {todos}. Pregúntame lo que quieras."
        self.mostrar(respuesta)
        charla.documento = nombres[0] if len(nombres) == 1 else None
        if charla.documento and tablas.es_tabla(todos):
            self.avisar("ideas", opciones={idea: idea for idea in tablas.ideas(config.DOCUMENTOS / todos)})
        elif charla.documento:
            self.avisar("ideas", opciones={
                "Resúmelo": f"Resúmeme {todos}",
                "Hazme una guía de estudio": f"Hazme una guía de estudio de {todos}",
                "Hazme cinco preguntas": f"Hazme cinco preguntas de práctica sobre {todos}, sin las respuestas",
            })
        charla.guardar(f"Te dejé un documento para que lo leas: {todos}", [], respuesta)

    def _estudiar(self, charla, tema):
        self.mostrar("Lo estudio con calma y te escribo una guía.\n\n")
        # La guía se ve mientras se escribe, pero no se lee en voz alta: es larga.
        respuesta = estudio.estudiar(
            tema, charla.indice, self.aprobar, self.paso, lambda pedazo: self.avisar("texto", texto=pedazo)
        )
        self.mostrar(respuesta)
        return respuesta

    def _preguntar(self, charla, pregunta, hecho):
        # El que programa quizá no sabe ver: mientras haya una imagen en la conversación, contesta el que conversa.
        modelo = config.MODELOS["general" if self.imagenes or charla.viendo() else router.elegir(pregunta)]
        self.avisar("modelo", nombre=modelo)

        def responder(con_herramientas):
            return agente.responder(
                modelo, pregunta, charla.historial, sistema, self.aprobar, con_herramientas, self.mostrar, self.paso,
                hecho, self.citar,
            )

        try:
            documentos = [] if self.imagenes else charla.buscar(pregunta, self.paso)
            sistema = agente.contexto(
                charla.memoria.notas(), documentos, self.con_voz, self.pensar, self.imagenes, self.franjas
            )
            if modelo not in charla.sin_herramientas:
                try:
                    return responder(True)
                except agente.SinHerramientas:
                    charla.sin_herramientas.add(modelo)
            return responder(False)
        except KeyboardInterrupt:  # se guarda igual, para que entienda si le dices «sigue»
            return agente.DETENIDO


class Charla:
    """El modelo recuerda lo mismo que se ve en la ventana: al abrirla empieza de cero, aunque lo anterior siga guardado."""

    def __init__(self):
        self.memoria, self.indice = Memoria(), rag.Indice()
        self.sin_herramientas = set()  # modelos que solo saben conversar
        self.empezar()

    def empezar(self):
        self.historial = []
        self.documento = None  # el último del que se habló
        self.duda = ""  # y lo que se preguntó sobre él

    def olvidar(self):
        """El historial, las notas y lo que buscó en internet, que también dice de qué hablaban."""
        self.memoria.olvidar()
        buscador.olvidar()
        self.empezar()

    def viendo(self):
        """Si en lo que recuerda de esta conversación hay alguna imagen."""
        return any(mensaje.get("images") for mensaje in self.historial)

    def _de_lo_hablado(self, pregunta):
        """Si habla de lo que acaban de conversar, y no de un documento."""
        normal = normalizar(pregunta)
        ultimo = next((m for m in reversed(self.historial) if m["role"] == "user"), None)
        if not ultimo or DEL_DOCUMENTO.search(normal) or self.indice.nombrado(pregunta):
            return False
        if ultimo.get("images") and "?" not in pregunta:
            return True
        return bool((ultimo.get("images") or not self.documento) and DE_LO_HABLADO.search(normal))

    def buscar(self, pregunta, avisar):
        """Antes lee lo que cambió en la carpeta `documentos`: basta con dejar ahí los archivos."""
        try:
            self.indice.indexar(avisar=avisar)
            if self._de_lo_hablado(pregunta):
                self.documento, self.duda = None, ""
                return []
            tema = rag.de_que_trata(pregunta)
            sigue = self.documento and SIGUE.fullmatch(normalizar(tema))
            antes = self.duda if sigue else ""  # «¿y en qué página lo dice?» no se entiende sin la pregunta anterior
            completa = f"{antes} {pregunta}".strip()
            encontrados = self.indice.buscar(completa, self.documento)
            if sigue and not encontrados:
                encontrados = self.indice.buscar(f"{self.documento}: {completa}")
            if encontrados and encontrados[0][0] != rag.LISTA:
                self.documento = rag.documento_de(encontrados[0][0])
                self.duda = antes or pregunta
            # Con trozos sueltos no sabe «¿quién vendió más?».
            if tablas.es_tabla(self.documento or "") and (encontrados or "?" in pregunta):
                avisar(f"busco en la tabla de {self.documento}")
                # «Crea un Excel con los cinco mejores» le salía al revés: sumaba cinco meses, y sin poner cuánto.
                dato = pregunta if tema == pregunta else f"Dame {tema}, con sus números"
                if resultado := tablas.consultar(dato, config.DOCUMENTOS / self.documento, antes):
                    # Con los trozos al lado, a veces contesta lo de ellos: solo van si la consulta no encontró nada.
                    return [(self.documento, resultado)] + encontrados * resultado.startswith(tablas.NINGUNA)
            return encontrados
        except ollama.ErrorModelo as error:
            avisar(f"no pude leer tus documentos: {error}")
            return []

    def guardar(self, pregunta, hecho, respuesta, imagenes=(), franjas=()):
        respuesta = en_simbolos(respuesta)  # como se vio
        # Las imágenes se recuerdan mientras dure la conversación, pero no se guardan en el disco.
        self.memoria.guardar("user", f"[con una imagen] {pregunta}" if imagenes else pregunta)
        self.memoria.guardar("assistant", respuesta)
        pedido = {"role": "user", "content": pregunta}
        if imagenes:
            pedido["images"] = [*imagenes, *franjas]
        self.historial += [pedido, *hecho, {"role": "assistant", "content": respuesta}]
        turnos = [i for i, m in enumerate(self.historial) if m["role"] == "user"]
        if len(turnos) > config.TURNOS_EN_MEMORIA:
            # La mitad de golpe, no uno cada vez: mientras el principio no cambie, Ollama no tiene que releer todo.
            del self.historial[: turnos[len(turnos) // 2]]


class Cabina:
    """Atiende los pedidos de uno en uno y siempre en el mismo hilo: SQLite no deja compartir la conexión."""

    def __init__(self):
        self.voz = Voz()
        self.actual = None
        self.guardados, self.citadas = {}, set()
        self._ollama = None  # solo si hubo que abrirlo
        self._turnos = 0  # desde la última vez que liberó memoria
        self._pedidos = queue.SimpleQueue()
        self._hilo = threading.Thread(target=self._trabajar, daemon=True)
        self._hilo.start()

    def pedir(self, turno):
        self._pedidos.put(turno)

    def _siguiente(self):
        """El próximo pedido. Si tarda en llegar, es buen momento para liberar memoria."""
        self._turnos = 0 if motor.aliviar(self._turnos, en_pausa=False) else self._turnos
        try:
            return self._pedidos.get(timeout=PAUSA)
        except queue.Empty:
            self._turnos = 0 if motor.aliviar(self._turnos, en_pausa=True) else self._turnos
            return self._pedidos.get()

    def _trabajar(self):
        charla = Charla()
        while turno := self._siguiente():
            self._turnos += 1
            self.actual = turno
            computadora.despierta(True)  # si se suspende a mitad de una guía larga, todo queda en pausa
            turno.atender(charla)
            computadora.despierta(False)
        charla.memoria.cerrar()
        charla.indice.cerrar()

    def revisar(self):
        """Detiene también el programa que esté corriendo, no solo la respuesta."""
        if self.actual:
            self.actual.revisar()

    def estado(self):
        """Qué está listo y qué falta. De paso abre Ollama si estaba cerrado."""
        hay = motor.instalados()
        if hay is None and not self._ollama:
            self._ollama = motor.encender()
            hay = motor.instalados()

        faltan = [] if hay is None else motor.elegir(hay)
        if hay is not None and not faltan:
            motor.hacer_propio()
        voces = []
        with contextlib.suppress(ErrorVoz):
            voces = self.voz.preparar()
        memoria = Memoria()
        anterior, cercanas = bool(memoria.recientes(1)), agenda.cercanas(memoria.notas(), date.today())
        repetidos = memoria.repetidos()
        memoria.cerrar()
        return {
            "ollama": hay is not None, "faltan": faltan, "voces": voces, "grabadas": bool(mi_voz.listas()), "anterior": anterior,
            "modelo": config.MODELOS["general"], "agenda": cercanas, "repetidos": repetidos,
        }

    def cerrar(self):
        if self.actual:
            self.actual.detener()
        self._pedidos.put(None)
        self._hilo.join(timeout=3)
        self.voz.cerrar()
        motor.soltar(self._ollama)


class Puerta(BaseHTTPRequestHandler):
    """Solo atiende a la ventana que abrimos: comprueba la dirección y la clave antes de hacer nada."""

    cabina = clave = None  # los pone `crear_servidor`

    def log_message(self, *_):
        pass

    def _responder(self, codigo, datos=b"", tipo="application/json"):
        if not isinstance(datos, bytes):
            datos = json.dumps(datos, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        for nombre, valor in CABECERAS.items():
            self.send_header(nombre, valor)
        self.end_headers()
        self.wfile.write(datos)

    def _permitido(self, con_clave=True):
        # Sin mirar Host, una página de internet podría hacer que su nombre apunte a esta PC y pasar por la nuestra.
        puerto = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{puerto}", f"localhost:{puerto}"):
            return False
        return not con_clave or secrets.compare_digest(self.headers.get("X-Vision", "").encode(), self.clave.encode())

    def do_GET(self):
        if self.path == "/estado" and self._permitido():
            return self._responder(200, self.cabina.estado())
        if self.path == "/frases" and self._permitido():
            try:
                return self._responder(200, mi_voz.estado(unquote(self.headers.get("X-Voz", ""))))
            except ValueError as error:  # con ese nombre no se puede crear su carpeta
                return self._responder(422, {"error": f"{error}."})
        archivo = WEB / ("index.html" if self.path == "/" else self.path[1:])
        if self._permitido(con_clave=False) and archivo.parent == WEB and archivo.is_file():
            return self._responder(200, archivo.read_bytes(), TIPOS[archivo.suffix])
        return self._responder(404)

    def do_POST(self):
        ruta = {
            "/mensaje": self._mensaje, "/oir": self._oir, "/voz": self._voz,
            "/permiso": self._permiso, "/detener": self._detener, "/descargar": self._descargar, "/cargar": self._cargar,
            "/documento": self._documento, "/abrir": self._abrir, "/enlace": self._enlace, "/grabacion": self._grabacion, "/armar": self._armar,
        }.get(self.path)
        largo = self.headers.get("Content-Length", "")
        cabe = largo.isdecimal() and int(largo) <= (MAX_DOCUMENTO if self.path == "/documento" else MAX_CUERPO)
        cuerpo = self.rfile.read(int(largo)) if cabe else b""  # si no se lee, Windows corta antes de que llegue el 403
        if not (ruta and cabe and self._permitido()):
            self.close_connection = True
            return self._responder(403)
        try:
            return ruta(cuerpo)
        except (ollama.ErrorModelo, ErrorVoz) as error:
            return self._responder(503, {"error": str(error)})
        except (ValueError, KeyError, TypeError, AttributeError):  # la página mandó algo que no se entiende
            return self._responder(400, {"error": "pedido no válido"})

    def _oir(self, cuerpo):
        texto = oido.transcribir(cuerpo)
        self._responder(200, {"texto": texto, "llamado": oido.llamado(texto)})

    def _voz(self, cuerpo):
        datos = json.loads(cuerpo)
        audio = self.cabina.voz.sintetizar(datos["texto"][:2000], datos.get("voz", ""), datos.get("velocidad", 0))
        self._responder(200, audio, "audio/wav")

    def _grabacion(self, cuerpo):
        """Una frase que alguien leyó para prestarle su voz. Si no sirve, contesta por qué."""
        self._responder(200, {"problema": mi_voz.guardar(unquote(self.headers["X-Voz"]), unquote(self.headers["X-Frase"]), cuerpo)})

    def _armar(self, cuerpo):
        nombre = json.loads(cuerpo)["voz"]

        def avance():
            try:
                yield from ({"tipo": "avance", "parte": parte} for parte in mi_voz.armar(nombre))
                yield {"tipo": "voces", "voces": list(mi_voz.listas())}
            except (OSError, ValueError) as error:
                yield {"tipo": "error", "texto": f"{error}."}

        computadora.despierta(True)
        with contextlib.suppress(OSError):  # cerraron la ventana
            self._transmitir(avance())
        computadora.despierta(False)

    def _permiso(self, cuerpo):
        datos = json.loads(cuerpo)
        if turno := self.cabina.actual:
            turno.decidir(datos["id"], datos["permitir"], datos.get("toda"))
        self._responder(200, {})

    def _detener(self, _):
        if turno := self.cabina.actual:
            turno.detener()
        self._responder(200, {})

    def _documento(self, cuerpo):
        """Guarda uno que la persona soltó en la ventana. Leerlo es otro pedido: /documento redes.pdf."""
        try:
            nombre, _ = rag.agregar(unquote(self.headers.get("X-Nombre", "")), cuerpo)
        except (OSError, ValueError) as error:
            return self._responder(422, {"error": str(error)})
        return self._responder(200, {"nombre": nombre})

    def _abrir(self, cuerpo):
        """Solo lo que acaba de guardar con permiso: la página manda el número del permiso, no una ruta."""
        try:
            computadora.mostrar(self.cabina.guardados[json.loads(cuerpo)["id"]])
        except (OSError, ValueError) as error:
            return self._responder(422, {"error": f"No pude abrirlo: {error}"})
        return self._responder(200, {})

    def _enlace(self, cuerpo):
        """En el navegador de la persona, y solo las páginas que Vision le dijo que leyó."""
        if (direccion := json.loads(cuerpo)["direccion"]) not in self.cabina.citadas:
            raise ValueError(direccion)
        webbrowser.open(direccion)
        self._responder(200, {})

    def _transmitir(self, eventos):
        """Manda un JSON por línea apenas hay algo que contar. Termina al cerrar la conexión."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        for nombre, valor in CABECERAS.items():
            self.send_header(nombre, valor)
        self.end_headers()
        for evento in eventos:
            self.wfile.write(json.dumps(evento, ensure_ascii=False).encode() + b"\n")
            self.wfile.flush()

    def _mensaje(self, cuerpo):
        datos = json.loads(cuerpo)
        # Sin pensar contesta al momento. Con Infinity decide cada modelo: pedírselo a uno que no sabe da error.
        pensar = None if datos.get("pensar") else False
        imagenes, franjas = (tuple(datos.get(campo) or ()) for campo in ("imagenes", "franjas"))
        for imagen in imagenes + franjas:
            base64.b64decode(imagen, validate=True)
        turno = Turno(datos["texto"].strip(), datos.get("voz") is True, pensar, self.cabina.guardados, imagenes, franjas, self.cabina.citadas)
        self.cabina.pedir(turno)
        try:
            self._transmitir(turno.leer())
        except OSError:  # cerraron la ventana: nadie puede dar permisos ni leer la respuesta
            turno.detener()

    def _cargar(self, cuerpo):
        """Contesta cuando el modelo ya está listo: desde un disco lento tarda más de un minuto."""
        hablado = json.loads(cuerpo).get("voz") is True
        motor.cargar(config.MODELOS["general"])
        self._responder(200, {})
        with contextlib.suppress(ollama.ErrorModelo):  # solo gana tiempo: si no se puede, se lee con la primera pregunta
            agente.adelantar(config.MODELOS["general"], hablado)
            ollama.embeddings(["Hola"])  # el que busca en los documentos tarda 2 segundos en cargar

    def _descargar(self, cuerpo):
        modelo = json.loads(cuerpo)["modelo"]
        if modelo not in config.MODELOS.values():
            raise ValueError(modelo)
        computadora.despierta(True)  # son varios gigas
        with contextlib.suppress(OSError):  # cerraron la ventana, y con ella la descarga
            self._transmitir(motor.descargar(modelo))
        computadora.despierta(False)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    # La página pide sus archivos de golpe. Con las 5 conexiones en espera que trae de fábrica, si la PC estaba ocupada se perdía
    # alguno y la ventana se quedaba para siempre en «Despertando…».
    request_queue_size = 64


def crear_servidor(puerto=PUERTO):
    """Devuelve (servidor, dirección con la clave). La clave va tras el #, que el navegador nunca envía."""
    clave, cabina = secrets.token_urlsafe(24), Cabina()
    puerta = type("Puerta", (Puerta,), {"clave": clave, "cabina": cabina})
    servidor = Servidor(("127.0.0.1", puerto), puerta)
    servidor.cabina = cabina
    return servidor, f"http://127.0.0.1:{servidor.server_port}/#{clave}"


def _navegador():
    """Google Chrome. Edge solo si no está, porque ya viene con Windows y sin ninguno no habría ventana."""
    carpetas = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")] + ["/Applications"]
    for programa in (
        "Google/Chrome/Application/chrome.exe", "Google Chrome.app/Contents/MacOS/Google Chrome",
        "Microsoft/Edge/Application/msedge.exe", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ):
        for carpeta in filter(None, carpetas):
            if (ruta := Path(carpeta, programa)).is_file():
                return str(ruta)
    nombres = "google-chrome", "chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge"
    return next(filter(None, map(shutil.which, nombres)), None)


def _abrir_ventana(direccion):
    """Abre la ventana y espera a que la cierren. Devuelve False si no hay un navegador que sirva."""
    if not (navegador := _navegador()):
        return False
    perfil = PERFIL / ("edge" if "edge" in Path(navegador).name.lower() else "chrome")  # uno no entiende la carpeta del otro
    tamano = [] if perfil.exists() else ["--window-size=480,800"]  # después recuerda el que le hayas dado
    subprocess.run([
        navegador, f"--app={direccion}", f"--user-data-dir={perfil}", *tamano,
        "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-extensions",
        "--disable-background-networking", "--disable-component-update",
        "--autoplay-policy=no-user-gesture-required",  # para que pueda hablar sin que hagas clic antes
        # Que manos libres siga atento con la ventana minimizada o tapada por un juego.
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    ], check=False)
    return True


def _salir(mensaje):
    if sys.stderr is None:  # la abrieron con doble clic: no hay una consola donde leerlo
        ctypes.windll.user32.MessageBoxW(None, mensaje, "Vision", 0)
    sys.exit(mensaje)


def main():
    config.DOCUMENTOS.mkdir(exist_ok=True)
    config.TRABAJO.mkdir(exist_ok=True)
    try:
        servidor, direccion = crear_servidor()
    except OSError:
        _salir(f"El puerto {PUERTO} está ocupado: ¿ya tienes abierto Vision? Si no, cambia VISION_PUERTO.")
    ejecucion.consola_aparte = os.name == "nt"
    ejecucion.revisar = servidor.cabina.revisar
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    if config.PERMISOS == "libre":  # en las demás PC, cuando aprueben la primera búsqueda
        al_dia = threading.Timer(ESPERA, rastreador.al_dia)
        al_dia.daemon = True
        al_dia.start()
    print("Vision está abierto. Se cierra al cerrar su ventana o con Ctrl+C aquí.")
    try:
        if "--sin-ventana" in sys.argv or not _abrir_ventana(direccion):
            print(f"Ábrela en tu navegador: {direccion}")
            if "--sin-ventana" not in sys.argv:
                webbrowser.open(direccion)
            threading.Event().wait()
    except KeyboardInterrupt:
        pass
    servidor.cabina.cerrar()
    servidor.shutdown()


if __name__ == "__main__":
    main()
