"""El rastreador: recorre los sitios de `sitios.txt` y anota qué páginas tienen, para que el buscador sepa dónde leer.

Trabaja como el de los buscadores grandes, en chiquito. De cada sitio lee su `robots.txt` y le hace caso; después sigue los
mapas que el propio sitio publica para que lo encuentren. No baja las páginas: la dirección casi siempre dice de qué tratan
(«/recetas/bolon-de-verde») y se leen solo cuando una pregunta las necesita. Va de uno en uno por sitio y con pausas.

Corre aparte, con la prioridad más baja, y cada vez llega un poco más atrás: `python -m vision.rastreador`.
"""
import contextlib
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

from . import config, internet
from .catalogo import MAX_PAGINAS, Catalogo
from .ejecucion import SIN_VENTANA

SITIOS = Path(__file__).with_name("sitios.txt")
A_LA_VEZ = 8  # sitios. A cada uno, un pedido a la vez
PAUSA = 0.4  # segundos entre dos pedidos al mismo sitio, si su robots.txt no pide más
MAX_PAUSA = 10
MAX_MAPAS = 12  # por sitio cada vez, y…
MAX_NUEVAS = 12_000  # …páginas. La próxima sigue más atrás: así de todos hay algo pronto, y no de uno solo todo
DURA = 240  # segundos: lo que no alcance queda para la próxima
CADA = 12  # horas entre una vuelta y la siguiente
NUESTRO = "asistente-local"  # cómo se presenta: ver `internet.CABECERAS`
# Páginas que solo juntan otras, o que son para verlas y no para leerlas.
SIN_TEXTO = re.compile(
    r"/(?:tags?|temas?|topics?|etiquetas?|categor(?:y|ias?)|taxonomy|autor(?:es)?|author|users?|videos?|fotos?|galerias?|fotogalerias?|podcasts?|programacion"
    r"|page|buscar|search|login|shorts)(?:/|$)|\.(?:jpe?g|png|gif|webp|pdf|mp4)$"
)


def sitios():
    """[(sitio, tema, dirección de sus titulares, qué páginas sirven)] de `sitios.txt`."""
    renglones = (renglon.split() for renglon in SITIOS.read_text(encoding="utf-8").splitlines() if not renglon.startswith("#"))
    return [
        (sitio, tema, next((d for d in detalles if d.startswith("https://")), ""), next((d for d in detalles if d.startswith("^")), ""))
        for sitio, tema, *detalles in filter(None, renglones)
    ]


class Reglas:
    """Lo que un sitio deja mirar a los programas, según su `robots.txt`: RFC 9309."""

    def __init__(self, texto):
        self.mapas, self.pausa, grupos = [], PAUSA, {}
        nombres, eran_nombres = [], False
        for renglon in texto.splitlines():
            clave, _, valor = renglon.partition("#")[0].partition(":")
            clave, valor = clave.strip().lower(), valor.strip()
            if clave == "sitemap":
                self.mapas.append(valor)
            elif clave == "user-agent":
                nombres = [*nombres, valor.lower()] if eran_nombres else [valor.lower()]
            elif clave in ("allow", "disallow", "crawl-delay"):
                for nombre in nombres:
                    grupos.setdefault(nombre, []).append((clave, valor))
            eran_nombres = clave == "user-agent" or eran_nombres and not clave
        self._reglas, prohibe = [], []
        for clave, valor in grupos.get(NUESTRO, grupos.get("*", [])):
            if clave == "crawl-delay":
                with contextlib.suppress(ValueError):
                    self.pausa = min(max(float(valor), PAUSA), MAX_PAUSA)
            elif valor:  # «Disallow:» vacío es que se puede todo
                patron = ".*".join(map(re.escape, valor.removesuffix("$").split("*"))) + "$" * valor.endswith("$")
                self._reglas.append((len(valor), clave == "allow", re.compile(patron)))
                prohibe += [patron] * (clave == "disallow")
        self._prohibe = re.compile("|".join(prohibe) or r"(?!)")  # casi todas pasan: con esta sola se sabe

    def permite(self, direccion):
        """Gana la regla más larga y, si empatan, la que deja."""
        partes = urlsplit(direccion)
        ruta = (partes.path or "/") + f"?{partes.query}" * bool(partes.query)
        if not self._prohibe.match(ruta):
            return True
        return max(((largo, deja) for largo, deja, patron in self._reglas if patron.match(ruta)), default=(0, True))[1]


