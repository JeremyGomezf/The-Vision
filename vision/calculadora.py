"""Calculadora para el agente: los modelos fallan en las cuentas, y `eval` ejecutaría cualquier código."""
import ast
import math
import operator
import re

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


def calcular(expresion):
    expresion = expresion.strip().rstrip("= ")
    cuenta = re.sub(r"%\s*de\b", "/100*", expresion.translate(SIGNOS))  # «25% de 40»
    if len(cuenta) > MAX_LARGO:
        raise ValueError("la cuenta es demasiado larga")
    if ambiguo := PORCENTAJE_AMBIGUO.search(cuenta):  # ¿200 + 10% es 220 o 200.1?
        raise ValueError(f"no queda claro de qué es el {ambiguo[1]}%; escríbelo así: 200 + 10% de 200")
    cuenta = PORCENTAJE.sub(r"(\1/100)", cuenta)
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
        raise ValueError("no entiendo esa cuenta; escríbela así: (3 + 4) * 2.5") from None
    if isinstance(valor, float):  # 0.1 + 0.2 da 0.3, no 0.30000000000000004
        valor = float(f"{valor:.12g}")
        valor = int(valor) if valor.is_integer() and abs(valor) < 1e15 else valor
    return f"{expresion} = {valor}"
