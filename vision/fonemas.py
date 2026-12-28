"""De texto escrito a sonidos del español de Ecuador: «guerra» es g e R a, con el acento en la e.

Las letras que no son evidentes:
  C «ch»   S «sh»   N «ñ»   R «rr»   r «pero»   x «jota»   Y «ll, y»   j «pie»   w «huevo»
  B D G  la b, d y g suaves de «lobo, dedo, lago»; b d g, las fuertes de «ambos, onda, tengo»
  _  silencio
"""
import re
from typing import NamedTuple

VOCALES = set("aeiou")
CONSONANTES = set("ptkbdgBDGCSfsxmnNlrRY")
SONIDOS = VOCALES | CONSONANTES | set("jw_")
COMA, DOS_PUNTOS, PUNTO, PREGUNTA = 1, 2, 3, 4  # lo que dura un silencio; PREGUNTA es la que sube al final


class Sonido(NamedTuple):
    letra: str
    fuerza: int = 0  # 1 si la vocal lleva el acento; en un silencio, cuál de los de arriba
    inicio: bool = False  # si con él empieza una palabra

UNIDADES = (
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho "
    "diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis veintisiete veintiocho veintinueve"
).split()
DECENAS = "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
CIENTOS = (
    "ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos"
).split()


def en_letras(n):
    """Un entero, como se dice: 21 es «veintiuno»."""
    if n < 0:
        return f"menos {en_letras(-n)}"
    if n < 30:
        return UNIDADES[n]
    if n < 100:
        return DECENAS[n // 10 - 3] + (f" y {UNIDADES[n % 10]}" if n % 10 else "")
    if n < 1000:
        return "cien" if n == 100 else CIENTOS[n // 100 - 1] + (f" {en_letras(n % 100)}" if n % 100 else "")
    for grande, uno, varios in (10**12, "un billón", "billones"), (10**6, "un millón", "millones"), (1000, "mil", "mil"):
        if n >= grande:
            cuantos, resto = divmod(n, grande)
            dicho = uno if cuantos == 1 else f"{_corto(en_letras(cuantos))} {varios}"
            return dicho + (f" {en_letras(resto)}" if resto else "")
    raise ValueError(n)


def _corto(dicho):
    """«Veintiuno» delante de otra palabra es «veintiún»."""
    return re.sub(r"veintiuno$", "veintiún", dicho) if dicho.endswith("veintiuno") else re.sub(r"\buno$", "un", dicho)


SUELTAS = set("de del y o a al en por con menos más es son entre que".split())  # «son veintiuno en total»
MASCULINAS = set("día días problema problemas programa programas sistema sistemas tema temas idioma idiomas mapa mapas gigas megas teras".split())


def _delante_de(dicho, palabra):
    if not palabra or palabra.lower() in SUELTAS:
        return dicho
    if re.search(r"as?$", palabra.lower()) and palabra.lower() not in MASCULINAS:
        dicho = re.sub(r"cientos\b", "cientas", dicho)
        dicho = re.sub(r"quinientos\b", "quinientas", dicho)
        return re.sub(r"uno$", "una", dicho)
    return _corto(dicho)


MEDIDAS = {
    "km": "kilómetros", "m": "metros", "cm": "centímetros", "mm": "milímetros", "kg": "kilos", "g": "gramos", "lb": "libras",
    "l": "litros", "ml": "mililitros", "gb": "gigas", "mb": "megas", "tb": "teras", "kb": "kilobytes", "h": "horas",
    "min": "minutos", "s": "segundos", "seg": "segundos", "km/h": "kilómetros por hora", "m/s": "metros por segundo",
    "hz": "hercios", "ghz": "gigahercios", "°c": "grados", "°": "grados", "º": "grados", "%": "por ciento", "w": "vatios",
}
ABREVIADAS = {
    "sr.": "señor", "sra.": "señora", "srta.": "señorita", "dr.": "doctor", "dra.": "doctora", "ing.": "ingeniero",
    "lic.": "licenciado", "ud.": "usted", "uds.": "ustedes", "etc.": "etcétera", "p. ej.": "por ejemplo",
    "ee. uu.": "Estados Unidos", "a. c.": "antes de Cristo", "d. c.": "después de Cristo", "n.º": "número", "núm.": "número",
    "a. m.": "a eme", "p. m.": "pe eme", "a.m.": "a eme", "p.m.": "pe eme", "ee.uu.": "Estados Unidos", "pág.": "página", "págs.": "páginas", "av.": "avenida", "vs.": "versus", "aprox.": "aproximadamente", "tel.": "teléfono",
}
# Palabras de otros idiomas, escritas como suenan aquí.
COMO_SUENAN = {
    "the": "de", "vision": "víshon", "google": "gúgol", "windows": "uíndous", "chrome": "croum", "software": "sófuer",
    "hardware": "járduer", "python": "páiton", "whatsapp": "guátsap", "youtube": "yútub", "online": "onláin", "email": "iméil",
    "e-mail": "iméil", "mouse": "máus", "wifi": "uáifai", "wi-fi": "uáifai", "web": "ueb", "ok": "okéi", "okay": "okéi", "cool": "cul",
    "app": "ap", "apps": "aps", "jeremy": "yéremi", "javascript": "yavascríp", "java": "yava", "excel": "éksel", "word": "uord",
    "powerpoint": "páuerpoint", "ollama": "oyama", "github": "guítjab", "link": "linc", "facebook": "féisbuk",
    "instagram": "instagram", "iphone": "áifon", "laptop": "láptop", "laptops": "láptops", "gmail": "yiméil", "spotify": "espótifai", "méxico": "méjico", "mexicano": "mejicano", "mexicana": "mejicana", "texas": "tejas", "karol": "károl", "ia": "ía",
    "marketing": "márquetin", "feedback": "fídbak", "backup": "bakap", "bluetooth": "blutuz", "show": "shou", "shows": "shous",
    "netflix": "nétflics", "tiktok": "tictoc", "jarvis": "yarvis", "ultron": "últron", "km": "kilómetros",
    "kg": "kilos", "gb": "gigas", "mb": "megas",
}
SIN_ACENTO = set(
    "el la los las un una unos unas de del en con por para que y e o u a al se me te lo le les nos su sus mi mis tu tus si como "
    "pero sin ni cuando donde aunque pues hasta desde".split()
)
LETRAS = {
    "b": "be", "c": "ce", "d": "de", "f": "efe", "g": "ge", "h": "ache", "j": "jota", "k": "ka", "l": "ele", "m": "eme", "n": "ene",
    "ñ": "eñe", "p": "pe", "q": "cu", "r": "erre", "s": "ese", "t": "te", "v": "ve", "w": "doble ve", "x": "equis", "y": "ye",
    "z": "zeta",
}

SIGNOS = {"=": " igual a ", "@": " arroba ", "#": " numeral ", "<": " menor que ", ">": " mayor que ", "+": " más "}
PUNTO_DENTRO = re.compile(r"(?<=[^\W\d_])\.(?=[^\W_])")  # «notas.txt», «ollama.com»
ORDINALES = "primero segundo tercero cuarto quinto sexto séptimo octavo noveno décimo".split()
ORDINAL = re.compile(r"\b(10|[1-9])\.?([ºª])(?! ?[CF]\b)")
DE_ORDINAL = str.maketrans("ºª", "oa")
ROMANO = re.compile(r"\b(?=[IVXLC]{2,}\b)(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})\b")
DINERO = re.compile(r"\$ ?(\d[\d ., ]*\d|\d)")
HORA = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
CIFRA = re.compile(r"\d{1,3}(?:[  ]\d{3})+(?![\d])|(?!0)\d{1,3}(?:\.\d{3})+(?![\d.,]*\d)|\d+")
NUMERO = re.compile(
    rf"(?P<menos>(?<![\w)])[-−])?(?P<entero>{CIFRA.pattern})(?:(?P<signo>[.,])(?P<decimal>\d+))?"
    r"(?:[  ]?(?P<medida>km/h|m/s|°C|[°º%]|(?:km|cm|mm|kg|lb|ml|[GMTK]B|GHz|Hz|min|seg|[mghlsW])(?![\w²³])))?"
    r"(?=(?P<sigue>\s+[^\W\d_]+)?)"
)


def _numero(m):
    entero = re.sub(r"[  .]", "", m["entero"])
    if len(entero) > 1 and entero[0] == "0" or len(entero) > 15:  # un teléfono o una clave: cifra por cifra
        dicho = " ".join(UNIDADES[int(c)] for c in entero)
    else:
        dicho = en_letras(int(entero))
    medida = MEDIDAS.get((m["medida"] or "").lower())
    if m["decimal"]:
        cifras = m["decimal"]
        cola = " ".join(UNIDADES[int(c)] for c in cifras) if len(cifras) > 2 or cifras[0] == "0" else en_letras(int(cifras))
        dicho += f" {'punto' if m['signo'] == '.' else 'coma'} {cola}"
    else:
        dicho = _delante_de(dicho, medida if medida and medida != "por ciento" else None if medida else (m["sigue"] or "").strip())
    if medida and dicho in ("un", "una") and medida.endswith("s"):
        medida = re.sub(r"s( |$)", r"\1", medida, count=1)
    return f"{'menos ' * bool(m['menos'])}{dicho}{' ' + medida if medida else ''}"


def _dinero(m):
    cifra = re.sub(r"[  ]", "", m[1])
    centavos = ""
    if partes := re.fullmatch(r"(.*\d)[.,](\d{2})", cifra):
        cifra, centavos = partes[1], partes[2]
    n = int(re.sub(r"\D", "", cifra))
    dicho = f"{_corto(en_letras(n))} {'dólar' if n == 1 else 'dólares'}"
    return dicho + (f" con {en_letras(int(centavos))}" if centavos.strip("0") else "")


def _hora(m):
    minutos = int(m[2])
    return f"{en_letras(int(m[1]))} {'en punto' if not minutos else ('cero ' * (minutos < 10)) + en_letras(minutos)}"


def _romano(m):
    valores, total = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}, 0
    for letra, sigue in zip(m[0], [*m[0][1:], None]):
        total += -valores[letra] if sigue and valores[sigue] > valores[letra] else valores[letra]
    return en_letras(total)


def normal(texto):
    """Lo que se escribe distinto de como se dice, en palabras: números, horas, dinero, medidas y abreviaturas."""
    for corta, larga in ABREVIADAS.items():
        texto = re.sub(rf"(?<!\w){re.escape(corta)}", larga, texto, flags=re.IGNORECASE)
    texto = ORDINAL.sub(lambda m: ORDINALES[int(m[1]) - 1][: -1] + m[2].translate(DE_ORDINAL), texto)
    texto = HORA.sub(_hora, DINERO.sub(_dinero, texto))
    texto = re.sub(r"(?<=\d)\s?[-–]\s?(?=\d)", " a ", texto)
    texto = NUMERO.sub(_numero, ROMANO.sub(_romano, PUNTO_DENTRO.sub(" punto ", texto)))
    for signo, dicho in SIGNOS.items():
        texto = texto.replace(signo, dicho)
    return texto


def _silabas(vocales):
    """Agrupa vocales seguidas en sílabas. Devuelve listas de lugares: «ie» va junta y «ía», separada."""
    grupos = []
    for i, letra in enumerate(vocales):
        debil = letra in "iuü"
        if grupos and (debil or vocales[i - 1] in "iuü") and vocales[i - 1] != letra:
            grupos[-1].append(i)
        else:
            grupos.append([i])
    return grupos


V = "aeiouáéíóúü"
# Se lee de izquierda a derecha y vale la primera que encaje. Las vocales salen tal cual, con su tilde.
REGLAS = [(re.compile(antes), sale) for antes, sale in (
    (r"^ps", "s"), (r"^x", "s"), (rf"^hi(?=[eé])|(?<![^{V}nls])y(?=[{V}])|ll", "Y"), (r"ch", "C"), (r"sh", "S"), (r"ph", "f"), (r"ñ", "N"),
    (r"^r|rr|(?<=[nls])r", "R"), (r"qu(?=[eiéí])|q|ck|cc(?![eiéí])", "k"), (r"cc(?=[eiéí])|xc(?=[eiéí])|x", "ks"),
    (r"gu(?=[eiéí])", "g"), (r"g(?=[eiéí])|j", "x"), (r"c(?=[eiéí])|z", "s"), (r"c", "k"), (r"v", "b"), (r"w", "u"), (r"y", "i"),
    (r"([bdfgklmnpst])\1", None), (r"h|'|-", ""),
)]
ACENTOS = str.maketrans("áéíóú", "aeiou")


def _en_sonidos(letras):
    hechos, i = "", 0
    while i < len(letras):
        for antes, sale in REGLAS:
            if encaja := antes.match(letras, i):
                hechos += encaja[1] if sale is None else sale
                i = encaja.end()
                break
        else:
            hechos += letras[i]
            i += 1
    return hechos


def _palabra(palabra, deletreada=False):
    """Los sonidos de una palabra suelta, con las b, d y g todavía fuertes."""
    escrita = COMO_SUENAN.get(palabra, palabra)
    if len(escrita) == 1 and escrita in LETRAS and escrita != "y" or not re.search(rf"[{V}y]", escrita):
        return [sonido for letra in escrita for sonido in _palabra(LETRAS.get(letra, letra if letra in V else ""), True)]
    letras = _en_sonidos(escrita)
    tramos = []
    for i in (i for i, c in enumerate(letras) if c in V):
        if tramos and tramos[-1][-1] == i - 1:
            tramos[-1].append(i)
        else:
            tramos.append([i])
    silabas = [[tramo[k] for k in grupo] for tramo in tramos for grupo in _silabas([letras[i] for i in tramo])]
    marcada = next((n for n, silaba in enumerate(silabas) if any(letras[i] in "áéíóú" for i in silaba)), None)
    if marcada is None:  # sin tilde: la penúltima si termina en vocal, n o s; si no, la última
        marcada = max(0, len(silabas) - (2 if re.search(r"[aeiou][ns]?$", escrita) else 1))
    nucleo = {}
    for n, silaba in enumerate(silabas):
        # Manda la vocal con tilde, o la fuerte, o la última de dos débiles; las otras se deslizan hacia ella.
        fuerte = next((i for i in silaba if letras[i] in "áéíóú"), None) or next((i for i in silaba if letras[i] in "aeo"), silaba[-1])
        for i in silaba:
            vocal = letras[i].translate(ACENTOS).replace("ü", "u")
            acentuada = n == marcada and (deletreada or escrita not in SIN_ACENTO)
            nucleo[i] = (vocal, acentuada) if i == fuerte else ({"i": "j", "u": "w"}.get(vocal, vocal), False)
    return [nucleo.get(i, (c, False)) for i, c in enumerate(letras) if i in nucleo or c in SONIDOS]


PAUSAS = {**dict.fromkeys(",()—–", COMA), **dict.fromkeys(";:…", DOS_PUNTOS), **dict.fromkeys(".!?\n", PUNTO)}
# «¿Qué hora es?» baja al final, como una frase cualquiera; «¿vienes?» sube.
CON_QUE = re.compile(r"\W*(?:(?:y|pero|oye|entonces|a|de|en|con|por|para|desde|hasta)\W+)*(?:qué|quién|cuál|cómo|dónde|cuándo|cuánt)", re.IGNORECASE)


def sonidos(texto):
    """Toda la frase, con las palabras corridas y un silencio al principio, al final y en cada signo."""
    dichos = [Sonido("_", PUNTO)]
    texto = normal(texto)
    for encontrado in re.finditer(r"[^\W\d_]+(?:-[^\W\d_]+)*|[,;:().!?…—–\n]", texto):
        trozo = encontrado[0]
        if trozo in PAUSAS:
            cuanto = PAUSAS[trozo]
            if trozo == "?" and not CON_QUE.match(re.split(r"[.!?\n]", texto[: encontrado.start()].replace("¿", "?"))[-1]):
                cuanto = PREGUNTA
            if dichos[-1].letra == "_":
                dichos[-1] = Sonido("_", max(dichos[-1].fuerza, cuanto))
            else:
                dichos.append(Sonido("_", cuanto))
            continue
        for parte in [trozo] if trozo.lower() in COMO_SUENAN else trozo.split("-"):
            dichos += [Sonido(letra, int(acento), not i) for i, (letra, acento) in enumerate(_palabra(parte.lower()))]
    if dichos[-1].letra != "_":
        dichos.append(Sonido("_", PUNTO))
    return _entre_palabras(dichos)


def _entre_palabras(dichos):
    """Lo que cambia según lo que hay al lado: la n de «un beso» suena m, y la b de «lobo» es suave."""
    hechos = []
    for i, sonido in enumerate(dichos):
        letra = sonido.letra
        antes = hechos[-1].letra if hechos else "_"
        sigue = dichos[i + 1].letra if i + 1 < len(dichos) else "_"
        if letra == "n" and sigue in "pbmf":
            letra = "m"
        elif letra in "bdg" and not (antes in "_mn" or letra == "d" and antes == "l"):
            letra = letra.upper()
        if letra == antes and letra != "_" and letra not in VOCALES:  # «los siete»: una sola s
            continue
        hechos.append(sonido._replace(letra=letra))
    return hechos
