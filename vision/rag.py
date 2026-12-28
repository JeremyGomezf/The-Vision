"""RAG: busca en tus documentos los trozos más parecidos a la pregunta. El índice queda guardado en SQLite."""
import heapq
import math
import operator
import re
import sqlite3
from array import array
from pathlib import PurePosixPath

from . import config, conocimientos, lector, ollama
from .herramientas import DISPOSITIVOS
from .texto import contiene, normalizar

try:
    from math import sumprod
except ImportError:  # antes de Python 3.12

    def sumprod(a, b):
        return sum(map(operator.mul, a, b))


VERSION = 2  # súbela si cambia la forma de trocear: así se vuelve a leer todo
LOTE = 16  # trozos que se convierten en vectores cada vez
# Letras por trozo. Corto se encuentra mejor, pero se entiende menos: por eso se entrega con lo que va antes y después.
TAMANO = 450
MAX_TROZOS = 4
MAX_ENTERO = 12  # un documento de hasta estos trozos se da completo si la pregunta lo nombra
# Cuánto se tiene que parecer para que tenga que ver. Medido con EmbeddingGemma: así conversar no arrastra documentos.
MINIMO_PREGUNTA, MINIMO_ORDEN = 0.32, 0.36  # «borra notas.txt» se parece un poco a cualquier documento
MINIMO_ABIERTO = 0.26  # el último del que se habló: lo más probable es que sigan con ese
# Los que comparte el equipo tocan de todo: con lo mínimo de arriba, «¿qué me recomiendas para cenar?» traía recetas. Lo que
# de verdad estaba en ellos pasó de 0.43 en 25 de 26 preguntas.
MINIMO_CONSULTA = 0.42
# Una palabra que sale en pocos trozos dice más que el parecido: «¿qué es la fanesca?» solo llegaba a 0.33.
RARA, PREMIO = 12, 0.12
LISTA = "lista de documentos"
MAX_LISTA = 40  # nombres de documentos que ve el modelo
CORTES = ("\n\n", "\n", ". ", " ")  # de mejor a peor sitio para cortar
# Sin tildes. «Mis apuntes de redes»: habla de un documento, no solo del tema.
_DOCUMENTO = r"(?:document|archivo|apunte|pdf|docx|xlsx|excel|pptx|guia|presentacion|diapositiva|libro)"
DE_DOCUMENTOS = re.compile(rf"\b{_DOCUMENTO}")
# «Haz una presentación corta sobre», «necesito un Excel con», y al final «en Word»: lo que queda es de qué trata.
_FORMATO = r"(?:presentaci[oó]n(?:es)?|diapositivas|power ?point|excel|word|documento|archivo|hoja de c[aá]lculo|tabla)"
PIDE_CREAR = re.compile(
    r"\W*(?:(?:oye|por favor|me|puedes|podr[ií]as|quiero que|necesito que)\W+)*"
    r"(?:(?:ha[zcg]|crea|cree|prep[aá]r|arma|genera|elabora|redact|escr[ií]b|dise[nñ])\w*|necesito|quiero|dame)"
    rf" (?:un[ao]?s? )?(?:\w+ )??{_FORMATO}(?: (?:de|en) (?:\w+ )?(?:word|excel|power ?point|diapositivas))*"
    r"(?: (?:cort|breve|larg|sencill|complet)\w*)*(?: (?:sobre|acerca de|con|de|que))? ", re.IGNORECASE
)
AL_FINAL = re.compile(rf" (?:y gu[aá]rda\w+ )?en (?:una? )?(?:archivo de )?{_FORMATO}\W*$", re.IGNORECASE)
LOS_SUYOS = re.compile(rf"\b(?:el|la|l[oa]s|del|al|mis?|tus?|es[aeo]s?|est[aeo]s?) (?:\w+ )?{_DOCUMENTO}")


def trocear(texto, tamano=TAMANO):
    """Trozos de unas `tamano` letras que terminan, si se puede, donde acaba un párrafo o una frase.

    No se repite ni se pierde nada: juntos vuelven a ser el texto.
    """
    trozos, inicio = [], 0
    while len(texto) - inicio > tamano * 4 // 3:  # una sobra muy corta va con el último: sola no se entendería
        fin, mitad = inicio + tamano, inicio + tamano // 2
        fin = next((i + len(c) for c in CORTES if (i := texto.rfind(c, mitad, fin)) >= 0), fin)
        trozos.append(texto[inicio:fin])
        inicio = fin
    trozos.append(texto[inicio:])
    return [trozo for trozo in trozos if trozo.strip()]


