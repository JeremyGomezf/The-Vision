"""Pasa las mismas preguntas y tareas por cada modelo, y guarda aciertos, tiempos y respuestas."""
import argparse
import json
import platform
import re
import statistics
import tempfile
import time
from datetime import datetime
from pathlib import Path

from vision import agente, config, ollama
from vision.rag import Indice
from vision.texto import contiene, normalizar

from . import tareas

CARPETA = Path(__file__).resolve().parent
PREGUNTAS = CARPETA / "preguntas.json"
DOCUMENTOS = CARPETA / "documentos"
RESULTADOS = CARPETA / "resultados"

# Formas de admitir que no se sabe, ya sin tildes. Exigen un verbo concreto:
# un «no» suelto, «no se preocupe» o «no hay problema» no cuentan.
ADMITE_NO_SABER = re.compile(
    r"\bno (lo |la )?(se|sabria|conozco|encuentro|encontre|dispongo|cuento con|puedo|es posible|"
    r"hay|existe|existen|aparece|figura|consta|tengo|tiene|incluye|incluyen|contiene|contienen|"
    r"menciona|mencionan|indica|indican|especifica|especifican|proporciona|proporcionan|dice|dicen|"
    r"se (menciona|indica|especifica|encuentra|encontro|dice|proporciona|detalla|incluye|establece|sabe))\b"
    r"(?! (preocup|negar|(ningun |ninguna |la menor )?(problema|duda|inconveniente|perdida)))"
    r"|\b(desconozco|sin informacion|falta informacion)\b"
)
# Lo que va justo antes de un dato negado: «no 30», «no es la sala Manglar». Tiene que ser en la misma frase, y
# «no es otra que Canberra» o «no dura más de 12 días» no niegan el dato.
NIEGA = (
    r"\bno (?:(?:lo |la |se )?(?:es|son|era|eran|fue|fueron|seria|serian|pagas?|cuesta|vale|dura|cierra|imprime|escribio|llama) "
    r"(?:(?!(?:sino|pero|que|es|son|otr[oa]s?|mas|menos|solo|hasta|antes)\b)[^\s.,;:]+ ){0,3})?[^\w\s.,;:]*"
)


def afirma(respuesta, dato):
    """Como `contiene`, pero en «no es Canberra, es Sídney» Canberra no cuenta."""
    negado = NIEGA + re.escape(normalizar(dato)) + r"(?!\w)"
    return contiene(re.sub(negado, " ", normalizar(respuesta)), dato)


def calificar(pregunta, respuesta):
    """Devuelve el motivo del fallo, o None si la respuesta es correcta."""
    if not respuesta.strip():
        return "respuesta vacía"
    for prohibida in pregunta.get("no_debe_decir", []):
        if contiene(respuesta, prohibida):
            return f"dijo «{prohibida}»"
    for opciones in pregunta.get("debe_decir", []):
        if not any(afirma(respuesta, opcion) for opcion in opciones):
            return f"faltó «{opciones[0]}»"
    if pregunta.get("debe_admitir_que_no_sabe") and not ADMITE_NO_SABER.search(normalizar(respuesta)):
        return "no admitió que no sabe"
    return None


def negar(*_):
    """La evaluación nunca da permiso para escribir ni ejecutar."""
    return False


def buscar_fragmentos(preguntas):
    """Busca una sola vez: así todos los modelos reciben exactamente lo mismo."""
    original = config.BASE_DATOS
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporal:
        # Si el índice llega a guardarse en disco, que no toque los datos del usuario.
        config.BASE_DATOS = Path(temporal) / "evaluacion.db"
        try:
            indice = Indice()
            indice.indexar(DOCUMENTOS)
            fragmentos = {p["id"]: indice.buscar(p["pregunta"]) for p in preguntas}
            indice.cerrar()
            return fragmentos
        finally:
            config.BASE_DATOS = original


