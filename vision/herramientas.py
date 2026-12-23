"""Lo que el agente puede hacer. Todo queda dentro de la carpeta 'trabajo'."""
import codecs
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

from . import config

LIMITE_SEGUNDOS = 120  # incluye lo que tardes en escribir si el programa te pide datos
LIMITE_CARACTERES = 200_000  # frena un programa que imprime sin parar


def _ruta(nombre):
    base = config.TRABAJO.resolve()
    destino = (base / nombre).resolve()
    if destino != base and base not in destino.parents:
        raise ValueError("ruta fuera de la carpeta de trabajo")
    return destino


def listar(carpeta="."):
    return "\n".join(sorted(p.name + ("/" if p.is_dir() else "") for p in _ruta(carpeta).iterdir())) or "(vacía)"


def leer(archivo):
    return _ruta(archivo).read_text(encoding="utf-8", errors="replace")[:6000]


def escribir(archivo, contenido):
    destino = _ruta(archivo)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido, encoding="utf-8")
    return f"guardado {archivo} ({len(contenido)} caracteres)"


@dataclass
class Ejecucion:
    salida: str
    fallo: str = ""  # vacío si terminó bien
    cancelada: bool = False  # la detuvo la persona con Ctrl+C


def _mostrar(texto):
    codificacion = sys.stdout.encoding or "utf-8"
    print(texto.encode(codificacion, "replace").decode(codificacion), end="", flush=True)


def correr(archivo, mostrar=_mostrar):
    """Ejecuta un .py mostrando su salida en vivo, para que se vea si pide datos. No pide permiso."""
    ruta = _ruta(archivo)
    if not ruta.is_file():
        raise ValueError(f"no existe el archivo {archivo}")
    proceso = subprocess.Popen(
        [sys.executable, "-u", str(ruta)],
        cwd=config.TRABAJO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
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
            mostrar(texto)

    lector = threading.Thread(target=leer_salida, daemon=True)
    lector.start()
    fallo, cancelada = "", False
    fin = time.monotonic() + LIMITE_SEGUNDOS
    try:
        while not fallo:
            try:
                codigo = proceso.wait(timeout=0.1)
                fallo = f"terminó con error (código {codigo})" if codigo else ""
                break
            except subprocess.TimeoutExpired:
                if total > LIMITE_CARACTERES:
                    fallo = "se detuvo: imprimía sin parar"
                elif time.monotonic() > fin:
                    fallo = f"se detuvo: no terminó en {LIMITE_SEGUNDOS} segundos"
    except KeyboardInterrupt:
        fallo, cancelada = "lo detuvo el usuario", True
    finally:
        if proceso.poll() is None:
            proceso.kill()
            proceso.wait()
        lector.join(timeout=2)
        if not lector.is_alive():
            proceso.stdout.close()
    return Ejecucion("".join(trozos)[-4000:], fallo, cancelada)


def ejecutar_python(archivo):
    resultado = correr(archivo)
    salida = resultado.salida or "(sin salida)"
    return f"{salida}\n[{resultado.fallo}]" if resultado.fallo else salida


def visible(texto):
    """Cambia los caracteres de control por «?»: podrían esconder parte del código en la consola."""
    return "".join(c if c.isprintable() or c in "\n\t" else "?" for c in str(texto).replace("\r\n", "\n"))


def pedir_permiso(nombre, argumentos, aprobar):
    """Muestra exactamente lo que va a pasar; para ejecutar, enseña también el código."""
    detalle = {clave: visible(valor) for clave, valor in argumentos.items()}
    if nombre == "ejecutar_python":
        codigo = _ruta(argumentos["archivo"]).read_text(encoding="utf-8", errors="replace")
        detalle["código"] = "\n" + visible(codigo)
    return aprobar(nombre, detalle)


# nombre: (función, descripción, parámetros, necesita permiso)
HERRAMIENTAS = {
    "listar": (listar, "Lista archivos de la carpeta de trabajo", {"carpeta": "ruta relativa"}, False),
    "leer": (leer, "Lee un archivo de texto", {"archivo": "ruta relativa"}, False),
    "escribir": (escribir, "Crea o reemplaza un archivo", {"archivo": "ruta relativa", "contenido": "texto"}, True),
    "ejecutar_python": (ejecutar_python, "Ejecuta un archivo .py", {"archivo": "ruta relativa"}, True),
}
OBLIGATORIOS = {"listar": [], "leer": ["archivo"], "escribir": ["archivo", "contenido"], "ejecutar_python": ["archivo"]}


def esquemas():
    return [
        {
            "type": "function",
            "function": {
                "name": nombre,
                "description": descripcion,
                "parameters": {
                    "type": "object",
                    "properties": {p: {"type": "string", "description": d} for p, d in parametros.items()},
                    "required": OBLIGATORIOS[nombre],
                },
            },
        }
        for nombre, (_, descripcion, parametros, _) in HERRAMIENTAS.items()
    ]


def usar(nombre, argumentos, aprobar):
    if nombre not in HERRAMIENTAS:
        return f"error: no existe la herramienta {nombre}"
    funcion, _, _, pide_permiso = HERRAMIENTAS[nombre]
    try:
        if pide_permiso and not pedir_permiso(nombre, argumentos, aprobar):
            return "el usuario no dio permiso"
        return funcion(**argumentos)
    except (OSError, ValueError, TypeError, KeyError) as error:
        return f"error: {error}"
