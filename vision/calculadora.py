"""Calculadora para el agente: los modelos fallan en las cuentas, y `eval` ejecutaría cualquier código."""
import ast
import math
import operator
import re
from datetime import date, timedelta
from fractions import Fraction

from .agenda import pasan
from .medidas import convertir
from .texto import fecha_larga, normalizar

OPERACIONES = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos,
}
FUNCIONES = {
    "sqrt": math.sqrt, "raiz": math.sqrt, "abs": abs, "round": round, "min": min, "max": max,
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "log10": math.log10, "exp": math.exp,
}
CONSTANTES = {"pi": math.pi, "e": math.e}
SIGNOS = str.maketrans({"×": "*", "·": "*", "÷": "/", "−": "-", "^": "**"})
PORCENTAJE = re.compile(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\w(.])")  # «25%», pero no «10 % 3»
PORCENTAJE_AMBIGUO = re.compile(r"(?<![\d.])(?!1\s*[+-])[\d.]+\)?\s*[+-]\s*" + PORCENTAJE.pattern)
# «¿Cuánto es 48 por 37 más 12?», ya sin tildes
PREGUNTA = re.compile(
    r"\W*(?:y\s+)?(?:cu[aá]nto\s+(?:es|son|da|sería)|calcula(?:me)?|resuelve|(?:cu[aá]l\s+es\s+)?el\s+resultado\s+de)\s+(.+?)\W*",
    re.IGNORECASE,
)
EN_PALABRAS = tuple((re.compile(rf"\b(?:{palabras})\b"), signo) for palabras, signo in (
    ("por ciento de", "% de"), ("dividido (?:para|por|entre)|dividido|entre", "/"), ("multiplicado por|por", "*"),
    ("al cuadrado", "**2"), ("al cubo", "**3"), ("elevado a(?: la)?", "**"), ("mas", "+"), ("menos", "-"),
))
RAIZ = re.compile(r"(?:la )?raiz (?:cuadrada )?de (\d+(?:\.\d+)?)")
CON_FECHAS = re.compile(r"(\d{4}-\d\d?-\d\d?)\s*([-+])\s*(?:(\d{4}-\d\d?-\d\d?)|(\d{1,6})(?:\s*d[ií]as?)?)")
# «17:30», «5:30 pm». Un rato también se puede escribir así: 15:00 + 2:30.
RELOJ = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?:\s*([ap])\.?\s?m\b\.?)?", re.IGNORECASE)
UNIDADES = (re.compile(r"(\d+(?:\.\d+)?)\s*min(?:utos?)?\b"), r"(\1/60)"), (re.compile(r"(?<=\d)\s*(?:h(?:oras?|rs?|s)?)\b"), "")
# La segunda línea es solo para el modelo. Sin ella se disculpaba por su calculadora: «se confundió con las horas».
SIN_CULPAS = "\nSi no se puede escribir así, contesta con lo que tú sabes, sin hablar de la calculadora."
NO_ES_CUENTA = f"eso no es una cuenta{SIN_CULPAS}"
NO_SE_ENTIENDE = f"no entiendo esa cuenta; escríbela así: (3 + 4) * 2.5, o con horas, 17:30 - 8:45 o 15:00 + 2.5{SIN_CULPAS}"
FRACCION = re.compile(r"\d+ ?/ ?\d+")
MAX_LARGO = 300
MAX_BITS = 10_000  # unas 3000 cifras


def _elevar(base, exponente):
    if isinstance(base, int) and isinstance(exponente, int) and base.bit_length() * exponente > MAX_BITS:
        raise OverflowError
    return base**exponente


def _evaluar(nodo):
    if isinstance(nodo, ast.Constant) and type(nodo.value) in (int, float):
        return nodo.value
    if isinstance(nodo, ast.Name) and nodo.id in CONSTANTES:
        return CONSTANTES[nodo.id]
    if isinstance(nodo, ast.UnaryOp) and type(nodo.op) in OPERACIONES:
        return OPERACIONES[type(nodo.op)](_evaluar(nodo.operand))
    if isinstance(nodo, ast.BinOp):
        operacion = _elevar if isinstance(nodo.op, ast.Pow) else OPERACIONES.get(type(nodo.op))
        if operacion:
            return operacion(_evaluar(nodo.left), _evaluar(nodo.right))
    if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id in FUNCIONES:
        argumentos = [_evaluar(a) for a in nodo.args]
        try:
            return FUNCIONES[nodo.func.id](*argumentos)
        except ValueError:  # sqrt(-1)
            raise ValueError("no tiene un resultado real") from None
    if isinstance(nodo, ast.Tuple):
        raise ValueError("usa punto para los decimales y no separes los miles")
    raise ValueError("solo admite números, + - * / // % **, paréntesis y funciones como sqrt o round")


def _con_fechas(cuenta):
    desde, signo, hasta, dias = cuenta.groups()
    try:
        desde = date(*map(int, desde.split("-")))
        if dias:
            return fecha_larga(desde + timedelta(int(f"{signo}{dias}")))
        antes, despues = sorted((desde, date(*map(int, hasta.split("-")))))
    except (ValueError, OverflowError):
        raise ValueError("esa fecha no existe; escríbela así: 2027-01-31") from None
    if signo == "+":
        raise ValueError("dos fechas no se suman: réstalas para saber cuántos días hay")
    return pasan(antes, despues)


