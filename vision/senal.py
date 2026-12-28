"""Lo que se puede medir en una grabación: qué timbre tiene cada instante, qué tan agudo es y dónde late la voz.

Todo con la librería estándar. Los números de abajo salen de cómo es una voz: el timbre cambia cada pocos milisegundos y la
garganta vibra entre 60 y 400 veces por segundo.
"""
import cmath
import io
import math
import wave
from array import array
from functools import lru_cache
from itertools import accumulate
from operator import add, mul, sub

HERCIOS = 24000
PASO = 120  # muestras entre una medida y la siguiente: 5 milisegundos
VENTANA = 512  # muestras que se miran en cada medida
FILTROS, COEFICIENTES = 26, 13
GRAVE, AGUDO = 60, 400
BAJA = 4  # para medir el tono basta con una de cada cuatro muestras
# La suma de los productos de dos listas. Desde Python 3.12 viene hecha, y tarda menos de la mitad.
producto = getattr(math, "sumprod", None) or (lambda a, b: sum(map(mul, a, b)))


@lru_cache(None)
def _giros(n):
    return [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]


def _fft(x):
    n = len(x)
    if n == 4:
        a, b, c, d = x
        p, q, r, s = a + c, a - c, b + d, (b - d) * -1j
        return [p + r, q + s, p - r, q - s]
    pares, impares = _fft(x[::2]), map(mul, _giros(n), _fft(x[1::2]))
    impares = list(impares)
    return [*map(add, pares, impares), *map(sub, pares, impares)]


