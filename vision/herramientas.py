"""Lo que el agente puede hacer. Sus archivos quedan siempre dentro de la carpeta 'trabajo'.

Antes de cambiar algo se pide permiso, la decisión queda anotada y se guarda un respaldo.
"""
import difflib
import json
import os
import re
import shutil
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import islice
from pathlib import Path

from . import buscador, computadora, config, diapositivas, ejecucion, excel, internet, lector, oficina, rastreador, word
from .calculadora import calcular
from .formulas import en_simbolos
from .lector import leer_texto
from .texto import normalizar, palabras

SIN_PERMISO = "el usuario no dio permiso"
RESERVADA = ".vision"  # respaldos y registro: el agente no la ve ni la toca
OCULTOS = {RESERVADA, "__pycache__", ".gitkeep"}
# Nombres especiales de Windows: guardar en «NUL» parece funcionar, pero no guarda nada.
DISPOSITIVOS = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)\s*(\..*)?", re.IGNORECASE)
MAX_LECTURA = 6000  # caracteres por llamada, para no llenar el contexto del modelo
MAX_BUSQUEDA = 5_000_000  # bytes: los archivos más grandes no se revisan al buscar
MAX_RESPALDOS = 20  # por archivo
PARA_LEER = (".docx", ".pptx", ".md", ".txt")
DE_OFFICE = {".docx": word.crear, ".xlsx": excel.crear, ".pptx": diapositivas.crear}  # se escriben en Markdown
# Otros que no son texto: si se guardaran como si lo fueran, el archivo no abriría.
EN_LUGAR_DE = (
    dict.fromkeys((".pdf", ".doc", ".odt", ".rtf"), ".docx") | dict.fromkeys((".ppt", ".odp"), ".pptx")
    | dict.fromkeys((".xls", ".xlsm", ".ods"), ".xlsx") | dict.fromkeys((".png", ".jpg", ".jpeg", ".gif", ".webp"), ".svg")
)


# --- Rutas y lectura


def resolver(nombre):
    """Convierte el nombre que da el modelo en una ruta, solo si queda dentro de la carpeta de trabajo."""
    base = config.TRABAJO.resolve()
    nombre = nombre.strip().replace("\\", "/")
    primera, *resto = nombre.split("/", 1)
    if resto and primera == base.name and not (base / primera).exists():
        nombre = resto[0] or "."  # los modelos suelen escribir «trabajo/notas.txt»
    # Primero sin tocar el disco: solo comprobar «\\servidor\x» ya haría que Windows se conecte a ese servidor.
    destino = Path(os.path.abspath(base / nombre))
    if destino.is_relative_to(base):
        destino = destino.resolve()  # y ahora siguiendo los enlaces, que pueden llevar afuera
    if not destino.is_relative_to(base):
        raise ValueError("ruta fuera de la carpeta de trabajo; usa una relativa, como notas.txt")
    relativa = destino.relative_to(base)
    if relativa.parts and relativa.parts[0].casefold() == RESERVADA:
        raise ValueError(f"la carpeta {RESERVADA} está reservada")
    # En Windows, «a.txt:b» escribe en un lugar que no se ve.
    if ":" in str(relativa) or any(map(DISPOSITIVOS.fullmatch, relativa.parts)):
        raise ValueError(f"{nombre} no es un nombre de archivo permitido")
    return destino


def _relativa(ruta):
    return ruta.relative_to(config.TRABAJO.resolve()).as_posix()


def _contenido(carpeta):
    """Lo que hay en la carpeta y dentro de ella, sin seguir enlaces que lleven afuera."""
    base = config.TRABAJO.resolve()
    for ruta in sorted(carpeta.rglob("*")):
        if not OCULTOS & set(ruta.relative_to(base).parts) and base in ruta.resolve().parents:
            yield ruta


def _carpeta(nombre):
    ruta = resolver(nombre)
    if not ruta.is_dir():
        raise ValueError(f"no existe la carpeta {nombre}")
    return ruta


def _archivo(nombre):
    ruta = resolver(nombre)
    if ruta.is_file():
        return ruta
    existentes = [_relativa(r) for r in _contenido(config.TRABAJO.resolve()) if r.is_file()]
    parecidos = difflib.get_close_matches(nombre, existentes, n=1)
    raise ValueError(f"no existe el archivo {nombre}" + (f"; ¿quisiste decir {parecidos[0]}?" if parecidos else ""))


