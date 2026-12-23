"""Lo que el agente puede hacer. Todo queda dentro de la carpeta 'trabajo'."""
import subprocess
import sys

from . import config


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


def ejecutar_python(archivo):
    ruta = _ruta(archivo)
    comando = [sys.executable, str(ruta)]
    if "input(" in ruta.read_text(encoding="utf-8", errors="replace"):
        # Pide datos: usa la consola directamente. No capturar stderr, porque
        # en una terminal Python puede escribir ahí la pregunta de input().
        proceso = subprocess.run(comando, cwd=config.TRABAJO, timeout=300)
        return f"programa interactivo terminado (código {proceso.returncode})"
    resultado = subprocess.run(
        comando, cwd=config.TRABAJO, capture_output=True, text=True, timeout=30
    )
    return (resultado.stdout + resultado.stderr)[-4000:] or "(sin salida)"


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
    if pide_permiso and not aprobar(nombre, argumentos):
        return "el usuario no dio permiso"
    try:
        return funcion(**argumentos)
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired) as error:
        return f"error: {error}"
