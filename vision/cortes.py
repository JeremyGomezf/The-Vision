"""Encuentra en una grabación dónde empieza y termina cada sonido, sabiendo qué frase se leyó.

Nadie le enseña antes cómo suena cada letra. Empieza con lo que se sabe de cualquier voz (una «s» es aire agudo, una «p» es
un silencio corto, una vocal es fuerte y con tono), corta con eso, mira cómo le salió cada sonido a esta persona y vuelve a
cortar, unas cuantas veces.
"""
import math

from . import senal
from .fonemas import VOCALES

PARTES = 3  # cada sonido empieza, está y termina
VUELTAS = 6
RARO = 13  # cuánto peor que lo normal en su letra tiene que calzar un sonido para no usarlo
NADA = -1e9
SORDAS, SOPLADAS = set("ptk"), set("sSCfx")
# Lo que se espera de cada clase: qué tan fuerte es (0 silencio, 1 lo más fuerte), si tiene tono, y qué tan aguda (-1 a 1).
ESPERADO = {
    "_": (0.02, 0.05, 0.0), **dict.fromkeys("aeo", (0.92, 0.95, -0.2)), **dict.fromkeys("iu", (0.8, 0.95, -0.3)),
    **dict.fromkeys("jw", (0.8, 0.95, -0.3)), **dict.fromkeys("mnN", (0.68, 0.95, -0.8)), **dict.fromkeys("lrBDGY", (0.7, 0.9, -0.4)),
    "R": (0.62, 0.75, -0.2), **dict.fromkeys("bdg", (0.45, 0.7, -0.6)), **dict.fromkeys("ptk", (0.22, 0.1, 0.1)),
    "s": (0.55, 0.08, 0.95), "S": (0.55, 0.08, 0.8), "C": (0.42, 0.08, 0.7), "f": (0.35, 0.12, 0.45), "x": (0.42, 0.2, 0.2),
}
CIERRE = (0.12, 0.15, 0.0)  # una «ch» o una «t» empiezan cerrando la boca: un silencio muy corto
DURA = {"_": 1, **dict.fromkeys("ptkCsSfx", 7), **dict.fromkeys("aeiou", 6), **dict.fromkeys("rBDGjwbdg", 3)}  # lo menos, en pasos


