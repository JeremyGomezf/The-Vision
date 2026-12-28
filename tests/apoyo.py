"""Lo que comparten las pruebas."""
import atexit
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vision import agente, config, internet


config.MI_IDENTIDAD = Path("no-existe.md")  # que las pruebas den lo mismo en todas las PC
config.MI_VOZ = Path("no-existe")  # tampoco con la voz de quien las corre
config.INTERNET = False  # las que buscan lo encienden, con páginas de mentira…
config.BUSCADOR = Path(tempfile.gettempdir()) / f"vision-pruebas-{os.getpid()}.db"  # …y sin tocar el índice de nadie
atexit.register(lambda: [ruta.unlink(missing_ok=True) for ruta in config.BUSCADOR.parent.glob(f"{config.BUSCADOR.name}*")])


def si(*_):
    return True


def no(*_):
    return False


def sin_apertura(mensajes):
    """Quita lo que va siempre al comienzo: que el agente ya miró la carpeta o, sin herramientas, el primer saludo."""
    for inicio in agente._inicio(True), agente._inicio(False):
        if mensajes[1:] and mensajes[1]["content"] == inicio[0]["content"]:
            return [mensajes[0], *mensajes[1 + len(inicio) :]]
    return list(mensajes)


class ConCarpeta(unittest.TestCase):
    """Usa una carpeta 'trabajo' temporal en lugar de la real."""

    def setUp(self):
        temporal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name)
        parche = patch.object(config, "TRABAJO", self.carpeta)
        parche.start()
        self.addCleanup(parche.stop)
        internet._hasta.clear()  # el sitio que pidió esperar en una prueba no tiene que ver con la siguiente
        parche = patch.object(internet, "_pedir", side_effect=ValueError("las pruebas no salen a internet"))
        self.pedir_pagina = parche.start()
        self.addCleanup(parche.stop)
        silencio = contextlib.redirect_stdout(io.StringIO())
        silencio.__enter__()
        self.addCleanup(silencio.__exit__, None, None, None)

    def archivo(self, contenido, nombre="p.py"):
        ruta = self.carpeta / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(contenido, encoding="utf-8")
        return ruta


class Permisos:
    """Responde a los permisos y recuerda lo que se le mostró a la persona."""

    def __init__(self, negar=()):
        self.negar = set(negar)
        self.pedidos = []

    def __call__(self, nombre, detalle):
        self.pedidos.append((nombre, detalle))
        return nombre not in self.negar

    @property
    def nombres(self):
        return [nombre for nombre, _ in self.pedidos]
