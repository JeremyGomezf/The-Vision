"""Equipo de modelos locales: uno planifica, otro programa y otro revisa.

Un programa no se da por bueno porque «se ve bien»: se ejecuta con ejemplos que la persona aprobó.
Si falla o muestra otra cosa, el resultado real vuelve al que programa para que lo corrija.
"""
import contextlib
import json
import re
from dataclasses import dataclass

from . import agente, config, ejecucion, herramientas, lector, ollama, texto

RONDAS = 2  # veces que el revisor puede pedir cambios antes de ejecutar
INTENTOS = 3  # versiones que se prueban como máximo
MAX_EJEMPLOS = 3
SALIDA_PARA_CORREGIR = 2000  # caracteres del error que recibe el modelo
MUESTRA = 1000  # caracteres que ve de cada archivo que nombra el pedido

# «Hazme un juego de adivinar un número», ya sin tildes ni signos.
_HAZ = (
    r"(?:(?:me )?(?:puedes|podrias) |(?:quiero|necesito) que (?:me )?)?"
    r"(?:haz|hazme|hacer|hacerme|hagas|crea|creame|crear|crearme|crees|programa|programame|programar|programes"
    r"|escribe|escribeme|escribir|escribas) "
)
PEDIDO = re.compile(
    _HAZ + r"(?:(?:un |una )?(?:nuevo |nueva |pequeno |pequena )?"
    r"(?:programa|programita|juego|script|calculadora|algo en python)\b"
    r"|(?=.*\b(?:en la|de|por) consola\b(?! de\b)))"  # «una lista de tareas en la consola»
)
# Si cambia cada vez, no hay ejemplo que valga: para cumplirlo, fijaría el número que hay que adivinar.
AZAR = re.compile(r"\bazar\b|\baleatori|\brandom")
DATOS = re.compile(r"\b(?:csv|tsv|json|xlsx)\b|\.txt\b", re.IGNORECASE)  # el pedido habla de un archivo que hay que leer
FILA = re.compile(r"\S *[,;\t|] *\S")  # «Ana,8,9»: así es un archivo, no lo que alguien escribe con el teclado
SIN_IMPORTANCIA = set(
    "a al algo con consola de del donde el en la las lo los me mi mis para por programa programita pueda python que se "
    "su un una y".split()
)

PROGRAMAR = (
    "Escribe un solo archivo Python completo, en un bloque de código, sin explicaciones. "
    "Usa solo la librería estándar."
)
PROPONER_EJEMPLOS = (
    "Propón hasta 3 ejemplos para comprobar un programa de consola. Responde solo con JSON, con esta forma:\n"
    '[{"entrada": ["Ana"], "debe_mostrar": ["Ana"]}]\n'
    "«entrada» es lo que la persona escribe con el teclado, un dato por línea y en orden; si el programa lee un "
    "archivo, lo que hay en el archivo no va ahí. «debe_mostrar» son "
    "los datos clave que tienen que aparecer en pantalla: números o palabras sueltas, nunca frases completas. "
    "Haz las cuentas con cuidado. Si el resultado depende del azar, la hora, internet o una ventana, responde []."
)


@dataclass(frozen=True)
class Ejemplo:
    entrada: tuple  # lo que se escribe con el teclado, línea por línea
    debe_mostrar: tuple  # textos o números que tienen que aparecer

    def __str__(self):
        muestra = " y ".join(f"«{t}»" for t in self.debe_mostrar)
        if not self.entrada:
            return f"sin escribir nada, muestra {muestra}"
        return f"si escribes {', '.join(f'«{linea}»' for linea in self.entrada)}, muestra {muestra}"


def archivo_para(frase):
    """Si la frase pide un programa, devuelve un nombre de archivo que todavía no exista. Si no, None."""
    frase = " ".join(re.findall(r"\w+", texto.normalizar(frase)))
    if not (pedido := PEDIDO.match(frase)):
        return None
    que = frase[frase.rindex(" ", 0, pedido.end()):]
    palabras = [p for p in que.split() if p not in SIN_IMPORTANCIA][:3]
    nombre = "_".join(palabras) or "programa"
    libres = (f"{nombre}{numero}.py" for numero in ("", *(f"_{n}" for n in range(2, 1000))))
    return next(archivo for archivo in libres if not herramientas.resolver(archivo).exists())