def evaluar(modelo, preguntas, fragmentos, avisar=print):
    ollama.chat(modelo, [{"role": "user", "content": "Hola"}])  # carga el modelo sin medirlo
    resultados = []
    for numero, pregunta in enumerate(preguntas, 1):
        sistema = agente.contexto([], fragmentos[pregunta["id"]])
        inicio = time.perf_counter()
        respuesta = agente.responder(modelo, pregunta["pregunta"], [], sistema, negar)
        segundos = time.perf_counter() - inicio
        if respuesta == agente.DETENIDO:
            raise KeyboardInterrupt
        fallo = calificar(pregunta, respuesta)
        avisar(f"  {numero}/{len(preguntas)} {pregunta['id']}: {fallo or 'bien'} ({segundos:.1f} s)")
        resultados.append({"pregunta": pregunta, "respuesta": respuesta, "segundos": segundos, "fallo": fallo})
    return resultados


def informe(por_modelo, fecha):
    categorias = list(dict.fromkeys(r["pregunta"]["categoria"] for rs in por_modelo.values() for r in rs))
    lineas = [
        "# Evaluación de modelos",
        "",
        f"{fecha:%Y-%m-%d %H:%M} · {platform.system()} · contexto de {config.CONTEXTO} tokens",
        "",
        "| Modelo | Aciertos | " + " | ".join(categorias) + " | Segundos por respuesta (mediana) |",
        "| --- " * (len(categorias) + 3) + "|",
    ]
    for modelo, resultados in por_modelo.items():
        celdas = [resultados] + [[r for r in resultados if r["pregunta"]["categoria"] == c] for c in categorias]
        cuentas = [f"{sum(r['fallo'] is None for r in grupo)}/{len(grupo)}" for grupo in celdas]
        # Una tarea del agente son varias respuestas: mezclarlas haría parecer lento al modelo.
        mediana = statistics.median(r["segundos"] for r in resultados if r["pregunta"]["categoria"] != tareas.CATEGORIA)
        lineas.append(f"| {modelo} | " + " | ".join(cuentas) + f" | {mediana:.1f} |")
    lineas += ["", "La calificación busca palabras clave: lee las respuestas antes de decidir."]
    for modelo, resultados in por_modelo.items():
        lineas += ["", f"## {modelo}"]
        for r in resultados:
            estado = "Bien" if r["fallo"] is None else f"Mal: {r['fallo']}"
            cita = "\n".join("> " + linea for linea in (r["respuesta"].strip() or "(vacía)").splitlines())
            lineas += ["", f"**{r['pregunta']['pregunta']}**", "", f"{estado} · {r['segundos']:.1f} s", "", cita]
    return "\n".join(lineas) + "\n"


def main(argumentos=None):
    analizador = argparse.ArgumentParser(prog="python -m evaluacion", description=__doc__)
    analizador.add_argument("modelos", nargs="*", help="modelos de Ollama; si no pones, usa los de config.py")
    opciones = analizador.parse_args(argumentos)
    modelos = list(dict.fromkeys(opciones.modelos or [config.MODELOS["general"], config.MODELOS["codigo"]]))
    config.INTERNET = False  # se compara lo que sabe cada modelo, no lo que encuentra el buscador
    preguntas = json.loads(PREGUNTAS.read_text(encoding="utf-8"))

    print("Buscando en los documentos de ejemplo...")
    try:
        fragmentos = buscar_fragmentos(preguntas)
    except ollama.ErrorModelo as error:
        print(f"{error}\nRevisa que Ollama esté abierto y descarga: ollama pull {config.MODELOS['embeddings']}")
        return 1

    por_modelo = {}
    for modelo in modelos:
        print(f"\n{modelo}")
        try:
            por_modelo[modelo] = evaluar(modelo, preguntas, fragmentos) + tareas.evaluar(modelo)
        except ollama.ErrorModelo as error:
            print(f"  No se pudo evaluar, queda fuera del informe: {error}")
        except KeyboardInterrupt:
            print("\nDetenido: el informe solo incluye los modelos que terminaron.")
            break
    if not por_modelo:
        return 1

    ahora = datetime.now()
    RESULTADOS.mkdir(exist_ok=True)
    destino = RESULTADOS / f"{ahora:%Y-%m-%d-%H%M%S}.md"
    destino.write_text(informe(por_modelo, ahora), encoding="utf-8")
    print()
    for modelo, resultados in por_modelo.items():
        print(f"{modelo}: {sum(r['fallo'] is None for r in resultados)}/{len(resultados)}")
    print(f"Informe: {destino}")
    return 0 if len(por_modelo) == len(modelos) else 1