def _vectores(textos, forma):
    """EmbeddingGemma acierta más si se le dice qué es una pregunta y qué es un documento."""
    if config.MODELOS["embeddings"].startswith("embeddinggemma"):
        textos = [forma + texto for texto in textos]
    return [_unitario(vector) for vector in ollama.embeddings(textos)]


def para_leer(nombre, trozo):
    """El nombre va con cada trozo: «eloy-alfaro» ya dice de quién habla un párrafo que solo pone «él»."""
    return f"{nombre} | text: {trozo.strip()}"


def _unitario(vector):
    """Si todos los vectores miden lo mismo, el producto dice por sí solo cuánto se parecen."""
    largo = math.sqrt(sumprod(vector, vector)) or 1.0
    return [x / largo for x in vector]


def agregar(nombre, datos):
    """Guarda un documento que eligió la persona y devuelve (con qué nombre quedó, cuántas páginas tiene).

    Nunca reemplaza otro. Si no se puede leer no lo guarda, y ValueError dice por qué.
    """
    nombre = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "-", nombre).strip(" .")
    ruta, numero = config.DOCUMENTOS / nombre, 1
    if ruta.suffix.lower() not in lector.EXTENSIONES or DISPOSITIVOS.fullmatch(nombre):
        raise ValueError("solo sé leer texto, Word, Excel, PowerPoint y PDF")
    while (estaba := ruta.exists()) and ruta.read_bytes() != datos:
        numero += 1
        ruta = ruta.with_name(f"{PurePosixPath(nombre).stem}-{numero}{ruta.suffix}")
    ruta.write_bytes(datos)
    try:
        return ruta.name, len(lector.paginas(ruta))
    except ValueError:
        if not estaba:
            ruta.unlink()
        raise


def documento_de(lugar):
    """«redes.pdf, página 3» sale de redes.pdf, y «ventas.xlsx, hoja Enero», de ventas.xlsx."""
    return re.sub(r", (?:página|diapositiva) \d+$|(?<=\.xls[xm]), hoja .*$", "", lugar, flags=re.IGNORECASE)