def _con_horas(cuenta):
    """«17:30 - 8:45» son 8 horas y 45 minutos, y «15:00 + 200 / 80», las 17:30."""
    en_horas = RELOJ.sub(lambda m: f"@{(int(m[1]) % 12 + 12 * (m[3] in 'pP') if m[3] else int(m[1])) + int(m[2]) / 60}", cuenta)
    en_horas, es_rato = re.subn(  # de las 22:00 a las 6:00 son 8
        r"@([\d.]+)\s*-\s*@([\d.]+)", lambda m: f"({(float(m[1]) - float(m[2])) % 24})", en_horas)
    for unidad, valor in UNIDADES:
        en_horas = unidad.sub(valor, en_horas)
    valor = _resolver(en_horas.replace("@", ""))
    horas, minutos = divmod(round(valor * 60), 60)
    if not es_rato:
        dia = {0: "", 1: " del día siguiente", -1: " del día anterior"}.get(horas // 24)
        if dia is None:
            raise ValueError("eso no da una hora del día; escríbelo así: 15:00 + 2.5")
        return f"{horas % 24}:{minutos:02d}{dia}"
    rato = " y ".join(f"{n} {que}{'s' * (n != 1)}" for n, que in ((horas, "hora"), (minutos, "minuto")) if n) or "0 minutos"
    # «(17:30 - 8:45) * 4.25» puede ser lo que gana: se dan las dos lecturas.
    return f"{valor:.6g}, o si son horas, {rato}" if re.search(r"[*/]", cuenta) else rato


def _resolver(cuenta):
    try:
        valor = _evaluar(ast.parse(cuenta, mode="eval").body)
        if isinstance(valor, complex):
            raise ValueError("no tiene un resultado real")
        if valor.bit_length() > MAX_BITS if isinstance(valor, int) else math.isinf(valor):
            raise OverflowError
    except ZeroDivisionError:
        raise ValueError("no se puede dividir entre cero") from None
    except OverflowError:
        raise ValueError("el resultado es demasiado grande") from None
    except (SyntaxError, TypeError, RecursionError, MemoryError):
        raise ValueError(NO_SE_ENTIENDE) from None
    return valor


def calcular(expresion):
    expresion = expresion.strip().rstrip("= ")
    if fechas := CON_FECHAS.fullmatch(expresion):
        return f"{expresion} = {_con_fechas(fechas)}"
    if medida := convertir(expresion):
        return f"{expresion} = {medida[1]}"
    if not re.search(r"\d", expresion) or re.fullmatch(r"\d{4}-\d\d?-\d\d?", expresion):
        raise ValueError(NO_ES_CUENTA)
    cuenta = re.sub(r"%\s*de\b", "/100*", expresion.translate(SIGNOS))  # «25% de 40»
    if len(cuenta) > MAX_LARGO:
        raise ValueError("la cuenta es demasiado larga")
    if RELOJ.search(cuenta):
        return f"{expresion} = {_con_horas(cuenta)}"
    if ambiguo := PORCENTAJE_AMBIGUO.search(cuenta):  # ¿200 + 10% es 220 o 200.1?
        raise ValueError(f"no queda claro de qué es el {ambiguo[1]}%; escríbelo así: 200 + 10% de 200")
    valor = _resolver(PORCENTAJE.sub(r"(\1/100)", cuenta))
    if isinstance(valor, float):  # 0.1 + 0.2 da 0.3, no 0.30000000000000004
        valor = float(f"{valor:.12g}")
        valor = int(valor) if valor.is_integer() and abs(valor) < 1e15 else valor
    return f"{expresion} = {valor}"


def _para_leer(cuenta, resultado):
    """«3/4 + 5/6» da 19/12, o sea 1.5833. Con doce cifras no se entiende al escucharlo."""
    if not re.fullmatch(r"-?\d+\.\d{5,}", resultado) or abs(float(resultado)) < 0.01:
        return resultado
    corto = f"{float(resultado):.4f}".rstrip("0")
    exacta = Fraction(resultado).limit_denominator(1000)
    if len(FRACCION.findall(cuenta)) > 1 and math.isclose(exacta, float(resultado), rel_tol=1e-10):
        return f"{exacta}, o sea {corto}"
    return f"{corto}, redondeado"


def cuenta_directa(texto):
    """Si solo preguntan una cuenta, la respuesta; si no, None. Así no hay que confiar en que el modelo sepa sumar."""
    if not (pregunta := PREGUNTA.fullmatch(texto)):
        return None
    cuenta = re.sub(r"(\d),(\d{1,2})(?!\d)", r"\1.\2", normalizar(pregunta[1])).removeprefix("el ")
    cuenta = RAIZ.sub(r"sqrt(\1)", cuenta)
    for palabras, signo in EN_PALABRAS:
        cuenta = palabras.sub(f" {signo} ", cuenta)
    if not re.search(r"\d.*[-+*/%^×÷(]|sqrt", cuenta):
        return None  # «¿cuánto es un kilo en libras?»
    try:
        return f"{pregunta[1][0].upper()}{pregunta[1][1:]} da {_para_leer(cuenta, calcular(cuenta).rsplit(' = ', 1)[1])}."
    except ValueError:
        return None  # que lo intente el modelo
