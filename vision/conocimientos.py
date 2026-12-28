"""Los textos que comparte el equipo llegan ya leídos: sus vectores van en Git, junto a ellos.

    python -m vision.conocimientos

Se usa después de agregar o cambiar un texto de `documentos/conocimientos`. Una PC sin tarjeta gráfica tarda unos 8 minutos
en leerlos todos; así los lee una sola, y las demás solo copian el resultado.
"""
import base64
import hashlib
import json
import tempfile
from array import array
from functools import lru_cache
from pathlib import Path

from . import config

CARPETA = "conocimientos/"
ARCHIVO = config.RAIZ / "documentos" / "conocimientos" / "vectores.json"


def _huella(textos):
    """Si cambia una letra, el nombre o la forma de trocear, ya no sirve lo guardado."""
    return hashlib.sha256("\0".join(textos).replace("\r\n", "\n").encode()).hexdigest()


@lru_cache(maxsize=1)
def _guardados():
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def vectores(nombre, textos):
    """Los de un documento, o None si no están o ya no corresponden. No hace falta que midan lo mismo: el índice los iguala."""
    if _guardados().get("modelo") != config.MODELOS["embeddings"]:
        return None
    suyos = _guardados()["documentos"].get(nombre)
    if not suyos or suyos["huella"] != _huella(textos):
        return None
    todos = array("b", base64.b64decode(suyos["vectores"]))
    largo = len(todos) // len(textos)
    return [todos[i : i + largo] for i in range(0, len(todos), largo)]


def _apretar(vector):
    """Cada número en un byte en vez de cuatro. Al buscar da casi lo mismo: ver `docs/DECISIONES.md`."""
    mayor = max(map(abs, vector))
    return array("b", [round(x * 127 / mayor) for x in vector])


def guardar(indice, forma):
    """Deja en el archivo lo que el índice sabe de los textos compartidos. `forma` arma lo que se leyó de cada trozo."""
    documentos = {}
    for nombre, texto, vector in indice.db.execute("SELECT documento, texto, vector FROM trozos ORDER BY documento, id"):
        textos, apretados = documentos.setdefault(nombre, ([], array("b")))
        textos.append(forma(nombre, texto))
        apretados.extend(_apretar(array("f", vector)))
    datos = {"modelo": config.MODELOS["embeddings"], "documentos": {
        nombre: {"huella": _huella(textos), "vectores": base64.b64encode(apretados).decode()}
        for nombre, (textos, apretados) in documentos.items()
    }}
    ARCHIVO.write_text(json.dumps(datos, indent=0), encoding="utf-8", newline="\n")
    return sum(len(textos) for textos, _ in documentos.values())


def main():
    from . import rag  # aquí, porque `rag` usa este módulo

    with tempfile.TemporaryDirectory() as temporal:
        indice = rag.Indice(Path(temporal) / "indice.db")
        try:
            indice.indexar(config.RAIZ / "documentos", solo=CARPETA)
            print(f"Listo: {guardar(indice, rag.para_leer)} trozos en {ARCHIVO.name}. Súbelo a Git junto con los textos.")
        finally:
            indice.cerrar()


if __name__ == "__main__":
    main()
