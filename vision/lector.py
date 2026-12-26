"""Saca el texto de un archivo: texto, código, Word, Excel, PowerPoint o PDF. Usa solo lo que ya traen Python y Windows."""
import ctypes
import posixpath
import re
import sys
import uuid
import zipfile
from datetime import datetime, timedelta
from itertools import islice
from xml.etree import ElementTree

from .oficina import original

TEXTO = {".txt", ".md", ".csv", ".py", ".cs", ".sql", ".java", ".kt", ".js", ".html", ".css"}
MAX_XML = 50_000_000  # bytes: un archivo comprimido con mala intención puede inflarse hasta llenar la memoria
MAX_FILAS = 5000  # por hoja de Excel: aprenderse más tardaría varios minutos
MAX_TABLA = 20_000  # las que se leen para hacer cuentas: con más, cada pregunta tardaría demasiado
DANADO = "está dañado o tiene contraseña"


def leer_texto(ruta):
    """Devuelve (texto, codificación, salto de línea), para poder guardarlo después igual que estaba."""
    datos = ruta.read_bytes()
    if b"\0" in datos[:8192]:
        raise ValueError(f"{ruta.name} no es un archivo de texto")
    for codificacion in ("utf-8-sig" if datos.startswith(b"\xef\xbb\xbf") else "utf-8", "cp1252", "latin-1"):
        try:
            texto = datos.decode(codificacion)
            break
        except UnicodeDecodeError:
            continue  # latin-1 nunca falla
    return texto.replace("\r\n", "\n"), codificacion, "\r\n" if b"\r\n" in datos else "\n"


# --- Word y PowerPoint: por dentro son un .zip con XML


def _texto_xml(comprimido, nombre):
    """Word y PowerPoint llaman igual a lo que importa: «t» es texto, «p» párrafo, «tr» fila y «tc» celda."""
    if comprimido.getinfo(nombre).file_size > MAX_XML:
        raise ValueError("es demasiado grande")
    partes, omitir = [], 0
    with comprimido.open(nombre) as archivo:
        for suceso, nodo in ElementTree.iterparse(archivo, ("start", "end")):
            etiqueta = nodo.tag.rsplit("}", 1)[-1]
            if etiqueta in ("Fallback", "pPr"):  # una copia para versiones viejas de Office, y el formato del párrafo
                omitir += 1 if suceso == "start" else -1
            elif suceso == "start" or omitir:
                if etiqueta == "txbxContent" and not omitir:  # un recuadro empieza en su propia línea
                    partes.append("\n")
            elif etiqueta == "t":
                partes.append(nodo.text or "")
            elif etiqueta in ("p", "br"):
                partes.append("\n")
            elif etiqueta == "tab":
                partes.append("\t")
            elif etiqueta == "tc":
                while partes and partes[-1].isspace():
                    partes.pop()
                partes.append(" | ")
            elif etiqueta == "tr" and partes:
                partes[-1] = "\n"
    return "".join(partes).strip()


def _word(ruta):
    with zipfile.ZipFile(ruta) as comprimido:
        nombre = next(n for n in comprimido.namelist() if re.fullmatch(r"word/document\d*\.xml", n))
        return [("", _texto_xml(comprimido, nombre))]


