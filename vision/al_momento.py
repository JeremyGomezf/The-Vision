"""Lo que cambia a cada rato y tiene un servicio abierto que lo dice: el clima y el cambio de moneda. Lo contesta sin modelo.

El clima es de Open-Meteo y el cambio, de ExchangeRate-API: los dos son gratis para uso personal, sin cuenta ni clave, y solo
piden que se diga de dónde salió. Solo sale el nombre de la ciudad, o nada.
"""
import json
import re
from datetime import date
from urllib.parse import urlencode

from . import internet
from .texto import DIAS, normalizar

DEL_CLIMA, DEL_CAMBIO = "https://open-meteo.com/", "https://www.exchangerate-api.com"
QUE_CIUDAD = "¿De qué ciudad?"

# --- El clima

_CUANDO = r"(?:hoy|ahora(?: mismo)?|manana|esta (?:noche|tarde|semana)|pasado manana|el fin de semana|este fin de semana)"
PIDE_CLIMA = re.compile(
    rf"\W*(?:(?:y|oye|dime|a ver|sabes)\W+)*(?:(?:que|como|cual es|cuanto) )?(?:(?:esta |va a estar |sera )?(?:el |la )?(?:clima|pronostico(?: del (?:clima|tiempo))?|temperatura)"
    rf"|(?:el )?tiempo (?:hace|hara|va a hacer)|(?:va a|puede) llover|llovera|llueve|esta lloviendo|(?:hace|hara) (?:mucho )?(?:calor|frio|sol)|(?:necesito|llevo) paraguas)"
    rf"(?: (?:hace|hay|hara|va a hacer|tenemos|tiene))?(?: (?:de|para|en))?(?: {_CUANDO})?(?: (?:en|de|para)(?: la ciudad de)? (?P<donde>[^\W\d][\w .'-]{{1,40}}?))?(?: {_CUANDO})?\W*"
)
_NO_ES_LUGAR = re.compile(r"(?:mi|la|el|tu|un|una|los|las) (?:pc|procesador|cpu|laptop|computadora|horno|cuerpo|selva|costa|sierra|amazonia|desierto|region\w*|planeta|tierra|sol)\b.*|aqui|hoy|manana")
_CIELO = {
    0: "despejado", 1: "casi despejado", 2: "algo nublado", 3: "nublado", 45: "con niebla", 48: "con niebla", 51: "con llovizna", 53: "con llovizna",
    55: "con llovizna", 56: "con llovizna helada", 57: "con llovizna helada", 61: "con lluvia ligera", 63: "con lluvia", 65: "con lluvia fuerte",
    66: "con lluvia helada", 67: "con lluvia helada", 71: "con nieve", 73: "con nieve", 75: "con mucha nieve", 77: "con nieve", 80: "con chubascos",
    81: "con chubascos", 82: "con chubascos fuertes", 85: "con nieve", 86: "con nieve", 95: "con tormenta", 96: "con tormenta y granizo", 99: "con tormenta y granizo",
}


def _json(direccion, **datos):
    try:
        return json.loads(internet.bajar(f"{direccion}?{urlencode(datos)}", espera=8))
    except json.JSONDecodeError as error:
        raise ValueError("ese servicio contestó algo que no entiendo") from error