# --- Herramientas que solo miran


def nombres():
    """Los de todo lo que hay en la carpeta de trabajo. Los de las carpetas terminan en «/»."""
    if not config.TRABAJO.is_dir():
        return []  # la borraron: al guardar algo se crea otra vez
    return [_relativa(r) + "/" * r.is_dir() for r in _contenido(config.TRABAJO.resolve())]


def _ficha(ruta):
    if ruta.is_dir():
        return f"{_relativa(ruta)}/"
    datos = ruta.stat()
    unidad, cuantos = next((par for par in (("MB", 2**20), ("KB", 2**10)) if datos.st_size >= par[1]), ("bytes", 1))
    pesa = f"{datos.st_size / cuantos:.1f}".removesuffix(".0")
    return f"{_relativa(ruta)} — {pesa} {unidad}, {datetime.fromtimestamp(datos.st_mtime):%Y-%m-%d %H:%M}"


def listar(carpeta="."):
    fichas = [_ficha(ruta) for ruta in islice(_contenido(_carpeta(carpeta)), 201)]
    if len(fichas) > 200:
        fichas[200] = "[hay más: lista una subcarpeta]"
    return "\n".join(fichas) or "(vacía)"


# «¿Qué archivos hay en la carpeta de trabajo?», ya sin tildes ni signos.
_AHI = "(?:en|de) (?:la|mi|tu) carpeta(?: de trabajo)?"
PIDE_LISTA = re.compile(
    rf"que archivos (?:hay|tengo|tienes)(?: {_AHI})?|que (?:hay|tengo|tienes) {_AHI}"
    rf"|(?:muestra|ensena|lista|dime)(?:me)? (?:los|mis|tus) archivos(?: {_AHI})?"
)


def lista_directa(pregunta):
    """Si solo preguntan qué archivos hay, la respuesta; si no, None. El modelo contestaba «como te dije antes»."""
    if not PIDE_LISTA.fullmatch(palabras(pregunta)):
        return None
    archivos = [nombre for nombre in nombres() if not nombre.endswith("/")]
    if len(archivos) < 2:
        return f"Hay un archivo: {archivos[0]}." if archivos else "La carpeta de trabajo está vacía."
    hay, mas = f"Hay {len(archivos)} archivos: {', '.join(archivos[:10])}", len(archivos) - 10
    return f"{hay} y {mas} más." if mas > 0 else f"{hay}."


# «Ábrelo», «abre la presentación», «abre gastos.xlsx». Sobre las palabras, sin signos ni tildes.
ABRE = re.compile(r"(?:(?:y|ahora|ya|me|puedes|podrias) )*abr(?:e|ir)(?:(?:me|nos)?(?P<eso>l[ao]s?)|me|nos)?(?: (?P<que>.+))?")
# Con artículo es un archivo: «abre el excel» habla del que hizo, y «abre excel», del programa.
SE_LLAMAN = {
    "presentacion|diapositivas|power ?point": (".pptx",), "excel|hoja|tabla": (".xlsx", ".csv"), "word": (".docx",),
    "pdf": (".pdf",), "documento": (".docx", ".pdf", ".txt", ".md"), "archivo": None, "guia": (".md",),
}
CON_TIPO = re.compile(r" (?:txt|md|csv|docx|xlsx|pptx|pdf|py|html|css|js|json)$")
DE_RELLENO = (
    "de calculo|que|hiciste|creaste|guardaste|acabas|hacer|crear|guardar|ultim[oa]|los?|las?|el|del?|mis?|es[ae]|est[ae]|con|para|sobre"
)


