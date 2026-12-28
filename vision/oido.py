"""Convierte en texto lo que dices, con un modelo de Ollama que corre en tu PC."""
import base64
import re

from . import config, ollama
from .texto import normalizar

# En inglés a propósito: con la misma instrucción en español, el modelo inventa frases enteras cuando solo hay ruido.
INSTRUCCION = (
    "Transcribe the following audio exactly as spoken. Output only the transcription text, nothing else. "
    "The audio is in Spanish."
)
# Cómo suele escribir su nombre el modelo que transcribe, con lo que la gente dice antes al llamar a alguien.
# «La Vision, abre Word» es con él; «la visión del proyecto», no: con «la», hace falta la coma.
NOMBRE = re.compile(r"\W*(?:(?:oye|hey|ey|hola|ok|okey|okay|a ver)\W+)*(?:(?:the|de|da)\W+|la\W+(?=\w+[,.:;!?]))?[vbl]i[sc]i?on\b")


def transcribir(wav):
    """Recibe una grabación en formato WAV y devuelve lo que se dijo, o nada si no hablaba nadie.

    Va por `chat` y no por `/v1/audio/transcriptions`, que usa otro tamaño de contexto: cuando el modelo que escucha
    es el mismo que conversa, Ollama lo volvería a cargar entero en cada cambio (medio minuto).
    """
    mensajes = [
        {"role": "system", "content": INSTRUCCION},
        # Ollama recibe el audio por el mismo sitio que las imágenes.
        {"role": "user", "content": "Transcribe this audio.", "images": [base64.b64encode(wav).decode()]},
    ]
    return ollama.chat(config.MODELOS["oido"], mensajes, pensar=False, temperature=0)["content"].strip()


def llamado(texto):
    """Si empieza por su nombre, devuelve lo que se pide después («Vision, ¿qué hora es?»). Si no, None."""
    if not (nombre := NOMBRE.match(normalizar(texto))):
        return None
    # `normalizar` quita tildes sin cambiar cuántas palabras hay: se cortan esas mismas del texto original.
    return " ".join(texto.split()[len(nombre[0].split()):]).lstrip(" ,.;:!")
