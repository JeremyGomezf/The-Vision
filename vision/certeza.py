"""¿De verdad lo sabe? Un modelo pequeño dice una fecha con la misma seguridad cuando la sabe que cuando la inventa.

Se le nota de dos maneras. Al escribir cada palabra calcula qué tan probable era, y si la inventa, alguna le salió dudosa: con una
sola consulta basta. Y si no se puede ver eso, cada vez que se la inventa dice una distinta: se le pide varias veces y se compara.
"""
import math
import re

from . import ollama
from .texto import normalizar

SOLO_EL_DATO = "Contesta solo con el dato, en pocas palabras. Si no lo sabes, contesta: no sé."
NO_SE = re.compile(r"\bno (?:(?:l[oa]|te) )*(?:se|tengo|puedo|conozco|recuerdo|hay)\b|\bdesconoz?c\w+")
# La palabra que menos segura le salió. De 64 datos, los 39 que pasaban de aquí estaban bien; de los otros 25, 9.
SEGURO = 0.998
COMPLETA = "Completa con el dato exacto, en pocas palabras."
CONOCE = 0.84  # «la fotosíntesis es…» le sale de corrido; «la Metrovía es…», a tropezones
SOBRAN = set("el la los las un una de del en y a al por fue es era son".split())


def _clave(dato):
    """Lo que importa: «En 1939» y «1 de septiembre de 1939» dicen el mismo año. Vacío, si contestó que no sabe."""
    dato = normalizar(dato)
    return frozenset() if NO_SE.search(dato) else frozenset(re.findall(r"\w+", dato)) - SOBRAN


def _iguales(uno, otro):
    return bool(uno and otro) and (uno <= otro or otro <= uno)


def _el_mas_dicho(datos):
    """Devuelve (el dato que más se repite, cuántas veces)."""
    claves = [_clave(dato) for dato in datos]
    votos = [sum(_iguales(clave, otra) for otra in claves) for clave in claves]
    return datos[votos.index(max(votos))], max(votos)


def _seguridades(mensaje):
    """Qué tan probable era cada palabra que escribió, de 0 a 1."""
    return [math.exp(pedazo["logprob"]) for pedazo in mensaje.get("logprobs") or () if re.search(r"\w", pedazo["token"])]


def _dato(mensaje):
    return " ".join((mensaje.get("content") or "").split()).strip(" .")


def de_una(modelo, pregunta):
    """(dato, qué tan seguro está, de 0 a 1) con una sola consulta: menos de un segundo. («», 0) si dice que no lo sabe."""
    mensaje = ollama.chat(
        modelo, [{"role": "system", "content": SOLO_EL_DATO}, {"role": "user", "content": pregunta}], pensar=False, logprobs=True,
        temperature=0, num_predict=24,
    )
    dato = _dato(mensaje)
    return (dato, min(_seguridades(mensaje), default=0.0)) if _clave(dato) else ("", 0.0)


def conoce(modelo, cosa):
    """Si sabe qué es «la fotosíntesis»: se le pide completar «la fotosíntesis es», y se mira si duda."""
    mensaje = ollama.chat(
        modelo, [{"role": "system", "content": COMPLETA}, {"role": "user", "content": f"{cosa} es"}], pensar=False, logprobs=True,
        temperature=0, num_predict=12,
    )
    seguridades = _seguridades(mensaje)
    return bool(seguridades) and math.prod(seguridades) ** (1 / len(seguridades)) >= CONOCE


def comprobar(modelo, pregunta, historial=()):
    """Devuelve (dato, seguro): («1820», True) si siempre dice lo mismo, («1925», False) si casi siempre, o (None, False).

    Con tres veces basta si coinciden todas o ninguna. Si coinciden dos, se le pregunta dos más.
    """
    antes = [m for m in historial if m["role"] in ("user", "assistant") and m.get("content")][-2:]  # «¿y cuándo murió?»
    mensajes = [
        {"role": "system", "content": SOLO_EL_DATO}, *({"role": m["role"], "content": m["content"][:300]} for m in antes),
        {"role": "user", "content": pregunta},
    ]
    datos = []
    while len(datos) < 5:
        # Con la temperatura en 1 se le nota la duda: con 0.6 repetía el mismo invento casi el triple de veces.
        respuesta = ollama.chat(modelo, mensajes, pensar=False, temperature=1, num_predict=24)
        datos.append(_dato(respuesta))
        if not _clave(datos[0]):
            return None, False  # si de entrada dice que no sabe, no hace falta insistir
        dato, veces = _el_mas_dicho(datos)
        if len(datos) == 3 and veces != 2:
            return (dato, True) if veces == 3 else (None, False)
    return (dato, False) if veces >= 4 else (None, False)
