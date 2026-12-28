"""Comparar textos sin tropezar con tildes, mayúsculas ni formatos de número, sacar el código de una respuesta y decir fechas."""
import math
import re
import unicodedata
from functools import lru_cache

NUMERO = re.compile(r"(?<!\w)-?\d+(?:[.,]\d+)*")  # en «3-5» el guion no es un signo
BLOQUE = re.compile(r"(?:^[ \t]*```[^\n`]*|```[\w+#-]*)\n(.*?)(?:^[ \t]*```|\Z)", re.DOTALL | re.MULTILINE)
DIAS = "lunes martes miércoles jueves viernes sábado domingo".split()
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
# Los que se dicen con letras, ya sin tildes: «en dos semanas», «dentro de tres horas».
NUMEROS = {
    palabra: numero for numero, palabra in enumerate(
        "cero un dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho "
        "diecinueve veinte".split()
    )
} | {"una": 1, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "noventa": 90, "cien": 100}


def normalizar(texto):
    """Minúsculas, sin tildes y con espacios simples."""
    if texto.isascii():  # nada que quitar: el rastreador lo hace con cien mil direcciones
        return " ".join(texto.lower().split())
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.split())


def palabras(texto):
    """Sin signos, tildes ni mayúsculas, para reconocer lo que se suele decir."""
    return " ".join(re.findall(r"\w+", normalizar(texto)))


# Las que no dicen de qué se habla. Sobre el texto normalizado.
VACIAS = frozenset(
    "a al algo ante aqui asi aun cada como con contra cual cuales cuando cuanta cuantas cuanto cuantos de del desde donde dos e el ella "
    "ellos en entre era eran es esa ese eso esta estan estas este esto estos fue fueron ha han hay hasta la las le les lo los mas me mi mis "
    "mucho muy ni no nos o otra otro para pero por porque pues que quien quienes se ser si sin sobre solo son su sus tambien te tiene "
    "tienen toda todo todos tu tus un una uno unos y ya yo".split()
)


@lru_cache(50_000)
def raiz(palabra):
    """La palabra sin lo que cambia: «recetas» y «receta», «nuevo» y «nuevas», «luz» y «luces». Ya normalizada."""
    if len(palabra) > 4 and palabra.endswith("es") and palabra[-3] not in "aeiou":
        palabra = palabra[:-2]
    elif len(palabra) > 4 and palabra.endswith("s"):
        palabra = palabra[:-1]
    if len(palabra) > 4 and palabra[-1] in "aeo":
        palabra = palabra[:-1]
    return palabra[:-1] + "c" if len(palabra) > 2 and palabra.endswith("z") else palabra


def raices(texto):
    """Las que dicen algo, sin repetir y en su orden. Así se anotan las páginas y así se buscan."""
    dichas = re.findall(r"[a-z0-9ñ]+", _con_enes(texto))
    return list(dict.fromkeys(raiz(palabra) for palabra in dichas if palabra not in VACIAS and (len(palabra) > 1 or palabra.isdigit())))


def _con_enes(texto):
    """Sin tildes, pero «año» no es «ano», y C++ y C# no son solo una letra."""
    if "++" in texto or "#" in texto:
        texto = re.sub(r"\b([cCfF])#", r"\1sharp", re.sub(r"\b[cC]\+\+", "cpp", texto))
    if texto.isascii():
        return texto.lower()
    return normalizar(unicodedata.normalize("NFC", texto.lower()).replace("ñ", "\0")).replace("\0", "ñ")


def contiene(texto, frase):
    """Busca la frase completa: «30» no aparece dentro de «300» ni de «30.5»."""
    patron = r"(?<!\w)(?<!\d[.,])" + re.escape(normalizar(frase)) + r"(?!\w)(?![.,]\d)"
    return re.search(patron, normalizar(texto)) is not None


def _valores(numero):
    """«1,000» puede ser mil o uno: se aceptan las dos lecturas."""
    entero, *resto = re.split(r"[.,]", numero)
    if not resto:
        return {float(entero)}
    valores = {float(f"{entero}{''.join(resto[:-1])}.{resto[-1]}")}
    if all(len(parte) == 3 for parte in resto):
        valores.add(float(entero + "".join(resto)))
    return valores


def muestra(salida, esperado):
    """Como `contiene`, pero compara los números por su valor: «8» vale por «8.0» y «3.33» por «3.3333»."""
    esperado = esperado.strip()
    if not NUMERO.fullmatch(esperado):
        return contiene(salida, esperado)
    decimales = len(re.split(r"[.,]", esperado)[-1]) if re.search(r"[.,]", esperado) else None

    def iguales(a, b):
        return math.isclose(a, b, rel_tol=1e-9) or (decimales and round(a, decimales) == round(b, decimales))

    buscados = _valores(esperado)
    return any(iguales(v, b) for n in NUMERO.findall(salida) for v in _valores(n) for b in buscados)


def extraer_codigo(respuesta):
    """El bloque más largo: algunos modelos añaden después otro corto con un ejemplo de uso."""
    return max(BLOQUE.findall(respuesta), key=len, default=respuesta).strip().removesuffix("```").rstrip() + "\n"


def fecha_larga(dia):
    return f"{DIAS[dia.weekday()]} {dia.day} de {MESES[dia.month - 1]} de {dia.year}"
