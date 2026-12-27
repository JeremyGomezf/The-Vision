"""Crea un Excel a partir de una tabla de Markdown o de un CSV. Las cuentas las hace el programa, no el modelo."""
import csv
import re
from datetime import date
from xml.sax.saxutils import escape, quoteattr

from .calculadora import calcular
from .oficina import FORMATOS, empaquetar, filas, limpio, relaciones
from .texto import normalizar

ESPACIO = f'xmlns="{FORMATOS}/spreadsheetml/2006/main"'
# Cómo se muestra cada número: su clave en Excel y, si es un formato propio, cómo se escribe.
FORMAS = {"": (0, None), "$": (164, '"$"#,##0.00'), "€": (165, '#,##0.00 "€"'), "%": (9, None), "%%": (10, None), "fecha": (14, None)}
NORMAL, TITULO, TOTAL = range(3)  # las filas que se ven distinto
FUNCIONES = {
    "SUM": "SUM", "SUMA": "SUM", "AVERAGE": "AVERAGE", "PROMEDIO": "AVERAGE", "MIN": "MIN", "MAX": "MAX", "COUNT": "COUNT",
    "CONTAR": "COUNT",
}
HACEN = {"SUM": sum, "AVERAGE": lambda v: sum(v) / len(v), "MIN": min, "MAX": max, "COUNT": len}
RANGO = re.compile(rf"\b({'|'.join(FUNCIONES)})\(([A-Z]{{1,2}})(\d{{1,5}}):([A-Z]{{1,2}})(\d{{1,5}})\)")
CELDA = re.compile(r"\b[A-Z]{1,2}\d{1,5}\b")
SUMAN = {"SUM": re.compile(r"\W*(?:(?:gran |sub)?total|suma)\b"), "AVERAGE": re.compile(r"\W*(?:promedio|media)\b")}
NUMERO = re.compile(r"(-?)\s*(?:US)?([$€]?)\s*(-?\d+(?:[.,]\d+)*)\s*(%|€|\$)?")
FECHA = re.compile(r"(\d{4})-(\d\d?)-(\d\d?)|(\d\d?)/(\d\d?)/(\d{4})")
DA = " → "  # «=SUM(B2:B4) → 65»: así se lee después, con la fórmula y lo que da
MAX_CELDAS = 20_000  # en un rango
ANCHO_MINIMO, ANCHO_MAXIMO = 10, 60  # en letras


# --- Del texto a las filas


def _separar(texto):
    """[(nombre de la hoja, filas)]. Un título empieza otra hoja, y lo que no es tabla queda solo en su fila."""
    con_barras = re.search(r"^\s*\|.+\|", texto, re.MULTILINE)
    signo = max(";\t,", key=texto.count)
    hojas, tabla = [["", []]], []
    for linea in [*texto.split("\n"), ""]:
        if con_barras and linea.lstrip().startswith("|"):
            tabla.append(linea)
            continue
        hojas[-1][1].extend(filas(tabla))
        tabla = []
        if titulo := re.match(r"#{1,6}\s+(.+)", linea):
            if hojas[-1][1]:
                hojas.append(["", []])
            hojas[-1][0] = titulo[1].strip("*# ")
        elif linea.strip() and not linea.lstrip().startswith("```"):
            hojas[-1][1].append([linea] if con_barras else next(csv.reader([linea], delimiter=signo, skipinitialspace=True)))
    return [(nombre, leidas) for nombre, leidas in hojas if leidas] or [("", [[""]])]


def _nombre(nombre, lugar, usados):
    """Excel no acepta más de 31 letras, ni algunos signos, ni dos hojas con el mismo nombre."""
    nombre = re.sub(r"[\[\]:*?/\\]", " ", nombre).strip(" '")[:31] or f"Hoja{lugar}"
    return nombre if nombre.lower() not in usados else f"{nombre[:27]} {lugar}"