class Medida:
    """Lo que se ve en una grabación en cada paso, con el nivel ya emparejado."""

    def __init__(self, muestras):
        self.timbre = senal.timbres(muestras)
        self.tono = senal.tonos(muestras)
        fuerza = [t[0] for t in self.timbre]
        orden = sorted(fuerza)
        self.piso, self.techo = orden[len(orden) // 20], orden[-len(orden) // 20]
        ancho = max(1.0, self.techo - self.piso)
        self.fuerza = [min(1.2, max(0.0, (f - self.piso) / ancho)) for f in fuerza]
        self.rasgos = [
            [(t[0] - self.techo) / 4, *t[1:], *(3 * c for c in cambio)]
            for t, cambio in zip(self.timbre, senal.cambios(self.timbre))
        ]

    def primeros(self, letras):
        """Qué tanto se parece cada paso a lo que se espera de cada letra."""
        agudo = [t[1] for t, f in zip(self.timbre, self.fuerza) if f > 0.25] or [0.0]
        media = sum(agudo) / len(agudo)
        abre = math.sqrt(sum((a - media) ** 2 for a in agudo) / len(agudo)) or 1.0
        puntos = {}
        for letra, parte in letras:
            fuerte, con_tono, aguda = CIERRE if letra in "Cptk" and parte == 0 else ESPERADO[letra]
            si, no = math.log(con_tono), math.log(1 - con_tono)
            puntos[letra, parte] = [
                -(((f - fuerte) / 0.16) ** 2) / 2 + (si if tono else no) * 1.5
                - ((max(-1.5, min(1.5, (media - t[1]) / abre / 1.6)) - aguda) / 0.55) ** 2 / 2 * (letra != "_")
                for t, f, tono in zip(self.timbre, self.fuerza, self.tono)
            ]
        return puntos


def _camino(sonidos, pasos, puntos, salto=1):
    """El reparto de los pasos entre los sonidos que más puntos suma. `puntos(i, parte)` da los de todos los pasos."""
    estados = []  # (sonido, parte, de dónde más se puede llegar)
    entrada = [-1]  # los estados desde los que se entra al sonido que sigue
    llegadas = []
    for i, sonido in enumerate(sonidos):
        partes = PARTES if sonido.letra != "_" else 1
        repetir = max(1, round(DURA.get(sonido.letra, 4) / partes / salto))
        primero = len(estados)
        for parte in range(partes):
            for _ in range(repetir):
                llegadas.append(entrada if len(estados) == primero else [len(estados) - 1])
                estados.append((i, parte))
        puede_faltar = sonido.letra == "_" and 0 < i < len(sonidos) - 1
        entrada = [len(estados) - 1, *(entrada if puede_faltar else ())]
    n = len(estados)
    columnas = {}
    for i, parte in estados:
        columnas.setdefault((i, parte), puntos(i, parte))
    datos = [columnas[e] for e in estados]
    valor = [d[0] if -1 in llega else NADA for d, llega in zip(datos, llegadas)]
    vueltas = []
    dos = [llega[1] if len(llega) > 1 else -1 for llega in llegadas]
    uno = [llega[0] for llega in llegadas]
    for paso in range(1, pasos):
        valor.append(NADA)  # al que apunta el -1
        vuelta = [
            (s if v >= valor[a] and v >= valor[b] else a if valor[a] >= valor[b] else b) for s, (v, a, b) in enumerate(zip(valor, uno, dos))
        ]
        valor = [valor[de] + d[paso] for de, d in zip(vuelta, datos)]
        vueltas.append(vuelta)
    s = max(entrada, key=lambda e: valor[e])
    total, camino = valor[s], [s]
    for vuelta in reversed(vueltas):
        camino.append(s := vuelta[s])
    camino.reverse()
    cortes, desde = {}, 0
    partes = {}
    for paso in range(1, pasos + 1):
        if paso == pasos or estados[camino[paso]] != estados[camino[paso - 1]]:
            i, parte = estados[camino[paso - 1]]
            partes[i, parte] = (desde, paso)
            cortes[i] = (cortes[i][0] if i in cortes else desde, paso)
            desde = paso
    return cortes, partes, total / pasos


class Oido:
    """Cómo suena cada letra en esta voz: el promedio de cada parte y cuánto varía."""

    def __init__(self):
        self.modelos = {}

    def aprender(self, tomas):
        """`tomas` son (medida, sonidos, partes): lo que le tocó a cada parte la última vez."""
        sumas = {}
        largo = 2 * senal.COEFICIENTES
        for medida, sonidos, partes in tomas:
            for (i, parte), (desde, hasta) in partes.items():
                clave = sonidos[i].letra, parte
                n, x, x2 = sumas.get(clave, (0, [0.0] * largo, [0.0] * largo))
                for rasgo in medida.rasgos[desde:hasta]:
                    x = [a + b for a, b in zip(x, rasgo)]
                    x2 = [a + b * b for a, b in zip(x2, rasgo)]
                sumas[clave] = n + hasta - desde, x, x2
        total = sum(n for n, _, _ in sumas.values())
        de_todos = [
            max(1e-3, b / total - (a / total) ** 2)
            for a, b in zip(*([sum(c) for c in zip(*(s[k] for s in sumas.values()))] for k in (1, 2)))
        ]
        self.modelos = {}
        for clave, (n, x, x2) in sumas.items():
            media = [a / n for a in x]
            # Con pocas muestras se cree menos en lo que varía cada letra y más en lo que varían todas.
            varia = [(n * max(0.0, b / n - m * m) + 12 * 0.4 * v) / (n + 12) + 0.02 * v for b, m, v in zip(x2, media, de_todos)]
            precisa = [1 / v for v in varia]
            base = -0.5 * sum(math.log(v) + m * m * p for v, m, p in zip(varia, media, precisa))
            self.modelos[clave] = base, [-0.5 * p for p in precisa] + [m * p for m, p in zip(media, precisa)]

    def _puntos(self, dobles, letra, parte, desde=0, hasta=None):
        base, pesos = self.modelos.get((letra, parte)) or self.modelos.get((letra, 0)) or (-100, None)
        hasta = len(dobles) if hasta is None else hasta
        vistos = [base + senal.producto(d, pesos) for d in dobles[desde:hasta]] if pesos else [base] * (hasta - desde)
        return [NADA] * desde + vistos + [NADA] * (len(dobles) - hasta)

    def buscar(self, medida, sonidos, _):
        """Por toda la frase, un paso de cada dos: así sale de un error grande."""
        dobles, vistos = medida.dobles[::2], {}

        def puntos(i, parte):
            clave = sonidos[i].letra, parte
            if clave not in vistos:
                vistos[clave] = self._puntos(dobles, *clave)
            return vistos[clave]

        cortes, partes, calza = _camino(sonidos, len(dobles), puntos, 2)
        n = len(medida.dobles)
        return tuple({c: (a * 2, min(n, b * 2)) for c, (a, b) in cual.items()} for cual in (cortes, partes)) + (calza,)

    def afinar(self, medida, sonidos, cortes, margen=14):
        n = len(medida.dobles)

        def puntos(i, parte):
            cerca = cortes.get(i) or (cortes[max(k for k in cortes if k < i)][1],) * 2  # una pausa que no hizo
            return self._puntos(medida.dobles, sonidos[i].letra, parte, max(0, cerca[0] - margen), min(n, cerca[1] + margen))

        return _camino(sonidos, n, puntos)


def _ajenos(tomas, hechas, oido):
    """Para cada toma, los sonidos que no se parecen a los demás de su letra: (los ajenos, los dudosos).

    Si son varios seguidos, ahí dijo otra palabra: son ajenos. Uno solo quizá está bien y le salió distinto.
    """
    vistos, por_letra = [], {}
    for (medida, sonidos), (cortes, partes, _) in zip(tomas, hechas):
        suma = dict.fromkeys(cortes, 0.0)
        for (i, parte), (desde, hasta) in partes.items():
            if sonidos[i].letra != "_":
                suma[i] += sum(oido._puntos(medida.dobles[desde:hasta], sonidos[i].letra, parte))
        vistos.append({i: (sonidos[i].letra, suma[i] / (b - a), b - a) for i, (a, b) in cortes.items() if sonidos[i].letra != "_"})
        for letra, calza, dura in vistos[-1].values():
            por_letra.setdefault(letra, []).append((calza, dura))
    normal = {letra: [sorted(c)[len(c) // 2] for c in zip(*datos)] for letra, datos in por_letra.items()}
    todos = []
    for vista in vistos:
        raros = [i for i, (letra, calza, dura) in sorted(vista.items()) if calza < normal[letra][0] - RARO or dura > 3 * normal[letra][1] + 6]
        ajenos = {i for a, b in zip(raros, raros[1:]) if b - a <= 4 for i in range(a, b + 1)}  # lo que queda entre dos raros, tampoco es de fiar
        todos.append((ajenos, set(raros) - ajenos))
    return todos


def cortar(tomas, avisar=lambda parte: None):
    """`tomas` es una lista de (Medida, sonidos).

    Devuelve, para cada una, {sonido: (desde, hasta)} en pasos, qué tan bien calza, cuáles sonidos no son lo que dice la frase y de cuáles duda.
    """
    for medida, _ in tomas:
        medida.dobles = [[*(x * x for x in r), *r] for r in medida.rasgos]
    hechas = []
    for medida, sonidos in tomas:
        puntos = medida.primeros({(s.letra, parte) for s in sonidos for parte in range(PARTES)})
        hechas.append(_camino(sonidos, len(medida.rasgos), lambda i, parte, p=puntos, s=sonidos: p[s[i].letra, parte]))
    oido = Oido()
    for vuelta in range(VUELTAS):
        oido.aprender([(medida, sonidos, partes) for (medida, sonidos), (_, partes, _) in zip(tomas, hechas)])
        afina = vuelta >= VUELTAS - 2  # las últimas dos, paso a paso y cerca de donde ya estaba
        hechas = [(oido.afinar if afina else oido.buscar)(medida, sonidos, cortes) for (medida, sonidos), (cortes, _, _) in zip(tomas, hechas)]
        avisar((vuelta + 1) / VUELTAS)
    return [(cortes, calza, *cuales) for (cortes, _, calza), cuales in zip(hechas, _ajenos(tomas, hechas, oido))]
