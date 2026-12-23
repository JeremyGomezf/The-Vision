"""Equipo de modelos locales: uno planifica, otro programa y otro revisa.

Un programa no se da por bueno porque «se ve bien»: se ejecuta con ejemplos que la persona aprobó.
Si falla o muestra otra cosa, el resultado real vuelve al que programa para que lo corrija.
"""
import json
import re
from dataclasses import dataclass

from . import config, ejecucion, herramientas, ollama, texto

RONDAS = 2  # veces que el revisor puede pedir cambios antes de ejecutar
INTENTOS = 3  # versiones que se prueban como máximo
MAX_EJEMPLOS = 3
BLOQUE = re.compile(r"(?:^[ \t]*```[^\n`]*|```[\w+#-]*)\n(.*?)(?:^[ \t]*```|\Z)", re.DOTALL | re.MULTILINE)
SALIDA_PARA_CORREGIR = 2000  # caracteres del error que recibe el modelo

PROGRAMAR = (
    "Escribe un solo archivo Python completo, en un bloque de código, sin explicaciones. "
    "Usa solo la librería estándar."
)
PROPONER_EJEMPLOS = (
    "Propón hasta 3 ejemplos para comprobar un programa de consola. Responde solo con JSON, con esta forma:\n"
    '[{"entrada": ["Ana"], "debe_mostrar": ["Ana"]}]\n'
    "«entrada» es lo que la persona escribe con el teclado, un dato por línea y en orden. «debe_mostrar» son "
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


def _preguntar(rol, instruccion, pedido):
    mensajes = [{"role": "system", "content": instruccion}, {"role": "user", "content": pedido}]
    return (ollama.chat(config.MODELOS[rol], mensajes).get("content") or "").replace("\r\n", "\n")


def extraer_codigo(respuesta):
    """El bloque más largo: algunos modelos añaden después otro corto con un ejemplo de uso."""
    return max(BLOQUE.findall(respuesta), key=len, default=respuesta).strip().removesuffix("```").rstrip() + "\n"


def _programar(pedido):
    return extraer_codigo(_preguntar("codigo", PROGRAMAR, pedido))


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
            return "Me detuve: el modelo repitió el mismo código sin corregir el error.", False
        codigo = nuevo
    return f"No logré que funcione en {INTENTOS} intentos. Prueba con un pedido más concreto u otro modelo.", False


def _pedir_ejemplos(base, aprobar, avisar):
    """La persona decide si los ejemplos son correctos: el modelo puede equivocarse en una cuenta."""
    avisar(f"proponiendo ejemplos con {config.MODELOS['general']}")
    ejemplos = leer_ejemplos(_preguntar("general", PROPONER_EJEMPLOS, base))
    if ejemplos and aprobar(
        "probar_con_ejemplos", {f"ejemplo {n}": herramientas.visible(e) for n, e in enumerate(ejemplos, 1)}
    ):
        return ejemplos
    return []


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
        actual = herramientas.leer_texto(ruta)[0] if original is not None else ""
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

    avisar(f"1/3 planificando con {config.MODELOS['general']}")
    plan = _preguntar("general", "Haz un plan corto, en pasos, para programar lo pedido.", pedido)
    base = f"Pedido: {pedido}\n\nPlan:\n{plan}"
    ejemplos = _pedir_ejemplos(base, aprobar, avisar)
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
