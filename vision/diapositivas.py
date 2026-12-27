"""Crea presentaciones de PowerPoint a partir de Markdown: cada título empieza una diapositiva."""
import math
import re
from xml.sax.saxutils import escape

from .oficina import FORMATOS, empaquetar, filas, limpio, relaciones, tramos

ANCHO, ALTO = 12_192_000, 6_858_000  # la pantalla ancha de siempre. Todo se mide en estas unidades: 12 700 son un punto
MARGEN = 762_000
ARRIBA, FONDO = 1_640_000, 6_150_000  # entre dónde va el contenido
TAMANOS = 28, 24, 20, 18, 16  # letras, en puntos: se usa la más grande con la que todo cabe
COLORES = {
    "dk1": "1A1F2B", "lt1": "FFFFFF", "dk2": "0B1B33", "lt2": "EAF4FB", "accent1": "1C9BD8", "accent2": "F2A541",
    "accent3": "7C5CFC", "accent4": "2BB673", "accent5": "E4572E", "accent6": "5B6B82", "hlink": "1C7ED6", "folHlink": "7C5CFC",
}
ESPACIOS = (
    f'xmlns:a="{FORMATOS}/drawingml/2006/main" xmlns:r="{FORMATOS}/officeDocument/2006/relationships" '
    f'xmlns:p="{FORMATOS}/presentationml/2006/main"'
)
DEL_PATRON = "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
FIJA = '<a:latin typeface="Consolas"/><a:cs typeface="Consolas"/>'
VACIO = '<a:p><a:endParaRPr lang="es-EC"/></a:p>'
# «## El ciclo», y también «**Diapositiva 3: El ciclo**», que es como la escribe un modelo al que no se le dijo cómo.
TITULO = re.compile(r"(#{2,6}|#(?=\s))\s*(.+)|\W*(?:diapositiva|slide)\s*\d+\s*[:.–-]\s*(.+)", re.IGNORECASE)
NUMERADA = re.compile(r"\W*(?:diapositiva|slide)\s*\d+\s*(?:[:.–-]\s*|$)", re.IGNORECASE)
PUNTO = re.compile(r"(\s*)([-*+•]|\d+[.)])\s+(.+)")
# La primera línea, si no es una frase, una lista ni una tabla: «El agua», «**El agua**», «Título: El agua».
DE_LA_PORTADA = re.compile(r"[*_]*(?:t[ií]tulo[*_]*:[*_]*\s*)?([^\W_](?:.{0,88}[^\s.:;|*_])?)[*_]*", re.IGNORECASE)
RAYA = re.compile(r"\s*([-*_])(\s*\1){2,}\s*")


# --- Del texto a las diapositivas


def _separar(texto):
    """[(título, renglones)]. «---» también separa, pero solo hace falta si lo que sigue no tiene título."""
    encontradas, en_codigo, nueva = [], False, True
    solo_subtitulos = all(len(almohadillas) > 2 for almohadillas in re.findall(r"^(#{2,6}|#(?=\s))", texto, re.MULTILINE))
    for linea in texto.split("\n"):
        if linea.lstrip().startswith("```"):
            en_codigo = not en_codigo
        titulo = None if en_codigo else TITULO.fullmatch(linea.strip())
        if titulo and (not titulo[1] or len(titulo[1]) < 3 or solo_subtitulos):
            encontradas.append((NUMERADA.sub("", titulo[2] or titulo[3]).strip("*# "), []))
            nueva = False
        elif titulo:  # «### Ventajas» es un subtítulo de la misma
            encontradas = encontradas or [("", [])]
            encontradas[-1][1].append(f"**{titulo[2].strip('*# ')}**")
        elif not en_codigo and RAYA.fullmatch(linea):
            nueva = True
        elif linea.strip():
            if nueva or not encontradas:
                encontradas.append(("", []))
            encontradas[-1][1].append(linea.rstrip())
            nueva = False
    titulo, renglones = encontradas[0] if len(encontradas) > 1 else ("", [])
    if not titulo and renglones and not PUNTO.match(renglones[0]) and (titulo := DE_LA_PORTADA.fullmatch(renglones[0].strip())):
        encontradas[0] = (titulo[1], renglones[1:])
    return encontradas or [("", [])]


