"""RAG: busca en tus documentos los trozos más parecidos a la pregunta."""
import math

from . import config, ollama

EXTENSIONES = {".txt", ".md", ".py", ".cs", ".sql", ".java", ".kt", ".js", ".html", ".css"}


def trocear(texto, tamano=900, solape=150):
    paso = tamano - solape
    return [texto[i : i + tamano] for i in range(0, max(len(texto) - solape, 1), paso) if texto.strip()]


def coseno(a, b):
    norma = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / norma if norma else 0.0


class Indice:
    def __init__(self):
        self.trozos = []  # (archivo, texto, vector)

    def indexar(self, carpeta=None):
        carpeta = carpeta or config.DOCUMENTOS
        pendientes = []
        for archivo in sorted(carpeta.rglob("*")):
            if archivo.is_file() and archivo.suffix.lower() in EXTENSIONES:
                texto = archivo.read_text(encoding="utf-8", errors="ignore")
                pendientes += [(archivo.name, t) for t in trocear(texto)]
        self.trozos = []
        for i in range(0, len(pendientes), 16):
            lote = pendientes[i : i + 16]
            vectores = ollama.embeddings([texto for _, texto in lote])
            self.trozos += [(nombre, texto, v) for (nombre, texto), v in zip(lote, vectores)]
        return len(self.trozos)

    def buscar(self, pregunta, k=3, minimo=0.3):
        if not self.trozos:
            return []
        objetivo = ollama.embeddings([pregunta])[0]
        puntuados = sorted(
            ((coseno(objetivo, v), nombre, texto) for nombre, texto, v in self.trozos),
            reverse=True,
        )
        return [(nombre, texto) for puntos, nombre, texto in puntuados[:k] if puntos >= minimo]
