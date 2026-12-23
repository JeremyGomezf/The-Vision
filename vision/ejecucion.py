"""Ejecuta programas de Python y avisa qué podrían tocar. El permiso lo pide `herramientas`."""
import ast
import codecs
import contextlib
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

from . import config

LIMITE_EN_VIVO = 300  # la persona está mirando y puede detenerlo con Ctrl+C
LIMITE_DE_PRUEBA = 15  # con datos de ejemplo no hay que esperar a nadie
LIMITE_CARACTERES = 200_000  # frena un programa que imprime sin parar

# Lo que Python necesita para funcionar. El resto no se pasa: ahí suele haber claves y contraseñas.
VARIABLES_PERMITIDAS = set(
    "SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC PATH PATHEXT TEMP TMP TMPDIR HOME HOMEDRIVE HOMEPATH "
    "USERPROFILE APPDATA LOCALAPPDATA PROGRAMDATA PROGRAMFILES LANG LC_ALL LC_CTYPE TZ TERM "
    "DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR".split()
)


@dataclass(frozen=True)
class Ejecucion:
    salida: str
    fallo: str = ""  # vacío si terminó bien
    cancelada: bool = False  # la detuvo la persona con Ctrl+C


def mostrar_en_consola(texto):
    codificacion = sys.stdout.encoding or "utf-8"
    print(texto.encode(codificacion, "replace").decode(codificacion), end="", flush=True)


def _entorno():
    entorno = {n: v for n, v in os.environ.items() if n.upper() in VARIABLES_PERMITIDAS}
    entorno["PYTHONUTF8"] = "1"  # tildes y emojis bien, también en los archivos que cree
    entorno["PYTHONDONTWRITEBYTECODE"] = "1"  # sin carpetas __pycache__ en 'trabajo'
    return entorno


def _terminar(proceso):
    if os.name == "nt":  # /T cierra también los programas que haya abierto
        subprocess.run(["taskkill", "/PID", str(proceso.pid), "/T", "/F"], capture_output=True)
    proceso.kill()
    proceso.wait()


