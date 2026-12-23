"""Lo que el agente puede hacer. Todo queda dentro de la carpeta 'trabajo'."""
import difflib
import os
from pathlib import Path

from . import config, ejecucion

SIN_PERMISO = "el usuario no dio permiso"


def resolver(nombre):
    """Convierte el nombre que da el modelo en una ruta, solo si queda dentro de la carpeta de trabajo."""
    base = config.TRABAJO.resolve()
    # Primero sin tocar el disco: solo comprobar «\\servidor\x» ya haría que Windows se conecte a ese servidor.
    destino = Path(os.path.abspath(base / nombre.replace("\\", "/")))
    if destino.is_relative_to(base):
        destino = destino.resolve()  # y ahora siguiendo los enlaces, que pueden llevar afuera
    if not destino.is_relative_to(base):
        raise ValueError("ruta fuera de la carpeta de trabajo")
    return destino


def listar(carpeta="."):
    return "\n".join(sorted(p.name + ("/" if p.is_dir() else "") for p in resolver(carpeta).iterdir())) or "(vacía)"


def leer(archivo):
    return resolver(archivo).read_text(encoding="utf-8", errors="replace")[:6000]


def escribir(archivo, contenido):
    destino = resolver(archivo)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(contenido, encoding="utf-8")
    return f"guardado {archivo} ({len(contenido)} caracteres)"


def ejecutar_python(archivo):
    resultado = ejecucion.correr(_programa(archivo))
    salida = resultado.salida[-4000:] or "(sin salida)"
    return f"{salida}\n[{resultado.fallo}]" if resultado.fallo else salida


def _programa(archivo):
    ruta = resolver(archivo)
    if not ruta.is_file():
        raise ValueError(f"no existe el archivo {archivo}")
    return ruta


def visible(texto):
    """Cambia los caracteres de control por «?»: podrían esconder parte del código en la consola."""
    return "".join(c if c.isprintable() or c in "\n\t" else "?" for c in str(texto).replace("\r\n", "\n"))


def diferencias(antes, despues):
    lineas = list(difflib.unified_diff(antes.splitlines(), despues.splitlines(), lineterm="", n=2))[2:]
    return "\n".join(lineas) or "(ninguna)"


def detallar(nombre, argumentos):
    """Lo que la persona ve antes de decidir: exactamente lo que va a pasar."""
    detalle = {clave: visible(valor) for clave, valor in argumentos.items()}
    if nombre == "escribir":
        ruta = resolver(argumentos["archivo"])
        if ruta.is_file():  # ya existe: se enseña qué cambia, no solo cómo queda
            antes = ruta.read_text(encoding="utf-8", errors="replace")
            del detalle["contenido"]
            detalle["cambios"] = "\n" + visible(diferencias(antes, argumentos["contenido"]))
    elif nombre == "ejecutar_python":
        ruta = _programa(argumentos["archivo"])
        codigo = ruta.read_text(encoding="utf-8", errors="replace")
        detalle["código"] = "\n" + visible(codigo)
        detalle.update(advertencia(codigo, ruta.parent))
    return detalle


def advertencia(codigo, carpeta):
    avisos = ejecucion.riesgos(codigo, carpeta)
    return {"OJO, este programa": ", ".join(avisos)} if avisos else {}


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
        if pide_permiso and not aprobar(nombre, detallar(nombre, argumentos)):
            return SIN_PERMISO
        return funcion(**argumentos)
    except (OSError, ValueError, TypeError, KeyError) as error:
        return f"error: {error}"