def _clima(donde, normal):
    lugares = _json("https://geocoding-api.open-meteo.com/v1/search", name=donde.strip(), count=5, language="es").get("results")
    if not lugares:
        raise ValueError(f"no conozco ninguna ciudad que se llame «{donde.strip()}»")
    lugar = next((uno for uno in lugares if uno.get("country_code") == "EC"), lugares[0])  # hay una Machala en Angola
    datos = _json(
        "https://api.open-meteo.com/v1/forecast", latitude=lugar["latitude"], longitude=lugar["longitude"], timezone="auto", forecast_days=7,
        current="temperature_2m,apparent_temperature,weather_code", daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    )
    ahora, dias = datos["current"], datos["daily"]
    nombre = lugar["name"] if lugar.get("country_code") == "EC" else f"{lugar['name']}, {lugar.get('country', '')}"

    def dia(i, cual):
        lluvia = dias["precipitation_probability_max"][i] or 0
        return (f"{cual}: entre {dias['temperature_2m_min'][i]:.0f} y {dias['temperature_2m_max'][i]:.0f} °C, {_CIELO.get(dias['weather_code'][i], 'variable')}, "
                f"{lluvia:.0f} % de probabilidad de lluvia.")

    if "semana" in normal:
        nombres = [DIAS[date.fromisoformat(cuando).weekday()].capitalize() for cuando in dias["time"]]
        cuales = range(7) if "fin de" not in normal else [i for i, cual in enumerate(nombres) if cual in ("Sábado", "Domingo")]
        return f"{nombre} esta semana:\n\n" + "\n".join(f"- {dia(i, nombres[i])}" for i in cuales)
    if "pasado manana" in normal:
        return dia(2, f"Pasado mañana en {nombre}")
    if "manana" in normal:
        return dia(1, f"Mañana en {nombre}")
    siente = f", aunque se siente como {ahora['apparent_temperature']:.0f}" if abs(ahora["apparent_temperature"] - ahora["temperature_2m"]) >= 3 else ""
    cielo = _CIELO.get(ahora["weather_code"], "variable")
    return f"En {nombre} hay {ahora['temperature_2m']:.0f} °C{siente}, y está {cielo}. {dia(0, 'Hoy')}"


# --- El cambio de moneda

_MONEDAS = {  # cómo se dice, normalizado: (código, en singular, en plural)
    r"dolar(?:es)? canadienses?": ("CAD", "dólar canadiense", "dólares canadienses"), r"euros?": ("EUR", "euro", "euros"),
    r"pesos? colombianos?": ("COP", "peso colombiano", "pesos colombianos"), r"pesos? mexicanos?": ("MXN", "peso mexicano", "pesos mexicanos"),
    r"pesos? argentinos?": ("ARS", "peso argentino", "pesos argentinos"), r"pesos? chilenos?": ("CLP", "peso chileno", "pesos chilenos"),
    r"pesos? uruguayos?": ("UYU", "peso uruguayo", "pesos uruguayos"), r"pesos? dominicanos?": ("DOP", "peso dominicano", "pesos dominicanos"),
    r"sol(?:es)?(?: peruanos?)?": ("PEN", "sol", "soles"), r"bolivianos?": ("BOB", "boliviano", "bolivianos"), r"bolivares?": ("VES", "bolívar", "bolívares"),
    r"real(?:es)?(?: brasilenos?)?": ("BRL", "real", "reales"), r"libras? esterlinas?|libras?": ("GBP", "libra esterlina", "libras esterlinas"),
    r"yen(?:es)?": ("JPY", "yen", "yenes"), r"yuan(?:es)?": ("CNY", "yuan", "yuanes"), r"won(?:es)?": ("KRW", "won", "wones"),
    r"francos? suizos?": ("CHF", "franco suizo", "francos suizos"), r"dolar(?:es)?(?: americanos?| estadounidenses?)?": ("USD", "dólar", "dólares"),
}
_DOLAR = _MONEDAS[r"dolar(?:es)?(?: americanos?| estadounidenses?)?"]
_PAISES = {  # «¿a cómo está el dólar en Colombia?»
    "colombia": "COP", "mexico": "MXN", "argentina": "ARS", "chile": "CLP", "peru": "PEN", "brasil": "BRL", "venezuela": "VES", "bolivia": "BOB", "uruguay": "UYU",
    "espana": "EUR", "europa": "EUR", "japon": "JPY", "china": "CNY", "corea": "KRW", "inglaterra": "GBP", "reino unido": "GBP", "canada": "CAD", "suiza": "CHF",
}
_MONEDA = "|".join(_MONEDAS)
_CANTIDAD = r"\d+(?:[.,]\d+)*"
PIDE_CAMBIO = re.compile(
    rf"(?!.*\b(?:tengo|gast\w*|cobr\w*|pag\w*|debo|list\w*|archivo|ahorr\w*|iphone|celular)\b)\W*(?:(?:y|oye|dime|a ver|sabes)\W+)*(?:a (?:como|cuanto)|cuant[oa]s?|convierte|pasa|cambia|que valor|cual es el (?:cambio|precio))\b.*\b(?:{_MONEDA})\b.*"
    rf"|\W*{_CANTIDAD} (?:{_MONEDA}) (?:a|en|son cuantos) (?:{_MONEDA})\W*"
)