def para_abrir(pedido, ultimo=None):
    """El archivo que piden abrir, de los de `trabajo` o `documentos`, o None. `ultimo` es del que venían hablando."""
    if not (orden := ABRE.fullmatch(_sueltas(pedido))):
        return None
    que = orden["que"] or ""
    if not que or que in ("eso", "ahora"):
        return ultimo if orden["eso"] or que == "eso" else None
    tipo = next((t for t in SE_LLAMAN if re.search(rf"\b(?:el|la|las|mi|es[ea]|est[ea]) (?:ultim[oa] )?(?:{t})\b", que)), None)
    if not tipo and not CON_TIPO.search(que):
        try:
            computadora.encontrar(que)
        except ValueError:
            pass
        else:
            return None  # «abre la calculadora» es el programa, aunque haya un calculadora.py
    formatos = SE_LLAMAN.get(tipo)
    claves = [clave.rstrip("s") for clave in re.sub(rf"\b(?:{tipo or '$'}|{DE_RELLENO})\b", "", que).split()]
    if not claves and (not tipo or ultimo and ultimo.suffix.lower() in (formatos or [ultimo.suffix.lower()])):
        return ultimo
    hay = [
        ruta for carpeta in (config.TRABAJO, config.DOCUMENTOS) for ruta in carpeta.rglob("*")
        if ruta.is_file() and not OCULTOS & set(ruta.relative_to(carpeta).parts) and (not formatos or ruta.suffix.lower() in formatos)
        and all(re.search(rf"\b{clave}", _sueltas(ruta.name)) for clave in claves)
    ]
    return max(hay, key=lambda ruta: ruta.stat().st_mtime, default=None)  # si hay varios, el más reciente


def _sueltas(texto):
    return palabras(texto.replace("_", " "))  # las de «carta_renuncia.docx»


def leer(archivo, desde="1"):
    lineas = lector.leer(_archivo(archivo)).splitlines(keepends=True)
    try:
        inicio = max(int(float(desde)), 1) - 1
    except (ValueError, OverflowError):
        raise ValueError("«desde» tiene que ser un número de línea") from None
    if inicio and inicio >= len(lineas):
        raise ValueError(f"{archivo} solo tiene {len(lineas)} líneas")
    trozo, fin = "", inicio
    while fin < len(lineas) and (not trozo or len(trozo) + len(lineas[fin]) <= MAX_LECTURA):
        trozo += lineas[fin]
        fin += 1
    if len(trozo) > MAX_LECTURA:
        trozo = trozo[:MAX_LECTURA] + "[línea cortada: es demasiado larga]\n"
    if fin < len(lineas):
        trozo += f"[faltan {len(lineas) - fin} líneas: sigue con desde={fin + 1}]"
    return trozo or "(vacío)"


def buscar(texto, carpeta="."):
    buscado, hallazgos, cerrados = normalizar(texto), [], []
    if not buscado:
        raise ValueError("falta el texto que hay que buscar")
    for ruta in filter(Path.is_file, _contenido(_carpeta(carpeta))):
        try:
            lineas = lector.leer(ruta).splitlines() if ruta.stat().st_size <= MAX_BUSQUEDA else None
        except (OSError, ValueError):
            lineas = None  # una imagen, por ejemplo
        if lineas is None:
            cerrados.append(_relativa(ruta))
            continue
        for numero, linea in enumerate(lineas, 1):
            if buscado in normalizar(linea):
                if len(hallazgos) == 40:
                    return "\n".join(hallazgos) + "\n[hay más: busca algo más concreto]"
                hallazgos.append(f"{_relativa(ruta)}:{numero}: {linea.strip()[:160]}")
    aviso = f"\n[no pude mirar dentro de {', '.join(cerrados[:10])}]" if cerrados else ""
    return ("\n".join(hallazgos) or f"«{texto}» no está en ningún archivo") + aviso


# --- Herramientas que cambian algo


def _respaldos(ruta):
    carpeta = config.TRABAJO.resolve() / RESERVADA / "respaldos" / _relativa(ruta)
    return carpeta, sorted(r for r in carpeta.glob("*") if r.is_file())


def _respaldar(ruta):
    if not ruta.is_file():
        return
    carpeta, copias = _respaldos(ruta)
    if copias and copias[-1].read_bytes() == ruta.read_bytes():
        return  # ya está guardado: pasa cuando el cambio anterior no se pudo hacer
    numero = int(copias[-1].name.split("-")[0]) + 1 if copias else 1
    carpeta.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ruta, carpeta / f"{numero:06d}-{datetime.now():%Y-%m-%d-%H%M%S}")
    for vieja in copias[: 1 - MAX_RESPALDOS]:
        vieja.unlink()


def _ultimo_respaldo(archivo):
    """Devuelve (ruta, copia más reciente que sea distinta de lo que hay ahora)."""
    ruta = resolver(archivo)
    actual = ruta.read_bytes() if ruta.is_file() else None
    for copia in reversed(_respaldos(ruta)[1]):
        if copia.read_bytes() != actual:
            return ruta, copia
    raise ValueError(f"no hay una versión anterior de {archivo}")


