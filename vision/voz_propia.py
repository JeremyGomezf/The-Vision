"""Habla con la voz de la persona: arma cada frase con pedazos de lo que ella grabó.

De todas las grabaciones se eligen los trozos más largos que sirvan, y entre los que sirven, los que mejor se unen. Los
trozos se cortan a mitad de un sonido, donde la boca está quieta, y se pegan golpe de voz con golpe de voz, para que no se
note. Si una frase se grabó entera, suena entera.
"""
import json
import math
from array import array
from functools import lru_cache
from operator import add, mul

from . import fonemas, senal
from .cortes import Medida, cortar
from .senal import HERCIOS, PASO

NOMBRE = "Mi voz"
PAUSA = {fonemas.COMA: 0.16, fonemas.DOS_PUNTOS: 0.26, fonemas.PUNTO: 0.34, fonemas.PREGUNTA: 0.34}  # segundos
ORILLA = int(0.045 * HERCIOS)  # lo que se deja de silencio pegado al primer y al último sonido
CANDIDATOS = 16
AJENO = "?"  # un pedazo donde dijo otra cosa: no se usa nunca
SIN_VOZ = 144  # muestras entre un golpe y otro donde la garganta no vibra: 6 milisegundos

# Si la persona no grabó un sonido, el más parecido.
PARECIDO = {
    "b": "B", "B": "b", "d": "D", "D": "d", "g": "G", "G": "g", "Y": "j", "j": "i", "w": "u", "N": "n", "R": "r", "r": "l", "S": "C",
    "C": "S", "x": "f", "f": "x", "m": "n", "n": "m", "p": "t", "t": "k", "k": "t", "s": "S", "l": "r", "i": "j", "u": "w", "a": "e",
    "e": "a", "o": "u",
}
CLASES = {letra: clase for clase, letras in enumerate(("aeo", "ij", "uw", "ptk", "bdg", "BDGY", "sSC", "fx", "mnN", "lrR", "_")) for letra in letras}
# Qué tanto se nota una unión a mitad de cada sonido: en una vocal, mucho; con la boca cerrada, casi nada.
SE_NOTA = {**dict.fromkeys("aeiou", 1.0), **dict.fromkeys("jw", 1.4), **dict.fromkeys("lR", 1.0), "r": 1.6, **dict.fromkeys("BDGY", 1.2),
           **dict.fromkeys("mnN", 0.7), **dict.fromkeys("bdg", 0.6), **dict.fromkeys("ptkC", 0.25), **dict.fromkeys("sSfx", 0.35), "_": 0.0}
UNIR, ACENTO, VECINO, FINAL, PUNTUACION, LARGO, DUDA = 0.9, 1.0, 0.35, 1.0, 0.5, 0.5, 3.0


class Pieza:
    """Un sonido dentro de una grabación."""

    __slots__ = ("toma", "letra", "fuerza", "desde", "centro", "hasta", "antes", "sigue", "falta", "va", "pausa", "largo", "vector", "tono", "raro")


def fuerza(muestras):
    return math.sqrt(senal.producto(muestras, muestras) / max(1, len(muestras)))


