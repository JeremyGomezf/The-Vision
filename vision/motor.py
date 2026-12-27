"""Prepara Ollama para la ventana: lo abre si hace falta, descarga los modelos y al salir libera la tarjeta gráfica."""
import contextlib
import json
import os
import shutil
import subprocess
import time
import urllib.request

from . import computadora, config, ejecucion

# Ollama guarda en la memoria hasta 8 GB de conversaciones por si vuelven, y cada pedido hablado deja unos 100 MB.
RECUERDO = {"LLAMA_ARG_CACHE_RAM": "1024"}  # en MB. Solo sirve si Ollama lo abre The Vision
JUSTA = 0.08  # si queda libre menos de esta parte de la memoria, la PC entera va lenta…
AGOTADA = 0.04  # …y con menos de esta, casi no se mueve
TURNOS = 10  # con menos, volver a cargar el modelo no libera casi nada
ESPERA = 15  # segundos para que Ollama termine de soltar un modelo; suele tardar menos de uno


def _pedir(ruta, datos=None, espera=5):
    cuerpo = None if datos is None else json.dumps(datos).encode()
    return urllib.request.urlopen(urllib.request.Request(config.OLLAMA + ruta, cuerpo), timeout=espera)


def _modelos(ruta):
    try:
        with _pedir(ruta) as respuesta:
            return {modelo["name"].removesuffix(":latest") for modelo in json.load(respuesta)["models"]}
    except (OSError, ValueError, KeyError):
        return None


def instalados():
    """Los modelos que ya están en esta PC, o None si Ollama no responde."""
    return _modelos("/api/tags")


def encender(espera=20):
    """Abre Ollama sin mostrar nada y espera a que responda. Devuelve el proceso, para cerrarlo al salir."""
    carpeta = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama")
    if not (programa := shutil.which("ollama") or shutil.which("ollama", path=carpeta)):  # recién instalado
        return None
    proceso = ejecucion.abrir(
        [programa, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=ejecucion.SIN_VENTANA, env=RECUERDO | dict(os.environ),
    )
    fin = time.monotonic() + espera
    while instalados() is None and proceso.poll() is None and time.monotonic() < fin:
        time.sleep(0.2)
    return proceso


def descargar(modelo):
    """Va contando cuánto lleva, en bytes. Si se deja a medias, la próxima vez sigue donde quedó."""
    try:
        with _pedir("/api/pull", {"model": modelo}, espera=120) as respuesta:
            for linea in respuesta:
                parte = json.loads(linea)
                if "error" in parte:
                    raise ValueError(parte["error"])
                if parte.get("total"):
                    yield {"tipo": "avance", "hecho": parte.get("completed", 0), "total": parte["total"]}
    except (OSError, ValueError) as error:
        yield {"tipo": "error", "texto": f"No se pudo descargar {modelo}: {error}"}


def cargar(modelo):
    """Lo deja listo en la tarjeta gráfica, para que la primera respuesta no tarde."""
    with contextlib.suppress(OSError):  # si falla, se verá al hacer la primera pregunta
        _pedir("/api/generate", {"model": modelo, "options": {"num_ctx": config.CONTEXTO}}, espera=300).close()


def aliviar(turnos, en_pausa):
    """Si la memoria está casi llena, hace que Ollama olvide esas conversaciones. Devuelve si lo hizo.

    Volver a cargar el modelo tarda, medio minuto desde un disco externo: mientras conversan, solo si ya no hay remedio.
    """
    libre, total = computadora.memoria() or (1, 1)
    if turnos < TURNOS or libre >= total * (JUSTA if en_pausa else AGOTADA):
        return False
    soltar()
    # Mientras lo suelta, Ollama contesta que ya está cargado: se quedaba sin él y la siguiente pregunta tardaba 46 segundos.
    fin = time.monotonic() + ESPERA
    while config.MODELOS["general"].removesuffix(":latest") in (_modelos("/api/ps") or ()) and time.monotonic() < fin:
        time.sleep(0.1)
    cargar(config.MODELOS["general"])
    return True


def soltar(proceso=None):
    """Deja libre la tarjeta gráfica, y cierra Ollama si lo abrimos nosotros."""
    for modelo in {m.removesuffix(":latest") for m in config.MODELOS.values()} & (instalados() or set()):
        with contextlib.suppress(OSError):
            _pedir("/api/generate", {"model": modelo, "keep_alive": 0}).close()
    if proceso:
        ejecucion.terminar(proceso)
