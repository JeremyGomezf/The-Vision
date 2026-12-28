"""Cliente mínimo para el Ollama que corre en tu propia PC."""
import json
import re
import urllib.error
import urllib.request

from . import config, formulas

# Gemma a veces pide la herramienta antes de terminar de pensar, y Ollama la deja mezclada con lo que pensó:
# call:calcular{expresion:<|"|>2 + 2<|"|>}<tool_call|>
_PEDIDO = re.compile(r"call:(\w+)\{(.*?)\}<tool_call\|>", re.DOTALL)
_DATO = re.compile(r'(\w+):(?:<\|"\|>(.*?)<\|"\|>|([^,<]*))', re.DOTALL)
# Al despertar una laptop suspendida, el motor que Ollama tenía cargado puede haberse caído. Si se le pide otra vez, abre uno.
_SE_CAYO = re.compile(r"dial tcp|connection|EOF|terminated|unexpectedly stopped", re.IGNORECASE)


# Lo que puede decir Ollama y cómo contárselo a la persona, que no tiene por qué leer un JSON en inglés.
_EN_CLARO = (
    (r"model .?[\"']([^\"'\\]+).*not found", "Me falta una parte para poder pensar. Cierra mi ventana y vuelve a abrirla: te ofrezco instalarla."),
    (r"memory|allocate", "No me alcanza la memoria de la PC para pensar. Cierra algún programa pesado e inténtalo otra vez."),
    ("", "Se me cruzaron los cables y no pude contestar. Inténtalo otra vez."),
)


class ErrorModelo(Exception):
    """Su texto es para la persona. En `detalle` queda lo que dijo Ollama, para el programa."""

    def __init__(self, texto, detalle=""):
        super().__init__(texto)
        self.detalle = detalle or texto


def _error(detalle):
    dicho, texto = next((dicho, texto) for patron, texto in _EN_CLARO if (dicho := re.search(patron, detalle, re.IGNORECASE)))
    return ErrorModelo(texto.format(*dicho.groups()), detalle)


def _post(ruta, datos, leer=json.load, otra_vez=True):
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
        if otra_vez and error.code == 500 and _SE_CAYO.search(detalle):
            return _post(ruta, datos, leer, otra_vez=False)
        raise _error(f"Ollama respondió {error.code}: {detalle}") from error
    except OSError as error:
        raise ErrorModelo("No pude conectar con Ollama. ¿Está abierto?", str(error)) from error


def _rescatar(mensaje):
    """Si se quedó callado, busca en lo que pensó las herramientas que quería usar."""
    pensado = mensaje.get("thinking") or ""
    if not mensaje.get("content") and not mensaje.get("tool_calls") and (pedidos := [*_PEDIDO.finditer(pensado)]):
        mensaje["thinking"] = pensado[: pedidos[0].start()].strip()
        mensaje["tool_calls"] = [
            {"function": {"name": p[1], "arguments": {d[1]: d[3] if d[2] is None else d[2] for d in _DATO.finditer(p[2])}}}
            for p in pedidos
        ]
    return mensaje


def _leer_stream(respuesta, al_token):
    """Ollama manda un JSON por línea; se muestra cada pedazo apenas llega."""
    mensaje = {"role": "assistant", "content": ""}
    for linea in respuesta:
        parte = json.loads(linea)
        if "error" in parte:
            raise _error(f"Ollama respondió: {parte['error']}")
        nuevo = parte.get("message", {})
        if nuevo.get("content"):
            mensaje["content"] += nuevo["content"]
            al_token(nuevo["content"])
        if nuevo.get("thinking"):  # el modelo lo necesita de vuelta cuando usa herramientas
            mensaje["thinking"] = mensaje.get("thinking", "") + nuevo["thinking"]
            al_token("")  # no se muestra, pero así se puede detener sin esperar a que empiece a responder
        if nuevo.get("tool_calls"):
            mensaje.setdefault("tool_calls", []).extend(nuevo["tool_calls"])
    return mensaje


def chat(modelo, mensajes, herramientas=None, al_token=None, pensar=None, logprobs=False, **opciones):
    """Devuelve el mensaje del modelo. `al_token` recibe la respuesta por pedazos, con las fórmulas en símbolos normales.

    Con `logprobs` el mensaje trae además qué tan seguro estaba de cada palabra: [{"token", "logprob"}].
    """
    datos = {
        "model": modelo,
        "messages": mensajes,
        "stream": al_token is not None,
        "keep_alive": config.MANTENER,  # con los 5 minutos de fábrica, volver a cargarlo tardaba de 10 a 40 segundos
        # Sin un tope, un modelo que se queda repitiendo lo mismo no termina nunca.
        "options": {**config.CARGA, "num_predict": config.CONTEXTO // 2, **opciones},
    }
    if herramientas:
        datos["tools"] = herramientas
    if pensar is not None:  # sin esto, cada modelo decide si piensa antes de contestar
        datos["think"] = pensar
    if logprobs:
        datos["logprobs"] = True
    if al_token:
        en_vivo = formulas.EnVivo(al_token)
        mensaje = _post("/api/chat", datos, lambda respuesta: _leer_stream(respuesta, en_vivo))
        en_vivo.terminar()
        return _rescatar(mensaje)
    respuesta = _post("/api/chat", datos)
    mensaje = _rescatar(respuesta["message"])
    return {**mensaje, "logprobs": respuesta.get("logprobs") or []} if logprobs else mensaje


def embeddings(textos):
    datos = {"model": config.MODELOS["embeddings"], "input": textos, "keep_alive": config.MANTENER}
    return _post("/api/embed", datos)["embeddings"]
