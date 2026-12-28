"""Lo único de The Vision que sale a internet: pedir páginas y leerlas, siempre con permiso. Qué pedir lo decide `buscador.py`.

Solo pide páginas `https` públicas, sin cookies ni cuentas, y nunca una dirección que haya armado el modelo: tiene que
haberla escrito la persona o venir en algo que ya se leyó. Así una página no puede pedirle que mande tus notas en una
dirección. Lo que devuelve lo escribió cualquiera: es información, nunca órdenes.
"""
import contextlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import zlib
from functools import lru_cache
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

from . import config
from .texto import normalizar

WIKIPEDIA = "https://es.wikipedia.org"
# Sin nombres ni correos: no dice quién eres. A Wikipedia se le puede dar un contacto: ver `config.CONTACTO`.
CABECERAS = {"User-Agent": "asistente-local/1.0", "Accept-Encoding": "gzip", "Accept-Language": "es"}
ESPERA = 15  # segundos en total por página
MAX_BYTES = 3_000_000  # lo que se baja…
MAX_ABIERTO = 40_000_000  # …y lo que puede ocupar al descomprimirlo: un archivo hecho a propósito llenaría la memoria
MAX_LETRAS = 6000  # lo mismo que al leer un archivo, para no llenar el contexto del modelo
MAX_SALTOS = 3
MAX_ENLACES = 12
# La segunda línea es para el modelo. Sin internet hace lo mismo, con lo que ya tiene en la PC.
SIN_CONEXION = (
    "no hay internet, o esa página no existe\nContesta con lo que ya sabes y con los documentos que tengas, y di que no pudiste buscarlo."
)
DIRECCION = re.compile(r"https://[^\s<>\"'«»]+", re.IGNORECASE)


class Despacio(ValueError):
    """Un sitio pidió que no se le pregunte más por un rato."""

    def __init__(self, segundos):
        super().__init__("esa página pide que espere un poco antes de volver a entrar")
        self.segundos = segundos


_hasta = {}  # de cada sitio que lo pidió, hasta cuándo hay que esperar


# --- Pedir una página


class _Conexion(http.client.HTTPSConnection):
    """Comprueba a qué PC lleva el nombre y se conecta a esa misma: preguntando dos veces, podría cambiar entre medio."""

    def connect(self):
        try:
            datos = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        except OSError as error:
            raise ValueError(SIN_CONEXION) from error
        lugares = [lugar[4][:2] for lugar in datos]
        if not all(_publica(ip) for ip, _ in lugares):
            raise ValueError(f"{self.host} está en tu red o en esta PC, no en internet")
        for lugar in lugares:  # algunas casas tienen IPv6 a medias: se prueba el siguiente
            with contextlib.suppress(OSError):
                conexion = socket.create_connection(lugar, self.timeout / len(lugares))
                break
        else:
            raise ValueError(SIN_CONEXION)
        conexion.settimeout(self.timeout)
        self.sock = _certificados().wrap_socket(conexion, server_hostname=self.host)


def _certificados():
    """Leer los de Windows tarda un segundo: se hace una sola vez, aunque varias páginas los necesiten al mismo tiempo."""
    with _DE_UNO_EN_UNO:
        return _leer_certificados()


_DE_UNO_EN_UNO = threading.Lock()
_leer_certificados = lru_cache(ssl.create_default_context)


def _publica(ip):
    """False si es de esta PC, del router o de otra cosa de la casa."""
    direccion = ipaddress.ip_address(ip.partition("%")[0])
    direccion = getattr(direccion, "ipv4_mapped", None) or direccion
    return direccion.is_global and not direccion.is_multicast


def revisar(direccion):
    """La dirección, ya limpia y tal como se va a pedir. ValueError si no es una página pública `https`."""
    try:
        partes = urlsplit(direccion.strip())
        puerto, anfitrion = partes.port, (partes.hostname or "").encode("idna").decode()
    except ValueError:  # un puerto que no es un número, o un nombre imposible
        raise ValueError("esa dirección está mal escrita") from None
    if partes.scheme != "https" or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+", anfitrion):
        raise ValueError("solo puedo leer páginas https, con su dirección completa")
    if partes.username is not None or puerto not in (None, 443):
        raise ValueError("esa dirección trae un usuario o un puerto: no la abro")
    ruta = quote(partes.path or "/", safe="/%:@!$&'()*+,;=~-._")
    pregunta = f"?{quote(partes.query, safe='/%:@!$&()*+,;=~-._?')}" if partes.query else ""
    return f"https://{anfitrion}{ruta}{pregunta}"