def _powerpoint(ruta):
    diapositivas = []
    with zipfile.ZipFile(ruta) as comprimido:
        nombres = comprimido.namelist()
        numeros = sorted(int(m[1]) for n in nombres if (m := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", n)))
        for lugar, numero in enumerate(numeros, 1):
            texto = _texto_xml(comprimido, f"ppt/slides/slide{numero}.xml")
            if (enlaces := f"ppt/slides/_rels/slide{numero}.xml.rels") in nombres:
                if notas := re.search(r"notesSlides/notesSlide\d+\.xml", comprimido.read(enlaces).decode()):
                    texto += "\nNotas: " + _texto_xml(comprimido, f"ppt/{notas[0]}")
            diapositivas.append((f"diapositiva {lugar}", texto))
    return diapositivas


# --- Excel: un .zip con un XML por hoja, y los textos y formatos aparte


def _ramas(comprimido, nombre, etiqueta):
    """Los nodos con esa etiqueta, de uno en uno para no llenar la memoria. Ninguno si no existe esa parte."""
    if nombre not in comprimido.namelist():
        return
    if comprimido.getinfo(nombre).file_size > MAX_XML:
        raise ValueError("es demasiado grande")
    with comprimido.open(nombre) as archivo:
        for _, nodo in ElementTree.iterparse(archivo):
            nodo.tag = nodo.tag.rsplit("}", 1)[-1]
            if nodo.tag == etiqueta:
                yield nodo
                nodo.clear()


def _formatos(comprimido):
    """Cómo se muestra cada estilo. En la celda solo hay un número: 46036 es una fecha y 0.35, un 35%."""
    codigos = {str(n): "d" for n in (*range(14, 23), 45, 46, 47)} | {"9": "%", "10": "%"}  # estos los trae Excel
    for propio in _ramas(comprimido, "xl/styles.xml", "numFmt"):  # sin los textos, los colores ni las monedas
        codigos[propio.get("numFmtId")] = re.sub(r'"[^"]*"|\[[^]]*\]|\\.', "", propio.get("formatCode") or "").lower()
    for estilos in _ramas(comprimido, "xl/styles.xml", "cellXfs"):
        return {str(i): codigos.get(estilo.get("numFmtId"), "") for i, estilo in enumerate(estilos)}
    return {}


def _valor(celda, textos, formatos):
    valor, tipo = "".join(n.text or "" for n in celda.iter() if n.tag in ("v", "t")), celda.get("t", "n")
    if tipo == "s":
        valor = textos[int(valor)]
    elif tipo == "b":
        valor = "sí" if valor == "1" else "no"
    elif tipo == "n" and valor:
        numero, formato = float(valor), formatos.get(celda.get("s"), "")
        if "%" in formato:
            return f"{numero * 100:.10g}%"
        if re.search("[dmyhs]", formato) and 0 <= numero < 2_958_466:  # días desde 1900 hasta el año 9999
            momento = datetime(1899, 12, 30) + timedelta(seconds=round(numero * 86400))
            return f"{momento:%H:%M}" if numero < 1 else f"{momento:%Y-%m-%d}" + f" {momento:%H:%M}" * (numero % 1 > 0)
        return str(int(numero)) if numero.is_integer() and abs(numero) < 1e15 else f"{numero:.10g}"
    return " ".join(valor.split())


def _filas(comprimido, nombre, textos, formatos):
    """De cada fila que no está vacía, {columna: valor} y en qué columnas hay un número, que puede ser una fecha."""
    for fila in _ramas(comprimido, nombre, "row"):
        celdas, numeros = {}, set()
        for lugar, celda in enumerate(fila.iter("c")):
            if valor := _valor(celda, textos, formatos):
                columna = re.match("[A-Z]*", celda.get("r", ""))[0] or lugar
                celdas[columna] = valor
                if celda.get("t", "n") == "n":
                    numeros.add(columna)
        if celdas:
            yield celdas, numeros


def _hojas(ruta, maximo):
    """(nombre de la hoja, sus filas), y None al final si tenía demasiadas."""
    with zipfile.ZipFile(ruta) as comprimido:
        textos = ["".join(t.text or "" for t in texto.iter("t")) for texto in _ramas(comprimido, "xl/sharedStrings.xml", "si")]
        partes = {r.get("Id"): r.get("Target") for r in _ramas(comprimido, "xl/_rels/workbook.xml.rels", "Relationship")}
        formatos = _formatos(comprimido)
        for hoja in _ramas(comprimido, "xl/workbook.xml", "sheet"):
            parte = partes[next(valor for clave, valor in hoja.attrib.items() if clave.endswith("}id"))]
            filas = _filas(comprimido, posixpath.join("xl", parte).lstrip("/"), textos, formatos)
            leidas = [*islice(filas, maximo)]
            yield hoja.get("name"), leidas + [None] * bool(next(filas, None))


def _son_titulos(celdas, numeros):
    """«Concepto | 2025 | 2026» también lo son, aunque un año sea un número."""
    return len(numeros) < len(celdas) and all(re.fullmatch(r"(?:19|20)\d\d", celdas[c]) for c in numeros)


def _excel(ruta):
    """Cada fila repite los títulos de sus columnas, «Vendedor: Ana | Enero: 120», para que se entienda sola."""
    hojas = []
    for nombre, filas in _hojas(ruta, MAX_FILAS):
        lineas, titulos = [], {}
        for celdas, numeros in filter(None, filas):
            lineas.append(" | ".join(f"{titulos[c]}: {v}" if c in titulos else v for c, v in celdas.items()))
            if not titulos and len(celdas) > 2 and _son_titulos(celdas, numeros):  # con dos puede ser «Nombre | Ana»
                titulos = celdas
        hojas.append((f"hoja {nombre}", "\n".join(lineas + ["[hay más filas]"] * (None in filas))))
    return hojas


def tablas(ruta):
    """De cada hoja que tiene una tabla: (nombre, títulos, filas, si están todas), con los números como números."""
    for nombre, leidas in _hojas(ruta, MAX_TABLA):
        filas = [*filter(None, leidas)]
        lugar = next((i for i, (celdas, numeros) in enumerate(filas) if len(celdas) > 1 and _son_titulos(celdas, numeros)), None)
        if lugar is None:
            continue
        titulos = filas[lugar][0]
        datos = [(celdas, numeros) for celdas, numeros in filas[lugar + 1 :] if celdas.keys() & titulos.keys()]
        # «Concepto | Monto» es una tabla si debajo hay montos. «Nombre | Ana», no.
        if datos and (len(titulos) > 2 or all(numeros for _, numeros in datos)):
            yield nombre, [*titulos.values()], [
                [_numero(celdas[c]) if c in numeros else celdas.get(c) for c in titulos] for celdas, numeros in datos
            ], len(filas) == len(leidas)


def _numero(valor):
    """«35%» se queda en 35, como se ve. Una fecha sigue siendo un texto."""
    try:
        numero = float(valor.rstrip("%"))
    except ValueError:
        return valor
    return int(numero) if numero.is_integer() else numero


# --- PDF: con el lector que Windows trae para su buscador, a través de su interfaz IFilter

_LECTOR_PDF = uuid.UUID("6C337B26-3E38-4F98-813B-FBA18BAB64F5").bytes_le
_CON_FLUJO = uuid.UUID("B824B49D-22AC-4161-AC8A-9916E8FA3F7F").bytes_le  # IInitializeWithStream
_FILTRO = uuid.UUID("89BCB740-6119-101A-BCB7-00DD010655AF").bytes_le  # IFilter
_ULTIMO_TEXTO = 0x41709


def _llamar(objeto, lugar, *datos):
    """Llama a una función de un objeto de Windows por el lugar que ocupa en su tabla."""
    tabla = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    tipo = ctypes.WINFUNCTYPE(ctypes.c_ulong, *[ctypes.c_void_p] * (len(datos) + 1))
    return tipo(tabla[lugar])(objeto, *datos)


def _pdf(ruta):
    if sys.platform != "win32":
        raise ValueError("los PDF solo se pueden leer en Windows")
    flujo, lector, filtro = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    ole = ctypes.OleDLL("ole32")
    ole.CoInitialize(None)
    try:
        # 0x20: que otros programas puedan seguir usando el archivo
        ctypes.OleDLL("shlwapi").SHCreateStreamOnFileEx(ctypes.c_wchar_p(str(ruta)), 0x20, 0, 0, None, ctypes.byref(flujo))
        ole.CoCreateInstance(_LECTOR_PDF, None, 1, _CON_FLUJO, ctypes.byref(lector))
        if (
            _llamar(lector, 3, flujo, 0)  # Initialize
            or _llamar(lector, 0, _FILTRO, ctypes.byref(filtro))  # QueryInterface
            or _llamar(filtro, 3, 0x3F, 0, None, ctypes.byref(ctypes.c_ulong()))  # Init
        ):
            raise ValueError(DANADO)
        paginas, trozo, letras = [], (ctypes.c_ulong * 20)(), ctypes.create_unicode_buffer(4097)
        while _llamar(filtro, 4, trozo) == 0:  # GetChunk: primero da los datos del archivo y después cada página
            if not trozo[2] & 1:  # no es texto
                continue
            texto, resultado = "", 0
            while resultado == 0:
                largo = ctypes.c_ulong(4096)
                resultado = _llamar(filtro, 5, ctypes.byref(largo), letras)  # GetText
                if resultado in (0, _ULTIMO_TEXTO):
                    texto += letras[: largo.value]
            paginas.append((f"página {len(paginas) + 1}", texto.strip()))
        return paginas
    finally:
        for objeto in filter(None, (filtro, lector, flujo)):
            _llamar(objeto, 2)  # Release
        ole.CoUninitialize()


# --- Lo que usa el resto del programa

_LECTORES = {".docx": _word, ".xlsx": _excel, ".xlsm": _excel, ".pptx": _powerpoint, ".pdf": _pdf}
EXTENSIONES = TEXTO | _LECTORES.keys()


def paginas(ruta):
    """Lista de (lugar, texto): una por página, hoja o diapositiva, o una sola con lugar vacío si no las tiene.

    Si no se puede leer lanza ValueError, con el motivo escrito para la persona.
    """
    if not (lector := _LECTORES.get(ruta.suffix.lower())):
        return [("", leer_texto(ruta)[0])]
    if (markdown := original(ruta)) is not None:  # lo hizo The Vision: así se puede corregir tal como se escribió
        return [("", markdown)]
    try:
        hojas = lector(ruta)
    except (OSError, ValueError):
        raise
    except Exception as error:  # noqa: BLE001 - un archivo dañado puede fallar de muchas maneras
        raise ValueError(DANADO) from error
    if not any(texto for _, texto in hojas):
        raise ValueError("no tiene texto: parece escaneado o son solo imágenes")
    return hojas


def leer(ruta):
    """Todo el texto, con una marca donde empieza cada página."""
    return "\n\n".join(f"[{lugar}]\n{texto}" if lugar else texto for lugar, texto in paginas(ruta))
