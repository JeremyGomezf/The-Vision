"""Decide qué modelo responde."""
import re

PISTAS_CODIGO = re.compile(
    r"(```|\b(c[oó]digo|python|c#|java|kotlin|godot|sql|html|css|bug|error|"
    r"funci[oó]n|clase|compila\w*|script|programa\w*)(?!\w))",
    re.IGNORECASE,
)


def elegir(texto):
    return "codigo" if PISTAS_CODIGO.search(texto) else "general"