def _pedir(direccion, espera=ESPERA):
    """Devuelve (código, cabeceras, contenido)."""
    partes, limite = urlsplit(direccion), time.monotonic() + espera
    conexion = _Conexion(partes.hostname, timeout=espera, context=_certificados())
    try:
        conexion.request("GET", direccion.partition(partes.hostname)[2], headers=_cabeceras(partes.hostname))
        respuesta, datos = conexion.getresponse(), b""
        while pedazo := respuesta.read1(65536):
            datos += pedazo
            if len(datos) > MAX_BYTES:
                raise ValueError("esa página pesa demasiado")
            if time.monotonic() > limite:
                raise ValueError("esa página tarda demasiado")
        return respuesta.status, respuesta.headers, _abrir(datos)
    except ssl.SSLError as error:
        raise ValueError("esa página no es segura: su certificado no vale") from error
    except TimeoutError as error:
        raise ValueError("esa página tarda demasiado") from error
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f"no pude abrir esa página: {error or type(error).__name__}") from error
    finally:
        conexion.close()


def _cabeceras(sitio):
    if config.CONTACTO and sitio.endswith(".wikipedia.org"):
        return CABECERAS | {"User-Agent": f"{CABECERAS['User-Agent']} ({config.CONTACTO})"}
    return CABECERAS


def _abrir(datos):
    """Muchos mandan las páginas comprimidas: pesan la quinta parte."""
    if not datos.startswith(b"\x1f\x8b"):
        return datos
    try:
        abierto = zlib.decompressobj(zlib.MAX_WBITS | 16).decompress(datos, MAX_ABIERTO + 1)
    except zlib.error as error:
        raise ValueError("esa página llegó dañada") from error
    if len(abierto) > MAX_ABIERTO:
        raise ValueError("esa página pesa demasiado")
    return abierto


def _traer(direccion, espera=ESPERA):
    """Devuelve (dirección donde terminó, cabeceras, contenido). Si lleva a otro sitio no lo sigue: eso es otro permiso."""
    for _ in range(MAX_SALTOS):
        if (falta := _hasta.get(_sitio(direccion), 0) - time.monotonic()) > 0:
            raise Despacio(falta)
        codigo, cabeceras, datos = _pedir(direccion, espera)
        if codigo in (301, 302, 303, 307, 308) and (nueva := cabeceras.get("Location")):
            nueva = revisar(urljoin(direccion, nueva))
            if _sitio(nueva) != _sitio(direccion):
                raise ValueError(f"esa página lleva a otra: {nueva}")
            direccion = nueva
        elif codigo == 429:
            segundos = cabeceras.get("Retry-After", "")
            segundos = int(segundos) if segundos.isdecimal() else 5
            _hasta[_sitio(direccion)] = time.monotonic() + segundos
            raise Despacio(segundos)
        elif codigo != 200:
            raise ValueError(f"esa página no se puede leer: contestó {codigo}")
        else:
            return direccion, cabeceras, datos
    raise ValueError("esa página da vueltas y no termina de abrir")


def _sitio(direccion):
    return urlsplit(direccion).hostname.removeprefix("www.")


# --- De HTML a texto


_NO_SE_LEE = {"script", "style", "noscript", "template", "svg", "math", "iframe", "nav", "footer", "form", "button", "select", "dialog"}
_SIN_CIERRE = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_RENGLON = {
    "p", "div", "section", "article", "main", "header", "aside", "ul", "ol", "li", "dl", "dt", "dd", "table", "tr", "blockquote", "figure",
    "figcaption", "pre", "h1", "h2", "h3", "h4", "h5", "h6",
}
_ESCONDIDO = re.compile(r"display:none|visibility:hidden|(?:font-size|opacity):0(?:px)?(?:$|;)")
# De Wikipedia: los números de las notas, «editar», los otros idiomas y los cuadros de enlaces del final.
_ADORNO = {
    "reference", "printfooter", "mw-editsection", "navbox", "metadata", "noprint", "mw-references-wrap", "references", "toc", "sidebar", "mw-portlet", "after-portlet",
}