def _para_cambiar(ruta):
    """(texto, codificación, salto de línea) de un archivo que se quiere cambiar."""
    if ruta.suffix.lower() not in DE_OFFICE:
        return leer_texto(ruta)
    if (markdown := oficina.original(ruta)) is None:
        raise ValueError(f"{ruta.name} perdería su formato: déjalo como está y guarda tu versión con otro nombre")
    return markdown, "utf-8", "\n"


def _en_bytes(ruta, texto, codificacion="utf-8", salto=os.linesep):
    """Lo que se va a guardar. Se prepara antes de abrir el archivo: si falla, el original no queda vacío."""
    formato = ruta.suffix.lower()
    if formato in EN_LUGAR_DE:
        raise ValueError(f"no puedo crear archivos {formato}: usa {EN_LUGAR_DE[formato]}")
    if formato in DE_OFFICE:
        return DE_OFFICE[formato](texto)
    texto = texto.replace("\r\n", "\n").replace("\n", salto)
    try:
        return texto.encode(codificacion)
    except UnicodeEncodeError:  # por ejemplo, un emoji en un archivo antiguo
        return texto.encode()


def escribir(archivo, contenido):
    destino = resolver(archivo)
    if destino.is_dir():
        raise ValueError(f"{archivo} es una carpeta")
    if destino.is_file():
        _para_cambiar(destino)  # si no se puede leer, tampoco se reescribe
    datos = _en_bytes(destino, contenido)
    _respaldar(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(datos)
    return f"guardado {archivo} ({len(contenido)} caracteres)" + _cuentas(destino)


def _cuentas(ruta):
    """Lo que calculó el programa al hacer un Excel: si no, el modelo cuenta el total que sacó de memoria."""
    if ruta.suffix.lower() != ".xlsx":
        return ""
    con_cuentas = [linea for linea in oficina.original(ruta).split("\n") if excel.DA in linea]
    return "".join(f"\n{linea}" for linea in ["Las cuentas dieron esto:", *con_cuentas[-10:]] if con_cuentas)


def _reemplazo(archivo, antes, despues):
    """Calcula el cambio sin guardarlo: si no se puede hacer, no se molesta a la persona pidiendo permiso."""
    ruta = _archivo(archivo)
    texto, codificacion, salto = _para_cambiar(ruta)
    antes, despues = antes.replace("\r\n", "\n"), despues.replace("\r\n", "\n")
    if antes not in texto and "\\n" in antes:  # a veces manda «ana\\nluis», con la barra y la ene
        antes, despues = antes.replace("\\n", "\n"), despues.replace("\\n", "\n")
    if antes not in texto:
        antes = en_simbolos(antes)  # recuerda la fórmula como la escribió, no como quedó guardada
    veces = texto.count(antes) if antes else 0
    if veces > 1:
        raise ValueError(f"ese texto aparece {veces} veces: incluye más de lo que lo rodea para que sea único")
    if not veces:
        lineas = [linea.strip() for linea in texto.splitlines()]
        parecidas = difflib.get_close_matches(antes.strip().split("\n")[0], lineas, n=1)
        pista = f"; la línea más parecida es «{parecidas[0]}»" if parecidas else ""
        # La segunda línea es para el modelo: así lo vuelve a intentar, en vez de preguntar qué hacer.
        raise ValueError(f"ese texto no está en {archivo}{pista}\nLéelo y copia «antes» tal como está ahí, o guárdalo entero con «escribir».")
    if antes == despues:
        raise ValueError("el texto nuevo es igual al que ya está")
    if not despues and f"\n{antes}\n" in f"\n{texto}":  # «quita la leche» no debe dejar un renglón vacío
        antes += "\n"
    return ruta, texto, texto.replace(antes, despues), codificacion, salto


def reemplazar(archivo, antes, despues):
    ruta, _, nuevo, codificacion, salto = _reemplazo(archivo, antes, despues)
    datos = _en_bytes(ruta, nuevo, codificacion, salto)
    _respaldar(ruta)
    ruta.write_bytes(datos)
    return f"cambiado {archivo}" + _cuentas(ruta)


def _movimiento(origen, destino):
    desde, hasta = _archivo(origen), resolver(destino)
    if hasta.is_dir() or destino.rstrip().endswith(("/", "\\")):
        hasta /= desde.name
    if hasta.exists():
        raise ValueError(f"ya existe {_relativa(hasta)}")
    return desde, hasta


def mover(origen, destino):
    desde, hasta = _movimiento(origen, destino)
    hasta.parent.mkdir(parents=True, exist_ok=True)
    desde.rename(hasta)
    return f"movido {origen} a {_relativa(hasta)}"


def copiar(origen, destino):
    desde, hasta = _movimiento(origen, destino)
    hasta.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(desde, hasta)
    return f"copiado {origen} a {_relativa(hasta)}"


def crear_carpeta(carpeta):
    ruta = _carpeta_nueva(carpeta)
    ruta.mkdir(parents=True)
    return f"creada la carpeta {_relativa(ruta)}"


def _carpeta_nueva(nombre):
    if (ruta := resolver(nombre)).exists():
        raise ValueError(f"ya existe {nombre}")
    return ruta


def _carpeta_vacia(nombre):
    """La ruta, si es una carpeta sin nada; None si no es una carpeta."""
    ruta = resolver(nombre)
    if not ruta.is_dir():
        return None
    if ruta == config.TRABAJO.resolve() or any(ruta.iterdir()):
        raise ValueError(f"la carpeta {nombre} no está vacía")
    return ruta


def borrar(archivo):
    if carpeta := _carpeta_vacia(archivo):
        carpeta.rmdir()
        return f"borrada la carpeta {archivo}"
    ruta = _archivo(archivo)
    _respaldar(ruta)
    ruta.unlink()
    return f"borrado {archivo}; se puede recuperar con restaurar"


def restaurar(archivo):
    ruta, respaldo = _ultimo_respaldo(archivo)
    datos = respaldo.read_bytes()
    _respaldar(ruta)  # restaurar también se puede deshacer
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(datos)
    respaldo.unlink(missing_ok=True)  # al final: si el archivo está abierto en otro programa, la copia no se pierde
    return f"restaurado {archivo}"


def _programa(archivo):
    ruta = _archivo(archivo)
    if ruta.suffix.lower() != ".py":
        raise ValueError("solo se pueden ejecutar archivos .py")
    return ruta


def ejecutar_python(archivo):
    resultado = ejecucion.correr(_programa(archivo))
    salida = resultado.salida[-4000:] or "(sin salida)"
    return f"{salida}\n[{resultado.fallo}]" if resultado.fallo else salida


# --- Catálogo


@dataclass(frozen=True)
class Herramienta:
    funcion: Callable
    descripcion: str
    parametros: dict  # nombre: descripción para el modelo
    opcionales: tuple = ()
    pide_permiso: bool = False


_ARCHIVO = {"archivo": "ruta relativa, como notas.txt"}
HERRAMIENTAS = {
    "listar": Herramienta(
        listar, "Lista los archivos de la carpeta de trabajo, con lo que pesan y su fecha", {"carpeta": "subcarpeta"}, ("carpeta",)),
    "leer": Herramienta(
        leer, "Lee un archivo de texto, Word, Excel, PowerPoint o PDF", {**_ARCHIVO, "desde": "número de línea por la que empezar"}, ("desde",)),
    "buscar": Herramienta(
        buscar, "Busca un texto dentro de todos los archivos",
        {"texto": "lo que se busca", "carpeta": "subcarpeta"}, ("carpeta",)),
    "calcular": Herramienta(
        calcular, "Hace una cuenta exacta, también con fechas, horas y medidas",
        {"expresion": "por ejemplo (3 + 4) * 2.5, 2027-01-31 - 2026-12-25, 2026-12-25 + 45, 6:30 - 23:00 o 250 gramos a onzas"}),
    "escribir": Herramienta(
        escribir, "Crea un archivo o lo reescribe entero. También hace documentos de Word (.docx), presentaciones de PowerPoint "
        "(.pptx) y hojas de Excel (.xlsx)",
        {"archivo": "ruta relativa, como notas.txt, carta.docx, agua.pptx o gastos.xlsx",
         # Si le sale empezar por «##», olvida la comilla de apertura y Ollama no entiende el pedido: 8 de cada 12 veces.
         "contenido": "texto completo del archivo. El de Office va en Markdown: en una presentación, la primera línea es el título, "
                      "sin nada delante, y cada diapositiva empieza con ##; en un Excel, una tabla con los títulos de sus columnas, y "
                      "fórmulas como =B2*C2 si hay cuentas"},
        pide_permiso=True),
    "reemplazar": Herramienta(
        reemplazar, "Cambia una parte de un archivo y deja igual el resto",
        {**_ARCHIVO, "antes": "texto exacto que ya está en el archivo", "despues": "texto nuevo"}, pide_permiso=True),
    "mover": Herramienta(
        mover, "Mueve un archivo o le cambia el nombre",
        {"origen": "ruta actual", "destino": "ruta nueva"}, pide_permiso=True),
    "copiar": Herramienta(
        copiar, "Hace una copia de un archivo, con otro nombre o en otra carpeta",
        {"origen": "ruta actual", "destino": "ruta de la copia"}, pide_permiso=True),
    "crear_carpeta": Herramienta(
        crear_carpeta, "Crea una carpeta vacía", {"carpeta": "ruta relativa, como universidad"}, pide_permiso=True),
    "borrar": Herramienta(borrar, "Borra un archivo o una carpeta vacía", _ARCHIVO, pide_permiso=True),
    "restaurar": Herramienta(
        restaurar, "Devuelve un archivo a como estaba antes del último cambio, o recupera uno borrado",
        _ARCHIVO, pide_permiso=True),
    "ejecutar_python": Herramienta(ejecutar_python, "Ejecuta un archivo .py", _ARCHIVO, pide_permiso=True),
    "buscar_en_internet": Herramienta(
        buscador.buscar, "Busca en internet lo que no sabes o quizá cambió, y dice qué cuentan varias páginas",
        {"texto": "la pregunta, como ¿quién es el presidente de Ecuador?"}, pide_permiso=True),
    "leer_pagina": Herramienta(
        internet.leer, "Lee una página web que dio el usuario o que ya encontraste",
        {"direccion": "completa, como https://es.wikipedia.org/wiki/Quito", "dato": "qué se busca en ella"}, ("dato",), pide_permiso=True),
}
DE_INTERNET = {"buscar_en_internet", "leer_pagina"}
if sys.platform == "win32":
    HERRAMIENTAS |= {
        "abrir": Herramienta(
            computadora.abrir, "Abre un programa instalado, una carpeta personal o una página web",
            {"nombre": "por ejemplo calculadora, descargas o wikipedia.org"}, pide_permiso=True),
        "ventana": Herramienta(
            computadora.ventana, "Cierra, minimiza o trae al frente un programa que ya está abierto",
            {"accion": "cerrar, minimizar o traer", "nombre": "el programa, como word"}, pide_permiso=True),
        "sonido": Herramienta(
            computadora.sonido, "Cambia el volumen, o pausa y pasa lo que ya está sonando. No puede elegir qué suena",
            {"accion": f"un volumen de 0 a 100, o {', '.join(computadora.TECLAS)}"}),
        "brillo": Herramienta(
            computadora.brillo, "Cambia el brillo de la pantalla", {"cuanto": "de 0 a 100, o subir, bajar"}),
        "hora_en": Herramienta(
            computadora.hora_en, "Dice qué hora es en otra ciudad u otro país",
            {"zona": "su zona horaria, como Europe/Madrid o America/New_York"}),
        "estado_pc": Herramienta(
            computadora.estado_pc, "Dice cómo está la PC: batería, memoria, discos y tarjeta gráfica", {}),
    }


def esquemas():
    """Las herramientas en el formato que Ollama le pasa al modelo."""
    return [
        {
            "type": "function",
            "function": {
                "name": nombre,
                "description": h.descripcion,
                "parameters": {
                    "type": "object",
                    "properties": {p: {"type": "string", "description": d} for p, d in h.parametros.items()},
                    "required": [p for p in h.parametros if p not in h.opcionales],
                },
            },
        }
        for nombre, h in HERRAMIENTAS.items()
    ]


# --- Permisos

# Cómo se dice cada cosa que necesita permiso: «¿Puedo guardar notas.txt?»
EN_PALABRAS = {
    "escribir": "guardar {archivo}",
    "reemplazar": "cambiar {archivo}",
    "mover": "mover {origen} a {destino}",
    "copiar": "copiar {origen} a {destino}",
    "crear_carpeta": "crear la carpeta {carpeta}",
    "borrar": "borrar {archivo}",
    "restaurar": "devolver {archivo} a como estaba",
    "ejecutar_python": "ejecutar {archivo}",
    "abrir": "abrir {nombre}",
    "ventana": "{accion} {nombre}",
    "energia": "{accion} la PC",
    "buscar_en_internet": "buscar «{texto}» en internet",
    "leer_pagina": "entrar a {direccion}",
    "probar_con_ejemplos": "probarlo con estos ejemplos",
    "volver_a_la_version_anterior": "devolver {archivo} a como estaba",
    "guardar_guia": "guardar la guía en {archivo}",
    "olvidar": "olvidar esto",
    "olvidar_todo": "borrar el historial, tus notas y lo que busqué en internet",
}


# Todo esto se queda en `trabajo` y tiene respaldo, así que se puede aprobar de una vez para la tarea entera.
# Borrar y ejecutar se preguntan siempre.
DE_LA_TAREA = {"escribir", "reemplazar", "mover", "copiar", "crear_carpeta", "restaurar"}


def ya_aprobado(accion, toda_la_tarea):
    """Si no hace falta preguntar: lo aprobó para toda la tarea, o en esta PC eligió que no le pregunten."""
    return accion in DE_LA_TAREA and toda_la_tarea or config.PERMISOS == "libre" and accion in DE_LA_TAREA | DE_INTERNET | {"abrir"}


def en_palabras(accion, datos):
    return EN_PALABRAS.get(accion, accion).format_map(defaultdict(str, datos))


# Cómo se cuenta lo que ya pasó. Las que no están aquí lo dicen solas: «guardado notas.txt».
HECHO = {
    "listar": "miré qué hay en la carpeta",
    "leer": "leí {archivo}",
    "buscar": "busqué «{texto}»",
    "ejecutar_python": "ejecuté {archivo}",
    "buscar_en_internet": "busqué «{texto}» en internet",
    "leer_pagina": "leí {direccion}",
    "hora_en": "miré la hora de {zona}",
    "estado_pc": "miré cómo está la PC",
}


def contar(accion, datos, resultado):
    """Una línea para la persona: qué se hizo o por qué no se pudo."""
    if resultado.startswith(SIN_PERMISO):
        texto = f"no me diste permiso para {en_palabras(accion, datos)}"
    elif resultado.startswith("error: "):
        texto = f"no pude {en_palabras(accion, datos)}: {resultado[7:]}"
    else:
        texto = HECHO[accion].format_map(defaultdict(str, datos)) if accion in HECHO else resultado
    return visible(texto).split("\n")[0][:160]


def ruta_de(accion, datos):
    """El archivo que queda después de hacer algo, para poder abrirlo; None si no queda ninguno."""
    if accion == "guardar_guia":
        return config.DOCUMENTOS / "guias" / Path(datos["archivo"]).name
    dato = {"mover": "destino", "copiar": "destino"} | dict.fromkeys(("escribir", "reemplazar", "restaurar"), "archivo")
    dato = dato.get(accion)
    return resolver(datos[dato]) if dato else None


def visible(texto):
    """Cambia los caracteres de control por «?»: podrían esconder parte del código en la consola."""
    return "".join(c if c.isprintable() or c in "\n\t" else "?" for c in str(texto).replace("\r\n", "\n"))


def _cambios(antes, despues):
    lineas = list(difflib.unified_diff(antes.splitlines(), despues.splitlines(), lineterm="", n=2))[2:]
    return "\n" + (visible("\n".join(lineas)) or "(ninguno)")


def advertencia(codigo, carpeta):
    avisos = ejecucion.riesgos(codigo, carpeta)
    return {"OJO, este programa": ", ".join(avisos)} if avisos else {}


def detallar(nombre, argumentos):
    """Lo que la persona ve antes de decidir: exactamente lo que va a pasar."""
    detalle = {clave: visible(valor) for clave, valor in argumentos.items()}
    if nombre == "escribir":
        ruta = resolver(argumentos["archivo"])
        _en_bytes(ruta, argumentos["contenido"])  # si no se puede guardar, se sabe antes de preguntar
        if ruta.is_file():  # ya existe: se enseña qué cambia, no solo cómo queda
            del detalle["contenido"]
            detalle["cambios"] = _cambios(_para_cambiar(ruta)[0], argumentos["contenido"])
    elif nombre == "reemplazar":
        _, antes, despues, *_ = _reemplazo(**argumentos)
        detalle = {"archivo": detalle["archivo"], "cambios": _cambios(antes, despues)}
    elif nombre in ("mover", "copiar"):
        detalle["destino"] = visible(_relativa(_movimiento(**argumentos)[1]))
    elif nombre == "crear_carpeta":
        _carpeta_nueva(argumentos["carpeta"])
    elif nombre == "borrar" and not _carpeta_vacia(argumentos["archivo"]):
        _archivo(argumentos["archivo"])
        detalle["nota"] = "queda un respaldo"
    elif nombre == "restaurar":
        ruta, respaldo = _ultimo_respaldo(argumentos["archivo"])
        try:
            detalle["cambios"] = _cambios(leer_texto(ruta)[0] if ruta.is_file() else "", leer_texto(respaldo)[0])
        except ValueError:
            detalle["cambios"] = "no se pueden mostrar: no es texto"
    elif nombre == "ejecutar_python":
        ruta = _programa(argumentos["archivo"])
        codigo = leer_texto(ruta)[0]
        detalle["código"] = "\n" + visible(codigo)
        detalle.update(advertencia(codigo, ruta.parent))
    elif nombre == "buscar_en_internet":
        detalle["sale de tu PC"] = "solo esas palabras, hacia Wikipedia. En las demás páginas solo entro a leer"
        if rastreador.falta():
            detalle["la primera vez"] = f"bajo además la lista de páginas de {len(rastreador.sitios())} sitios, para encontrar mejor: 60 MB en tu disco"
    elif nombre == "leer_pagina":
        detalle = {"direccion": internet.revisar(argumentos["direccion"])}  # tal como se va a pedir
    elif nombre == "abrir":
        detalle = {"nombre": computadora.encontrar(argumentos["nombre"])[0]}
    elif nombre == "ventana":
        detalle["nombre"] = computadora.encontrar_ventana(argumentos["nombre"])[0]
    return detalle


def autorizar(nombre, detalle, aprobar):
    """Pregunta a la persona y anota su respuesta. Si no se puede anotar, falla antes de hacer nada."""
    permitido = bool(aprobar(nombre, detalle))
    apunte = {
        "fecha": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
        "accion": nombre,
        "sobre": next(iter(detalle.values()), None),  # el archivo, casi siempre
        "permitido": permitido,
    }
    registro = config.TRABAJO / RESERVADA / "registro.jsonl"
    registro.parent.mkdir(parents=True, exist_ok=True)
    with registro.open("a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(apunte, ensure_ascii=False) + "\n")
    return permitido


def _validar(herramienta, argumentos):
    """Deja solo los datos conocidos, como texto. Los modelos pequeños mandan de todo."""
    datos = {}
    for nombre in herramienta.parametros:
        valor = argumentos.get(nombre)
        if isinstance(valor, (dict, list)):  # pidieron guardar un JSON y lo mandó sin convertir
            valor = json.dumps(valor, ensure_ascii=False, indent=2)
        if valor is not None:
            datos[nombre] = str(valor)
    faltan = [n for n in herramienta.parametros if n not in datos and n not in herramienta.opcionales]
    if faltan:
        raise ValueError(f"faltan datos: {', '.join(faltan)}")
    if datos.get("archivo", "").lower().endswith(PARA_LEER):  # lo va a leer una persona, no un programa
        datos |= {n: en_simbolos(datos[n]) for n in ("contenido", "despues") if n in datos}
    return datos


def usar(nombre, argumentos, aprobar):
    """Hace lo que pide el modelo. Siempre devuelve texto: los errores también son para que él los lea."""
    herramienta = HERRAMIENTAS.get(nombre)
    if not herramienta:
        return f"error: no existe la herramienta {nombre}; hay: {', '.join(HERRAMIENTAS)}"
    try:
        argumentos = _validar(herramienta, argumentos)
        if herramienta.pide_permiso and not autorizar(nombre, detallar(nombre, argumentos), aprobar):
            return SIN_PERMISO
        return herramienta.funcion(**argumentos)
    except (OSError, ValueError) as error:
        return f"error: {error}"