def _numero(texto):
    """«1.500» son mil quinientos y «1,5» es uno y medio."""
    entero, *resto = re.split(r"[.,]", texto)
    if resto and all(len(parte) == 3 for parte in resto):
        return float(entero + "".join(resto))
    return float(f"{entero}{''.join(resto[:-1])}.{resto[-1]}") if resto else float(entero)


def _en_cifras(valor):
    decimales = 0 if valor >= 1000 else 2 if valor >= 0.1 else 5
    return f"{valor:,.{decimales}f}".replace(",", " ").replace(".", ",").removesuffix(",00")


def _cuales(normal):
    """(la que se cambia, a cuál, cuánto), o None si no son dos: el dólar del Ecuador no tiene cambio."""
    dichas, resto = [], normal
    for forma, datos in _MONEDAS.items():  # las largas van antes: «dólares canadienses» no son también «dólares»
        dichas += [(hallada.start(), datos) for hallada in re.finditer(rf"\b(?:{forma})\b", resto)]
        resto = re.sub(rf"\b(?:{forma})\b", lambda hallada: "-" * len(hallada[0]), resto)
    unicas = list(dict.fromkeys(datos for _, datos in sorted(dichas)))
    por_pais = [datos for pais, codigo in _PAISES.items() if re.search(rf"\b{pais}\b", normal) for datos in _MONEDAS.values() if datos[0] == codigo]
    cantidad = re.search(rf"({_CANTIDAD}) (?:{_MONEDA})\b", normal)
    if len(unicas) == 1:
        unicas += [datos for datos in por_pais or [_DOLAR] if datos != unicas[0]]
    if len(unicas) != 2:
        return None
    de, a = unicas
    if cantidad:  # «¿cuántos euros son 100 dólares?»: la que tiene el número es la que se cambia
        de = next(datos for forma, datos in _MONEDAS.items() if re.fullmatch(forma, cantidad[0].removeprefix(cantidad[1]).strip()))
        a = next(datos for datos in unicas if datos != de)
    return de, a, _numero(cantidad[1]) if cantidad else 1.0


def _cambio(de, a, cuanto):
    valores = _json("https://open.er-api.com/v6/latest/USD").get("rates") or {}
    if de[0] not in valores or a[0] not in valores:
        raise ValueError("no tengo el cambio de esa moneda")
    da = cuanto * valores[a[0]] / valores[de[0]]
    return f"{_en_cifras(cuanto)} {de[1] if cuanto == 1 else de[2]} {'es' if cuanto == 1 else 'son'} {_en_cifras(da)} {a[1] if da == 1 else a[2]}, al cambio de hoy."


FALTA = "falta la ciudad"


def pide(texto):
    """«clima» o «cambio» si pregunta por eso, FALTA si no dijo de qué ciudad, o «»."""
    normal = normalizar(texto)
    if (clima := PIDE_CLIMA.fullmatch(normal)) and not _NO_ES_LUGAR.fullmatch(clima["donde"] or ""):
        return "clima" if clima["donde"] else FALTA
    return "cambio" if PIDE_CAMBIO.fullmatch(normal) and _cuales(normal) else ""


def contestar(texto):
    """(la respuesta, de dónde salió), o None si no pide nada de esto. ValueError si no se pudo averiguar."""
    normal = normalizar(texto)
    if (clima := PIDE_CLIMA.fullmatch(normal)) and not _NO_ES_LUGAR.fullmatch(clima["donde"] or ""):
        return (_clima(clima["donde"], normal), DEL_CLIMA) if clima["donde"] else (QUE_CIUDAD, "")
    if PIDE_CAMBIO.fullmatch(normal) and (cuales := _cuales(normal)):
        return _cambio(*cuales), DEL_CAMBIO
    return None