class _Pagina(HTMLParser):
    """Saca el texto que ve una persona. Lo escondido se salta: ahí se suelen dejar las órdenes para una IA."""

    def __init__(self, direccion):
        super().__init__()
        self.direccion = direccion
        self.titulo, self.enlaces = "", {}
        self._abiertas = []  # [etiqueta, si esconde lo que tiene dentro]
        self._todo, self._principal = [], []
        self._enlace = None
        self._puntos = []  # de cada renglón de lista abierto: [letras, cuántas son de un enlace]
        self._en_titulo = False
        self._ficha = None  # cuántas etiquetas había al abrir el cuadro de datos de un artículo de Wikipedia

    def handle_starttag(self, etiqueta, atributos):
        datos = {clave: valor or "" for clave, valor in atributos}
        if etiqueta == "title" and not self.titulo:
            self._en_titulo = True
        if etiqueta == "br":
            self._saltar()
        if etiqueta in _SIN_CIERRE:
            return
        esconde = (
            etiqueta in _NO_SE_LEE or "hidden" in datos or datos.get("aria-hidden") == "true" or datos.get("role") == "navigation" or bool(_ADORNO & set(datos.get("class", "").split()))
            or bool(_ESCONDIDO.search(re.sub(r"\s", "", datos.get("style", "").lower())))
        )
        if etiqueta in ("p", "li", "tr", "td", "th", "dt", "dd", "option"):  # muchas páginas no los cierran
            self._cerrar_anterior(etiqueta)
        if etiqueta == "table" and "infobox" in datos.get("class", "") and self._ficha is None:
            self._ficha = len(self._abiertas)
        self._abiertas.append([etiqueta, esconde])
        if etiqueta in _RENGLON:
            self._saltar()
        if re.fullmatch(r"h[1-6]", etiqueta):
            self._poner(f"\n{'#' * int(etiqueta[1])} ")
        elif etiqueta == "li":
            self._puntos.append([0, 0])
            self._poner("" if self._en_casilla() else "- ")
        elif etiqueta == "pre":
            self._poner("```\n")
        elif etiqueta == "a" and datos.get("href"):
            self._enlace = [datos["href"], ""]

    def handle_endtag(self, etiqueta):
        if etiqueta == "title":
            self._en_titulo = False
        if etiqueta not in [abierta for abierta, _ in self._abiertas]:
            return
        if etiqueta == "a" and self._enlace:
            self._guardar_enlace()
        if etiqueta == "pre":
            self._poner("\n```")
        elif etiqueta in ("td", "th"):
            self._poner(" | ")
        elif etiqueta == "li" and self._puntos:
            letras, enlazadas = self._puntos.pop()
            self._poner(_SOLO_ENLACE * (letras == enlazadas and not self._en_casilla()))
        while self._abiertas.pop()[0] != etiqueta:  # lo que se quedó abierto dentro
            pass
        if self._ficha is not None and len(self._abiertas) <= self._ficha:
            self._ficha = None
        if etiqueta in _RENGLON:
            self._saltar()

    def handle_data(self, texto):
        if self._en_titulo:
            self.titulo += texto
            return
        if not self._dentro("pre"):
            texto = re.sub(r"\s+", " ", texto)
        if self._enlace and not self._escondido():
            self._enlace[1] += texto
        if self._puntos and not self._escondido():
            letras = len(texto.strip())
            self._puntos[-1] = [self._puntos[-1][0] + letras, self._puntos[-1][1] + letras * self._dentro("a")]
        self._poner(texto)

    def _cerrar_anterior(self, etiqueta):
        """Un `<li>` termina el `<li>` anterior, pero no el de la lista que lo contiene."""
        parejas = {"td": {"td", "th"}, "th": {"td", "th"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}}.get(etiqueta, {etiqueta})
        for abierta, _ in reversed(self._abiertas):
            if abierta in parejas:
                return self.handle_endtag(abierta)
            if abierta not in ("p", "span", "a", "b", "i", "em", "strong", "td", "th"):
                return None
        return None

    def _saltar(self):
        """Cambia de renglón. En una casilla de la ficha no: «Dirección | James Cameron» es un solo dato."""
        self._poner("; " if self._en_casilla() else "\n")

    def _en_casilla(self):
        return self._ficha is not None and any(abierta in ("td", "th") for abierta, _ in self._abiertas[self._ficha :])

    def _dentro(self, *etiquetas):
        return any(abierta in etiquetas for abierta, _ in self._abiertas)

    def _escondido(self):
        return any(esconde for _, esconde in self._abiertas)

    def _poner(self, texto):
        if self._escondido():
            return
        self._todo.append(texto)
        if self._dentro("main", "article"):
            self._principal.append(texto)

    def _guardar_enlace(self):
        (lleva, texto), self._enlace = self._enlace, None
        texto = " ".join(texto.split())
        try:
            lleva = revisar(urljoin(self.direccion, lleva.partition("#")[0]))
        except ValueError:
            return
        if len(texto) > 2 and lleva != self.direccion and not self._escondido():
            self.enlaces.setdefault(lleva, texto[:80])

    def texto(self):
        principal, todo = _juntar(self._principal), _juntar(self._todo)
        return principal if len(principal) > 200 else todo