def limpiar(muestras):
    """Quita el zumbido grave y deja todas las grabaciones con el mismo volumen."""
    salida, antes, y = [], 0.0, 0.0
    for m in muestras:
        y = 0.984 * (y + m - antes)
        antes = m
        salida.append(y)
    tramos = sorted(fuerza(salida[i : i + 480]) for i in range(0, len(salida), 480))
    habla = tramos[len(tramos) * 6 // 10 :]
    gana = 2600 / max(1.0, sum(habla) / len(habla))
    tope = max(map(abs, salida)) or 1
    gana = min(gana, 30000 / tope)
    return array("h", (int(m * gana) for m in salida))


def _centro(letra, medida, desde, hasta):
    """El paso donde la boca está más quieta, que es donde menos se nota una unión."""
    if hasta - desde < 3:
        return (desde + hasta) // 2
    if letra in "ptkCbdgr":  # cerrada del todo: el momento más callado, antes de que estalle
        fin = desde + max(2, (hasta - desde) * (7 if letra == "r" else 6) // 10)
        return min(range(desde, fin), key=lambda i: medida.fuerza[i])
    tercio = (hasta - desde) * 3 // 10
    quietud = [
        sum(c * c for c in medida.rasgos[i][senal.COEFICIENTES + 1 :]) for i in range(desde + tercio, max(desde + tercio + 1, hasta - tercio))
    ]
    medio = len(quietud) / 2
    return desde + tercio + min(range(len(quietud)), key=lambda i: quietud[i] * (1 + abs(i - medio) / (medio + 1)))


def armar(tomas, avisar=lambda parte: None):
    """Prepara la voz con [(frase, muestras, medida)]. Devuelve lo que hay que guardar: (datos, sonido)."""
    listas = [(medida, fonemas.sonidos(frase)) for frase, _, medida in tomas]
    hechos = cortar(listas, avisar)
    calces = sorted(calza for _, calza, *_ in hechos)
    normal = calces[len(calces) // 2]
    sonido, grabadas = array("h"), []
    for (frase, muestras, medida), (_, sonidos), (cortes, calza, ajenos, dudosos) in zip(tomas, listas, hechos):
        if calza < normal - 4 or 3 * len(ajenos) > len(cortes):  # leyó otra cosa: mejor no usarla
            continue
        piezas = []
        for i in sorted(cortes):
            desde, hasta = cortes[i]
            letra = sonidos[i].letra
            centro = _centro(letra, medida, desde, hasta)
            piezas.append([
                AJENO if i in ajenos else letra, sonidos[i].fuerza, desde * PASO, centro * PASO, hasta * PASO, medida.tono[centro], medida.timbre[centro], i in dudosos,
            ])
        grabadas.append({"frase": frase, "lugar": len(sonido), "largo": len(muestras), "piezas": piezas, "latidos": senal.latidos(muestras, medida.tono)})
        sonido.extend(muestras)
    return {"hercios": HERCIOS, "grabadas": grabadas}, sonido


@lru_cache(4096)
def _subida(n):
    """Media campana: dos seguidas y encimadas suman siempre uno, así que una copia sin cambios sale idéntica."""
    return [0.5 - 0.5 * math.cos(math.pi * (i + 0.5) / n) for i in range(n)]


class VozPropia:
    def __init__(self, datos, sonido):
        self.sonido = sonido
        self.tomas = datos["grabadas"]
        self.piezas, self.pares, self.golpes = [], {}, []
        for n, toma in enumerate(self.tomas):
            self._agregar(n, toma)
            self.golpes.append(self._golpes(toma))
        self._comparar()

    def _agregar(self, n, toma):
        lista = toma["piezas"]
        for i, (letra, fuerza, desde, centro, hasta, tono, timbre, dudosa) in enumerate(lista):
            p = Pieza()
            p.toma, p.letra, p.fuerza, p.tono, p.vector, p.raro = n, letra, fuerza, tono, timbre, DUDA * dudosa
            p.desde, p.centro, p.hasta = desde, centro, hasta
            p.antes = lista[i - 1][0] if i else "_"
            p.sigue = lista[i + 1][0] if i + 1 < len(lista) else "_"
            if letra == "_":  # del silencio solo sirve lo pegado al sonido
                p.centro = max(desde, hasta - ORILLA) if i == 0 else min(hasta, desde + ORILLA) if i + 1 == len(lista) else (desde + hasta) // 2
            p.falta, p.pausa = _hasta_la_pausa([x[0] for x in lista], [x[1] for x in lista], i)
            p.va = _desde_la_pausa([x[0] for x in lista], i)
            p.largo = (hasta - desde) / HERCIOS
            if i:
                self.pares.setdefault((lista[i - 1][0], letra), []).append(len(self.piezas) - 1)
            self.piezas.append(p)

    def _comparar(self):
        """Deja el timbre de cada pieza en una escala donde la distancia es lo que se nota al unirlas."""
        con_voz = [math.log2(p.tono) for p in self.piezas if p.tono] or [7.0]
        self.tono_medio = sum(con_voz) / len(con_voz)
        columnas = list(zip(*(p.vector for p in self.piezas if p.letra not in ("_", AJENO)))) or [(0.0, 1.0)] * senal.COEFICIENTES
        medias = [sum(c) / len(c) for c in columnas]
        abren = [math.sqrt(sum((x - m) ** 2 for x in c) / len(c)) or 1.0 for c, m in zip(columnas, medias)]
        por_letra = {}
        for p in self.piezas:
            p.vector = [(x - m) / a * 0.45 for x, m, a in zip(p.vector, medias, abren)]
            p.vector.append(((math.log2(p.tono) - self.tono_medio) if p.tono else 0.0) * 5)
            por_letra.setdefault(p.letra, []).append(p.largo)
        dura = {letra: (m := sum(x) / len(x), math.sqrt(sum((v - m) ** 2 for v in x) / len(x)) or 0.01) for letra, x in por_letra.items()}
        for p in self.piezas:  # demasiado corta o larga para ser ese sonido: quizá se cortó mal
            media, abre = dura[p.letra]
            p.raro += LARGO * max(0.0, abs(p.largo - media) / abre - 1.5) if p.letra != "_" else 0.0

    def _golpes(self, toma):
        """Los latidos de la voz y, donde no hay, marcas parejas. Cada una es (lugar, si hay voz)."""
        marcas, antes = [], 0
        for lugar in [*toma["latidos"], toma["largo"]]:
            hueco = lugar - antes
            if hueco > 2.2 * HERCIOS / senal.GRAVE or not marcas:
                cuantas = max(1, round(hueco / SIN_VOZ))
                marcas += [(antes + hueco * k // cuantas, False) for k in range(1 if marcas else 0, cuantas)]
            if lugar < toma["largo"]:
                marcas.append((lugar, True))
            antes = lugar
        return marcas

    # --- Elegir los pedazos

    def _pedido(self, texto):
        """Los sonidos que hacen falta, cambiando los que nunca grabó por el más parecido."""
        hay = {letra for par in self.pares for letra in par} - {AJENO}
        pedidos = []
        for s in fonemas.sonidos(texto):
            letra, vistas = s.letra, set()
            while letra not in hay and letra not in vistas:
                vistas.add(letra)
                letra = PARECIDO.get(letra, letra)
            if letra in hay:
                pedidos.append(s._replace(letra=letra))
        return pedidos

    def _posibles(self, pedidos, i):
        """Pares de piezas (izquierda, derecha) para ir del sonido `i` al que sigue, con lo que cuesta cada uno."""
        a, b = pedidos[i].letra, pedidos[i + 1].letra
        letras, fuerzas = [s.letra for s in pedidos], [s.fuerza for s in pedidos]
        lado = self._cuesta(letras, fuerzas, i, "izquierda"), self._cuesta(letras, fuerzas, i + 1, "derecha")
        if juntas := self.pares.get((a, b)):
            return [(lado[0](j) + lado[1](j + 1), j, j + 1) for j in juntas]
        # Nunca dijo esos dos seguidos: se unen en el borde, con vecinos que muevan la boca parecido.
        izquierdas = sorted((lado[0](j), j) for (x, _), js in self.pares.items() if x == a for j in js)[:6]
        derechas = sorted((lado[1](j + 1), j + 1) for (_, y), js in self.pares.items() if y == b for j in js)[:6]
        return [(ci + cd + 1.5, j, k) for ci, j in izquierdas for cd, k in derechas]

    def _cuesta(self, letras, fuerzas, i, lado):
        """Qué tan distinta es una pieza de lo que hace falta en el lugar `i`."""
        letra, fuerza = letras[i], fuerzas[i]
        antes, sigue = letras[i - 1] if i else "_", letras[i + 1] if i + 1 < len(letras) else "_"
        falta, pausa = _hasta_la_pausa(letras, fuerzas, i)
        va = _desde_la_pausa(letras, i)
        piezas = self.piezas

        def costo(j):
            p = piezas[j]
            suma = 0.0
            if letra in fonemas.VOCALES and p.fuerza != fuerza:
                suma += ACENTO
            otro, quiere = (p.antes, antes) if lado == "izquierda" else (p.sigue, sigue)
            if otro != quiere:
                suma += VECINO if CLASES.get(otro) == CLASES[quiere] else 2 * VECINO
            if p.falta != falta and min(p.falta, falta) < 5:
                suma += FINAL * min(3, abs(p.falta - falta)) / 3
            if p.va != va and min(p.va, va) < 3:
                suma += FINAL * 0.3
            if falta < 7 and p.pausa != pausa:
                suma += PUNTUACION * (2 if fonemas.PREGUNTA in (pausa, p.pausa) else 1)
            return suma

        return costo

    def elegir(self, texto):
        """El camino más barato: piezas que sirvan y que se unan bien. Seguir en la misma grabación no cuesta nada."""
        pedidos = self._pedido(texto)
        columnas = []
        for i in range(len(pedidos) - 1):
            todas = sorted(self._posibles(pedidos, i))
            columnas.append((dict(((j, k), c) for c, j, k in todas), {(j, k) for _, j, k in todas[:CANDIDATOS]}))
        for (_, antes), (todas, quedan) in zip(columnas, columnas[1:]):  # la que sigue a una buena también entra
            quedan |= {(k, k + 1) for _, k in antes if (k, k + 1) in todas}
        for (todas, quedan), (_, sigue) in reversed(list(zip(columnas, columnas[1:]))):
            quedan |= {(j - 1, j) for j, _ in sigue if (j - 1, j) in todas}
        camino, dist = [], math.dist
        for i, (todas, quedan) in enumerate(columnas):
            nota = SE_NOTA[pedidos[i].letra]
            nuevos = {}
            for par in quedan:
                pieza, raro = self.piezas[par[0]].vector, self.piezas[par[0]].raro
                if camino:
                    valor, de = min(
                        (v + (0.0 if otro[1] == par[0] else raro + self.piezas[otro[1]].raro + nota * (UNIR + dist(self.piezas[otro[1]].vector, pieza))), otro)
                        for otro, (v, _) in camino[-1].items()
                    )
                else:
                    valor, de = 0.0, None
                nuevos[par] = valor + todas[par], de
            camino.append(nuevos)
        par = min(camino[-1], key=lambda p: camino[-1][p][0])
        elegidos = [par]
        for paso in reversed(camino[1:]):
            elegidos.append(par := paso[par][1])
        return pedidos, elegidos[::-1]

    # --- Unirlos

    def _tramos(self, pedidos, elegidos):
        """Lo seguido de una misma grabación va junto: (toma, desde, hasta) y, antes de cada silencio, cuánto dura."""
        tramos = []
        for i, (j, k) in enumerate(elegidos):
            a, b = self.piezas[j], self.piezas[k]
            if k == j + 1:
                trozos = [(a.toma, a.centro, b.centro)]
            else:
                trozos = [(a.toma, a.centro, a.hasta), (b.toma, b.desde, b.centro)]
            for toma, desde, hasta in trozos:
                en_pausa = pedidos[i].letra == "_" and i and desde == a.centro
                if tramos and not en_pausa and tramos[-1][0] == toma and tramos[-1][2] == desde:
                    tramos[-1][2] = hasta
                else:
                    tramos.append([toma, desde, hasta, PAUSA[pedidos[i].fuerza] if en_pausa else None])
        return tramos

    def decir(self, texto, velocidad=0):
        """Las muestras de la frase ya dicha. La velocidad va de -10 a 10, como en las voces de Windows."""
        pedidos = self._pedido(texto)
        if not any(s.letra != "_" for s in pedidos):
            return array("h")
        tramos = self._tramos(*self.elegir(texto))
        return _pegar(self, tramos, 1.05 ** velocidad)


def _hasta_la_pausa(letras, fuerzas, i):
    """Cuántos sonidos faltan para callarse (9 es lejos) y qué signo hay ahí."""
    for k in range(i, len(letras)):
        if letras[k] == "_" and k:
            return min(9, k - i), fuerzas[k]
    return 9, fonemas.PUNTO


def _desde_la_pausa(letras, i):
    for k in range(i, -1, -1):
        if letras[k] == "_":
            return min(9, i - k)
    return 9


def _pegar(voz, tramos, rapido):
    """Pone los golpes de voz de cada tramo uno detrás de otro, acercando el tono y el volumen de los que se juntan."""
    partes = []
    for toma, desde, hasta, pausa in tramos:
        lugar, golpes = voz.tomas[toma]["lugar"], voz.golpes[toma]
        a = next((n for n, (x, _) in enumerate(golpes) if x >= desde), len(golpes))
        b = next((n for n, (x, _) in enumerate(golpes) if x >= hasta), len(golpes))
        b = max(b, a + 1)
        partes.append({"toma": toma, "lugar": lugar, "golpes": golpes, "a": a, "b": min(b, len(golpes)), "pausa": pausa})
    for p in partes:
        p["tono"] = [_vuelta(p["golpes"], n) for n in range(p["a"], p["b"])]
    _emparejar(voz, partes)
    salida = [0.0] * 240
    lugar = 240.0
    for n, p in enumerate(partes):
        if p["pausa"]:
            lugar += p["pausa"] * HERCIOS / rapido
        lugar = _poner(voz, salida, lugar, partes, n, rapido)
    del salida[round(lugar) :]  # lo que quedó reservado de más
    tope = max(1.0, max(map(abs, salida)) / 32000)
    return array("h", (int(m / tope) for m in salida))


def _vuelta(golpes, n):
    """Cuántas muestras hay de un golpe al siguiente."""
    if n + 1 < len(golpes):
        largo = golpes[n + 1][0] - golpes[n][0]
        if largo <= 2.2 * HERCIOS / senal.GRAVE:
            return largo
    return golpes[n][0] - golpes[n - 1][0] if n and golpes[n][0] - golpes[n - 1][0] < 2.2 * HERCIOS / senal.GRAVE else SIN_VOZ


def _emparejar(voz, partes):
    """En cada unión, los dos lados se encuentran a mitad de camino, y el cambio se reparte por todo el trozo."""
    for p in partes:
        p["sube"], p["gana"] = [0.0, 0.0], [0.0, 0.0]
    for izquierda, derecha in zip(partes, partes[1:]):
        if derecha["pausa"]:
            continue
        a, b = _orilla(voz, izquierda, -1), _orilla(voz, derecha, 1)
        if a[0] and b[0]:
            salto = max(-0.5, min(0.5, math.log2(b[0] / a[0])))
            izquierda["sube"][1], derecha["sube"][0] = salto / 2, -salto / 2
            if a[1] and b[1]:
                salto = max(-1.6, min(1.6, math.log2(b[1] / a[1])))
                izquierda["gana"][1], derecha["gana"][0] = salto / 2, -salto / 2


def _orilla(voz, p, lado):
    """El tono y la fuerza de los tres golpes pegados a la unión, si tienen voz."""
    indices = range(p["b"] - 3, p["b"]) if lado < 0 else range(p["a"], p["a"] + 3)
    buenos = [n for n in indices if 0 < n < len(p["golpes"]) - 1 and p["golpes"][n][1]]
    if not buenos:
        return 0, 0
    tono = HERCIOS / (sum(_vuelta(p["golpes"], n) for n in buenos) / len(buenos))
    x, y = p["golpes"][buenos[0]][0], p["golpes"][min(buenos[-1] + 1, len(p["golpes"]) - 1)][0]
    return tono, fuerza(voz.sonido[p["lugar"] + x : p["lugar"] + y]) or 1


def _poner(voz, salida, lugar, partes, n, rapido):
    p = partes[n]
    a, b, golpes = p["a"], p["b"], p["golpes"]
    cuantos = b - a
    tiempos = [0.0]
    for t in p["tono"]:
        tiempos.append(tiempos[-1] + t)
    fin, t, k = tiempos[-1], 0.0, 0
    while t < fin - 1:
        while k + 1 < cuantos and abs(tiempos[k + 1] - t) <= abs(tiempos[k] - t):
            k += 1
        parte = t / fin
        con_voz = golpes[a + k][1]
        sube = p["sube"][0] * (1 - parte) + p["sube"][1] * parte if con_voz else 0.0
        gana = 2 ** (p["gana"][0] * (1 - parte) + p["gana"][1] * parte)
        vuelta = p["tono"][k] / 2**sube
        mezclas = [(p, a + k, gana)]
        # Cerca de una unión suenan los dos lados a la vez, uno apagándose y el otro entrando.
        for otra, borde, signo in ((n + 1, cuantos - k, 1), (n - 1, k + 1, -1)):
            if borde <= 3 and con_voz and 0 <= otra < len(partes) and not (partes[max(n, otra)]["pausa"]):
                q = partes[otra]
                gemelo = q["a"] - borde if signo > 0 else q["b"] - 1 + borde
                if 0 <= gemelo < len(q["golpes"]) and q["golpes"][gemelo][1]:
                    entra = 0.5 - (borde - 0.5) / 6
                    g = q["gana"][0 if signo > 0 else 1]
                    mezclas = [(x, y, z * (1 - entra)) for x, y, z in mezclas] + [(q, gemelo, 2**g * entra)]
        for q, golpe, cuanto in mezclas:
            _sumar(voz.sonido, salida, round(lugar), q["lugar"], q["golpes"], golpe, vuelta, cuanto, voz.tomas[q["toma"]]["largo"])
        lugar += vuelta
        t += vuelta * rapido
    return lugar


def _sumar(sonido, salida, donde, base, golpes, n, vuelta, cuanto, largo):
    """Copia un golpe de voz: desde el anterior hasta el siguiente, entrando y saliendo suave."""
    aqui = golpes[n][0]
    antes = min(aqui - golpes[n - 1][0] if n else SIN_VOZ, round(vuelta * 1.15), aqui)
    sigue = min(golpes[n + 1][0] - aqui if n + 1 < len(golpes) else SIN_VOZ, round(vuelta * 1.15), largo - aqui)
    if antes < 2 or sigue < 2:
        return
    antes = min(antes, donde)
    if len(salida) < donde + sigue:
        salida.extend([0.0] * (donde + sigue - len(salida) + 4096))
    centro = base + aqui
    ventana = _subida(antes) + _subida(sigue)[::-1]
    if cuanto != 1:
        ventana = [v * cuanto for v in ventana]
    a, b = donde - antes, donde + sigue
    salida[a:b] = map(add, salida[a:b], map(mul, sonido[centro - antes : centro + sigue], ventana))


def guardar(carpeta, datos, sonido):
    """Los dos archivos se cambian al final y de un golpe: si se apaga la PC a la mitad, queda la voz de antes."""
    nuevos = [carpeta / "voz.pcm.nuevo", carpeta / "voz.json.nuevo"]
    nuevos[0].write_bytes(sonido.tobytes())
    nuevos[1].write_text(json.dumps(datos), encoding="utf-8")
    for nuevo in nuevos:
        nuevo.replace(nuevo.with_suffix(""))


def abrir(carpeta):
    sonido, datos = array("h", (carpeta / "voz.pcm").read_bytes()), json.loads((carpeta / "voz.json").read_text(encoding="utf-8"))
    if len(sonido) < max(toma["lugar"] + toma["largo"] for toma in datos["grabadas"]):
        raise ValueError("ese sonido no es de esa voz")
    return VozPropia(datos, sonido)


def preparar(frase, datos):
    """Una grabación recién hecha, lista para `armar`."""
    muestras = limpiar(senal.leer(datos))
    return frase, muestras, Medida(muestras)
