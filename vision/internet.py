"""Lo único de The Vision que sale a internet: buscar en Wikipedia y leer una página, siempre con permiso.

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
import time
from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

from .texto import normalizar

WIKIPEDIA = "https://es.wikipedia.org"
# Sin nombres ni correos: no dice quién eres.
CABECERAS = {"User-Agent": "asistente-local/1.0", "Accept-Encoding": "identity", "Accept-Language": "es"}
ESPERA = 15  # segundos en total por página
MAX_BYTES = 3_000_000
MAX_LETRAS = 6000  # lo mismo que al leer un archivo, para no llenar el contexto del modelo
MAX_SALTOS = 3
MAX_ENLACES = 12
# La segunda línea es para el modelo. Sin internet hace lo mismo, con lo que ya tiene en la PC.
SIN_CONEXION = (
    "no hay internet, o esa página no existe\nContesta con lo que ya sabes y con los documentos que tengas, y di que no pudiste buscarlo."
)
DIRECCION = re.compile(r"https://[^\s<>\"'«»]+", re.IGNORECASE)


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


@lru_cache
def _certificados():
    """Leer los de Windows tarda un segundo: se hace una sola vez."""
    return ssl.create_default_context()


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


def _pedir(direccion):
    """Devuelve (código, cabeceras, contenido)."""
    partes, limite = urlsplit(direccion), time.monotonic() + ESPERA
    conexion = _Conexion(partes.hostname, timeout=ESPERA, context=_certificados())
    try:
        conexion.request("GET", direccion.partition(partes.hostname)[2], headers=CABECERAS)
        respuesta, datos = conexion.getresponse(), b""
        while pedazo := respuesta.read1(65536):
            datos += pedazo
            if len(datos) > MAX_BYTES:
                raise ValueError("esa página pesa demasiado")
            if time.monotonic() > limite:
                raise ValueError("esa página tarda demasiado")
        return respuesta.status, respuesta.headers, datos
    except ssl.SSLError as error:
        raise ValueError("esa página no es segura: su certificado no vale") from error
    except TimeoutError as error:
        raise ValueError("esa página tarda demasiado") from error
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f"no pude abrir esa página: {error or type(error).__name__}") from error
    finally:
        conexion.close()


def _traer(direccion):
    """Devuelve (dirección donde terminó, cabeceras, contenido). Si lleva a otro sitio no lo sigue: eso es otro permiso."""
    for _ in range(MAX_SALTOS):
        codigo, cabeceras, datos = _pedir(direccion)
        if codigo in (301, 302, 303, 307, 308) and (nueva := cabeceras.get("Location")):
            nueva = revisar(urljoin(direccion, nueva))
            if _sitio(nueva) != _sitio(direccion):
                raise ValueError(f"esa página lleva a otra: {nueva}")
            direccion = nueva
        elif codigo == 429:
            raise ValueError("esa página pide que espere un poco antes de volver a entrar")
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
# De Wikipedia: los números de las notas, «editar», y los cuadros de enlaces del final.
_ADORNO = {"reference", "mw-editsection", "navbox", "metadata", "noprint", "mw-references-wrap", "references", "toc", "sidebar"}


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

    def handle_starttag(self, etiqueta, atributos):
        datos = {clave: valor or "" for clave, valor in atributos}
        if etiqueta == "title" and not self.titulo:
            self._en_titulo = True
        if etiqueta == "br":
            self._poner("\n")
        if etiqueta in _SIN_CIERRE:
            return
        esconde = (
            etiqueta in _NO_SE_LEE or "hidden" in datos or datos.get("aria-hidden") == "true" or datos.get("role") == "navigation" or bool(_ADORNO & set(datos.get("class", "").split()))
            or bool(_ESCONDIDO.search(re.sub(r"\s", "", datos.get("style", "").lower())))
        )
        if etiqueta in ("p", "li", "tr", "td", "th", "dt", "dd", "option"):  # muchas páginas no los cierran
            self._cerrar_anterior(etiqueta)
        self._abiertas.append([etiqueta, esconde])
        if etiqueta in _RENGLON:
            self._poner("\n")
        if re.fullmatch(r"h[1-6]", etiqueta):
            self._poner(f"\n{'#' * int(etiqueta[1])} ")
        elif etiqueta == "li":
            self._puntos.append([0, 0])
            self._poner("- ")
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
            self._poner(_SOLO_ENLACE * (letras == enlazadas))
        while self._abiertas.pop()[0] != etiqueta:  # lo que se quedó abierto dentro
            pass
        if etiqueta in _RENGLON:
            self._poner("\n")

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
        renglones = _sin_menus([re.sub(r"[ \t]+", " ", renglon).strip(" |¶").replace(" | | ", " | ") for renglon in partes[i].split("\n")])
        partes[i] = _SEGUIDOS.sub(lambda renglon: f"{renglon[1] or renglon[2]}\n", "\n".join("" if re.fullmatch(r"-|#+", renglon) else renglon for renglon in renglones))
    return re.sub(r"\n{3,}", "\n\n", "".join(partes)).strip()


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


def buscar(texto):
    """Los tres artículos que mejor coinciden, con el comienzo de cada uno: casi siempre basta para contestar."""
    if not (texto := " ".join(texto.split())[:200]):
        raise ValueError("falta decir qué hay que buscar")
    datos = urlencode({
        "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": texto, "gsrlimit": 3,
        "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exlimit": 3, "inprop": "url",
    })
    _, _, cuerpo = _traer(f"{WIKIPEDIA}/w/api.php?{datos}")
    try:
        hallados = sorted(json.loads(cuerpo).get("query", {}).get("pages", []), key=lambda pagina: pagina["index"])
        articulos = [(pagina["title"], revisar(pagina["fullurl"]), pagina.get("extract", "").strip()) for pagina in hallados]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("Wikipedia contestó algo que no entiendo") from error
    if not articulos:
        return f"Wikipedia no tiene nada sobre «{texto}»"
    cabe = MAX_LETRAS // len(articulos)
    return "\n\n".join(f"{titulo}\n{direccion}\n{_recortar(comienzo, cabe) or '(sin resumen)'}" for titulo, direccion, comienzo in articulos)


def leer(direccion, dato=""):
    """El texto de una página. Si es larga, el comienzo y los párrafos que hablan de `dato`."""
    direccion = revisar(direccion)
    final, cabeceras, cuerpo = _traer(direccion)
    tipo = cabeceras.get_content_type()
    if tipo not in ("text/html", "application/xhtml+xml", "text/plain"):
        raise ValueError(f"eso no es una página para leer, es {tipo}")
    texto, titulo, enlaces = _letras(cuerpo, cabeceras), "", {}
    if tipo != "text/plain":
        pagina = _Pagina(final)
        pagina.feed(texto)
        pagina.close()
        texto, titulo, enlaces = pagina.texto(), " ".join(pagina.titulo.split()), pagina.enlaces
    if not texto.strip():
        raise ValueError("esa página no tiene texto: quizá solo funciona en un navegador")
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
