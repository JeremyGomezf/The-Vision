"""Las grabaciones con que la persona le presta su voz a Vision. Se quedan en `mi-voz/`, que no se sube a Git.

Cada frase son dos archivos: `007.wav`, y `007.txt` con lo que se leyó. `python -m vision.mi_voz` arma la voz con todas.
En `mi-voz/frases.txt` van, una por línea, las que cada quien quiera sumar: lo que dice siempre suena entero, sin uniones.
"""
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import config, ejecucion, fonemas, senal, voz_propia

FRASES = (Path(__file__).parent / "frases.txt").read_text(encoding="utf-8").splitlines()  # van primero las que más aportan
MINIMO, BASTANTE = 25, 40  # con cuántas ya se le entiende, y con cuántas suena bien
TRAMO = senal.HERCIOS // 100  # se mira de a 10 milisegundos
ORILLA = 25  # tramos que se dejan de silencio a cada lado
POR_SONIDO = 0.075  # segundos: lo que dura un sonido, hablando normal


def duracion(frase):
    """Cuántos segundos se tarda, más o menos, en leerla."""
    return round(len(fonemas.sonidos(frase)) * POR_SONIDO, 1)


def frases():
    """Las que hay que leer. Las propias van después de las que ya alcanzan para sonar bien."""
    try:
        suyas = (config.MI_VOZ / "frases.txt").read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return FRASES
    suyas = [frase for frase in dict.fromkeys(map(str.strip, suyas)) if len(fonemas.sonidos(frase)) > 3 and frase not in FRASES]
    return [*FRASES[:BASTANTE], *suyas, *FRASES[BASTANTE:]]


def grabadas():
    """Lo que ya leyó: {frase: su grabación}."""
    parejas = ((ruta.with_suffix(".txt"), ruta) for ruta in sorted(config.MI_VOZ.glob("[0-9]*.wav")))
    return {texto.read_text(encoding="utf-8").strip(): ruta for texto, ruta in parejas if texto.is_file()}


def estado():
    hechas, todas = grabadas(), frases()
    return {
        "frases": todas, "segundos": [duracion(frase) for frase in todas],
        "hechas": [n for n, frase in enumerate(todas) if frase in hechas], "minimo": MINIMO, "bastante": BASTANTE,
    }


def _fuerzas(muestras):
    return [voz_propia.fuerza(muestras[i : i + TRAMO]) for i in range(0, len(muestras) - TRAMO + 1, TRAMO)]


def revisar(muestras, frase):
    """Devuelve (qué le falla, desde, hasta): si sirve, la parte donde habla."""
    fuerzas = _fuerzas(muestras)
    if len(fuerzas) < 2 * ORILLA:
        return "No alcancé a oírte.", 0, 0
    orden = sorted(fuerzas)
    ruido, voz = orden[len(orden) // 10], orden[-len(orden) // 5]
    suena = [i for i, fuerza in enumerate(fuerzas) if fuerza > max(ruido * 2, voz * 0.04)]
    if voz < 90 or not suena:
        return "Se oye muy bajito. Acércate un poco al micrófono.", 0, 0
    if voz < 6 * ruido:  # 15 decibeles
        return "Hay mucho ruido de fondo. Apaga el ventilador o la música, o acércate más.", 0, 0
    if sum(abs(m) > 32600 for m in muestras) > 20:
        return "Sonó demasiado fuerte. Aléjate un poco del micrófono.", 0, 0
    dura, espera = (suena[-1] - suena[0]) / 100, duracion(frase)
    if dura < espera * 0.5:
        return "Se cortó antes de terminar. Léela completa.", 0, 0
    if dura > espera * 2.2 + 1.5:
        return "Duró demasiado. Léela de corrido, sin otras palabras.", 0, 0
    return "", max(0, suena[0] - ORILLA) * TRAMO, (suena[-1] + 1 + ORILLA) * TRAMO


def guardar(frase, datos):
    """Guarda la grabación de una frase si sirve. Si no, devuelve por qué, para que la repita."""
    if frase not in frases():
        raise ValueError(f"no te pedí leer «{frase}»")
    muestras = senal.leer(datos)
    problema, desde, hasta = revisar(muestras, frase)
    if problema:
        return problema
    config.MI_VOZ.mkdir(exist_ok=True)
    if not (ruta := grabadas().get(frase)):
        ultima = max((int(otra.stem) for otra in config.MI_VOZ.glob("[0-9]*.wav")), default=0)
        ruta = config.MI_VOZ / f"{ultima + 1:03}.wav"
    ruta.write_bytes(senal.escribir(muestras[desde:hasta]))
    ruta.with_suffix(".txt").write_text(frase, encoding="utf-8")
    return ""


def armar():
    """Arma la voz en un programa aparte, para que la ventana siga respondiendo. Va diciendo cuánto lleva, de 0 a 1."""
    lento = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    with subprocess.Popen(
        [ejecucion.PYTHON, "-m", "vision.mi_voz"], cwd=config.RAIZ, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        env=os.environ | {"VISION_MI_VOZ": str(config.MI_VOZ)}, creationflags=ejecucion.SIN_VENTANA | lento,
    ) as proceso:
        try:
            yield from map(float, proceso.stdout)
        finally:
            if proceso.poll() is None and proceso.stdout.read(1):  # cerraron la ventana a la mitad
                proceso.kill()
    if proceso.returncode:
        raise ValueError("No pude armar tu voz con estas grabaciones")


def _medir(ruta):
    return voz_propia.preparar(ruta.with_suffix(".txt").read_text(encoding="utf-8").strip(), ruta.read_bytes())


def main():
    rutas, tomas = list(grabadas().values()), []
    with ProcessPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as equipo:
        for toma in equipo.map(_medir, rutas):
            tomas.append(toma)
            print(0.4 * len(tomas) / len(rutas), flush=True)
    voz_propia.guardar(config.MI_VOZ, *voz_propia.armar(tomas, lambda parte: print(0.4 + 0.6 * parte, flush=True)))


if __name__ == "__main__":
    main()
