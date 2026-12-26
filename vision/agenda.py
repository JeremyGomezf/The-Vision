"""Las notas con fecha: qué día es cada una y cuánto falta.

El modelo se equivoca con el calendario: decía que el 14 de enero cae sábado. Por eso las fechas las resuelve el
programa al anotar: «mi examen es mañana» se guarda como «mi examen es el sábado 26 de diciembre de 2026», y así
también se entiende dentro de un mes.
"""
import calendar
import re
import unicodedata
from datetime import date, timedelta

from .texto import DIAS, MESES, NUMEROS, fecha_larga, normalizar, palabras

_SEMANA = [normalizar(dia) for dia in DIAS]
_DIA, _MES = "|".join(_SEMANA), "|".join(MESES)
# Sobre el texto normalizado. «En la mañana» no es un día, y de «el viernes 15» no se sabe el mes.
DICHA = re.compile(
    rf"\b(?P<el>el )?(?:(?:{_DIA}),? )?(?P<dia>\d{{1,2}}) de (?P<mes>{_MES})(?: del? (?P<ano>\d{{4}}))?\b"
    r"|\b(?P<cerca>pasado manana|(?<!la )manana|hoy)\b(?! en dia)"
    rf"|\b(?:(?:el|este) (?:proximo )?|proximo )(?P<semana>{_DIA})\b(?: que viene)?(?! \d| pasado| de la )"
)
CERCA = {"hoy": 0, "manana": 1, "pasado manana": 2}
GUARDADA = re.compile(rf"(?<!lo dijo el )\b(?:{_DIA}) (\d{{1,2}}) de ({_MES}) de (\d{{4}})\b")
SIN_RESOLVER = re.compile(rf"\b(?:ayer|semanas?|mes(?:es)?|anos?|dias?|(?:el|al) \d{{1,2}}|{_DIA})\b")
CADA_ANO = re.compile(r"\b(?:cumple\w*|aniversario|naci\w*)\b")  # no es solo el próximo


def _fecha(ano, mes, dia):
    try:
        return date(int(ano), MESES.index(mes) + 1, int(dia))
    except ValueError:
        return None  # 31 de febrero


def _mas_cerca(cae, de, sentido=1):
    """El primero a partir de un día o, con -1, el último hasta ese día. `cae` dice qué fecha es en cada año."""
    dias = map(cae, range(de.year, de.year + 9 * sentido, sentido))  # son nueve años por los bisiestos
    return next((dia for dia in dias if dia and (dia - de).days * sentido >= 0), None)


def _cual(dicha, hoy):
    if dicha["cerca"]:
        return hoy + timedelta(CERCA[dicha["cerca"]])
    if dicha["semana"]:
        return hoy + timedelta((_SEMANA.index(dicha["semana"]) - hoy.weekday() - 1) % 7 + 1)
    if dicha["ano"]:
        return _fecha(dicha["ano"], dicha["mes"], dicha["dia"])
    return _mas_cerca(lambda ano: _fecha(ano, dicha["mes"], dicha["dia"]), hoy)


def fechas(texto, hoy):
    """Los días que nombra un texto. Sin el año, «el 14 de enero» es el próximo."""
    return list(dict.fromkeys(filter(None, (_cual(dicha, hoy) for dicha in DICHA.finditer(normalizar(texto))))))


def con_fecha(nota, hoy):
    """La nota como conviene guardarla: con la fecha entera en lugar de «mañana» o «el viernes»."""
    # Compuesta y con espacios simples mide lo mismo que normalizada: así se cambia justo el pedazo que es.
    nota = " ".join(unicodedata.normalize("NFC", nota).split())
    normal, partes, desde = normalizar(nota), [], 0
    cada_ano = CADA_ANO.search(normal)
    for dicha in DICHA.finditer(normal) if len(normal) == len(nota) else ():
        if (dia := _cual(dicha, hoy)) and not (cada_ano and dicha["dia"]):
            articulo = "" if dicha["dia"] and not dicha["el"] else "el "  # «la fiesta del 14 de enero»
            partes += [nota[desde:dicha.start()], articulo, f"{dia.day} de {MESES[dia.month - 1]}" if cada_ano else fecha_larga(dia)]
            desde = dicha.end()
    if not partes and not cada_ano and SIN_RESOLVER.search(normal):
        return f"{nota} (lo dijo el {fecha_larga(hoy)})"
    return re.sub(rf"\b([Dd]e|[Aa]) el (?=(?:{'|'.join(DIAS)}) \d)", _juntar, "".join(partes)) + nota[desde:]


