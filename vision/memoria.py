"""Historial y notas guardados en SQLite, para que recuerde entre sesiones."""
import sqlite3

from . import config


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
