"""Lo que comparten los archivos de Word, Excel y PowerPoint: por dentro son un .zip con XML, y no hace falta tener Office.

Dentro va también el Markdown original, para poder corregirlos después sin perder el formato. Office lo quita al guardar:
así se sabe que la persona ya lo cambió por su cuenta y no hay que tocárselo.
"""
import io
import re
import zipfile

CABECERA = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
FORMATOS = "http://schemas.openxmlformats.org"
ORIGINAL = "vision.md"
MAX_ORIGINAL = 10_000_000  # bytes: uno con mala intención puede inflarse hasta llenar la memoria
CON_FORMATO = re.compile(r"(\*\*.+?\*\*|`[^`]+`|(?<!\w)[*_][^*_\s][^*_]*[*_](?!\w))")


def limpio(texto):
    """Sin los caracteres que dañan el XML."""
    return "".join(c for c in texto.replace("\r\n", "\n") if c.isprintable() or c in "\n\t")


def tramos(linea):
    """Los pedazos de una línea, cada uno con su marca: «**» negrita, «*» cursiva, «`» código, o nada."""
    for parte in filter(None, CON_FORMATO.split(linea)):
        marca = "" if not CON_FORMATO.fullmatch(parte) else "**" if parte.startswith("**") else parte[0].replace("_", "*")
        yield parte.strip("*`_") if marca else parte, marca


def filas(lineas):
    """Las de una tabla de Markdown, todas con el mismo número de columnas."""
    leidas = [[celda.strip() for celda in linea.strip().strip("|").split("|")] for linea in lineas]
    leidas = [fila for fila in leidas if not all(re.fullmatch(r":?-+:?", celda) for celda in fila)]
    columnas = max(map(len, leidas), default=1)
    return [fila + [""] * (columnas - len(fila)) for fila in leidas]


def relaciones(*enlaces):
    """Qué partes usa una parte: («slide», «slides/slide1.xml») queda como rId1, y así las demás."""
    cuerpo = "".join(
        f'<Relationship Id="rId{i}" Type="{FORMATOS}/officeDocument/2006/relationships/{tipo}" Target="{destino}"/>'
        for i, (tipo, destino) in enumerate(enlaces, 1)
    )
    return f'<Relationships xmlns="{FORMATOS}/package/2006/relationships">{cuerpo}</Relationships>'


def empaquetar(partes, tipos, markdown):
    """El archivo completo. `tipos` dice qué es cada parte, sin el comienzo, que siempre es igual. La primera manda."""
    detalle = "".join(
        f'<Override PartName="/{parte}" ContentType="application/vnd.openxmlformats-officedocument.{tipo}+xml"/>'
        for parte, tipo in tipos.items()
    )
    contenido = (
        f'<Types xmlns="{FORMATOS}/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/><Default Extension="md" ContentType="text/markdown"/>{detalle}</Types>'
    )
    archivo = io.BytesIO()
    with zipfile.ZipFile(archivo, "w", zipfile.ZIP_DEFLATED) as comprimido:
        principal = relaciones(("officeDocument", next(iter(tipos))))
        for nombre, parte in {"[Content_Types].xml": contenido, "_rels/.rels": principal, **partes}.items():
            comprimido.writestr(nombre, CABECERA + parte)
        comprimido.writestr(ORIGINAL, markdown)
    return archivo.getvalue()


def original(ruta):
    """El Markdown de un archivo creado aquí, o None si lo hizo otro programa o la persona ya lo cambió con Office."""
    try:
        with zipfile.ZipFile(ruta) as comprimido:
            pequeno = comprimido.getinfo(ORIGINAL).file_size < MAX_ORIGINAL
            return comprimido.read(ORIGINAL).decode() if pequeno else None
    except (KeyError, ValueError, zipfile.BadZipFile):
        return None