def _juntar(m):
    return "del " if m[1].lower() == "de" else "al "


# --- Cuánto falta


def _mas_meses(dia, meses):
    """Un mes después del 31 de enero es el 28 de febrero."""
    ano, mes = divmod(dia.year * 12 + dia.month - 1 + meses, 12)
    return date(ano, mes + 1, min(dia.day, calendar.monthrange(ano, mes + 1)[1]))


def pasan(antes, despues):
    """«20 días», «8332 días, o sea 22 años, 9 meses y 22 días»."""
    dias = (despues - antes).days
    todos = f"{dias} día{'s' * (dias != 1)}"
    if dias <= 31:
        return todos
    meses = (despues.year - antes.year) * 12 + despues.month - antes.month - (despues.day < antes.day)
    sobran = (despues - _mas_meses(antes, meses)).days
    partes = [
        f"{cuanto} {uno if cuanto == 1 else varios}"
        for cuanto, uno, varios in ((meses // 12, "año", "años"), (meses % 12, "mes", "meses"), (sobran, "día", "días"))
        if cuanto
    ]
    return f"{todos}, o sea {' y '.join(filter(None, (', '.join(partes[:-1]), partes[-1])))}"


def falta(dia, hoy):
    if dia < hoy:
        return f"fue hace {pasan(dia, hoy)}"
    return {0: "es hoy", 1: "es mañana"}.get((dia - hoy).days) or f"faltan {pasan(hoy, dia)}"


# --- «¿Qué día cae el 10 de agosto?», «¿cuánto falta para navidad?», «¿cuándo es el día de la madre?»


def _pascua(ano):
    """El domingo de Pascua: el primero después de la primera luna llena desde el 21 de marzo, con la regla de Gauss."""
    siglo = ano // 100
    luna = (19 * (ano % 19) + siglo - siglo // 4 - (8 * siglo + 13) // 25 + 15) % 30
    luna -= luna // 28 * (1 - 29 // (luna + 1) * ((21 - ano % 19) // 11))
    return date(ano, 3, 28) + timedelta(luna - (ano + ano // 4 + luna + 2 - siglo + siglo // 4) % 7)


def _fija(dia, mes):
    return lambda ano: date(ano, mes, dia)


def _domingo(cual, mes):
    return lambda ano: date(ano, mes, 1) + timedelta((6 - date(ano, mes, 1).weekday()) % 7 + 7 * (cual - 1))


def _antes_de_pascua(dias):
    return lambda ano: _pascua(ano) - timedelta(dias)


# El día de la madre y el del padre, como en Ecuador: en otros países cambian.
FIESTAS = {
    "ano nuevo": _fija(1, 1), "reyes magos": _fija(6, 1), "san valentin": _fija(14, 2), "mujer": _fija(8, 3), "trabajo": _fija(1, 5),
    "halloween": _fija(31, 10), "difuntos": _fija(2, 11), "nochebuena": _fija(24, 12), "navidad": _fija(25, 12),
    "fin de ano": _fija(31, 12), "madre": _domingo(2, 5), "padre": _domingo(3, 6), "carnaval": _antes_de_pascua(48),
    "miercoles de ceniza": _antes_de_pascua(46), "semana santa": _antes_de_pascua(7), "jueves santo": _antes_de_pascua(3),
    "viernes santo": _antes_de_pascua(2), "pascua": _antes_de_pascua(0),
}
PIDE_FECHA = re.compile(
    r"(?:y |oye )*(?:(?:en )?(?:que (?:fecha|dia)(?: de la semana)?|cuando) (?:es|son|cae|caen|sera|seria|fue|era|cayo)"
    r"|cuant[oa]s?(?: dias| tiempo)? (?:falta|queda)n? para) (?:que sea )?(?:el (?:dia|domingo) del? )?(.+?)(?: en ecuador| este ano)*"
)


# «¿Qué fecha será dentro de dos semanas?», «¿qué día fue hace 45 días?»
DENTRO = re.compile(rf"(dentro de|en|hace) (\d{{1,4}}|{'|'.join(NUMEROS)}) (dia|semana|mes|ano)(?:e?s)?")
# «¿Cuántos días hay entre el 3 de marzo y el 10 de agosto?». El modelo sumaba las fechas, y luego decía que 150.
ENTRE = re.compile(
    r"(?:y |oye )*cuant[oa]s? (?:dias|(?P<semanas>semanas)|meses|anos|tiempo)"
    r"(?: hay| pasan?| pasaron| paso| van?| falta| faltan| han? pasado)* (?:entre|desde|del?) (?P<desde>.+?)(?: (?:y|hasta|al?) (?P<hasta>.+))?"
)


def _cada_ano(dicho):
    """Qué fecha es en cada año, si no dice de cuál habla: «navidad», «el 3 de marzo». Si lo dice, None."""
    if fiesta := FIESTAS.get(re.sub("^(?:el |las? |los )?(?:(?:dia|domingo) del? )?(?:las? |los )?", "", dicho)):
        return fiesta
    dicha = DICHA.fullmatch(dicho)
    return (lambda ano: _fecha(ano, dicha["mes"], dicha["dia"])) if dicha and dicha["dia"] and not dicha["ano"] else None


def _fijo(dicho, hoy):
    return _cual(dicha, hoy) if (dicha := DICHA.fullmatch(dicho)) else None


def _dias_entre(pregunta, hoy):
    """Sin decir el año, «del 20 de diciembre al 5 de enero» cruza el año nuevo, y «desde navidad hasta hoy» es la que ya pasó."""
    if not (pedido := ENTRE.fullmatch(palabras(pregunta))):
        return None
    desde, hasta = pedido["desde"], pedido["hasta"] or "hoy"
    cae_antes, cae_despues = _cada_ano(desde), _cada_ano(hasta)
    antes, despues = (None if cae else _fijo(dicho, hoy) for dicho, cae in ((desde, cae_antes), (hasta, cae_despues)))
    if cae_antes:
        antes = _mas_cerca(cae_antes, despues, -1) if despues else _mas_cerca(cae_antes, hoy)
    if cae_despues and antes:
        despues = _mas_cerca(cae_despues, antes)
    if not (antes and despues):
        return None  # «¿cuántos días hay de vacaciones?»
    antes, despues = sorted((antes, despues))
    semanas, sobran = divmod((despues - antes).days, 7)
    hay = f"{semanas} semanas y {sobran} días" if pedido["semanas"] else pasan(antes, despues)
    return f"Del {fecha_larga(antes)} al {fecha_larga(despues)} hay {hay}."


def _dentro_de(hoy, sentido, cuanto, unidad):
    cuanto = (NUMEROS[cuanto] if cuanto in NUMEROS else int(cuanto)) * (-1 if sentido == "hace" else 1)
    try:
        if unidad in ("mes", "ano"):
            return _mas_meses(hoy, cuanto * (12 if unidad == "ano" else 1))
        return hoy + timedelta(cuanto * (7 if unidad == "semana" else 1))
    except (ValueError, OverflowError):
        return None  # dentro de 9000 años


def fecha_directa(pregunta, hoy):
    """Con todo a la vista, el modelo aún se equivocaba. Si no es una fecha que se pueda calcular, None."""
    if not (pedida := PIDE_FECHA.fullmatch(palabras(pregunta))):
        return _dias_entre(pregunta, hoy)
    if dentro := DENTRO.fullmatch(pedida[1]):
        return f"El {fecha_larga(dia)}." if (dia := _dentro_de(hoy, *dentro.groups())) else None
    if fiesta := FIESTAS.get(re.sub("^(?:el|las?|los) ", "", pedida[1])):
        dia = _mas_cerca(fiesta, hoy)
    elif not (dicha := DICHA.fullmatch(pedida[1])) or not (dia := _cual(dicha, hoy)):
        return None  # «¿cuánto falta para mi examen?»: eso lo dice una nota, o un documento
    if pedida[1] in CERCA:
        return f"{pedida[1].replace('manana', 'mañana').capitalize()} es {fecha_larga(dia)}."
    if 0 <= (dia - hoy).days <= 1:
        return f"Es {'hoy' if dia == hoy else 'mañana'}, {fecha_larga(dia)}."
    return f"El {fecha_larga(dia)}: {falta(dia, hoy)}."


# --- Las notas que ya están guardadas


def guardadas(notas):
    """[(día, nota)] de las que tienen una fecha."""
    encontradas = ((GUARDADA.search(normalizar(nota)), nota) for nota in notas)
    return [(_fecha(*dicha.group(3, 2, 1)), nota) for dicha, nota in encontradas if dicha]


def _decir(dia, nota, hoy):
    """«Mi examen es mañana», o «mi examen es el jueves 14 de enero de 2027: faltan 20 días»."""
    if cerca := {0: "hoy", 1: "mañana"}.get((dia - hoy).days):
        dicha = GUARDADA.search(normalizar(nota))
        antes = re.sub(r"\b(?:el|(de|a)l) $", lambda m: f"{m[1]} " if m[1] else "", nota[: dicha.start()])
        return antes + cerca + nota[dicha.end() :]
    return f"{nota}: {falta(dia, hoy)}"


def cercanas(notas, hoy):
    """Lo de hoy y lo de mañana: es lo primero que se ve al abrir la ventana."""
    return [_decir(dia, nota, hoy) for dia, nota in sorted(guardadas(notas)) if 0 <= (dia - hoy).days <= 1]


# «¿Qué tengo pendiente?», «¿tengo algo para mañana?», «¿qué sabes de mí?». Sobre las palabras, sin signos ni tildes.
_DE_CUANDO = rf"(?: para| en)? (hoy|manana|pasado manana|esta semana|(?:el|este) (?:{_DIA}))"
_PENDIENTE = r"(?: pendientes?| anotad[oa]s?| agendad[oa]s?| que hacer)"
PIDE_NOTAS = re.compile(
    rf"(?:y |oye )*(?:(?:que|tengo) (?:tengo|hay|algo){_PENDIENTE}|(?:que |tengo )?pendientes(?: tengo| hay)?"
    r"|(?:(?:dime|muestra(?:me)?|ensename|lee(?:me)?|cuales son) )?(?:mis|tus|las) (?:notas|pendientes)"
    r"|que notas (?:tienes|tengo|hay)|que (?:sabes|recuerdas) de mi|que te (?:pedi|dije) (?:que )?record\w+)"
    rf"(?:{_DE_CUANDO})?"
    rf"|(?:y |oye )*(?:que|tengo) (?:tengo|hay|algo){_PENDIENTE}?{_DE_CUANDO}"
)


def notas_directas(pregunta, notas, hoy):
    """Si preguntan por sus notas, la respuesta; si no, None. El modelo contestaba que no tenía ninguna."""
    if not (pedida := PIDE_NOTAS.fullmatch(palabras(pregunta))):
        return None
    con = sorted(guardadas(notas), key=lambda par: (par[0] < hoy, par[0]))  # lo que ya pasó, después
    sin = [nota for nota in notas if nota not in [n for _, n in con]]
    if cuando := pedida[1] or pedida[2]:
        hasta = hoy + timedelta(7) if cuando == "esta semana" else fechas(cuando, hoy)[0]
        desde = hoy if cuando == "esta semana" else hasta
        con, sin = [(dia, nota) for dia, nota in con if desde <= dia <= hasta], []
        if not con:
            return None  # quizá lo dice un documento, como el horario de clases
    if not notas:
        return "No tengo notas tuyas. Dime «recuerda que…» y lo guardo."
    renglones = [_decir(dia, nota, hoy) for dia, nota in con] + sin
    return "Esto me pediste recordar:\n\n" + "\n".join(f"- {renglon}" for renglon in renglones)


def sobre(tema, notas, todas=all):
    """Las notas que hablan de algo: «mi dentista» encuentra «el viernes tengo dentista». Con `any` basta una palabra."""
    normal = normalizar(tema)
    claves = re.findall(r"\w{4,}", normal) or re.findall(r"\b(?!las|los|del|mis|que|una)\w{3}\b", normal)  # «lo del pan»
    return [nota for nota in notas if claves and todas(re.search(rf"\b{clave}", normalizar(nota)) for clave in claves)]
