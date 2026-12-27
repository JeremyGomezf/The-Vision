"""Ejecuta programas de Python y avisa qué podrían tocar. El permiso lo pide `herramientas`."""
import ast
import codecs
import contextlib
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import config

LIMITE_EN_VIVO = 300  # segundos: la persona está mirando y puede detenerlo con Ctrl+C
LIMITE_DE_PRUEBA = 15  # con datos de ejemplo no hay que esperar a nadie
LIMITE_CARACTERES = 200_000  # frena un programa que imprime sin parar
LIMITE_CARACTERES_EN_VIVO = 5_000_000  # un juego de consola redibuja mucho y no está dañado

PYTHON = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable)  # pythonw no tiene consola
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EN_OTRA_CONSOLA = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

# Lo que Python necesita para funcionar. El resto no se pasa: ahí suele haber claves y contraseñas.
VARIABLES_PERMITIDAS = set(
    "SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC PATH PATHEXT TEMP TMP TMPDIR HOME HOMEDRIVE HOMEPATH "
    "USERPROFILE APPDATA LOCALAPPDATA PROGRAMDATA PROGRAMFILES LANG LC_ALL LC_CTYPE TZ TERM "
    "DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR LD_LIBRARY_PATH".split()
)


@dataclass(frozen=True)
class Ejecucion:
    salida: str
    fallo: str = ""  # vacío si terminó bien
    cancelada: bool = False  # la cortó Ctrl+C, o el límite mientras la persona lo usaba: no prueba que esté mal


# `app` cambia estas dos cosas, porque una ventana no tiene consola ni Ctrl+C.
consola_aparte = False


def revisar():
    """Se llama a cada rato mientras un programa corre: puede lanzar KeyboardInterrupt para detenerlo."""


def mostrar_en_consola(texto):
    if os.name == "nt" and "\f" in texto:  # así llega os.system("cls"), que usan muchos juegos de consola
        os.system("cls")
        texto = texto.rsplit("\f", 1)[1]
    codificacion = sys.stdout.encoding or "utf-8"
    print(texto.encode(codificacion, "replace").decode(codificacion), end="", flush=True)


def _entorno():
    entorno = {n: v for n, v in os.environ.items() if n.upper() in VARIABLES_PERMITIDAS}
    entorno["PYTHONUTF8"] = "1"  # tildes y emojis bien, también en los archivos que cree
    entorno["PYTHONDONTWRITEBYTECODE"] = "1"  # sin carpetas __pycache__ en 'trabajo'
    return entorno


