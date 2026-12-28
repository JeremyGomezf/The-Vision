"""Una boca de mentira: dice frases con cuentas, sin ninguna voz instalada, y sabe dónde empezó cada sonido."""
import math
import random
from array import array

from vision import fonemas, senal

FORMAS = {  # lo que resuena en la boca con cada letra, en hercios, y qué tan fuerte sale
    "a": (750, 1300, 2500, 1.0), "e": (480, 1900, 2600, 1.0), "i": (300, 2300, 3000, 0.8), "o": (480, 900, 2500, 1.0), "u": (320, 750, 2400, 0.8),
    "j": (290, 2200, 3000, 0.6), "w": (310, 700, 2300, 0.6), "m": (250, 1000, 2200, 0.35), "n": (250, 1500, 2400, 0.35), "N": (250, 2000, 2800, 0.35),
    "l": (350, 1400, 2700, 0.5), "r": (420, 1400, 2300, 0.3), "R": (420, 1300, 2300, 0.3), "B": (300, 900, 2300, 0.3), "D": (300, 1600, 2600, 0.3),
    "G": (300, 1300, 2200, 0.3), "Y": (280, 2100, 2900, 0.4), "b": (200, 800, 2000, 0.08), "d": (200, 1600, 2600, 0.08), "g": (200, 1300, 2200, 0.08),
}
AIRE = {"s": (6200, 0.3), "S": (3400, 0.3), "C": (3600, 0.3), "f": (5000, 0.08), "x": (1800, 0.14), "p": (900, 0.1), "t": (4200, 0.14), "k": (2000, 0.14)}
CIERRA = set("ptkC")  # antes de sonar, la boca se cierra un momento


def _resonar(x, frecuencia, ancho):
    r = math.exp(-math.pi * ancho / senal.HERCIOS)
    b, c = 2 * r * math.cos(2 * math.pi * frecuencia / senal.HERCIOS), -r * r
    y1 = y2 = 0.0
    salida = []
    for v in x:
        y1, y2 = (1 - r) * v + b * y1 + c * y2, y1
        salida.append(y1)
    return salida


def _sonido(letra, n, tono, azar):
    if letra == "_":
        return [0.0] * n
    if letra in AIRE:
        centro, fuerza = AIRE[letra]
        callado = n * 6 // 10 if letra in CIERRA else 0
        x = [0.0] * callado + _resonar([azar.uniform(-1, 1) for _ in range(n - callado)], centro, 1500)
    else:
        *resuena, fuerza = FORMAS[letra]
        golpe, x = senal.HERCIOS / tono, [0.0] * n
        for k in range(int(n / golpe) + 1):
            if (lugar := int(k * golpe)) < n:
                x[lugar] = 1.0
        x = list(map(sum, zip(*(_resonar(x, f, 60 + 40 * i) for i, f in enumerate(resuena)))))
    tope = max(map(abs, x)) or 1.0
    orilla = min(96, n // 4)  # entra y sale suave, para que no haya un clic
    return [v / tope * fuerza * min(1.0, (i + 1) / orilla, (n - i) / orilla) for i, v in enumerate(x)]


def decir(frase, tono=120, fuerza=9000, ruido=6, semilla=1):
    """Devuelve (las muestras, [(letra, desde, hasta)…]), con los lugares en muestras."""
    azar, x, lugares = random.Random(semilla), [], []
    for sonido in fonemas.sonidos(frase):
        dura = 0.25 if sonido.letra == "_" else (0.1 if sonido.fuerza else 0.085) if sonido.letra in fonemas.VOCALES else 0.07
        n = int(dura * azar.uniform(0.85, 1.2) * senal.HERCIOS)
        lugares.append((sonido.letra, len(x), len(x) + n))
        x += _sonido(sonido.letra, n, tono * azar.uniform(0.97, 1.03), azar)
    return array("h", (int(v * fuerza + azar.gauss(0, ruido)) for v in x)), lugares