def _partir(renglones):
    """(párrafos, filas de la tabla): cada párrafo es (texto, nivel, marca). La marca es «•», «1», «`» si es código, o nada."""
    parrafos, tabla, en_codigo = [], [], False
    for linea in renglones:
        if linea.lstrip().startswith("```"):
            en_codigo = not en_codigo
        elif en_codigo:
            parrafos.append((linea, 0, "`"))
        elif linea.lstrip().startswith("|"):
            tabla.append(linea)
        elif punto := PUNTO.fullmatch(linea):
            nivel = min(len(punto[1].expandtabs(4)) // 2, 4)
            parrafos.append((punto[3], nivel, "1" if punto[2][0].isdigit() else "•"))
        else:
            parrafos.append((linea.strip().removeprefix("> "), 0, ""))
    return parrafos, filas(tabla)


def _alto(parrafos, tamano):
    """Cuántos puntos ocupan, más o menos: una letra mide la mitad de ancho que de alto."""
    caben = (ANCHO - 2 * MARGEN) / 12_700 / (tamano * 0.5)
    return sum(
        math.ceil(max(len(texto), 1) / (caben - 4 * nivel)) * tamano * 1.2 + tamano * 0.4 for texto, nivel, _ in parrafos
    )


def _repartir(titulo, parrafos, tabla):
    """[(título, párrafos, tabla, tamaño)]: si no cabe ni con la letra pequeña, sigue en otra."""
    libre = (FONDO - ARRIBA) / 12_700
    para_texto = libre - min(len(tabla) * 30 + 12, libre * 0.75) if tabla else libre
    for tamano in TAMANOS:
        if _alto(parrafos, tamano) <= para_texto:
            return [(titulo, parrafos, tabla, tamano)]
    if len(parrafos) < 2:
        return [(titulo, parrafos, tabla, TAMANOS[-1])]
    if tabla:
        return [*_repartir(titulo, parrafos, []), (titulo, [], tabla, TAMANOS[1])]
    corte = next((i for i in range(1, len(parrafos)) if _alto(parrafos[: i + 1], TAMANOS[1]) > libre), len(parrafos) // 2)
    return [(titulo, parrafos[:corte], [], TAMANOS[1]), *_repartir(titulo, parrafos[corte:], [])]


# --- De las diapositivas al XML


def _color(nombre, transparencia=""):
    return f'<a:solidFill><a:schemeClr val="{nombre}">{transparencia}</a:schemeClr></a:solidFill>'


def _letras(partes, tamano=0, negrita=False, color=""):
    """`partes` es lo que da `tramos`. Sin tamaño ni color, los del diseño."""
    letras = ""
    for texto, marca in partes:
        como = f' sz="{tamano * 100}"' if tamano else ""
        como += ' b="1"' if negrita or marca == "**" else ' i="1"' if marca == "*" else ""
        letras += f'<a:r><a:rPr lang="es-EC"{como}>{color}{FIJA if marca == "`" else ""}</a:rPr><a:t>{escape(texto)}</a:t></a:r>'
    return letras


def _parrafo(texto, nivel, marca, tamano):
    if marca == "`":
        return f'<a:p><a:pPr marL="0" indent="0"><a:buNone/></a:pPr>{_letras([(texto, marca)], min(tamano, 18))}</a:p>'
    sangria, punto = f'marL="{342_900 + 400_000 * nivel}" indent="-342900"', ""
    if marca == "1":
        punto = '<a:buFont typeface="+mj-lt"/><a:buAutoNum type="arabicPeriod"/>'
    elif not marca:
        sangria, punto = 'marL="0" indent="0"', "<a:buNone/>"
    return f"<a:p><a:pPr {sangria}>{punto}</a:pPr>{_letras(tramos(texto), tamano - 2 * min(nivel, 2))}</a:p>"


def _sitio(x, y, ancho, alto, de="a"):
    return f'<{de}:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{ancho}" cy="{alto}"/></{de}:xfrm>'


def _caja(numero, nombre, tipo, parrafos="", lugar="", cuerpo="<a:bodyPr/>", estilos=""):
    """Un recuadro de texto. Lo que no se le diga (dónde va, cómo es la letra) lo toma del diseño."""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{numero}" name="{nombre}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        f"<p:nvPr><p:ph {tipo}/></p:nvPr></p:nvSpPr><p:spPr>{lugar}</p:spPr>"
        f"<p:txBody>{cuerpo}<a:lstStyle>{estilos}</a:lstStyle>{parrafos or VACIO}</p:txBody></p:sp>"
    )


def _adorno(numero, forma, sitio, color, opaco=100):
    transparencia = f'<a:alpha val="{opaco * 1000}"/>' if opaco < 100 else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{numero}" name="Adorno {numero}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        f'<p:spPr>{_sitio(*sitio)}<a:prstGeom prst="{forma}"><a:avLst/></a:prstGeom>{_color(color, transparencia)}'
        f"<a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/>{VACIO}</p:txBody></p:sp>"
    )


