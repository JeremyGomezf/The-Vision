"""Preguntas sobre un Excel: el modelo escribe la consulta y la cuenta la hace SQLite. Él solo ve trozos, y suma mal."""
import functools
import re
import sqlite3
import time

from . import config, lector, ollama
from .texto import MESES, normalizar

INSTRUCCIONES = "Escribes consultas para SQLite. Contesta solo con la consulta, sin explicar nada."
PEDIDO = """{tablas}

{antes}Pregunta: {pregunta}

Escribe un solo SELECT que la conteste. Si pregunta quién o cuál, que traiga el nombre y también el número. Si compara
cosas, trae todas las que compara. Los nombres de personas búscalos con LIKE '%…%'. Si la respuesta no está en esas
tablas, contesta NO."""
CONSULTA = re.compile(r"\b(?:select|with)\b[^;`]*", re.IGNORECASE)
SUMA = re.compile("Σ(?! over)")
# «¿Qué datos hay?», «¿de qué trata este Excel?», pero no «¿qué hay más, gorras o camisetas?».
SOBRE_LA_TABLA = re.compile(
    r"(?:.*\b)?(?:(?:que|cuales) (?:(?:datos|informacion|columnas|hojas) )?(?:es|son|hay|tiene|contiene|trae)"
    r"|de que (?:es|va|trata|se trata))(?: en \S.*\.xls[xm]| \S+\.xls[xm]| (?:aqui|ahi|esto|eso)"
    r"|(?: en)?(?: (?:el|la|este|esta|ese|esa|mi|un))? (?:archivo|excel|documento|tabla|hoja|libro))?\W*"
)
CLAVES = re.compile(r"\b(?:id|nº?|num\w*|cod\w*|cedula|ruc|tel\w*|cel\w*|ano)\b")  # columnas de números que nadie promedia
NINGUNA = "Ninguna fila"
TOTALES = re.compile(r"(?:(?:sub)?total(?:es)?|suma|promedio)\b")  # la fila que resume las demás se sumaría dos veces
RESERVADAS = set(
    "all and as by case desc else end from group in index is join key limit not null on or order set table to when".split()
)
MAX_RESULTADO = 30  # filas
MAX_SEGUNDOS = 3
MAX_VALORES = 12  # de una columna de texto: con más, serían media hoja


def es_tabla(nombre):
    return nombre.lower().endswith((".xlsx", ".xlsm"))


def _parecido(a, b):
    a, b = normalizar(a), normalizar(b)
    return (a > b) - (a < b)


def _como(patron, texto):
    """LIKE sin tildes ni mayúsculas: al hablar se pierden."""
    partes = re.split("([%_])", normalizar(str(patron)))
    patron = "".join({"%": ".*", "_": "."}.get(p, re.escape(p)) for p in partes)
    return re.fullmatch(patron, normalizar(str(texto or ""))) is not None


def _nombres(textos):
    """Como se llaman en la consulta: «Nota final (/10)» es nota_final_10."""
    nombres = []
    for i, texto in enumerate(textos, 1):
        nombre = "_".join(re.findall(r"[a-z0-9]+", normalizar(texto))) or f"columna_{i}"
        if nombre[0].isdigit() or nombre in RESERVADAS:
            nombre = f"c_{nombre}"
        nombres.append(f"{nombre}_{i}" if nombre in nombres else nombre)
    return nombres


def _nombra(pregunta, titulos):
    """«¿Cuánto vendió en marzo?» nombra la columna «MAR», y «¿cuánto vendió Marta?», no."""
    suyas, dichas = (re.findall(r"\w{3,}", normalizar(texto)) for texto in (" ".join(titulos), pregunta))
    return any(
        s == d or d in MESES and s == d[:3] or min(len(s), len(d)) > 3 and (s.startswith(d) or d.startswith(s))
        for s in suyas for d in dichas
    )


@functools.lru_cache(maxsize=1)
def _leer(ruta, _cambio):
    """Se suelen hacer varias preguntas seguidas del mismo archivo: si no cambió, no lo lee otra vez."""
    return [*lector.tablas(ruta)]


