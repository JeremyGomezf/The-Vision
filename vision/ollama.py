"""Cliente mínimo para el Ollama que corre en tu propia PC."""
import json
import urllib.error
import urllib.request

from . import config


class ErrorModelo(Exception):
    pass


def _post(ruta, datos, leer=json.load):
    peticion = urllib.request.Request(
        config.OLLAMA + ruta,
        json.dumps(datos).encode(),
        {"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(peticion, timeout=600) as respuesta:
            return leer(respuesta)
    except urllib.error.HTTPError as error:
        detalle = error.read().decode(errors="replace")
        raise ErrorModelo(f"Ollama respondió {error.code}: {detalle}") from error
    except OSError as error:
        raise ErrorModelo(f"No pude conectar con Ollama. ¿Está abierto? ({error})") from error


def _leer_stream(respuesta, al_token):
    """Ollama manda un JSON por línea; se muestra cada pedazo apenas llega."""
    mensaje = {"role": "assistant", "content": ""}
    for linea in respuesta:
        parte = json.loads(linea)
        if "error" in parte:
            raise ErrorModelo(f"Ollama respondió: {parte['error']}")
        nuevo = parte.get("message", {})
        if nuevo.get("content"):
            mensaje["content"] += nuevo["content"]
            al_token(nuevo["content"])
        if nuevo.get("tool_calls"):
            mensaje.setdefault("tool_calls", []).extend(nuevo["tool_calls"])
    return mensaje


def chat(modelo, mensajes, herramientas=None, al_token=None):
    datos = {
        "model": modelo,
        "messages": mensajes,
        "stream": al_token is not None,
        "options": {"num_ctx": config.CONTEXTO},
    }
    if herramientas:
        datos["tools"] = herramientas
    if al_token:
        return _post("/api/chat", datos, lambda respuesta: _leer_stream(respuesta, al_token))
    return _post("/api/chat", datos)["message"]


def embeddings(textos):
    datos = {"model": config.MODELOS["embeddings"], "input": textos}
    return _post("/api/embed", datos)["embeddings"]