def espectro(muestras):
    """La fuerza de cada frecuencia, de 0 a la mitad de HERCIOS. Son tantas muestras como VENTANA."""
    n = len(muestras) // 2  # dos muestras reales caben en un número complejo: la mitad de trabajo
    z = _fft(list(map(complex, muestras[::2], muestras[1::2])))
    fuerza = [0.0] * (n + 1)
    giros = _giros(2 * n)
    for k in range(1, n // 2 + 1):
        a, b = z[k], z[n - k].conjugate()
        par, impar = (a + b) / 2, (a - b) * -0.5j * giros[k]
        x, y = par + impar, par - impar
        fuerza[k] = x.real * x.real + x.imag * x.imag
        fuerza[n - k] = y.real * y.real + y.imag * y.imag
    fuerza[0], fuerza[n] = (z[0].real + z[0].imag) ** 2, (z[0].real - z[0].imag) ** 2
    return fuerza


@lru_cache(None)
def _filtros():
    """Triángulos cada vez más anchos, como oye el oído: (desde, hasta, pesos)."""
    def mel(f):
        return 1127 * math.log(1 + f / 700)

    bajo, alto = mel(80), mel(7600)
    orillas = [700 * (math.exp((bajo + (alto - bajo) * i / (FILTROS + 1)) / 1127) - 1) * VENTANA / HERCIOS for i in range(FILTROS + 2)]
    filtros = []
    for a, b, c in zip(orillas, orillas[1:], orillas[2:]):
        desde, hasta = math.ceil(a), math.floor(c) + 1
        filtros.append((desde, hasta, [min((k - a) / (b - a), (c - k) / (c - b)) for k in range(desde, hasta)]))
    return filtros


COSENOS = [[math.cos(math.pi * i * (j + 0.5) / FILTROS) for j in range(FILTROS)] for i in range(COEFICIENTES)]
HAMMING = [0.54 - 0.46 * math.cos(2 * math.pi * i / (VENTANA - 1)) for i in range(VENTANA)]


def timbres(muestras):
    """El timbre de cada instante, en 13 números: el primero es la fuerza; los demás, la forma de la boca."""
    orilla = [0.0] * (VENTANA // 2)
    x = [*orilla, *map(sub, muestras, [0.0, *(m * 0.95 for m in muestras[:-1])]), *orilla]
    filtros, salida = _filtros(), []
    for i in range(0, len(muestras), PASO):
        fuerza = espectro(list(map(mul, x[i : i + VENTANA], HAMMING)))
        bandas = [math.log(producto(fuerza[a:b], pesos) + 1.0) for a, b, pesos in filtros]
        salida.append([producto(bandas, fila) for fila in COSENOS])
    return salida


def cambios(timbre, ancho=2):
    """Cuánto está cambiando el timbre en cada instante."""
    n, total = len(timbre), 2 * sum(k * k for k in range(1, ancho + 1))
    hechos = []
    for i in range(n):
        suma = [0.0] * COEFICIENTES
        for k in range(1, ancho + 1):
            antes, despues = timbre[max(0, i - k)], timbre[min(n - 1, i + k)]
            suma = [s + k * (d - a) for s, d, a in zip(suma, despues, antes)]
        hechos.append([s / total for s in suma])
    return hechos


def _decimar(muestras):
    """Una de cada BAJA, con las de al lado promediadas para que lo agudo no estorbe."""
    sumas = [0, *accumulate(muestras)]
    ancho = 2 * BAJA
    return [(b - a) / ancho for a, b in zip(sumas[::BAJA], sumas[ancho::BAJA])]


def tonos(muestras):
    """Cuántas veces por segundo vibra la garganta en cada instante, o 0 si no vibra (una s, un silencio)."""
    x = _decimar(muestras)
    media = sum(x) / len(x)
    x = [m - media for m in x]
    hercios, ancho = HERCIOS / BAJA, 200  # 33 milisegundos: dos vueltas de la voz más grave
    corto, largo = int(hercios / AGUDO), int(hercios / GRAVE)
    margen = [0.0] * (ancho // 2 + largo)
    x = [*margen[: ancho // 2], *x, *margen]
    energia = [0.0, *accumulate(m * m for m in x)]
    piso = max(energia[i + ancho] - energia[i] for i in range(0, len(x) - ancho, ancho // 2)) * 0.002
    candidatos = []
    for i in range(0, len(muestras), PASO):
        a = i // BAJA
        tramo, propia = x[a : a + ancho], energia[a + ancho] - energia[a]
        posibles = [(0, 0.45)]  # callar también es una respuesta: vale lo que un parecido de 0,45
        if propia > piso:
            parecido = [
                producto(tramo, x[a + r : a + r + ancho]) / math.sqrt(propia * (energia[a + r + ancho] - energia[a + r]) + 1.0)
                for r in range(corto - 1, largo + 2)
            ]
            picos = [  # dos vueltas se parecen tanto como una: por eso las largas valen un poco menos
                (p - 0.08 * r / largo, r) for r, (antes, p, sigue) in enumerate(zip(parecido, parecido[1:], parecido[2:]), corto)
                if p > 0.3 and p >= antes and p > sigue
            ]
            for valor, r in sorted(picos, reverse=True)[:4]:
                antes, p, sigue = parecido[r - corto : r - corto + 3]
                fino = r + (antes - sigue) / (2 * (antes - 2 * p + sigue) or 1)  # el pico cae entre dos muestras
                posibles.append((hercios / fino, valor))
        candidatos.append(posibles)
    return _camino_suave(candidatos)


def _camino_suave(candidatos):
    """De los tonos posibles de cada instante, los que juntos forman una línea sin saltos."""
    puntos, vueltas = [(-v, None) for _, v in candidatos[0]], []
    for antes, ahora in zip(candidatos, candidatos[1:]):
        nuevos = []
        for tono, valor in ahora:
            mejor = min(
                (p + (0 if not (tono or otro) else 0.12 if not (tono and otro) else abs(math.log2(tono / otro)) * 1.5), k)
                for k, ((otro, _), (p, _)) in enumerate(zip(antes, puntos))
            )
            nuevos.append((mejor[0] - valor, mejor[1]))
        vueltas.append([k for _, k in nuevos])
        puntos = nuevos
    k = min(range(len(puntos)), key=lambda i: puntos[i][0])
    camino = [k]
    for vuelta in reversed(vueltas):
        camino.append(k := vuelta[k])
    return [posibles[k][0] for posibles, k in zip(candidatos, reversed(camino))]


def latidos(muestras, tono):
    """Dónde está cada golpe de voz: el punto más bajo o más alto de cada vuelta, siempre del mismo lado."""
    suave = _suavizar(muestras)
    positivo = sum(m * m * m for m in suave[::3]) >= 0
    x = suave if positivo else [-m for m in suave]
    marcas, i, n = [], 0, len(tono)
    while i < n:
        if not tono[i]:
            i += 1
            continue
        j = i
        while j < n and tono[j]:
            j += 1
        desde, hasta = max(0, i * PASO - PASO // 2), min(len(x), j * PASO + PASO // 2)
        marcas += _latidos_de(x, desde, hasta, tono)
        i = j
    return marcas


def _suavizar(muestras, ancho=16):
    sumas = [0, *accumulate([*[0] * (ancho // 2), *muestras, *[0] * (ancho // 2)])]
    return [(b - a) / ancho for a, b in zip(sumas, sumas[ancho:])]


def _latidos_de(x, desde, hasta, tono):
    """Los de un tramo con voz. Empieza por el golpe más fuerte y camina hacia los dos lados."""
    def vuelta(lugar):
        return HERCIOS / (tono[min(len(tono) - 1, max(0, round(lugar / PASO)))] or cerca)

    con_voz = [t for t in tono[desde // PASO : hasta // PASO + 1] if t]
    if not con_voz:
        return []
    cerca = sorted(con_voz)[len(con_voz) // 2]
    centro = max(range(desde, hasta), key=x.__getitem__)
    marcas = [centro]
    for lado in 1, -1:
        lugar = centro
        while True:
            largo = vuelta(lugar)
            a, b = lugar + lado * int(largo * 0.75), lugar + lado * int(largo * 1.25)
            a, b = min(a, b), max(a, b) + 1
            if a < desde or b > hasta:
                break
            ideal = lugar + lado * largo
            tope = max(map(abs, x[a:b])) or 1
            lugar = max(range(a, b), key=lambda k: x[k] / tope - 1.2 * abs(k - ideal) / largo)  # alto, y donde se lo espera
            marcas.append(lugar)
    return sorted(marcas)


def leer(datos):
    """Las muestras de un WAV de 16 bits y un canal."""
    try:
        with wave.open(io.BytesIO(datos)) as archivo:
            if (archivo.getnchannels(), archivo.getsampwidth(), archivo.getframerate()) == (1, 2, HERCIOS):
                return array("h", archivo.readframes(archivo.getnframes()))
    except (wave.Error, EOFError):
        pass
    raise ValueError("no es una grabación de esta ventana")


def escribir(muestras):
    """Un WAV con esas muestras."""
    archivo = io.BytesIO()
    with wave.open(archivo, "wb") as salida:
        salida.setnchannels(1)
        salida.setsampwidth(2)
        salida.setframerate(HERCIOS)
        salida.writeframes(muestras.tobytes())
    return archivo.getvalue()