def _hojas(ruta):
    try:
        return _leer(ruta, ruta.stat().st_mtime_ns)
    except Exception:  # noqa: BLE001 - lo movieron o se dañó después de leerlo: quedan los trozos que ya se conocen
        return []


def _de_numeros(filas):
    """En qué columnas no hay textos."""
    columnas = enumerate(zip(*filas))
    return [i for i, valores in columnas if any(valores) and not any(isinstance(v, str) for v in valores)]


def _abrir(ruta, pregunta):
    """Devuelve la base, que solo vive en la memoria, cómo son sus tablas y cuáles filas entraron."""
    hojas, db, descripcion = _hojas(ruta), sqlite3.connect(":memory:"), []
    db.create_collation("parecido", _parecido)
    db.create_function("like", 2, _como, deterministic=True)

    def guardar(tabla, titulos, filas, para="{}, {} filas como estas"):
        columnas = _nombres(titulos)
        db.execute(f"CREATE TABLE {tabla}({', '.join(f'{c} COLLATE parecido' for c in columnas)})")
        # Con decimales: si no, para SQLite 7 / 2 son 3.
        decimales = ([float(v) if isinstance(v, int) else v for v in fila] for fila in filas)
        db.executemany(f"INSERT INTO {tabla} VALUES ({', '.join('?' * len(columnas))})", decimales)
        descripcion.append(para.format(f"{tabla}({', '.join(columnas)})", len(filas)) + ":")
        descripcion.extend(f"  {', '.join(map(repr, fila))}" for fila in filas[:3])
        for columna, valores in zip(columnas, zip(*filas)):  # sin verlos, no sabe que existe la fila «Utilidad neta»
            distintos = {v for v in valores if isinstance(v, str)}
            if 1 < len(distintos) <= MAX_VALORES and len(filas) > 3:
                descripcion.append(f"  {columna} es {', '.join(map(repr, sorted(distintos)))}")

    def primer_texto(fila):
        return normalizar(next((v for v in fila if isinstance(v, str)), ""))

    for tabla, (_, titulos, filas, _) in zip(_nombres(nombre for nombre, *_ in hojas), hojas):
        filas = [fila for fila in filas if not TOTALES.match(primer_texto(fila))]
        guardar(tabla, titulos, filas)
        numeros = _de_numeros(filas)
        # «¿En qué mes vendió más?» compara columnas, y para eso hace falta una fila por cada una. Si la pregunta ya nombra
        # la columna, esa otra tabla solo confunde al modelo.
        if len(numeros) > 2 and not _nombra(pregunta, [titulos[i] for i in numeros]):
            demas = [i for i in range(len(titulos)) if i not in numeros]
            guardar(f"{tabla}_por_columna", [*(titulos[i] for i in demas), "columna", "valor"], [
                [*(fila[i] for i in demas), titulos[i], fila[i]] for fila in filas for i in numeros if fila[i] is not None
            ], "{}, solo para sumar o comparar columnas entre sí: cada fila de arriba está aquí una vez por columna")
    cuales = "todas las filas" if all(todas for *_, todas in hojas) else f"solo las primeras {lector.MAX_TABLA} filas"
    return db, "\n".join(descripcion), cuales


def ideas(ruta):
    """Preguntas con una columna de verdad, para enseñar qué se le puede pedir."""
    for _, titulos, filas, _ in _hojas(ruta):
        if numeros := [titulos[i] for i in _de_numeros(filas) if not CLAVES.search(normalizar(titulos[i]))]:
            columna = numeros[-1]
            return ["¿Qué datos hay?", f"¿Cuál es el más alto en {columna}?", f"¿Cuál es el promedio de {columna}?"]
    return ["¿Qué datos hay?"]


