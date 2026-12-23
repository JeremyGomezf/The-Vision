"""Equipo de modelos locales: uno planifica, otro programa y otro revisa."""
import re

from . import config, herramientas, ollama

RONDAS = 2


def _preguntar(rol, instruccion, texto):
    mensajes = [{"role": "system", "content": instruccion}, {"role": "user", "content": texto}]
    return ollama.chat(config.MODELOS[rol], mensajes).get("content", "")


def extraer_codigo(texto):
    bloque = re.search(r"```[\w+#-]*\n(.*?)```", texto, re.DOTALL)
    return (bloque.group(1) if bloque else texto).strip() + "\n"


def _programar(pedido):
    return extraer_codigo(_preguntar(
        "codigo", "Escribe un solo archivo Python completo, en un bloque de código, sin explicaciones.", pedido))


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

    avisar("\n" + codigo)
    guardado = herramientas.usar("escribir", {"archivo": archivo, "contenido": codigo}, aprobar)
    if not guardado.startswith("guardado"):
        return guardado
    salida = herramientas.usar("ejecutar_python", {"archivo": archivo}, aprobar)
    return f"{guardado}\n{salida}"