def _preguntar(rol, instruccion, pedido):
    mensajes = [{"role": "system", "content": instruccion}, {"role": "user", "content": pedido}]
    # Con cada pedazo que llega se revisa si la persona lo detuvo desde la ventana.
    respuesta = ollama.chat(config.MODELOS[rol], mensajes, al_token=lambda _: ejecucion.revisar())
    return (respuesta.get("content") or "").replace("\r\n", "\n")


def _programar(pedido):
    return texto.extraer_codigo(_preguntar("codigo", PROGRAMAR, pedido))


def _lineas(valor, maximo):
    """Acepta un texto, un número o una lista de ellos. Devuelve None si es otra cosa."""
    valores = valor if isinstance(valor, list) else [valor]
    if any(isinstance(v, bool) or not isinstance(v, (str, int, float)) for v in valores):
        return None
    lineas = [linea.strip() for v in valores for linea in str(v).split("\n")]
    return tuple(lineas) if len(lineas) <= maximo and all(len(linea) <= 200 for linea in lineas) else None


def _ejemplo(dato):
    if not isinstance(dato, dict):
        return None
    entrada = _lineas(dato.get("entrada", []), maximo=20)
    debe_mostrar = tuple(filter(None, _lineas(dato.get("debe_mostrar"), maximo=5) or ()))
    return Ejemplo(entrada, debe_mostrar) if entrada is not None and debe_mostrar else None


def leer_ejemplos(respuesta):
    """Busca la última lista JSON válida: antes puede haber borradores. Lo que no tenga la forma se ignora."""
    respuesta, encontrados = respuesta[-8000:], []
    decodificador = json.JSONDecoder()
    for corchete in re.finditer(r"\[", respuesta):
        try:
            datos, _ = decodificador.raw_decode(respuesta, corchete.start())
        except (ValueError, RecursionError):
            continue
        encontrados = [e for e in map(_ejemplo, datos) if e] or encontrados
    return encontrados[:MAX_EJEMPLOS]


def error_de_sintaxis(codigo):
    """Lo detecta sin ejecutar nada. Devuelve None si el código está bien escrito."""
    if not codigo.strip():
        return "El código está vacío."
    try:
        compile(codigo, "programa", "exec")
    except (SyntaxError, ValueError) as error:
        return f"{type(error).__name__}: {error}"
    return None


def _comprobar(ruta, ejemplos):
    """Ejecuta los ejemplos en orden. Devuelve (qué salió mal, si la persona lo detuvo)."""
    for ejemplo in ejemplos:
        resultado = ejecucion.correr(ruta, "".join(f"{linea}\n" for linea in ejemplo.entrada))
        if resultado.cancelada:
            return None, True
        faltan = [t for t in ejemplo.debe_mostrar if not texto.muestra(resultado.salida, t)]
        if not faltan and "EOFError: EOF when reading a line" in resultado.salida:
            continue  # ya mostró todo y solo esperaba más datos, como hace un menú
        if resultado.fallo or faltan:
            motivo = f"el programa {resultado.fallo}" if resultado.fallo else f"no apareció «{faltan[0]}»"
            salida = resultado.salida[-SALIDA_PARA_CORREGIR:] or "(nada)"
            return f"No cumplió un ejemplo: {motivo}.\nEjemplo: {ejemplo}.\nMostró:\n{salida}", False
    return None, False


