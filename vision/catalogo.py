"""El índice del buscador: qué páginas hay, de qué tratan y qué decían las que ya leyó. Vive en `buscador.db`, en esta PC.

Es un índice invertido, como el de los buscadores grandes: de cada palabra sabe en qué páginas está. Lo lleva FTS5, que
viene con SQLite y ordena con BM25: vale más una palabra que sale en pocas páginas que una que está en todas.
"""
import json
import math
import re
import sqlite3
import time
from hashlib import blake2b
from urllib.parse import unquote

from . import config
from .texto import raices

MAX_PAGINAS = 600_000  # unos 100 MB; con las primeras 80.000 ocupaba 14
MAX_LEIDAS = 1500  # páginas enteras que se guardan, por si vuelven a hacer falta o no hay internet


def _fila(direccion):
    """El mismo número siempre para la misma dirección: así no se anota dos veces."""
    return int.from_bytes(blake2b(direccion.encode(), digest_size=8).digest(), "big") >> 1


class Catalogo:
    def __init__(self, ruta=None):
        self.db = sqlite3.connect(ruta or config.BUSCADOR, timeout=20)
        # Con WAL se puede buscar mientras el rastreador, que es otro proceso, está anotando.
        self.db.executescript(
            "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;"
            "CREATE VIRTUAL TABLE IF NOT EXISTS paginas USING fts5(raices, direccion UNINDEXED, titulo UNINDEXED,"
            " resumen UNINDEXED, fecha UNINDEXED, sitio UNINDEXED, tokenize='ascii');"
            "CREATE VIRTUAL TABLE IF NOT EXISTS palabras USING fts5vocab(paginas, 'row');"
            "CREATE TABLE IF NOT EXISTS sitios(sitio TEXT PRIMARY KEY, reglas TEXT, visto REAL);"
            "CREATE TABLE IF NOT EXISTS mapas(direccion TEXT PRIMARY KEY, fecha TEXT);"
            "CREATE TABLE IF NOT EXISTS leidas(direccion TEXT PRIMARY KEY, titulo TEXT, texto TEXT, cuando REAL);"
            "CREATE TABLE IF NOT EXISTS pedidas(texto TEXT PRIMARY KEY, hallado TEXT, cuando REAL);"
        )

    def cerrar(self):
        self.db.close()

    # Lo que anota el rastreador

    def anotar(self, sitio, tema, paginas):
        """`paginas`: [(dirección, fecha, título, resumen)]. Sin título, de qué trata se saca de la dirección."""
        con_titulo, sin_titulo = [], []
        for direccion, fecha, titulo, resumen in paginas:
            dice = " ".join(raices(f"{palabras_de(direccion)} {titulo} {resumen} {tema}"))
            (con_titulo if titulo else sin_titulo).append((_fila(direccion), dice, direccion, titulo, resumen, fecha, sitio))
        with self.db as db:
            # La que trae título reemplaza a la que ya estaba; la que no, solo entra si es nueva. No sirve «INSERT OR IGNORE»: con un
            # índice FTS5, el SQLite que trae Python 3.10 en Windows contesta con un error.
            db.executemany("DELETE FROM paginas WHERE rowid = ?", [fila[:1] for fila in con_titulo])
            db.executemany(
                "INSERT INTO paginas(rowid, raices, direccion, titulo, resumen, fecha, sitio) SELECT ?,?,?,?,?,?,?"
                " WHERE NOT EXISTS (SELECT 1 FROM paginas_docsize WHERE id = ?)", [(*fila, fila[0]) for fila in con_titulo + sin_titulo],
            )

    def quitar(self, direccion):
        """Ya no existe."""
        with self.db as db:
            db.execute("DELETE FROM paginas WHERE rowid = ?", (_fila(direccion),))

    def cuantas(self):
        return self.db.execute("SELECT count(*) FROM paginas_docsize").fetchone()[0]

    # Lo que pregunta el buscador

    def buscar(self, buscadas, cuantas=40, desde="", sitios=()):
        """Las páginas que mejor coinciden: [(dirección, título, resumen, fecha, sitio, raíces)]. Con `desde`, las más nuevas."""
        condicion, datos = "", []
        if buscadas:
            condicion, datos = " AND paginas MATCH ?", [" OR ".join(f'"{raiz}"' for raiz in buscadas)]
        if desde:
            condicion += " AND fecha >= ?"
            datos.append(desde)
        if sitios:
            condicion += f" AND sitio IN ({','.join('?' * len(sitios))})"
            datos += sitios
        orden = "rank" if buscadas and not desde else "fecha DESC"
        pedido = f"SELECT direccion, titulo, resumen, fecha, sitio, raices FROM paginas WHERE 1{condicion} ORDER BY {orden} LIMIT ?"
        return self.db.execute(pedido, (*datos, cuantas)).fetchall()

    def rareza(self, buscadas):
        """Cuánto dice cada palabra: «ecuador» está en miles de páginas, y «encebollado», en pocas."""
        total, buscadas = self.cuantas(), list(dict.fromkeys(buscadas))
        halladas = dict(self.db.execute(f"SELECT term, doc FROM palabras WHERE term IN ({','.join('?' * len(buscadas))})", buscadas))
        return {raiz: math.log(1 + (total + 1000) / (halladas.get(raiz, 0) + 1)) for raiz in buscadas}

    # Las que ya leyó

    def leida(self, direccion, horas):
        """(título, texto) si la leyó hace menos de tantas horas."""
        return self.db.execute(
            "SELECT titulo, texto FROM leidas WHERE direccion = ? AND cuando > ?", (direccion, time.time() - horas * 3600)
        ).fetchone()

    def guardar_leida(self, direccion, titulo, texto):
        with self.db as db:
            db.execute("INSERT OR REPLACE INTO leidas VALUES (?,?,?,?)", (direccion, titulo, texto, time.time()))
            db.execute("DELETE FROM leidas WHERE direccion NOT IN (SELECT direccion FROM leidas ORDER BY cuando DESC LIMIT ?)", (MAX_LEIDAS,))

    def pedida(self, texto, dias=7):
        """Lo que Wikipedia contestó a esa búsqueda, si se le preguntó hace poco: así no se le pide dos veces."""
        hay = self.db.execute("SELECT hallado FROM pedidas WHERE texto = ? AND cuando > ?", (texto.lower(), time.time() - dias * 86400)).fetchone()
        return hay and json.loads(hay[0])

    def guardar_pedida(self, texto, hallado):
        with self.db as db:
            db.execute("INSERT OR REPLACE INTO pedidas VALUES (?,?,?)", (texto.lower(), json.dumps(hallado, ensure_ascii=False), time.time()))
            db.execute("DELETE FROM pedidas WHERE cuando < ?", (time.time() - 30 * 86400,))

    def ya_leidas(self):
        """[(dirección, título, texto)] de todas: lo que puede consultar sin internet."""
        return self.db.execute("SELECT direccion, titulo, texto FROM leidas ORDER BY cuando DESC").fetchall()

    def olvidar(self):
        """Qué buscó y qué leyó dice qué le preguntaron. El índice de los sitios no dice nada de nadie y se queda."""
        with self.db as db:
            db.execute("DELETE FROM leidas")
            db.execute("DELETE FROM pedidas")


def palabras_de(direccion):
    """«…/recetas/bolon-de-verde.html» dice «recetas bolon de verde»."""
    ruta = re.sub(r"^https?://[^/]+|[?#].*$", "", direccion)
    return re.sub(r"[/_+.-]+", " ", re.sub(r"\.\w{2,5}/?$", "", unquote(ruta)))