class Indice:
    """Los documentos ya leídos. Al ponerlo al día solo vuelve a leer los que cambiaron."""

    def __init__(self, ruta=None):
        self.db = sqlite3.connect(ruta or config.BASE_DATOS)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS documentos(nombre TEXT PRIMARY KEY, huella TEXT);"
            "CREATE TABLE IF NOT EXISTS trozos(id INTEGER PRIMARY KEY, documento TEXT, lugar TEXT, texto TEXT,"
            " vector BLOB);"
            "CREATE INDEX IF NOT EXISTS trozos_documento ON trozos(documento);"
        )

    # Poner al día

    def indexar(self, carpeta=None, avisar=print, solo=""):
        """Lee lo nuevo de la carpeta y olvida lo que ya no está. Devuelve cuántos trozos hay.

        Con `solo` se queda con los documentos cuyo nombre empieza así.
        """
        carpeta = carpeta or config.DOCUMENTOS
        archivos = {
            ruta.relative_to(carpeta).as_posix(): ruta
            for ruta in sorted(carpeta.rglob("*"))
            # Word crea un «~$apuntes.docx» mientras tiene abierto el documento
            if ruta.suffix.lower() in lector.EXTENSIONES and ruta != conocimientos.ARCHIVO and not ruta.name.startswith("~$") and ruta.is_file()
        }
        archivos = {nombre: ruta for nombre, ruta in archivos.items() if nombre.startswith(solo)}
        leidos = dict(self.db.execute("SELECT nombre, huella FROM documentos"))
        with self.db:
            for nombre in leidos.keys() - archivos.keys():
                self._quitar(nombre)
        for nombre, ruta in archivos.items():
            estado = ruta.stat()
            huella = f"{VERSION} {config.MODELOS['embeddings']} {estado.st_mtime_ns} {estado.st_size}"
            if leidos.get(nombre) != huella:
                self._leer(nombre, ruta, huella, avisar)
        return self.db.execute("SELECT count(*) FROM trozos").fetchone()[0]

    def _leer(self, nombre, ruta, huella, avisar):
        filas, vectores = [], []
        if not (compartido := nombre.startswith(conocimientos.CARPETA)):
            avisar(f"leyendo {nombre}")
        try:
            for lugar, texto in lector.paginas(ruta):
                filas += [(nombre, lugar, trozo) for trozo in trocear(texto)]
        except ValueError as error:  # queda anotado sin trozos: no se intenta otra vez hasta que cambie
            avisar(f"no pude leer {nombre}: {error}")
        except OSError as error:  # lo tiene abierto otro programa, por ejemplo: se intenta la próxima vez
            return avisar(f"no pude leer {nombre}: {error.strerror or error}")
        textos = [para_leer(nombre, trozo) for _, _, trozo in filas]
        if hechos := conocimientos.vectores(nombre, textos) if compartido else None:
            vectores = [_unitario(vector) for vector in hechos]
        else:
            if compartido:
                avisar(f"leyendo {nombre}")
            for i in range(0, len(textos), LOTE):
                vectores += _vectores(textos[i : i + LOTE], "title: ")
        with self.db:  # todo o nada: si lo detienen a la mitad, no queda un documento a medias
            self._quitar(nombre)
            self.db.executemany(
                "INSERT INTO trozos(documento, lugar, texto, vector) VALUES (?, ?, ?, ?)",
                [(*fila, array("f", vector).tobytes()) for fila, vector in zip(filas, vectores)],
            )
            self.db.execute("INSERT INTO documentos VALUES (?, ?)", (nombre, huella))

    def _quitar(self, nombre):
        self.db.execute("DELETE FROM trozos WHERE documento = ?", (nombre,))
        self.db.execute("DELETE FROM documentos WHERE nombre = ?", (nombre,))

    # Buscar

    def buscar(self, pregunta, abierto=None, k=MAX_TROZOS):
        """Lista de (de dónde sale, texto), primero lo del documento que más se parece.

        Si la pregunta nombra un documento solo busca en ese. `abierto` es el último del que se habló.
        """
        if not (nombres := self._nombres()):
            return []  # y así no se carga ese modelo para nada
        nombrado, pregunta = _nombrado(pregunta, nombres), de_que_trata(pregunta)
        compartidos = {}
        [objetivo] = _vectores([pregunta], "task: search result | query: ")
        puntos, suyos = {}, {}
        for i, documento, vector in self.db.execute(
            "SELECT id, documento, vector FROM trozos WHERE documento = coalesce(?, documento) ORDER BY id", (nombrado,)
        ):
            parecido = sumprod(objetivo, array("f", vector))
            if not nombrado and documento.startswith(conocimientos.CARPETA):
                compartidos[i] = parecido
                continue
            puntos[i] = parecido
            if documento == (nombrado or abierto):
                suyos[i] = puntos[i]
        if nombrado:
            if len(suyos) > MAX_ENTERO:  # el comienzo, que suele decir de qué trata, y lo más parecido
                suyos = [*list(suyos)[:2], *_mejores(suyos, k)]
            return self._textos(suyos)
        elegidos = _mejores(puntos, k, MINIMO_PREGUNTA if "?" in pregunta else MINIMO_ORDEN)
        if siguen := _mejores(suyos, k, MINIMO_ABIERTO):  # de los otros, solo lo que se parezca más
            elegidos = [i for i in elegidos if puntos[i] > suyos[siguen[0]]] + siguen
        if compartidos and max(compartidos.values()) < MINIMO_CONSULTA:
            for i in self._con_palabras_raras(pregunta) & compartidos.keys():
                compartidos[i] += PREMIO
        consulta = _mejores(compartidos, k, MINIMO_CONSULTA)
        if consulta and elegidos and puntos[elegidos[0]] >= compartidos[consulta[0]]:
            consulta = []  # lo suyo dice más
        elif consulta and not siguen:
            elegidos = []
        # Sin lo de alrededor aciertan igual, y se leen en menos de la mitad del tiempo: sin tarjeta gráfica son 3 segundos.
        encontrados = self._textos(elegidos) + self._textos(consulta, alrededor=0)
        if DE_DOCUMENTOS.search(normalizar(pregunta)) and not contiene(pregunta, "carpeta de trabajo"):
            suyos = [nombre for nombre in nombres if not nombre.startswith(conocimientos.CARPETA)]
            encontrados.append((LISTA, "\n".join(suyos[:MAX_LISTA]) or "(ninguno todavía)"))
        return encontrados

    def _con_palabras_raras(self, pregunta):
        """Los trozos compartidos que traen alguna palabra de la pregunta que casi no aparece en los demás."""
        hallados = set()
        for palabra in set(re.findall(r"[^\W\d_]{5,}", pregunta)):
            suyos = self.db.execute(
                "SELECT id FROM trozos WHERE documento LIKE ? AND texto LIKE ? LIMIT ?", (f"{conocimientos.CARPETA}%", f"%{palabra}%", RARA + 1)
            ).fetchall()
            hallados |= {i for i, in suyos} if len(suyos) <= RARA else set()
        return hallados

    def _textos(self, elegidos, alrededor=1):
        """Cada trozo con lo que va justo antes y después en su página. Los que quedan seguidos se juntan."""
        filas = {i: resto for i, *resto in self.db.execute(
            "SELECT DISTINCT t.id, t.documento, t.lugar, t.texto FROM trozos e JOIN trozos t"
            f" ON t.id BETWEEN e.id - {alrededor} AND e.id + {alrededor} AND t.documento = e.documento AND t.lugar = e.lugar"
            f" WHERE e.id IN ({','.join('?' * len(elegidos))}) ORDER BY t.id", [*elegidos]
        )}
        juntos = []
        for i, (documento, lugar, texto) in filas.items():
            if juntos and filas.get(i - 1, [])[:2] == [documento, lugar]:
                juntos[-1][2] += texto
            else:
                juntos.append([documento, lugar, texto])
        orden = list(dict.fromkeys(filas[i][0] for i in elegidos))
        juntos.sort(key=lambda junto: orden.index(junto[0]))
        return [(f"{documento}, {lugar}" if lugar else documento, texto.strip()) for documento, lugar, texto in juntos]

    def nombrado(self, pregunta):
        """El documento del que habla la persona, o None."""
        return _nombrado(pregunta, self._nombres())

    def suyos(self):
        """Los documentos que dio la persona, sin los conocimientos que ya venían."""
        return [nombre for nombre in self._nombres() if not nombre.startswith("conocimientos/")]

    def _nombres(self):
        return [nombre for nombre, in self.db.execute("SELECT DISTINCT documento FROM trozos ORDER BY documento")]

    def cerrar(self):
        self.db.close()


