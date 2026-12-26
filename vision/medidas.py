"""Pasar de una medida a otra: libras, pies, galones, grados. El modelo decía que 300 libras son 0.66 quintales."""
import re

from .texto import NUMEROS, normalizar

# Cuánto vale cada una en la primera de su grupo. El quintal y la arroba son los de América: 100 y 25 libras.
GRUPOS = (
    {"metro": 1, "m": 1, "kilometro": 1000, "km": 1000, "centimetro": 0.01, "cm": 0.01, "milimetro": 0.001, "mm": 0.001,
     "pulgada": 0.0254, "pie": 0.3048, "yarda": 0.9144, "milla": 1609.344},
    {"gramo": 1, "g": 1, "gr": 1, "kilo": 1000, "kilogramo": 1000, "kg": 1000, "miligramo": 0.001, "mg": 0.001, "libra": 453.59237,
     "lb": 453.59237, "onza": 28.349523125, "oz": 28.349523125, "arroba": 11339.80925, "quintal": 45359.237, "tonelada": 1e6},
    {"litro": 1, "l": 1, "mililitro": 0.001, "ml": 0.001, "galon": 3.785411784, "taza": 0.24, "cucharada": 0.015, "cucharadita": 0.005},
    {"m2": 1, "km2": 1e6, "hectarea": 10_000},
    {"segundo": 1, "minuto": 60, "hora": 3600, "dia": 86_400, "semana": 604_800},
    {"mega": 1, "megabyte": 1, "mb": 1, "giga": 1024, "gigabyte": 1024, "gb": 1024, "tera": 1024**2, "terabyte": 1024**2, "tb": 1024**2,
     "kilobyte": 1 / 1024, "kb": 1 / 1024},
    {"km/h": 1, "m/s": 3.6, "mph": 1.609344},
    {"celsius": 1, "fahrenheit": 5 / 9},  # además, sus ceros no coinciden
)
GRADOS = GRUPOS[-1]
LARGAS = (
    (r"(?:grados )?(?:celsius|centigrados|c)|°c", "celsius"), (r"(?:grados )?(?:fahrenheit|f)|°f", "fahrenheit"),
    (r"kilometros? cuadrados?", "km2"), (r"metros? cuadrados?", "m2"),
    (r"(?:kilometros?|km) por hora", "km/h"), (r"metros? por segundo", "m/s"), (r"millas? por hora", "mph"),
)
PARTES = {"medio": 0.5, "media": 0.5, "cuarto": 0.25, "un cuarto": 0.25}  # «tres horas y cuarto»
PREGUNTAS = tuple(re.compile(rf"[^\w-]*(?:(?:y|oye|a ver|dime)\W+)*{forma}\W*", re.IGNORECASE) for forma in (
    r"cu[aá]nt[oa]s? (?P<a>.+?) (?:son|es|hay en|tienen?|equivalen? a) (?P<de>.+?)",
    r"(?:convierte|convertir|pasa|pasar)(?:me)? (?P<de>.+?) (?:a|en) (?P<a>.+?)",
    r"(?:(?:a )?cu[aá]nto (?:es|son|pesan?|miden?|equivalen?) )?(?P<de>.+?) (?:a|en) (?P<a>.+?)",  # «250 gramos a onzas»
))


def _unidad(nombre):
    """(grupo, cuánto vale), o None: «libras», «galones», «grados centígrados»."""
    nombre = normalizar(nombre)
    for larga, corta in LARGAS:
        if re.fullmatch(larga, nombre):
            nombre = corta
    formas = [nombre, *(nombre.removesuffix(plural) for plural in ("s", "es") if nombre.endswith(plural))]
    return next(((grupo, grupo[forma]) for grupo in GRUPOS for forma in formas if forma in grupo), None)


def _numero(dicho):
    """«3», «2,5», «tres» o «media». «1,000» puede ser mil o uno: None, y que decida el modelo."""
    if re.fullmatch(r"-?\d+(?:[.,]\d{1,2}|\.\d{4,})?", dicho):
        return float(dicho.replace(",", "."))
    return PARTES.get(dicho, NUMEROS.get(dicho))


def _cantidad(texto):
    """«5 pies y 7 pulgadas», «media libra» o «3 kilos y medio»: (grupo, cuánto en la primera de su grupo), o None."""
    total, grupo, vale = 0, None, 0
    for parte in re.split(r"\s+y\s+|,\s+", normalizar(texto)):
        if grupo and parte in PARTES:
            total += PARTES[parte] * vale
            continue
        dicha = re.fullmatch(r"(-?[\d.,]*\d|\w+)\s*(\D.*)", parte)
        numero, unidad = (_numero(dicha[1]), _unidad(dicha[2])) if dicha else (None, None)
        if numero is None or not unidad or grupo not in (None, unidad[0]):
            return None
        grupo, vale = unidad
        total += (numero - 32 if grupo is GRADOS and vale != 1 else numero) * vale
    return grupo, total


def convertir(texto):
    """«¿Cuántas onzas son 250 gramos?» o «250 gramos a onzas»: (lo que preguntan, «8.82 onzas»), o None."""
    for forma in PREGUNTAS:
        if (dicho := forma.fullmatch(texto)) and (de := _cantidad(dicho["de"])) and (a := _unidad(dicho["a"])) and a[0] is de[0]:
            valor = de[1] / a[1] + 32 * (a[0] is GRADOS and a[1] != 1)
            corto = f"{valor:.2f}" if abs(valor) >= 1 else f"{valor:.3g}"
            corto = corto.rstrip("0").rstrip(".") if "." in corto else corto
            pies, pulgadas = divmod(round(valor * 12), 12)
            aparte = f", o sea {pies} pies y {pulgadas} pulgadas" if a[1] == 0.3048 and "." in corto and valor > 1 else ""
            return dicho["de"], f"{corto} {dicho['a']}{aparte}"
    return None


def medida_directa(texto):
    """La respuesta, si solo preguntan eso; si no, None."""
    if not (dada := convertir(texto)):
        return None
    return f"{dada[0][0].upper()}{dada[0][1:]} son {dada[1]}."