class _Limites(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Aquí solo se usa `opciones`."""

    _fields_ = [("tiempos", ctypes.c_int64 * 2), ("opciones", ctypes.c_uint32), ("memoria", ctypes.c_size_t * 2),
                ("procesos", ctypes.c_uint32), ("afinidad", ctypes.c_size_t), ("prioridad", ctypes.c_uint32 * 2),
                ("contadores", ctypes.c_uint64 * 6), ("topes", ctypes.c_size_t * 4)]


def _limitar(grupo, opciones):
    limites = _Limites(opciones=opciones)
    ctypes.windll.kernel32.SetInformationJobObject(grupo, 9, ctypes.byref(limites), ctypes.sizeof(limites))


def abrir(orden, **opciones):
    """Abre un programa en su propio grupo, que incluye todo lo que ese programa abra después.

    Cerrarlos uno por uno (con «taskkill /T») a veces no alcanzaba al que se abría en ese instante, y quedaba
    corriendo solo para siempre. Además, si The Vision se cierra de golpe, Windows cierra el grupo.
    """
    proceso = subprocess.Popen(orden, **opciones)
    proceso.grupo = None
    if os.name == "nt":
        nucleo = ctypes.windll.kernel32
        grupo = ctypes.c_void_p(nucleo.CreateJobObjectW(None, None))
        _limitar(grupo, 0x2000)  # cerrar todos cuando se suelte el grupo
        if nucleo.AssignProcessToJobObject(grupo, ctypes.c_void_p(int(proceso._handle))):
            proceso.grupo = grupo
    return proceso


def terminar(proceso):
    if proceso.grupo:
        ctypes.windll.kernel32.TerminateJobObject(proceso.grupo, 1)
    else:
        proceso.kill()
    proceso.wait()


def soltar(proceso):
    """Terminó solo: lo que haya dejado abierto, como una página en el navegador, sigue abierto."""
    if proceso.grupo:
        _limitar(proceso.grupo, 0)
        ctypes.windll.kernel32.CloseHandle(proceso.grupo)
        proceso.grupo = None


def correr(ruta, entrada=None, mostrar=mostrar_en_consola):
    """Ejecuta un .py dentro de la carpeta de trabajo.

    Sin `entrada`, el programa usa tu teclado y se ve en vivo, también cuando pregunta algo.
    Con `entrada`, recibe ese texto como si lo hubieras escrito y no muestra nada.
    """
    en_vivo = entrada is None
    if en_vivo and consola_aparte:
        return _en_su_consola(ruta)
    limite = LIMITE_EN_VIVO if en_vivo else LIMITE_DE_PRUEBA
    maximo = LIMITE_CARACTERES_EN_VIVO if en_vivo else LIMITE_CARACTERES
    proceso = abrir(
        [PYTHON, "-u", str(ruta)],
        cwd=config.TRABAJO, env=_entorno(), stdin=None if en_vivo else subprocess.PIPE,
        # Juntas: la pregunta de input() y los errores salen en orden y ninguno se pierde.
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=0 if en_vivo else SIN_VENTANA,
    )
    trozos, total = [], 0

    def leer_salida():
        nonlocal total
        decodificador = codecs.getincrementaldecoder("utf-8")("replace")
        while datos := proceso.stdout.read1(4096):
            if total > maximo:
                continue  # se sigue vaciando para que el programa pueda cerrarse
            texto = decodificador.decode(datos).replace("\r\n", "\n")
            trozos.append(texto)
            total += len(texto)
            if en_vivo:
                mostrar(texto)

    def dar_entrada():
        with contextlib.suppress(OSError), proceso.stdin as teclado:  # puede terminar sin leerla toda
            teclado.write(entrada.encode())

    lector = threading.Thread(target=leer_salida, daemon=True)
    lector.start()
    if not en_vivo:  # aparte, porque un programa que no lee nos dejaría esperando sin límite
        threading.Thread(target=dar_entrada, daemon=True).start()
    fallo, cancelada = "", False
    fin = time.monotonic() + limite
    try:
        while not fallo:
            revisar()
            codigo = proceso.poll()
            if codigo is not None:
                fallo = f"terminó con error (código {codigo})" if codigo else ""
                break
            if total > maximo:
                fallo = "se detuvo: imprimía sin parar"
            elif time.monotonic() > fin:
                fallo = f"se detuvo: no terminó en {limite} segundos"
                cancelada = en_vivo  # quizá es un juego y la persona seguía jugando
            else:  # sin wait(timeout): en Windows con Python 3.10, un Ctrl+C ahí espera a que el programa termine solo
                time.sleep(0.05)
    except KeyboardInterrupt:
        fallo, cancelada = "se detuvo con Ctrl+C", True
    finally:
        if proceso.poll() is None:
            terminar(proceso)
        soltar(proceso)
        lector.join(timeout=2)
        if not lector.is_alive():
            proceso.stdout.close()
    return Ejecucion("".join(trozos), fallo, cancelada)


def _en_su_consola(ruta):
    """Abre una consola nueva que hace allí lo mismo que `correr`, y lee el resultado que deja en un archivo."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as carpeta:
        informe = Path(carpeta, "informe.json")
        proceso = abrir(
            [PYTHON, "-m", "vision.ejecucion", str(ruta), str(informe)], cwd=config.RAIZ, creationflags=EN_OTRA_CONSOLA
        )
        try:
            while not informe.exists():
                revisar()
                time.sleep(0.1)
                if proceso.poll() is not None and not informe.exists():
                    terminar(proceso)  # el programa podía seguir aunque su consola ya no esté
                    return Ejecucion("", "se detuvo: cerraste su consola", True)
        except KeyboardInterrupt:
            terminar(proceso)
            return Ejecucion("", "se detuvo", True)
        finally:
            soltar(proceso)
        return Ejecucion(**json.loads(informe.read_text(encoding="utf-8")))


def _atender_consola(ruta, informe):
    """Lo que corre dentro de la consola nueva. Queda abierta para poder leer lo último que mostró."""
    resultado = correr(ruta)
    borrador = Path(f"{informe}.borrador")
    borrador.write_text(json.dumps(asdict(resultado)), encoding="utf-8")
    borrador.replace(informe)  # aparece de golpe y completo
    with contextlib.suppress(EOFError, KeyboardInterrupt):
        input(f"\n[{resultado.fallo or 'terminó'}] Pulsa Enter para cerrar. ")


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


def _limpia_pantalla(nodo):
    """`os.system("cls")`, también con `"cls" if … else "clear"`: es inofensivo y muy común."""
    if not (isinstance(nodo, ast.Call) and len(nodo.args) == 1):
        return False
    orden = nodo.args[0]
    opciones = [orden.body, orden.orelse] if isinstance(orden, ast.IfExp) else [orden]
    return all(isinstance(o, ast.Constant) and o.value in ("cls", "clear") for o in opciones)


def _usos(arbol):
    """Nombres completos que usa el código: con `from os import remove as r`, `r` es `os.remove`."""
    alias, usos = {}, set()
    inofensivos = {id(nodo.func) for nodo in ast.walk(arbol) if _limpia_pantalla(nodo)}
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
        if id(nodo) in inofensivos:
            continue
        if isinstance(nodo, ast.Attribute):
            usos.add(_nombre_completo(nodo, alias))
        elif isinstance(nodo, ast.Name) and id(nodo) not in raices:
            usos.add(alias.get(nodo.id, f"builtins.{nodo.id}"))
        elif isinstance(nodo, ast.Call) and _abre_para_escribir(nodo, alias):
            usos.add("ABRE_PARA_ESCRIBIR")
        elif isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and RUTA_EXTERNA.match(nodo.value):
            usos.add("RUTA_EXTERNA")
    return usos


def _importados(usos, carpeta):
    """Archivos de la carpeta que se ejecutan al importarlos, aunque se llamen igual que un módulo de Python."""
    modulos = {uso.split(".")[0] for uso in usos} - {"", "builtins"}
    posibles = [ruta for m in modulos for ruta in (carpeta / f"{m}.py", *(carpeta / m).glob("**/*.py"))]
    return {ruta for ruta in posibles if ruta.is_file()}


def riesgos(codigo, carpeta=None):
    """Qué podría tocar el programa, junto con los archivos de `carpeta` que importa.

    Ayuda a revisar, pero no es una garantía: hay formas de esconderlo.
    """
    usos, importados, pendientes = set(), set(), [codigo]
    while pendientes:
        try:
            nuevos = _usos(ast.parse(pendientes.pop()))
        except (SyntaxError, ValueError, RecursionError):
            continue
        usos |= nuevos
        if carpeta:
            sin_ver = _importados(nuevos, carpeta) - importados
            importados |= sin_ver
            pendientes += [ruta.read_text(encoding="utf-8", errors="replace") for ruta in sin_ver]
    avisos = [aviso for aviso, patron in RIESGOS if any(re.fullmatch(patron, uso) for uso in usos)]
    if importados:
        nombres = sorted(ruta.relative_to(carpeta).as_posix() for ruta in importados)
        avisos.append(f"también ejecuta {', '.join(nombres)}")
    return avisos


if __name__ == "__main__":
    _atender_consola(*sys.argv[1:])
