"""Equipo de modelos locales: uno planifica, otro programa y otro revisa.

Si el programa falla al ejecutarse, el error vuelve al que programa para que lo corrija."""
import re

from . import config, herramientas, ollama

RONDAS = 2  # veces que el revisor puede pedir cambios antes de ejecutar
INTENTOS = 3  # versiones que se prueban como máximo


def _preguntar(rol, instruccion, texto):
    mensajes = [{"role": "system", "content": instruccion}, {"role": "user", "content": texto}]
    return ollama.chat(config.MODELOS[rol], mensajes).get("content", "")


def extraer_codigo(texto):
    bloque = re.search(r"```[\w+#-]*\n(.*?)```", texto, re.DOTALL)
    return (bloque.group(1) if bloque else texto).strip() + "\n"


def _programar(pedido):
    return extraer_codigo(_preguntar(
        "codigo",
        "Escribe un solo archivo Python completo, en un bloque de código, sin explicaciones. "
        "Usa solo la librería estándar.",
        pedido))


def error_de_sintaxis(codigo):
    """Lo detecta sin ejecutar nada. Devuelve None si el código está bien escrito."""
    try:
        compile(codigo, "programa", "exec")
    except (SyntaxError, ValueError) as error:
        return f"{type(error).__name__}: {error}"
    return None


def _probar(archivo, codigo, aprobar, avisar):
    """Guarda y ejecuta, con un permiso para cada cosa. Devuelve (mensaje final, error a corregir)."""
    guardado = herramientas.usar("escribir", {"archivo": archivo, "contenido": codigo}, aprobar)
    if not guardado.startswith("guardado"):
        return guardado, None
    # El código completo se acaba de mostrar al pedir permiso para guardarlo.
    if not aprobar("ejecutar_python", {"archivo": archivo, "código": "el que acabas de guardar"}):
        return f"{guardado}. No se ejecutó.", None
    avisar("ejecutando (Ctrl+C lo detiene)\n")
    resultado = herramientas.correr(archivo)
    if resultado.cancelada or not resultado.fallo:
        return f"\n{guardado}. " + ("Lo detuviste." if resultado.cancelada else "Terminó sin errores."), None
    return None, f"El programa {resultado.fallo}.\nSalida:\n{resultado.salida[-2000:]}"


def crear(archivo, pedido, aprobar, avisar=print):
    avisar(f"1/3 planificando con {config.MODELOS['general']}")
    plan = _preguntar("general", "Haz un plan corto, en pasos, para programar lo pedido.", pedido)
    base = f"Pedido: {pedido}\n\nPlan:\n{plan}"

    avisar(f"2/3 programando con {config.MODELOS['codigo']}")
    codigo = _programar(base)

    for ronda in range(1, RONDAS + 1):
        avisar(f"3/3 revisando con {config.MODELOS['revisor']} (ronda {ronda})")
        critica = _preguntar(
            "revisor",
            "Revisa el código contra el pedido. Si no hay errores responde solo APROBADO. Si hay, lístalos.",
            f"Pedido: {pedido}\n\nCódigo:\n{codigo}",
        )
        if critica.strip().upper().startswith("APROBADO"):
            break
        avisar("el revisor encontró problemas, corrigiendo")
        codigo = _programar(f"{base}\n\nCódigo actual:\n{codigo}\nCorrige esto:\n{critica}")

    for intento in range(1, INTENTOS + 1):
        final, error = None, error_de_sintaxis(codigo)
        if not error:
            final, error = _probar(archivo, codigo, aprobar, avisar)
        if not error:
            return final
        avisar(f"\nintento {intento} de {INTENTOS}: {error.splitlines()[0]}")  # el resto ya se vio
        if intento == INTENTOS:
            break
        avisar(f"\ncorrigiendo con {config.MODELOS['codigo']}")
        nuevo = _programar(f"{base}\n\nCódigo actual:\n{codigo}\n\nAl probarlo falló:\n{error}\n\nCorrígelo.")
        if nuevo == codigo:
            return "Me detuve: el modelo repitió el mismo código sin corregir el error."
        codigo = nuevo
    return f"No logré que funcione en {INTENTOS} intentos. Prueba con un pedido más concreto u otro modelo."
