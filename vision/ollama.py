"""Cliente mínimo para el Ollama que corre en tu propia PC."""
import json
import urllib.error
import urllib.request

from . import config


class ErrorModelo(Exception):
    pass


def _post(ruta, datos):
    peticion = urllib.request.Request(
        config.OLLAMA + ruta,
        json.dumps(datos).encode(),
        {"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(peticion, timeout=600) as respuesta:
            return json.load(respuesta)
    except urllib.error.HTTPError as error:
        detalle = error.read().decode(errors="replace")
        raise ErrorModelo(f"Ollama respondió {error.code}: {detalle}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise ErrorModelo(f"No pude conectar con Ollama. ¿Está abierto? ({error})") from error


def chat(modelo, mensajes, herramientas=None):
    datos = {
        "model": modelo,
        "messages": mensajes,
        "stream": False,
        "options": {"num_ctx": config.CONTEXTO},
    }
    if herramientas:
        datos["tools"] = herramientas
    return _post("/api/chat", datos)["message"]


def embeddings(textos):
    datos = {"model": config.MODELOS["embeddings"], "input": textos}
    return _post("/api/embed", datos)["embeddings"]