def _sin_agrupar(consulta):
    """«SELECT vendedor, SUM(enero) FROM ventas» suma a todos y le pone un nombre cualquiera. SQLite no avisa."""

    def marcar(trozo):
        funcion, dentro = trozo.groups()
        suma = funcion in ("sum", "total", "count", "avg") or SUMA.search(dentro) and "select" not in dentro
        return "Σ" if suma else f"{funcion}·"

    texto, antes = " ".join(consulta.lower().split()), ""
    while texto != antes:  # cambia cada paréntesis por una marca, de adentro hacia afuera: puede traer otra consulta
        antes, texto = texto, re.sub(r"(\w*) ?\(([^()]*)\)", marcar, texto)
    columnas = texto.partition("select ")[2].partition(" from ")[0].split(",")
    sueltas = [c.strip() for c in columnas if re.fullmatch(r"(?:distinct )?[a-z_][\w.]*(?: as \w+)?", c.strip())]
    return sueltas if "group by" not in texto and any(map(SUMA.search, columnas)) else []


def _escribir(valor, dividio):
    if not isinstance(valor, float):
        return "nada" if valor is None else valor
    if abs(valor) >= 1:
        return f"{round(valor, 4):.15g}"
    # Si le llega «0.2652», así lo dice cuando le preguntan cuánto crecieron las ventas.
    return f"{valor:.4g}" + f" (o sea, {valor * 100:.4g} %)" * (dividio and valor != 0)


def consultar(pregunta, ruta, antes=""):
    """El resultado, escrito para el modelo que contesta. Vacío si la respuesta no está en esas tablas.

    `antes` es la pregunta anterior: «¿y en enero?» no se entiende sin ella.
    """
    db, descripcion, cuales = _abrir(ruta, f"{antes} {pregunta}")
    pedido = PEDIDO.format(tablas=descripcion, pregunta=pregunta, antes=antes and f"Antes preguntó: {antes}\n")
    mensajes = [{"role": "system", "content": INSTRUCCIONES}, {"role": "user", "content": pedido}]
    try:
        # Con una consulta, de una lista de notas contestaba las cédulas de todos.
        if descripcion and SOBRE_LA_TABLA.fullmatch(normalizar(pregunta)):
            return f"El archivo tiene estas tablas, con algunas filas de ejemplo:\n{descripcion}"
        for _ in range(2 if descripcion else 0):
            opciones = {"pensar": False, "temperature": 0, "num_predict": 400}
            escrito = ollama.chat(config.MODELOS["general"], mensajes, **opciones)["content"]
            if not (consulta := CONSULTA.search(escrito)):
                return ""
            limite = time.monotonic() + MAX_SEGUNDOS
            db.set_progress_handler(lambda: time.monotonic() > limite, 10_000)
            try:
                if sueltas := _sin_agrupar(consulta[0]):
                    raise sqlite3.Error(f"falta GROUP BY {', '.join(sueltas)}, así que suma a todos juntos")
                cursor = db.execute(consulta[0])
                filas = cursor.fetchmany(MAX_RESULTADO + 1)
            except sqlite3.Error as error:
                corregir = f"No funciona: {error}. Corrígela."
                mensajes += [{"role": "assistant", "content": escrito}, {"role": "user", "content": corregir}]
                continue
            usada = " ".join(consulta[0].split())
            if all(valor is None for fila in filas for valor in fila):  # la suma de ninguna fila es «nada»
                return f"{NINGUNA} de la tabla cumple con esta consulta: {usada}"
            titulos = [columna[0] for columna in cursor.description]
            lineas = [
                " | ".join(f"{t}: {_escribir(v, '/' in usada)}" for t, v in zip(titulos, fila)) for fila in filas[:MAX_RESULTADO]
            ]
            if len(filas) > MAX_RESULTADO:
                lineas.append("[hay más]")
            # Dicho así entiende que esa es la respuesta. Con «resultado de esta consulta: columna: ABR», la mitad de las
            # veces contestaba que necesitaba abrir el archivo.
            hecha, lista = f"{antes} {pregunta}".strip(), "\n".join(lineas)
            return f"Ya se calculó, con {cuales} de la tabla, la respuesta a «{hecha}»:\n{lista}\n(Consulta usada: {usada})"
        return ""
    finally:
        db.close()