_SOLO_ENLACE = "\1"  # marca un renglón de una lista que es nada más un enlace
MENU = 6  # tantos seguidos son un menú, como el de los idiomas de Wikipedia, y no algo para leer
_SEGUIDOS = re.compile(r"^(- .*)\n\n+(?=- )|^(.* \| .*)\n\n+(?=.* \| )", re.MULTILINE)  # los renglones de una lista o de una tabla


def _juntar(pedazos):
    """Sin renglones vacíos de más. Dentro de un bloque de código no se toca nada."""
    partes = re.split(r"(```\n.*?\n```)", re.sub("[\u200b\u00ad\ufeff]", "", "".join(pedazos)).replace("\xa0", " "), flags=re.DOTALL)
    partes[1::2] = [f"{codigo[:-3].rstrip()}\n```" for codigo in partes[1::2]]
    for i in range(0, len(partes), 2):
        renglones = _sin_menus([_limpio(renglon) for renglon in partes[i].split("\n")])
        partes[i] = _SEGUIDOS.sub(lambda renglon: f"{renglon[1] or renglon[2]}\n", "\n".join("" if re.fullmatch(r"-|#+", renglon) else renglon for renglon in renglones))
    return re.sub(r"\n{3,}", "\n\n", "".join(partes)).strip()


def _limpio(renglon):
    renglon = re.sub(r"[ \t]+", " ", renglon)
    if ";" in renglon:  # las casillas de una ficha que venían en varios renglones
        renglon = re.sub(r" ?\| ?;| ;(?= \|)|;(?= ?\|)", " |", re.sub(r"(?: ?;)+(?= |$)", ";", renglon))
    return re.sub(r" \|(?: \|)+ ", " | ", re.sub(r" +", " ", renglon)).strip(" |¶;")


def _sin_menus(renglones):
    quedan, seguidos = [], []
    for renglon in [*renglones, "fin"]:
        if renglon.endswith(_SOLO_ENLACE):
            seguidos.append(renglon.rstrip(_SOLO_ENLACE))
        elif renglon:
            quedan += seguidos if len(list(filter(None, seguidos))) < MENU else []
            quedan.append(renglon)
            seguidos = []
        else:
            (seguidos if seguidos else quedan).append("")
    return quedan[:-1]


def _letras(datos, cabeceras):
    """El texto, con la codificación que diga la página. La mayoría es UTF-8."""
    dicha = cabeceras.get_content_charset() or next(iter(re.findall(rb"<meta[^>]{0,200}charset=[\"']?([\w-]+)", datos[:4000], re.IGNORECASE)), b"utf-8")
    try:
        return datos.decode(dicha if isinstance(dicha, str) else dicha.decode(), "replace")
    except LookupError:
        return datos.decode("utf-8", "replace")


# --- Lo que usa el agente


def articulos(texto, nombres=(), idioma="es", cuantos=5, espera=ESPERA):
    """Lo que encuentra Wikipedia: ([(título, dirección, dónde coincide, si se llama así)], cómo se escribe, si parece un error).

    `nombres` son los que podría tener el artículo, y se miran aunque la búsqueda no los traiga.
    """
    escrito = {
        forma for uno in nombres or (texto,)  # «gta 6» es «GTA 6»
        for forma in (uno, uno.title(), " ".join(p.upper() if len(p) < 4 else p.capitalize() for p in uno.split()))
    }
    datos = urlencode({
        "action": "query", "format": "json", "formatversion": 2, "list": "search", "srsearch": texto, "srlimit": cuantos,
        "srinfo": "suggestion", "srprop": "snippet", "titles": "|".join(uno for uno in escrito if "|" not in uno), "redirects": 1,
        "prop": "pageprops", "ppprop": "disambiguation",  # «Bombilla» solo lleva a otras: no sirve para leer
    })
    sitio = f"https://{idioma}.wikipedia.org"
    _, cabeceras, cuerpo = _traer(f"{sitio}/w/api.php?{datos}", espera)
    try:
        respuesta = json.loads(_letras(cuerpo, cabeceras))["query"]
        iguales = [uno for uno in respuesta.get("pages", ()) if uno.get("pageid")]
        no_sirven = {uno["title"] for uno in iguales if uno.get("pageprops")}
        hallados = {uno["title"]: ("", True) for uno in iguales if uno["title"] not in no_sirven}
        for uno in respuesta["search"]:
            if uno["title"] not in no_sirven:
                hallados[uno["title"]] = unescape(re.sub("<[^>]+>", "", uno.get("snippet", ""))), uno["title"] in hallados
        return [
            (titulo, revisar(f"{sitio}/wiki/{quote(titulo.replace(' ', '_'), safe='()!,:')}"), coincide, exacto)
            for titulo, (coincide, exacto) in hallados.items()
        ], (respuesta.get("searchinfo") or {}).get("suggestion", "")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("Wikipedia contestó algo que no entiendo") from error