def de_que_trata(pregunta):
    """«Haz una presentación sobre el agua» es «el agua»: habla de una nueva, no de las que ya tiene."""
    if LOS_SUYOS.search(normalizar(pregunta)):
        return pregunta
    return AL_FINAL.sub("", PIDE_CREAR.sub("", pregunta, count=1)).strip() or pregunta


def _mejores(puntos, k, minimo=-1.0):
    """Los `k` que más se parecen, de mayor a menor. Ninguno, si ni el primero llega a `minimo`."""
    mejores = heapq.nlargest(k, puntos, puntos.get)
    return mejores if mejores and puntos[mejores[0]] >= minimo else []


def _nombrado(pregunta, nombres):
    """El documento del que habla la persona: «redes.pdf», «la guía de redes». None si no está claro cuál es."""
    for nombre in nombres:
        if contiene(pregunta, PurePosixPath(nombre).name):
            return nombre
    pregunta = normalizar(pregunta)
    if not DE_DOCUMENTOS.search(pregunta):
        return None
    palabras, coinciden = set(re.findall(r"[a-z]{4,}", pregunta)), {}
    for nombre in nombres:
        suyas = re.findall(r"[a-z]{4,}", normalizar(PurePosixPath(nombre).stem))
        coinciden[nombre] = len({p for p in suyas if p in palabras and not DE_DOCUMENTOS.match(p)})
    mejor = max(coinciden, key=coinciden.get, default=None)
    return mejor if mejor and coinciden[mejor] and list(coinciden.values()).count(coinciden[mejor]) == 1 else None