def correr(ruta, entrada=None, mostrar=mostrar_en_consola):
    """Ejecuta un .py dentro de la carpeta de trabajo.

    Sin `entrada`, el programa usa tu teclado y se ve en vivo, también cuando pregunta algo.
    Con `entrada`, recibe ese texto como si lo hubieras escrito y no muestra nada.
    """
    en_vivo = entrada is None
    limite = LIMITE_EN_VIVO if en_vivo else LIMITE_DE_PRUEBA
    proceso = subprocess.Popen(
        [sys.executable, "-u", str(ruta)],
        cwd=config.TRABAJO, env=_entorno(), stdin=None if en_vivo else subprocess.PIPE,
        # Juntas: la pregunta de input() y los errores salen en orden y ninguno se pierde.
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    trozos, total = [], 0

    def leer_salida():
        nonlocal total
        decodificador = codecs.getincrementaldecoder("utf-8")("replace")
        while datos := proceso.stdout.read1(4096):
            if total > LIMITE_CARACTERES:
                continue  # se sigue vaciando para que el programa pueda cerrarse
            texto = decodificador.decode(datos).replace("\r\n", "\n")
            trozos.append(texto)
            total += len(texto)
            if en_vivo:
                mostrar(texto)

    lector = threading.Thread(target=leer_salida, daemon=True)
    lector.start()
    fallo, cancelada = "", False
    fin = time.monotonic() + limite
    try:
        if not en_vivo:
            with contextlib.suppress(OSError):  # terminó sin leer todo lo que se le dio
                proceso.stdin.write(entrada.encode())
                proceso.stdin.close()
        while not fallo:
            try:
                codigo = proceso.wait(timeout=0.1)
                fallo = f"terminó con error (código {codigo})" if codigo else ""
                break
            except subprocess.TimeoutExpired:
                if total > LIMITE_CARACTERES:
                    fallo = "se detuvo: imprimía sin parar"
                elif time.monotonic() > fin:
                    fallo = f"se detuvo: no terminó en {limite} segundos"
    except KeyboardInterrupt:
        fallo, cancelada = "lo detuvo el usuario", True
    finally:
        if proceso.poll() is None:
            _terminar(proceso)
        lector.join(timeout=2)
        if not lector.is_alive():
            proceso.stdout.close()
    return Ejecucion("".join(trozos), fallo, cancelada)


# Lo que conviene saber antes de aprobar: (aviso, nombres que lo delatan)
RIESGOS = (
    ("borra o mueve archivos",
     r"os\.(\*|remove|unlink|rmdir|removedirs|renames?|replace|truncate)|shutil\.(\*|rmtree|move)"
     r"|.*\.(unlink|rmdir|rmtree|rename)"),
    ("crea o cambia archivos",
     r"ABRE_PARA_ESCRIBIR|os\.open|shutil\.(\*|copy\w*|make_archive|unpack_archive)|.*\.(write_text|write_bytes)"),
    ("usa rutas fuera de la carpeta de trabajo",
     r"RUTA_EXTERNA|os\.chdir|.*\.expanduser|pathlib\.Path\.(home|cwd)"),
    ("se conecta a internet",
     r"(socket|socketserver|urllib(?!\.parse)|http|ftplib|smtplib|imaplib|poplib|xmlrpc|webbrowser"
     r"|requests|httpx|aiohttp|websockets?)(\..*)?"),
    ("abre o cierra otros programas",
     r"(subprocess|pty)(\..*)?|os\.(\*|system|popen|startfile|kill|exec\w+|spawn\w+|posix_spawn\w*)"),
    ("lee tus variables de entorno", r"os\.(\*|environb?|getenvb?)(\..*)?"),
    ("toca partes internas del sistema", r"(ctypes|winreg|_winapi)(\..*)?"),
    ("controla el teclado o el ratón", r"(pyautogui|pynput|keyboard|mouse)(\..*)?"),
    ("ejecuta código que no se ve a simple vista",
     r"builtins\.(eval|exec|compile|__import__)|(importlib|runpy|marshal|pickle)(\..*)?"),
)
RUTA_EXTERNA = re.compile(r"~([\\/]|$)|\.\.([\\/]|$)|[A-Za-z]:[\\/]|\\\\|/(home|Users|etc|usr|var|root|mnt|tmp)\b")


def _nombre_completo(nodo, alias):
    partes = []
    while isinstance(nodo, ast.Attribute):
        partes.append(nodo.attr)
        nodo = nodo.value
    if isinstance(nodo, ast.Name) and nodo.id in alias:
        return ".".join([alias[nodo.id], *reversed(partes)])
    return f".{partes[0]}"  # método de un objeto cualquiera, como ruta.unlink()


def _abre_para_escribir(llamada, alias):
    funcion = llamada.func
    if isinstance(funcion, ast.Name) and funcion.id == "open" and "open" not in alias:
        modos = llamada.args[1:2]
    elif isinstance(funcion, ast.Attribute) and funcion.attr == "open":
        modos = llamada.args[:2]  # ruta.open("w") lo lleva primero; io.open(ruta, "w"), segundo
    else:
        return False
    modos = [*modos, *(k.value for k in llamada.keywords if k.arg == "mode")]
    textos = [m.value for m in modos if isinstance(m, ast.Constant) and isinstance(m.value, str)]
    return any(re.fullmatch(r"[rwaxbt+]{1,4}", t) and set(t) & set("wax+") for t in textos)


def _usos(arbol):
    """Nombres completos que usa el código: con `from os import remove as r`, `r` es `os.remove`."""
    alias, usos = {}, set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for modulo in nodo.names:
                usos.add(modulo.name)
                raiz = modulo.name.split(".")[0]
                alias[modulo.asname or raiz] = modulo.name if modulo.asname else raiz
        elif isinstance(nodo, ast.ImportFrom):
            for importado in nodo.names:
                completo = f"{nodo.module or ''}.{importado.name}"
                usos.add(completo)
                alias[importado.asname or importado.name] = completo
    # En `urllib.parse.quote` cuenta el nombre completo, no `urllib` suelto.
    raices = {id(nodo.value) for nodo in ast.walk(arbol) if isinstance(nodo, ast.Attribute)}
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Attribute):
            usos.add(_nombre_completo(nodo, alias))
        elif isinstance(nodo, ast.Name) and id(nodo) not in raices:
            usos.add(alias.get(nodo.id, f"builtins.{nodo.id}"))
        elif isinstance(nodo, ast.Call) and _abre_para_escribir(nodo, alias):
            usos.add("ABRE_PARA_ESCRIBIR")
        elif isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and RUTA_EXTERNA.match(nodo.value):
            usos.add("RUTA_EXTERNA")
    return usos


def riesgos(codigo):
    """Qué podría tocar el programa. Ayuda a revisar, pero no es una garantía: hay formas de esconderlo."""
    try:
        usos = _usos(ast.parse(codigo))
    except (SyntaxError, ValueError, RecursionError):
        return []
    return [aviso for aviso, patron in RIESGOS if any(re.fullmatch(patron, uso) for uso in usos)]