def _columna(lugar):
    """0 es A, 25 es Z y 26 es AA."""
    return (chr(64 + lugar // 26) if lugar >= 26 else "") + chr(65 + lugar % 26)


def _lugar(columna):
    return sum((ord(letra) - 64) * 26**i for i, letra in enumerate(reversed(columna))) - 1


# --- De cada texto a su valor


def _cifra(cifra, moneda):
    """«1,234.50», «1.234,50» y «1234.5» son lo que parecen; en «$1.500» el punto separa los miles y en «3.142», no."""
    signos = re.findall("[.,]", cifra)
    miles = len(signos) > 1 and len(set(signos)) == 1
    if len(signos) == 1 and re.search(r"[1-9]\d{0,2}[.,]\d{3}$", cifra):
        miles = signos[0] == "," or bool(moneda)
    *entero, decimales = re.split("[.,]", cifra) if signos and not miles else [re.sub("[.,]", "", cifra), ""]
    valor = float(f"{''.join(entero)}.{decimales or 0}")
    return int(valor) if valor.is_integer() else valor


def _valor(texto):
    """(valor, su forma). Lo que no es un número ni una fecha queda como texto."""
    if fecha := FECHA.fullmatch(texto):
        try:
            dia = date(*map(int, fecha.group(1, 2, 3) if fecha[1] else fecha.group(6, 5, 4)))
            return (dia - date(1899, 12, 30)).days, "fecha"
        except ValueError:
            return texto, ""  # 31/02/2027
    numero = NUMERO.fullmatch(texto)
    # Un teléfono o una cédula: si fuera un número perdería el cero del comienzo, o las últimas cifras.
    if not numero or re.match(r"-?0\d", numero[3]) or len(re.sub(r"\D", "", numero[3])) > 11:
        return texto, ""
    moneda = numero[2] or (numero[4] or "").strip("%")
    valor = _cifra(numero[3], moneda) * (-1 if numero[1] else 1)
    if numero[4] == "%":
        return valor / 100, "%" if isinstance(valor, int) else "%%"
    return valor, moneda


def _es_numero(valor):
    return isinstance(valor, (int, float))


def _calcular(lugar, celdas, camino=()):
    """Cuánto da una celda. Solo entiende cuentas con otras celdas: otra fórmula podría abrir una página o un programa."""
    contenido = celdas.get(lugar, ("", ""))[0]
    if not str(contenido).startswith("="):
        return contenido
    if lugar in camino or len(camino) > 100:
        raise ValueError("depende de sí misma")

    def rango(m):
        lugares = [(c, f) for c in range(_lugar(m[2]), _lugar(m[4]) + 1) for f in range(int(m[3]), int(m[5]) + 1)]
        if len(lugares) > MAX_CELDAS:
            raise ValueError("son demasiadas celdas")
        valores = [_calcular(f"{_columna(c)}{f}", celdas, (*camino, lugar)) for c, f in lugares]
        valores = [valor for valor in valores if _es_numero(valor)]
        return f"({HACEN[FUNCIONES[m[1]]](valores) if valores else 0!r})"

    def otra(m):
        valor = _calcular(m[0], celdas, (*camino, lugar)) or 0
        if not _es_numero(valor):
            raise ValueError(f"{m[0]} no es un número")
        return f"({valor!r})"

    da = calcular(CELDA.sub(otra, RANGO.sub(rango, contenido[1:]))).rsplit(" = ", 1)[1]
    return float(da) if re.search("[.e]", da) else int(da)


def _son_titulos(fila):
    """«Gasto | 2025 | 2026» sí. «Luz | 20», no: es el primer dato."""
    datos = [celda for celda in fila if not re.fullmatch(r"(?:19|20)\d\d", celda)]
    return len(fila) > 1 and bool(datos) and not any(c.startswith("=") or _es_numero(_valor(c)[0]) for c in datos)


def le_falta(texto):
    """Lo que el modelo olvida: «Luz | 20» directo, y nadie sabe qué es cada columna, o solo los títulos."""
    hojas = [leidas for _, leidas in _separar(limpio(texto))]
    if sum(map(len, hojas)) < 2:
        return "los datos, una fila por cada uno"
    tablas = ([fila for fila in leidas if len(fila) > 1] for leidas in hojas)
    return "los títulos de sus columnas, en la primera fila" * any(tabla and not _son_titulos(tabla[0]) for tabla in tablas)


def _sumar(leidas):
    """«Total | 60» pasa a ser una suma de verdad: los modelos suman mal, y así se actualiza si cambian un número."""
    primera = int(_son_titulos(leidas[0]))
    for i, fila in enumerate(leidas[primera + 1 :], primera + 1):  # hace falta algo que sumar
        if not (funcion := next((f for f, dice in SUMAN.items() if dice.match(normalizar(fila[0]))), None)):
            continue
        # Hasta ahí llega lo que se suma: un subtotal no se suma dos veces.
        antes = [f for f in leidas[primera:i] if not any(dice.match(normalizar(f[0])) for dice in SUMAN.values())]
        numericas = []
        for c in range(1, len(fila)):
            valores = [f[c] for f in antes if c < len(f) and f[c]]
            if valores and all(v.startswith("=") or _es_numero(_valor(v)[0]) for v in valores):
                numericas.append(c)
        for c in numericas:
            if len(antes) == i - primera and (fila[c] or len(numericas) == 1):
                fila[c] = f"={funcion}({_columna(c)}{primera + 1}:{_columna(c)}{i})"
    return leidas


def _leer(leidas):
    """{lugar: (valor o fórmula, su forma)}"""
    celdas = {}
    for f, fila in enumerate(leidas, 1):
        for c, texto in enumerate(fila):
            es_formula = texto.startswith("=")
            celdas[f"{_columna(c)}{f}"] = (texto.upper().replace("$", "").replace(";", ","), "") if es_formula else _valor(texto)
    for lugar, (contenido, _) in celdas.items():  # una suma de dólares se ve en dólares
        if str(contenido).startswith("="):
            de = [celdas.get(otra, ("", ""))[1] for otra in CELDA.findall(contenido)]
            celdas[lugar] = contenido, next(filter(None, de), "").replace("fecha", "")
    return celdas


# --- De las filas al XML


def _hoja(leidas):
    """(el XML de una hoja, el mismo contenido en Markdown)."""
    leidas = _sumar([[celda.split(DA)[0].replace("**", "").strip() for celda in fila] for fila in leidas])
    celdas = _leer(leidas)
    cuerpo, markdown, anchos = "", [], {}
    for f, fila in enumerate(leidas, 1):
        es_total = f > 1 and any(dice.match(normalizar(fila[0])) for dice in SUMAN.values())
        tipo = TOTAL if es_total else TITULO if f == 1 and _son_titulos(fila) else NORMAL
        cuerpo += f'<row r="{f}">'
        for c, escrita in enumerate(fila):
            lugar, formula = f"{_columna(c)}{f}", ""
            contenido, forma = celdas[lugar]
            if str(contenido).startswith("="):
                try:
                    valor = _calcular(lugar, celdas)
                    formula = RANGO.sub(lambda m: f"{FUNCIONES[m[1]]}({m[2]}{m[3]}:{m[4]}{m[5]})", contenido[1:])
                    contenido, fila[c] = valor, f"={formula}{DA}{valor:.10g}"
                    if forma == "%" and round(valor * 100, 8) % 1:
                        forma = "%%"  # con decimales
                except ValueError:
                    contenido, forma = escrita, ""  # queda escrita, pero no se ejecuta
            estilo = 1 + tipo * len(FORMAS) + [*FORMAS].index(forma)
            if _es_numero(contenido):
                cuerpo += f'<c r="{lugar}" s="{estilo}">{f"<f>{formula}</f>" if formula else ""}<v>{contenido!r}</v></c>'
                largo = len(f"{contenido:,.2f}") + 1 if forma in ("$", "€", "fecha") else len(f"{contenido:.10g}")
            else:
                texto = f'<is><t xml:space="preserve">{escape(contenido)}</t></is>'
                cuerpo += f'<c r="{lugar}" s="{estilo}" t="inlineStr">{texto}</c>'
                largo = len(contenido)
            if len(fila) > 1:  # un título largo, solo en su fila, no ensancha la columna
                anchos[c] = max(anchos.get(c, 0), largo)
        cuerpo += "</row>"
        markdown += [f"| {' | '.join(fila)} |"] + [f"|{'---|' * len(fila)}"] * (f == 1)
    columnas = "".join(
        f'<col min="{c + 1}" max="{c + 1}" width="{min(max(ancho + 3, ANCHO_MINIMO), ANCHO_MAXIMO)}" customWidth="1"/>'
        for c, ancho in anchos.items()
    )
    fija = '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' * (len(leidas) > 1)
    xml = (
        f'<worksheet {ESPACIO}><sheetViews><sheetView workbookViewId="0">{fija}</sheetView></sheetViews>'
        f'{f"<cols>{columnas}</cols>" if columnas else ""}<sheetData>{cuerpo}</sheetData></worksheet>'
    )
    return xml, "\n".join(markdown)


def _estilos():
    propias = [(clave, escribe) for clave, escribe in FORMAS.values() if escribe]
    formas = "".join(f'<numFmt numFmtId="{clave}" formatCode={quoteattr(escribe)}/>' for clave, escribe in propias)
    letras = "".join(
        f'<font>{extra}<name val="Calibri"/></font>'
        for extra in ('<sz val="11"/>', '<b/><sz val="11"/><color rgb="FFFFFFFF"/>', '<b/><sz val="11"/>')
    )
    rellenos = '<fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>' + "".join(
        f'<fill><patternFill patternType="solid"><fgColor rgb="{color}"/></patternFill></fill>' for color in ("FF1F3864", "FFE8EEF7")
    )
    lados = "left", "right", "top", "bottom"
    lineas = "".join(f'<{lado} style="thin"><color rgb="FFD0D7E2"/></{lado}>' for lado in lados)
    bordes = f"<border>{''.join(f'<{lado}/>' for lado in lados)}<diagonal/></border><border>{lineas}<diagonal/></border>"
    estilos = '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'  # el de las celdas vacías
    for tipo, relleno, lado in (NORMAL, 0, ""), (TITULO, 2, ' horizontal="center"'), (TOTAL, 3, ""):
        estilos += "".join(
            f'<xf numFmtId="{clave}" fontId="{tipo}" fillId="{relleno}" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" '
            f'applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"{lado}/></xf>'
            for clave, _ in FORMAS.values()
        )
    return (
        f'<styleSheet {ESPACIO}><numFmts count="{len(propias)}">{formas}</numFmts><fonts count="3">{letras}</fonts>'
        f'<fills count="4">{rellenos}</fills><borders count="2">{bordes}</borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        f'<cellXfs count="{3 * len(FORMAS) + 1}">{estilos}</cellXfs></styleSheet>'
    )


def crear(texto):
    """El libro completo, listo para guardarlo con la extensión .xlsx."""
    partes, tipos, hojas, markdown, usados = {}, {"xl/workbook.xml": "spreadsheetml.sheet.main"}, "", [], set()
    separadas = _separar(limpio(texto))
    for i, (titulo, leidas) in enumerate(separadas, 1):
        nombre = _nombre(titulo, i, usados)
        usados.add(nombre.lower())
        partes[f"xl/worksheets/sheet{i}.xml"], tabla = _hoja(leidas)
        tipos[f"xl/worksheets/sheet{i}.xml"] = "spreadsheetml.worksheet"
        hojas += f'<sheet name={quoteattr(nombre)} sheetId="{i}" r:id="rId{i}"/>'
        markdown.append(f"# {titulo}\n\n{tabla}\n" if titulo else f"{tabla}\n")
    enlaces = [("worksheet", f"worksheets/sheet{i}.xml") for i in range(1, len(separadas) + 1)]
    partes |= {
        "xl/styles.xml": _estilos(),
        "xl/_rels/workbook.xml.rels": relaciones(*enlaces, ("styles", "styles.xml")),
        "xl/workbook.xml": (
            f'<workbook {ESPACIO} xmlns:r="{FORMATOS}/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews>'
            f'<sheets>{hojas}</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>'
        ),
    }
    tipos["xl/styles.xml"] = "spreadsheetml.styles"
    return empaquetar(partes, tipos, "\n".join(markdown))
