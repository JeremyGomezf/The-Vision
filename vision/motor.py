"""Prepara Ollama para la ventana: lo abre si hace falta, descarga los modelos y al salir libera la tarjeta gráfica."""
import contextlib
import json
import os
import re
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
SABEN_OIR = "gemma4:e4b", "gemma4:e2b"  # del mejor al más liviano. También ven y usan herramientas
# Los primeros no conversan, solo comparan textos. Los otros no corren en esta PC: mandarían afuera lo que escribes.
NO_CONVERSAN = re.compile(r"embed|minilm|bge-|cloud")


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


def elegir(hay):
    """Cambia cada modelo que no está por el mejor de los que hay. Devuelve los que hay que descargar sin remedio."""
    hay, usados = {modelo.removesuffix(":latest") for modelo in hay}, config.MODELOS

    def falta(rol):
        return rol in usados and usados[rol].removesuffix(":latest") not in hay

    oyen = [modelo for modelo in (*SABEN_OIR, config.PROPIO) if modelo in hay]
    conversan = oyen + sorted(modelo for modelo in hay if not NO_CONVERSAN.search(modelo))
    if sin_nada := falta("general") and not conversan:
        faltan = [usados["general"]] + [usados["embeddings"]] * falta("embeddings")
    elif falta("general"):
        usados["general"] = conversan[0]
    for rol in usados.keys() - {"general", "embeddings"}:
        if falta(rol):
            usados[rol] = oyen[0] if rol == "oido" and oyen else usados["general"]
    return faltan if sin_nada else []


def hacer_propio():
    """Arma «the-vision»: el modelo que conversa, con nuestro nombre, su identidad y sus ajustes dentro.

    No lo entrena: los números son los mismos, así que no ocupa más disco ni hay que cargarlo otra vez. Si algo falla, se
    sigue con el de base.
    """
    base = config.MODELOS["general"]
    if base == config.PROPIO:
        return
    with contextlib.suppress(OSError, ValueError, KeyError):
        identidad = config.IDENTIDAD.read_text(encoding="utf-8").strip()
        if _del_propio() != (base, identidad):  # armarlo tarda de 2 a 4 segundos
            datos = {"from": base, "system": identidad, "parameters": {"num_ctx": config.CONTEXTO}, "stream": False}
            with _pedir("/api/create", {"model": config.PROPIO, **datos}, espera=60) as respuesta:
                if json.load(respuesta)["status"] != "success":
                    return
        for rol, modelo in config.MODELOS.items():
            if modelo == base:
                config.MODELOS[rol] = config.PROPIO


def _del_propio():
    """(con qué modelo se armó, con qué identidad), o None si todavía no existe."""
    try:
        with _pedir("/api/show", {"model": config.PROPIO}) as respuesta:
            datos = json.load(respuesta)
        return datos["details"]["parent_model"], datos["system"]
    except (OSError, KeyError):
        return None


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
    except ValueError as error:
        yield {"tipo": "error", "texto": f"No se pudo descargar: {error}"}
    except OSError:
        yield {"tipo": "error", "texto": "No se pudo descargar. ¿Hay internet?"}


def cargar(modelo):
    """Lo deja listo en la tarjeta gráfica, para que la primera respuesta no tarde."""
    with contextlib.suppress(OSError):  # si falla, se verá al hacer la primera pregunta
        datos = {"model": modelo, "options": {"num_ctx": config.CONTEXTO}, "keep_alive": config.MANTENER}
        _pedir("/api/generate", datos, espera=300).close()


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