def bajar(direccion, espera=ESPERA):
    """Lo que hay en una dirección, tal como viene: el mapa de un sitio, sus titulares o los datos de un servicio."""
    _, cabeceras, cuerpo = _traer(revisar(direccion), espera)
    return _letras(cuerpo, cabeceras)


def texto_de(direccion, espera=ESPERA):
    """(título, texto, enlaces) de una página."""
    final, cabeceras, cuerpo = _traer(revisar(direccion), espera)
    tipo = cabeceras.get_content_type()
    if tipo not in ("text/html", "application/xhtml+xml", "text/plain"):
        raise ValueError(f"eso no es una página para leer, es {tipo}")
    texto, titulo, enlaces = _letras(cuerpo[:MAX_BYTES * 2], cabeceras), "", {}
    if tipo != "text/plain":
        pagina = _Pagina(final)
        pagina.feed(texto)
        pagina.close()
        texto, titulo, enlaces = pagina.texto(), " ".join(pagina.titulo.split()), pagina.enlaces
    if not texto.strip():
        raise ValueError("esa página no tiene texto: quizá solo funciona en un navegador")
    return titulo, texto, enlaces


def leer(direccion, dato=""):
    """El texto de una página. Si es larga, el comienzo y los párrafos que hablan de `dato`."""
    titulo, texto, enlaces = texto_de(direccion)
    partes = [titulo, _lo_que_importa(texto, dato)]
    if elegidos := _enlaces_utiles(enlaces, dato):
        partes.append("Enlaces de la página:\n" + "\n".join(f"- {nombre}: {lleva}" for lleva, nombre in elegidos))
    return "\n\n".join(filter(None, partes))


def claves(texto):
    """Las palabras que dicen algo, sin su final: «presidentes» y «presidente» son la misma."""
    return {palabra[:6] for palabra in re.findall(r"\w{4,}|\d+", normalizar(texto))}


def _lo_que_importa(texto, dato):
    if len(texto) <= MAX_LETRAS:
        return texto
    buscadas, parrafos = claves(dato), [parrafo for parrafo in re.split(r"\n+", texto) if parrafo.strip()]
    puntos = {i: len(buscadas & claves(parrafo)) for i, parrafo in enumerate(parrafos)}
    elegidos, libre = set(), MAX_LETRAS
    comienzo = [i for i in puntos if sum(len(p) + 1 for p in parrafos[: i + 1]) <= MAX_LETRAS // (3 if buscadas else 1)] or [0]
    for i in [*comienzo, *sorted((i for i in puntos if puntos[i]), key=lambda i: -puntos[i])]:
        largo = min(len(parrafos[i]), MAX_LETRAS // 3) + 7
        if i not in elegidos and largo <= libre:
            elegidos.add(i)
            libre -= largo
    trozos, antes = [], -1
    for i in sorted(elegidos):
        trozos.append("[…]\n" * (i > antes + 1) + _recortar(parrafos[i], MAX_LETRAS // 3))
        antes = i
    return "\n".join(trozos) + "\n[…]" * (antes < len(parrafos) - 1)


def _enlaces_utiles(enlaces, dato):
    """Los que hablan de lo que se busca. Sin saber qué se busca, ninguno: el menú de la página no ayuda."""
    buscadas = claves(dato)
    puntos = {lleva: len(buscadas & claves(f"{nombre} {unquote(lleva)}")) for lleva, nombre in enlaces.items()}
    mejores = sorted((lleva for lleva in enlaces if puntos[lleva]), key=lambda lleva: -puntos[lleva])
    return [(lleva, enlaces[lleva]) for lleva in mejores[:MAX_ENLACES]]


def _recortar(texto, largo):
    if len(texto) <= largo:
        return texto
    corte = texto.rfind(". ", largo // 2, largo)
    return texto[: corte + 1 if corte > 0 else largo] + " […]"


def direcciones(texto):
    """Las que aparecen en un texto, para saber cuáles se pueden abrir."""
    halladas = set()
    for hallada in DIRECCION.findall(texto):
        hallada = hallada.rstrip(".,;:!?]}")
        while hallada.endswith(")") and hallada.count(")") > hallada.count("("):  # «(https://…/Mercurio_(planeta))»
            hallada = hallada[:-1].rstrip(".,;:!?]}")
        with contextlib.suppress(ValueError):
            halladas.add(revisar(hallada))
    return halladas
