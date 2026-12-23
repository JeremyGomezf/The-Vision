"""Comparar textos sin tropezar con tildes, mayúsculas ni formatos de número."""
import math
import re
import unicodedata

NUMERO = re.compile(r"(?<!\w)-?\d+(?:[.,]\d+)*")  # en «3-5» el guion no es un signo


def normalizar(texto):
    """Minúsculas, sin tildes y con espacios simples."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.split())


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