def _dibujo(formas, fondo="", nombre=""):
    grupo = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    llamada = f' name="{nombre}"' if nombre else ""
    return f"<p:cSld{llamada}>{fondo}<p:spTree>{grupo}{formas}</p:spTree></p:cSld>"


def _tabla(leidas, desde):
    ancho = (ANCHO - 2 * MARGEN) // len(leidas[0])
    alto = min((FONDO - desde) // len(leidas), 460_000)
    tamano = max(min(18, alto // 12_700 // 2), 10)
    cuerpo = ""
    for i, fila in enumerate(leidas):
        fondo = _color("bg1" if i % 2 else "lt2" if i else "dk2")
        cuerpo += f'<a:tr h="{alto}">'
        for celda in fila:
            letras = _letras(tramos(celda), tamano, negrita=not i, color=_color("tx1" if i else "bg1"))
            cuerpo += (
                f"<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{f'<a:p>{letras}</a:p>' if letras else VACIO}</a:txBody>"
                f'<a:tcPr anchor="ctr">{fondo}</a:tcPr></a:tc>'
            )
        cuerpo += "</a:tr>"
    rejilla = f'<a:gridCol w="{ancho}"/>' * len(leidas[0])
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="9" name="Tabla"/><p:cNvGraphicFramePr>'
        '<a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
        f'{_sitio(MARGEN, desde, ancho * len(leidas[0]), alto * len(leidas), "p")}'
        f'<a:graphic><a:graphicData uri="{FORMATOS}/drawingml/2006/table"><a:tbl><a:tblPr firstRow="1"/>'
        f"<a:tblGrid>{rejilla}</a:tblGrid>{cuerpo}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )


def _portada(titulo, renglones):
    tamano = 48 if len(titulo) <= 40 else 38 if len(titulo) <= 80 else 30
    debajo = "".join(f"<a:p>{_letras(tramos(texto))}</a:p>" for texto, _, _ in _partir(renglones)[0])
    return _dibujo(
        _caja(2, "Título", 'type="ctrTitle"', f"<a:p>{_letras(tramos(titulo), tamano)}</a:p>")
        + _caja(3, "Subtítulo", 'type="subTitle" idx="1"', debajo)
    )


def _contenido(numero, titulo, parrafos, tabla, tamano):
    formas = _caja(2, "Título", 'type="title"', titulo and f"<a:p>{_letras(tramos(titulo), 26 if len(titulo) > 50 else 0)}</a:p>")
    desde, lugar = ARRIBA, ""
    if parrafos and tabla:
        alto = int(_alto(parrafos, tamano) * 12_700) + 150_000
        desde, lugar = ARRIBA + alto, _sitio(MARGEN, ARRIBA, ANCHO - 2 * MARGEN, alto)
    if parrafos:
        formas += _caja(3, "Contenido", 'idx="1"', "".join(_parrafo(*parrafo, tamano) for parrafo in parrafos), lugar)
    if tabla:
        formas += _tabla(tabla, desde)
    campo = (
        '<a:p><a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum">'
        f'<a:rPr lang="es-EC"/><a:t>{numero}</a:t></a:fld></a:p>'
    )
    return _dibujo(formas + _caja(4, "Número", 'type="sldNum" sz="quarter" idx="12"', campo))


# --- El diseño: el mismo para todas, así se cambia de una vez desde PowerPoint


def _tema():
    colores = "".join(f'<a:{nombre}><a:srgbClr val="{color}"/></a:{nombre}>' for nombre, color in COLORES.items())
    letra = '<a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/>'
    relleno = _color("phClr")
    linea = f'<a:ln w="9525">{relleno}</a:ln>'
    efecto = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return (
        f'<a:theme xmlns:a="{FORMATOS}/drawingml/2006/main" name="The Vision"><a:themeElements>'
        f'<a:clrScheme name="The Vision">{colores}</a:clrScheme>'
        f'<a:fontScheme name="The Vision"><a:majorFont>{letra}</a:majorFont><a:minorFont>{letra}</a:minorFont></a:fontScheme>'
        f'<a:fmtScheme name="The Vision"><a:fillStyleLst>{relleno * 3}</a:fillStyleLst><a:lnStyleLst>{linea * 3}</a:lnStyleLst>'
        f"<a:effectStyleLst>{efecto * 3}</a:effectStyleLst><a:bgFillStyleLst>{relleno * 3}</a:bgFillStyleLst></a:fmtScheme>"
        "</a:themeElements></a:theme>"
    )


def _fondo(color):
    return f"<p:bg><p:bgPr>{_color(color)}<a:effectLst/></p:bgPr></p:bg>"


def _patron():
    ancho = ANCHO - 2 * MARGEN
    formas = (
        _adorno(5, "rect", (0, 0, 180_000, ALTO), "accent1")
        + _caja(2, "Título", 'type="title"', f'<a:p>{_letras([("Título", "")])}</a:p>', _sitio(MARGEN, 420_000, ancho, 1_000_000),
                '<a:bodyPr lIns="0" rIns="0" anchor="ctr"><a:normAutofit/></a:bodyPr>')
        + _caja(3, "Contenido", 'type="body" idx="1"', f'<a:p>{_letras([("Texto", "")])}</a:p>',
                _sitio(MARGEN, ARRIBA, ancho, FONDO - ARRIBA), '<a:bodyPr lIns="0" rIns="0"><a:normAutofit/></a:bodyPr>')
        + _caja(4, "Número", 'type="sldNum" sz="quarter" idx="4"', "", _sitio(ANCHO - MARGEN - 900_000, 6_330_000, 900_000, 330_000),
                '<a:bodyPr rIns="0" anchor="ctr"/>',
                f'<a:lvl1pPr algn="r"><a:defRPr sz="1200">{_color("accent6")}</a:defRPr></a:lvl1pPr>')
    )
    niveles = "".join(
        f'<a:lvl{i}pPr marL="{342_900 + 400_000 * (i - 1)}" indent="-342900"><a:spcBef><a:spcPct val="40000"/></a:spcBef>'
        f'<a:buClr><a:schemeClr val="accent1"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="•"/>'
        f'<a:defRPr sz="{max(2400 - 200 * (i - 1), 1800)}">{_color("tx1")}<a:latin typeface="+mn-lt"/></a:defRPr></a:lvl{i}pPr>'
        for i in range(1, 6)
    )
    iguales = " ".join(f'{color}="{color}"' for color in [*COLORES][4:])
    return (
        f'<p:sldMaster {ESPACIOS}>{_dibujo(formas, _fondo("bg1"))}'
        f'<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" {iguales}/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/><p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle><a:lvl1pPr><a:lnSpc><a:spcPct val="90000"/></a:lnSpc><a:defRPr sz="3400" b="1">'
        f'{_color("tx2")}<a:latin typeface="+mj-lt"/></a:defRPr></a:lvl1pPr></p:titleStyle>'
        f"<p:bodyStyle>{niveles}</p:bodyStyle><p:otherStyle/></p:txStyles></p:sldMaster>"
    )


def _disenos():
    """La portada, oscura y con círculos, y el de las demás, que es el patrón tal cual."""
    ajusta = '<a:bodyPr lIns="0"{}><a:normAutofit/></a:bodyPr>'
    titulo = f'<a:lvl1pPr algn="l"><a:defRPr sz="4800" b="1">{_color("bg1")}</a:defRPr></a:lvl1pPr>'
    debajo = f'<a:lvl1pPr marL="0" indent="0" algn="l"><a:buNone/><a:defRPr sz="2200">{_color("bg2")}</a:defRPr></a:lvl1pPr>'
    portada = (
        _adorno(5, "ellipse", (8_300_000, -900_000, 5_200_000, 5_200_000), "accent1", 16)
        + _adorno(6, "ellipse", (9_500_000, 2_700_000, 3_900_000, 3_900_000), "accent3", 18)
        + _adorno(7, "ellipse", (8_750_000, 1_550_000, 2_100_000, 2_100_000), "accent1", 30)
        + _adorno(8, "rect", (MARGEN, 3_720_000, 1_500_000, 60_000), "accent1")
        + _caja(2, "Título", 'type="ctrTitle"', "", _sitio(MARGEN, 1_250_000, 8_300_000, 2_300_000), ajusta.format(' anchor="b"'), titulo)
        + _caja(3, "Subtítulo", 'type="subTitle" idx="1"', "", _sitio(MARGEN, 3_980_000, 7_600_000, 1_500_000), ajusta.format(""), debajo)
    )
    contenido = (
        _caja(2, "Título", 'type="title"') + _caja(3, "Contenido", 'idx="1"')
        + _caja(4, "Número", 'type="sldNum" sz="quarter" idx="12"')
    )
    return [
        f'<p:sldLayout {ESPACIOS} type="title" showMasterSp="0" preserve="1">'
        f'{_dibujo(portada, _fondo("tx2"), "Portada")}{DEL_PATRON}</p:sldLayout>',
        f'<p:sldLayout {ESPACIOS} type="obj" preserve="1">{_dibujo(contenido, nombre="Título y contenido")}{DEL_PATRON}</p:sldLayout>',
    ]


def crear(texto):
    """La presentación completa, lista para guardarla con la extensión .pptx."""
    texto = limpio(texto)
    paginas = []  # (qué diseño lleva, su dibujo)
    for i, (titulo, renglones) in enumerate(_separar(texto)):
        if not i and titulo and len(renglones) < 4 and not any(r.lstrip().startswith(("|", "```")) for r in renglones):
            paginas.append((1, _portada(titulo, renglones)))
            continue
        for parte in _repartir(titulo, *_partir(renglones)):
            paginas.append((2, _contenido(len(paginas) + 1, *parte)))
    numeros = range(1, len(paginas) + 1)
    lista = "".join(f'<p:sldId id="{255 + i}" r:id="rId{i}"/>' for i in numeros)
    patron = "ppt/slideMasters/slideMaster1.xml"
    tipos = {"ppt/presentation.xml": "presentationml.presentation.main", "ppt/theme/theme1.xml": "theme", patron: "presentationml.slideMaster"}
    partes = {
        "ppt/presentation.xml": (
            f'<p:presentation {ESPACIOS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId{len(paginas) + 1}"/>'
            f'</p:sldMasterIdLst><p:sldIdLst>{lista}</p:sldIdLst><p:sldSz cx="{ANCHO}" cy="{ALTO}"/>'
            '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": relaciones(
            *(("slide", f"slides/slide{i}.xml") for i in numeros), ("slideMaster", "slideMasters/slideMaster1.xml"), ("theme", "theme/theme1.xml"),
        ),
        "ppt/theme/theme1.xml": _tema(),
        patron: _patron(),
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": relaciones(
            ("slideLayout", "../slideLayouts/slideLayout1.xml"), ("slideLayout", "../slideLayouts/slideLayout2.xml"),
            ("theme", "../theme/theme1.xml"),
        ),
    }
    for i, diseno in enumerate(_disenos(), 1):
        tipos[f"ppt/slideLayouts/slideLayout{i}.xml"] = "presentationml.slideLayout"
        partes[f"ppt/slideLayouts/slideLayout{i}.xml"] = diseno
        partes[f"ppt/slideLayouts/_rels/slideLayout{i}.xml.rels"] = relaciones(("slideMaster", "../slideMasters/slideMaster1.xml"))
    for i, (diseno, dibujo) in enumerate(paginas, 1):
        tipos[f"ppt/slides/slide{i}.xml"] = "presentationml.slide"
        partes[f"ppt/slides/slide{i}.xml"] = f"<p:sld {ESPACIOS}>{dibujo}{DEL_PATRON}</p:sld>"
        partes[f"ppt/slides/_rels/slide{i}.xml.rels"] = relaciones(("slideLayout", f"../slideLayouts/slideLayout{diseno}.xml"))
    return empaquetar(partes, tipos, texto)
