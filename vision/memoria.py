"""Historial y notas guardados en SQLite, para que recuerde entre sesiones."""
import re
import sqlite3
from collections import Counter

from . import config
from .texto import palabras

# Lo que no se entiende sin lo anterior («ábrelo», «eso no») o no pide nada («hola», «gracias»): no sirve de atajo.
SUELTO = re.compile(
    r"\w*(?:[ae]|az|on)l[oa]s?\b.*|.*\b(?:es[aeo]|est[aeo]|es[ao]s|est[ao]s|anterior|mism[ao]|ahi|aqui|otra vez|tambien)\b.*"
    r"|(?:hola|ok|okey|si|no|ya|listo|sigue|gracias|genial|bien|chao|adios|buen[ao]s?)\b.{0,12}"
)


class Memoria:
    def __init__(self, ruta=None):
        self.db = sqlite3.connect(ruta or config.BASE_DATOS)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS mensajes(id INTEGER PRIMARY KEY, rol TEXT, texto TEXT);"
            "CREATE TABLE IF NOT EXISTS notas(id INTEGER PRIMARY KEY, texto TEXT);"
        )

    def guardar(self, rol, texto):
        with self.db:
            self.db.execute("INSERT INTO mensajes(rol, texto) VALUES (?, ?)", (rol, texto))

    def recientes(self, turnos=None):
        limite = 2 * (turnos or config.TURNOS_EN_MEMORIA)
        filas = self.db.execute(
            "SELECT rol, texto FROM mensajes ORDER BY id DESC LIMIT ?", (limite,)
        ).fetchall()
        return [{"role": rol, "content": texto} for rol, texto in reversed(filas)]

    def repetidos(self, cuantos=3):
        """Lo que la persona pide una y otra vez, para tenerlo a un toque. Lo reciente cuenta más."""
        filas = self.db.execute("SELECT texto FROM mensajes WHERE rol = 'user' ORDER BY id DESC LIMIT 300")
        puntos, veces, escrito = Counter(), Counter(), {}
        for hace, (texto,) in enumerate(filas):
            dicho = palabras(texto)
            if not dicho or len(texto) > 45 or texto.startswith(("/", "[")) or SUELTO.fullmatch(dicho):
                continue
            puntos[dicho] += 0.99**hace
            veces[dicho] += 1
            escrito.setdefault(dicho, texto.strip())  # como lo escribió la última vez
        return [escrito[dicho] for dicho, _ in puntos.most_common() if veces[dicho] > 1][:cuantos]

    def anotar(self, texto):
        with self.db:
            self.db.execute("INSERT INTO notas(texto) VALUES (?)", (texto,))

    def notas(self):
        return [fila[0] for fila in self.db.execute("SELECT texto FROM notas ORDER BY id")]

    def olvidar(self):
        with self.db:
            self.db.execute("DELETE FROM mensajes")
            self.db.execute("DELETE FROM notas")

    def cerrar(self):
        self.db.close()