def _probar(archivo, codigo, ejemplos, aprobar, avisar):
    """Guarda y ejecuta, con un permiso para cada cosa. Devuelve (mensaje final, error a corregir)."""
    if error := error_de_sintaxis(codigo):
        avisar(f"\n{error}")
        return None, error
    guardado = herramientas.usar("escribir", {"archivo": archivo, "contenido": codigo}, aprobar)
    if not guardado.startswith("guardado"):
        return guardado, None
    ruta, logro = herramientas.resolver(archivo), ""
    permiso = {"archivo": archivo, "código": "el que acabas de aprobar"}
    if ejemplos:
        permiso["veces"] = f"{len(ejemplos)} con los ejemplos y una contigo"
    permiso |= herramientas.advertencia(codigo, ruta.parent)
    if not herramientas.autorizar("ejecutar_python", permiso, aprobar):
        return f"{guardado}. No se ejecutó.", None

    if ejemplos:
        error, detenido = _comprobar(ruta, ejemplos)
        if detenido:
            return f"{guardado}. Lo detuviste.", None
        if error:
            avisar(f"\n{error}")  # los ejemplos corren sin mostrarse: aquí se ve qué pasó
            return None, error
        logro = f"Cumplió los ejemplos ({len(ejemplos)}). "
        avisar(logro + "Ahora pruébalo tú.")
    avisar("ejecutando (Ctrl+C lo detiene)\n")
    resultado = ejecucion.correr(ruta)
    if resultado.cancelada or not resultado.fallo:
        final = f"El programa {resultado.fallo}." if resultado.fallo else "Terminó sin errores."
        return f"\n{guardado}. {logro}{final}", None
    return None, f"El programa {resultado.fallo}.\nMostró:\n{resultado.salida[-SALIDA_PARA_CORREGIR:]}"


def _hasta_que_funcione(archivo, codigo, base, ejemplos, aprobar, avisar):
    """Prueba, corrige y vuelve a probar. Devuelve (mensaje, si el archivo quedó en buen estado)."""
    motivo = f"No logré que funcione del todo en {INTENTOS} intentos."
    for intento in range(1, INTENTOS + 1):
        final, error = _probar(archivo, codigo, ejemplos, aprobar, avisar)
        if not error:
            return final, final.strip().startswith("guardado")
        avisar(f"\nintento {intento} de {INTENTOS}: no funcionó")
        if intento == INTENTOS:
            break
        avisar(f"\ncorrigiendo con {config.MODELOS['codigo']}")
        nuevo = _programar(f"{base}\n\nCódigo actual:\n{codigo}\n\nAl probarlo falló:\n{error}\n\nCorrígelo.")
        if nuevo == codigo:
            motivo = "Me detuve: el modelo repitió el mismo código sin corregir el error."
            break
        codigo = nuevo
    if herramientas.resolver(archivo).is_file():  # si ni siquiera estaba bien escrito, no se guardó
        motivo += f" Lo último quedó en {archivo}: pruébalo y dime qué cambiar, o pídelo con más detalle."
    return motivo, False


def _creible(ejemplo, base, filas):
    """Le quita lo que haría fallar a un programa que está bien. Devuelve None si no queda nada que comprobar.

    El modelo escribe con el teclado las filas del archivo que lee el programa, e inventa mensajes que nadie pidió.
    """
    entrada = ejemplo.entrada
    if sum(linea in filas for linea in entrada) > 1 or DATOS.search(base) and any(map(FILA.search, entrada)):
        if not filas or not filas.issubset(entrada):
            return None
        entrada = ()  # es justo lo que ya tiene el archivo
    sabido = "\n".join([base, *entrada])
    seguros = [t for t in ejemplo.debe_mostrar if re.search(r"\d", t) or texto.contiene(sabido, t)]
    debe_mostrar = tuple(t for t in seguros if not t.endswith(("...", "…")))  # «0.666…» no se puede comparar
    return Ejemplo(entrada, debe_mostrar) if debe_mostrar else None


def _pedir_ejemplos(base, filas, aprobar, avisar):
    """La persona decide si los ejemplos son correctos: el modelo puede equivocarse en una cuenta."""
    avisar(f"proponiendo ejemplos con {config.MODELOS['general']}")
    propuestos = leer_ejemplos(_preguntar("general", PROPONER_EJEMPLOS, base))
    ejemplos = [e for propuesto in propuestos if (e := _creible(propuesto, base, filas))]
    if ejemplos and aprobar(
        "probar_con_ejemplos", {f"ejemplo {n}": herramientas.visible(e) for n, e in enumerate(ejemplos, 1)}
    ):
        return ejemplos
    return []