def _dato(bloque, etiqueta):
    hallado = re.search(rf"<{etiqueta}\b[^>]*>(.*?)</{etiqueta}>", bloque, re.DOTALL)
    texto = re.sub(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", r"\1", hallado[1], flags=re.DOTALL) if hallado else ""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", unescape(texto))).split())


def _fecha(texto):
    """«Sun, 27 Dec 2026 21:46:06 +0000» o «2026-12-27T21:46:06Z», en la hora de esta PC: «2026-12-27 16:46»."""
    with contextlib.suppress(ValueError, TypeError, OverflowError, OSError):
        cuando = datetime.fromisoformat(texto.replace("Z", "+00:00")) if re.match(r"\d{4}-", texto) else parsedate_to_datetime(texto)
        if len(texto) <= 10:
            return texto
        return f"{cuando.astimezone():%Y-%m-%d %H:%M}"
    return texto[:10] if re.match(r"\d{4}-\d\d-\d\d", texto) else ""


# La dirección y, si lo dice, qué día cambió.
_COMUN = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*(https://[^\s<\]]+)[^<]*(?:\]\]>)?\s*</loc>(?:(?!</url>|</sitemap>|<loc>).)*?(?:<lastmod>\s*([\d-]{10})|(?=</url>|</sitemap>))", re.DOTALL)


def leer_mapa(xml):
    """([(otro mapa, fecha)], [(dirección, fecha, título, resumen)]). Sirve para un sitemap, el de noticias y un RSS."""
    if "<news:" not in xml and "<item" not in xml:  # uno común puede traer 50.000: de una sola pasada
        hallados = [(unescape(direccion), fecha) for direccion, fecha in _COMUN.findall(xml)]
        return (hallados, []) if "<sitemapindex" in xml[:3000] else ([], [(direccion, fecha, "", "") for direccion, fecha in hallados])
    paginas = []
    for _, bloque in re.findall(r"<(url|item)\b[^>]*>(.*?)</\1>", xml, re.DOTALL):
        if (direccion := _dato(bloque, "loc") or _dato(bloque, "link")).startswith("https://"):
            fecha = _fecha(_dato(bloque, "news:publication_date") or _dato(bloque, "pubDate") or _dato(bloque, "lastmod"))
            paginas.append((direccion, fecha, _dato(bloque, "news:title") or _dato(bloque, "title"), _dato(bloque, "description")[:300]))
    return [], paginas


def _dominio(direccion):
    return ".".join((urlsplit(direccion).hostname or "").split(".")[-2:])


def sirve(direccion, titulo, encaja):
    """Si la dirección dice de qué trata: «/mundo/articles/cx2l8y1ee0po» no, salvo que venga con su título."""
    ruta = urlsplit(direccion).path
    final = ruta.rstrip("/").rpartition("/")[2]
    if SIN_TEXTO.search(ruta) or not encaja.search(ruta):
        return False
    return bool(titulo or re.search(r"[a-z]{3}", final) and not re.fullmatch(r"(?=.*\d)[a-z\d]+", final))


def _recorrer(sitio, titulares, encaja, vistos, avanza, hasta):
    """Un sitio, mapa por mapa y con sus pausas. Lo que encuentra lo va dejando con `avanza`."""
    try:
        texto = internet.bajar(f"https://{sitio}/robots.txt")
    except ValueError as error:
        if "contestó 4" not in str(error):  # si no contesta, no se sabe qué permite: se deja para otro día
            return
        texto = ""
    reglas = Reglas(texto)
    if not reglas.permite(f"https://{sitio}/"):
        return
    avanza(sitio, reglas=texto)
    por_ver = [(mapa, "") for mapa in reglas.mapas or [f"https://{sitio}/sitemap.xml"]]
    if titulares:
        por_ver.insert(0, (titulares, ""))
    encaja, leidos, nuevas = re.compile(encaja), 0, 0
    while por_ver and leidos < MAX_MAPAS and nuevas < MAX_NUEVAS and time.monotonic() < hasta:
        mapa, fecha = por_ver.pop(0)
        if fecha and vistos.get(mapa) == fecha or re.search(r"image|video", mapa) or not reglas.permite(mapa):
            continue
        time.sleep(reglas.pausa)
        leidos += 1
        try:
            mapas, paginas = leer_mapa(internet.bajar(mapa))
        except ValueError:
            continue
        por_ver += sorted(mapas, key=lambda otro: otro[1], reverse=True)  # primero lo más nuevo
        utiles = [
            pagina for pagina in paginas
            if sirve(pagina[0], pagina[2], encaja) and _dominio(pagina[0]) == _dominio(f"https://{sitio}") and reglas.permite(pagina[0])
        ]
        nuevas += len(utiles)
        avanza(sitio, mapa=mapa, fecha=fecha, paginas=utiles)


def recorrer(catalogo, avisar=print, dura=DURA):
    """Una vuelta por todos los sitios. Devuelve cuántas páginas hay anotadas."""
    hallado, faltan = queue.Queue(maxsize=A_LA_VEZ), queue.SimpleQueue()
    temas = {}
    # Primero los que nunca vio o hace más que no visita.
    visitas = dict(catalogo.db.execute("SELECT sitio, visto FROM sitios"))
    for sitio, tema, *detalles in sorted(sitios(), key=lambda uno: visitas.get(uno[0]) or 0):
        temas[sitio] = tema
        faltan.put((sitio, *detalles))
    vistos, hasta = dict(catalogo.db.execute("SELECT direccion, fecha FROM mapas")), time.monotonic() + dura

    def trabajar():
        while time.monotonic() < hasta:
            try:
                sitio, titulares, encaja = faltan.get_nowait()
            except queue.Empty:
                break
            with contextlib.suppress(Exception):  # un sitio raro no detiene a los demás
                _recorrer(sitio, titulares, encaja, vistos, lambda *a, **b: hallado.put((a, b)), hasta)
        hallado.put(None)

    for _ in range(A_LA_VEZ):
        threading.Thread(target=trabajar, daemon=True).start()
    terminaron, hay = 0, catalogo.cuantas()
    while terminaron < A_LA_VEZ:
        if (nuevo := hallado.get()) is None:
            terminaron += 1
            continue
        (sitio,), datos = nuevo
        if "reglas" in datos:
            with catalogo.db as db:
                db.execute("INSERT OR REPLACE INTO sitios VALUES (?,?,?)", (sitio, datos["reglas"], time.time()))
        elif hay < MAX_PAGINAS:
            catalogo.anotar(sitio, temas[sitio], datos["paginas"])
            hay += len(datos["paginas"])
            if datos["fecha"]:
                with catalogo.db as db:
                    db.execute("INSERT OR REPLACE INTO mapas VALUES (?,?)", (datos["mapa"], datos["fecha"]))
            avisar(f"{sitio}: {len(datos['paginas'])} páginas")
    return catalogo.cuantas()


def hace_falta(catalogo):
    """Si pasó suficiente desde la última vuelta."""
    ultima = catalogo.db.execute("SELECT max(visto) FROM sitios").fetchone()[0]
    return not ultima or time.time() - ultima > CADA * 3600


def falta():
    """Si nunca dio una vuelta."""
    return not config.BUSCADOR.exists()


def al_dia():
    """Si ya toca otra vuelta, la empieza aparte. La primera es la que más importa: sin ella solo queda Wikipedia."""
    if not config.INTERNET:
        return
    with contextlib.suppress(sqlite3.Error, OSError):
        catalogo = Catalogo()
        toca = hace_falta(catalogo)
        catalogo.cerrar()
        if toca:
            en_segundo_plano()


def en_segundo_plano():
    """Lo deja corriendo aparte, sin estorbar. Devuelve el proceso."""
    opciones = {"creationflags": SIN_VENTANA | subprocess.IDLE_PRIORITY_CLASS} if sys.platform == "win32" else {}
    return subprocess.Popen(
        [sys.executable, "-m", "vision.rastreador"], cwd=config.RAIZ, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, **opciones,
    )


def main():
    catalogo = Catalogo()
    empezo = time.monotonic()
    hay = recorrer(catalogo)
    print(f"El buscador conoce {hay} páginas. Tardó {time.monotonic() - empezo:.0f} segundos.")
    catalogo.cerrar()


if __name__ == "__main__":
    main()
