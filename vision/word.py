"""Crea documentos de Word a partir de Markdown sencillo."""
import re
from xml.sax.saxutils import escape

from .oficina import FORMATOS, empaquetar, filas, limpio, relaciones, tramos

ANCHO = 9000  # de la zona de texto, en veinteavos de punto
NEGRITA = "<w:b/>"
CODIGO = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:sz w:val="20"/>'
CITA = '<w:i/><w:color w:val="595959"/>'
JUNTO = '<w:spacing w:after="40"/>'
FONDO = '<w:shd w:val="clear" w:fill="F2F2F2"/><w:spacing w:after="0"/>'
BORDES = "".join(
    f'<w:{lado} w:val="single" w:sz="4" w:color="BFBFBF"/>'
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV")
)
LETRAS = {"**": NEGRITA, "*": "<w:i/>", "`": CODIGO, "": ""}


# --- De Markdown a párrafos de Word


def _tramos(linea, letra=""):
    """El texto de una línea, con sus negritas, cursivas y código."""
    return "".join(
        f'<w:r><w:rPr>{letra}{LETRAS[marca]}</w:rPr><w:t xml:space="preserve">{escape(texto)}</w:t></w:r>'
        for texto, marca in tramos(linea)
    )


def _parrafo(texto, forma="", letra=""):
    return f"<w:p><w:pPr>{forma}</w:pPr>{_tramos(texto, letra)}</w:p>"


def _punto(sangria, marca, texto):
    margen = 360 + 180 * len(sangria)
    forma = (
        f'<w:tabs><w:tab w:val="left" w:pos="{margen}"/></w:tabs><w:spacing w:after="60"/>'
        f'<w:ind w:left="{margen}" w:hanging="360"/>'
    )
    return f"<w:p><w:pPr>{forma}</w:pPr><w:r><w:t>{marca}</w:t></w:r><w:r><w:tab/></w:r>{_tramos(texto)}</w:p>"


def _tabla(lineas):
    leidas = filas(lineas)
    columnas = len(leidas[0]) if leidas else 1
    ancho, cuerpo = ANCHO // columnas, ""
    for i, fila in enumerate(leidas):
        cuerpo += "<w:tr>"
        for celda in fila:
            contenido = _parrafo(celda, JUNTO, "" if i else NEGRITA)
            cuerpo += f'<w:tc><w:tcPr><w:tcW w:w="{ancho}" w:type="dxa"/></w:tcPr>{contenido}</w:tc>'
        cuerpo += "</w:tr>"
    return (
        f'<w:tbl><w:tblPr><w:tblW w:w="{ANCHO}" w:type="dxa"/><w:tblBorders>{BORDES}</w:tblBorders></w:tblPr>'
        f'<w:tblGrid>{"<w:gridCol/>" * columnas}</w:tblGrid>{cuerpo}</w:tbl><w:p/>'
    )


def _cuerpo(texto):
    salida, tabla, en_codigo = "", [], False
    for linea in [*texto.split("\n"), ""]:
        if linea.lstrip().startswith("|") and not en_codigo:
            tabla.append(linea)
            continue
        if tabla:
            salida += _tabla(tabla)
            tabla = []
        if linea.lstrip().startswith("```"):
            en_codigo = not en_codigo
        elif en_codigo:
            letras = f'<w:rPr>{CODIGO}</w:rPr><w:t xml:space="preserve">{escape(linea)}</w:t>'
            salida += f"<w:p><w:pPr>{FONDO}</w:pPr><w:r>{letras}</w:r></w:p>"
        elif titulo := re.match(r"(#{2,6}|#(?=\s))\s*(.+)", linea):  # «##El Sol», sin el espacio, también
            salida += _parrafo(titulo[2].strip("*# "), f'<w:pStyle w:val="Heading{min(len(titulo[1]), 3)}"/>')
        elif punto := re.match(r"(\s*)([-*+]|\d+[.)])\s+(.+)", linea):
            salida += _punto(punto[1], punto[2] if punto[2][0].isdigit() else "•", punto[3])
        elif cita := re.match(r"\s*>\s?(.*)", linea):
            salida += _parrafo(cita[1], '<w:ind w:left="360"/>', CITA)
        elif linea.strip() and not re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", linea):  # «---» solo separa
            salida += _parrafo(linea.strip())
    return salida


# --- El archivo

ESPACIO = f'xmlns:w="{FORMATOS}/wordprocessingml/2006/main"'


def _titulo(nivel, tamano):
    return (
        f'<w:style w:type="paragraph" w:styleId="Heading{nivel}"><w:name w:val="heading {nivel}"/>'
        '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
        f'<w:pPr><w:keepNext/><w:spacing w:before="{320 - 40 * nivel}" w:after="80"/><w:outlineLvl w:val="{nivel - 1}"/></w:pPr>'
        f'<w:rPr><w:b/><w:color w:val="1F3864"/><w:sz w:val="{tamano}"/></w:rPr></w:style>'
    )


ESTILOS = (
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/>'
    '<w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr>'
    '<w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="es-EC"/></w:rPr>'
    f"</w:style>{_titulo(1, 36)}{_titulo(2, 28)}{_titulo(3, 24)}"
)
PAGINA = (  # A4 con márgenes de 2,5 cm
    '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1417" w:right="1417" w:bottom="1417" w:left="1417" '
    'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
)


def crear(texto):
    """El documento completo, listo para guardarlo con la extensión .docx."""
    texto = limpio(texto)
    partes = {
        "word/_rels/document.xml.rels": relaciones(("styles", "styles.xml")),
        "word/styles.xml": f"<w:styles {ESPACIO}>{ESTILOS}</w:styles>",
        "word/document.xml": f"<w:document {ESPACIO}><w:body>{_cuerpo(texto)}{PAGINA}</w:body></w:document>",
    }
    tipos = {"word/document.xml": "wordprocessingml.document.main", "word/styles.xml": "wordprocessingml.styles"}
    return empaquetar(partes, tipos, texto)