def _muestras(pedido, menos):
    """(nombre, cómo empieza) de los archivos que nombra: sin verlos, se imagina las columnas y el programa no sirve."""
    for nombre in herramientas.nombres():
        if nombre != menos and texto.contiene(pedido, nombre.rsplit("/", 1)[-1]):
            with contextlib.suppress(OSError, ValueError):  # no es de texto, por ejemplo una foto
                yield nombre, lector.leer_texto(herramientas.resolver(nombre))[0][:MUESTRA]


def crear(archivo, pedido, aprobar, avisar=print):
    """Crea el programa, o lo modifica si ya existe."""
    try:
        return _crear(archivo, pedido, aprobar, avisar)
    except KeyboardInterrupt:
        return "Lo detuviste."


def _crear(archivo, pedido, aprobar, avisar):
    try:
        ruta = herramientas.resolver(archivo)
        original = ruta.read_bytes() if ruta.is_file() else None
        actual = lector.leer_texto(ruta)[0] if original is not None else ""
        muestras = list(_muestras(pedido, archivo))
    except (OSError, ValueError) as error:
        return f"error: {error}"
    if original is not None:
        if len(actual) > config.CONTEXTO:  # con unos 3 caracteres por token, ya ocupa un tercio
            return f"{archivo} es demasiado largo para este modelo. Sube VISION_CONTEXTO o divide el programa."
        avisar(f"{archivo} ya existe: voy a modificarlo")
        pedido = (
            f"Modifica este programa: {pedido}\nDevuelve el archivo completo y conserva lo que ya hacía."
            f"\n\nPrograma actual:\n{actual}"
        )

    filas = {linea.strip() for _, comienzo in muestras for linea in comienzo.splitlines()} - {""}
    pedido += "".join(f"\n\n{n} ya existe y empieza así. {agente.como_informacion(c, pedido)}" for n, c in muestras)
    avisar(f"1/3 planificando con {config.MODELOS['general']}")
    plan = _preguntar("general", "Haz un plan corto, en pasos, para programar lo pedido.", pedido)
    base = f"Pedido: {pedido}\n\nPlan:\n{plan}"
    ejemplos = []
    if AZAR.search(texto.normalizar(base)):
        avisar("depende del azar, así que no hay ejemplos que valgan: lo pruebas tú")
    else:
        ejemplos = _pedir_ejemplos(base, filas, aprobar, avisar)
    if ejemplos:
        base += "\n\nTiene que cumplir estos ejemplos:\n" + "\n".join(f"- {e}" for e in ejemplos)

    avisar(f"2/3 programando con {config.MODELOS['codigo']}")
    codigo = _programar(base)

    for ronda in range(1, RONDAS + 1):
        avisar(f"3/3 revisando con {config.MODELOS['revisor']} (ronda {ronda})")
        critica = _preguntar(
            "revisor",
            "Revisa el código contra el pedido. Si no hay errores responde solo APROBADO. Si hay, lístalos.",
            f"{base}\n\nCódigo:\n{codigo}",
        )
        if re.match(r"\W*APROBADO", critica, re.IGNORECASE):  # también «**Aprobado**»
            break
        avisar("el revisor encontró problemas, corrigiendo")
        codigo = _programar(f"{base}\n\nCódigo actual:\n{codigo}\nCorrige esto:\n{critica}")

    try:
        mensaje, listo = _hasta_que_funcione(archivo, codigo, base, ejemplos, aprobar, avisar)
    except (ollama.ErrorModelo, OSError) as error:
        mensaje, listo = str(error), False
    except KeyboardInterrupt:
        mensaje, listo = "Lo detuviste.", False
    if not listo and original is not None and (not ruta.is_file() or ruta.read_bytes() != original):
        avisar(f"\n{mensaje}")
        if herramientas.autorizar("volver_a_la_version_anterior", {"archivo": archivo}, aprobar):
            ruta.write_bytes(original)
            return f"{archivo} quedó como estaba."
        return f"{archivo} quedó con la última versión, que falla."
    return mensaje
