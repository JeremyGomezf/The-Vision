"""El buscador de Vision: entiende la pregunta, encuentra dónde leer, lee varias páginas a la vez y junta lo que la contesta.

Es propio: no le pregunta a ningún otro buscador ni usa nada de pago. Busca en el índice que arma `rastreador.py`, en los
titulares del momento y en Wikipedia, que ofrece su búsqueda a los programas. Así trabajan los grandes: rastrear, anotar en
un índice, ordenar los resultados y, al final, leer. La diferencia es que este lee por ti.

Todo lo que sale a internet pasa por `internet.py`, y solo salen las palabras de la búsqueda.
"""
import contextlib
import queue
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import urlsplit

from . import internet, rastreador
from .catalogo import Catalogo, palabras_de
from .texto import MESES, normalizar, raices

A_LEER = 4  # páginas por pregunta
PLAZO = 7  # segundos para leerlas, y…
BASTA = 2.5  # …si para entonces ya leyó dos, no espera a las demás
PACIENCIA = 20  # segundos: si Wikipedia pide esperar menos que esto y no hay otra respuesta, espera
CABE, POR_PAGINA = 2200, 1300  # letras para el modelo. En una PC sin tarjeta gráfica, mil letras son dos segundos de espera…
CABE_UN_DATO = 1100  # …y con mucho que leer, uno pequeño se enreda: para una fecha o un nombre basta lo que más contesta
FRESCOS = 20 * 60  # segundos que valen los titulares antes de volver a pedirlos
MINIMO = 0.5  # si ninguna página habla de lo que se busca al menos así, es que no lo encontró
DIARIOS = {"noticias", "mundo", "deportes"}
EXACTO = 1.4  # lo que vale el artículo de Wikipedia que se llama así
NADA = "no encontré nada claro sobre «{}»"


# --- Entender la pregunta

_PREGUNTAN = set("que quien quienes cual cuales cuando donde adonde como cuanto cuanta cuantos cuantas".split())
PREGUNTA = re.compile(rf"(?:\W*\b\w+\b)?\W*\b(?:{'|'.join(_PREGUNTAN)})\b")  # «¿a quién…?», «¿en qué…?»
_ANTES = set(  # lo que va entre la palabra que pregunta y aquello de lo que se habla
    "a al de del en el la los las lo un una unos unas y e o por para con hacia desde hasta sobre es son era eran fue fueron ser sera seria "
    "se me le les nos te ha han habia hay hubo esta estan estaba mas muy".split()
)
_ES = set("es son era eran fue fueron sera seria ha han".split())
_COSA = set("ano anos siglo fecha dia mes decada pais ciudad lugar provincia edad hora parte tipo epoca".split())  # «en qué año»
# «Escribió», «se independizó», «mató»: verbos de algo que ya pasó, sin tildes.
YA_PASO = (
    r"(?:fue(?:ron)?|eran?|hubo|hizo|dijo|tuvo|puso|cayo|huyo|(?:con|de)struyo|\w{2,}(?:aron|ieron|jeron)"
    r"|\w*(?:mur|nac|viv|ribr?|ubr|erd|sal|ocurr|suced|exist|extingu|dirig|surg|aparec|allec|hund|rind|leg|cib|virt)io"
    r"|(?:empez|comenz|lleg|termin|acab|gan|invent|cre|fund|independiz|public|estren|dur|pas|conquist|firm|declar|pint|viaj"
    r"|caus|mat|asesin|gobern|lanz|form|logr|proclam)o|(?<=\bse )\w{3,}o|(?<=\bquien )\w{3,}o)"
)
_VERBOS = re.compile(
    rf"{YA_PASO}|(?:met|compus|jug|anot|diseñ|disen|cant|escog|promet|recib)i?o|trata\w*|significa\w*|llama\w*|queda\w*|sirven?|cuestan?|vale[n]?|dura\w*|mide[n]?"
    r"|pesa[n]?|gana[n]?|hacen?|juegan?|salen?|viven?|empiezan?|termina[n]?|abren?|cierran?|funciona[n]?|prepara[n]?|cocina[n]?|usan?|puedo|puede[n]?|debo|dice[n]?"
    r"|tienen?|habla[n]?"
)
_HECHO = re.compile(r"\w{3,}[ai]d[oa]s?|hech[oa]s?|escrit[oa]s?|descubiert[oa]s?|muert[oa]s?|dich[oa]s?")
_ORDEN = re.compile(  # «no no, búscame en internet…»: lo que se dice antes de la pregunta
    r"\W*(?:(?:no|si|ya|ok|pero|entonces|digo|osea|o sea|a ver|mira|oye|vision|la vision|bueno|dale|por favor|porfa|y|e|tu|ahora|mejor"
    r"|(?:me )?(?:puedes|podrias)(?: decir(?:me)?)?|dime|sabes|sabrias|cuentame|(?:quiero|necesito|quisiera) saber|es (?:verdad|cierto) que"
    r"|(?:busca|buscar|investiga|investigar|averigua|averiguar|consulta|consultar|googlea|googlear|revisa|verifica|encuentra)(?:me|r|lo|la)*"
    r"|(?:hablame|cuentame|dime|informacion|info|algo|todo|datos)(?: (?:de|sobre|acerca de))"
    r"|en (?:internet|la web|google|la red|linea|wikipedia))\b[\s,.:;]*)+"
)
_AL_FINAL = re.compile(r"[\s,.;]*\b(?:por favor|porfa|gracias|en (?:internet|la web|google|la red|wikipedia)|y (?:dime|cuentame|resume\w*).*)[\s.!?]*$")
_TIEMPO = r"hoy|ayer|anoche|ahora(?: mismo)?|actualmente|en (?:este momento|la actualidad)|hoy en dia|esta (?:semana|noche)|este (?:ano|mes|fin de semana)"
_CON_TIEMPO = re.compile(rf"^(?:(?:{_TIEMPO})\b[\s,]*)+|(?:[\s,]*\b(?:de )?(?:{_TIEMPO}))+$")


def _igual_en_los_dos(texto):
    """El texto y su copia normalizada, si miden lo mismo: así lo que se quita en una se quita en la otra."""
    normal = normalizar(texto)
    return normal if len(normal) == len(texto) else None


def _sin_tiempo(texto):
    """«Barcelona hoy» es de Barcelona."""
    if normal := _igual_en_los_dos(texto):
        while cuando := _CON_TIEMPO.search(normal):
            texto, normal = (parte[: cuando.start()] + parte[cuando.end() :] for parte in (texto, normal))
    return texto.strip()


_ATRIBUTOS = set(raices(
    "sintomas causas tratamiento historia origen significado definicion concepto caracteristicas tipos ejemplos receta ingredientes requisitos precio "
    "capital moneda idioma alcalde presidente gol goles final habitantes poblacion beneficios resumen biografia edad altura fecha informacion datos partes funcion funciones ventajas desventajas"
))


# «La capital de Los Ríos»: hay otra región que se llama así en Chile, y un Bolívar en cada país.
_PROVINCIAS = {normalizar(nombre): f"Provincia de {nombre}{' (Ecuador)' * (nombre == 'Bolívar')}" for nombre in (
    "Azuay", "Bolívar", "Cañar", "Carchi", "Chimborazo", "Cotopaxi", "El Oro", "Esmeraldas", "Galápagos", "Guayas", "Imbabura", "Loja", "Los Ríos", "Manabí",
    "Morona Santiago", "Napo", "Orellana", "Pastaza", "Pichincha", "Santa Elena", "Santo Domingo de los Tsáchilas", "Sucumbíos", "Tungurahua", "Zamora Chinchipe",
)}
_PROVINCIA = re.compile(rf"(?:capital|prefect[oa]|gobernadora?|cantones|provincia|poblacion|habitantes) (?:del? )?({'|'.join(_PROVINCIAS)})")


def limpia(texto):
    """La parte que pregunta, sin lo que la rodea: «no no, ¿en qué año salió?, no pierdas el hilo» es «en qué año salió»."""
    texto = " ".join(texto.split())
    if normal := _igual_en_los_dos(texto):
        fin = _AL_FINAL.search(normal)
        desde = _ORDEN.match(normal)
        texto = texto[desde.end() if desde else 0 : fin.start() if fin and (not desde or fin.start() > desde.end()) else None]
    partes = [parte for parte in re.split(r"[¿?¡!\n]|[.,;:](?:\s|$)", texto) if parte.strip()]
    preguntan = [p for p in partes if _PREGUNTAN & set(re.findall(r"\w+", normalizar(p))[:3])]
    return " ".join((preguntan or [max(partes, key=len, default=texto)])[0].split())


def tema(texto):
    """De qué trata, o «» si no lo dice: de «¿cuándo fue creado SQL Server?», «SQL Server». «¿Y en qué año?» no lo dice."""
    palabras = limpia(texto).split()
    limpias = [re.sub(r"[^\w+#]", "", normalizar(palabra)) for palabra in palabras]
    i, pregunta, es, verbo, quien, cosa = 0, "", False, False, False, False
    while i < len(limpias):
        esta, antes = limpias[i], limpias[i - 1] if i else ""
        propio = palabras[i].lstrip("«\"'(")[:1].isupper() and i > 0  # «quién fue Machado»: es un nombre, no «machacado»
        if esta in _PREGUNTAN:
            pregunta, quien = esta, quien or esta.startswith("quien")
        elif esta in _ANTES or not esta or pregunta and antes in ("que", "cual") and esta in _COSA:
            es, cosa = es or esta in _ES, cosa or bool(pregunta) and esta in _COSA
        elif pregunta and not verbo and not propio and (
            _HECHO.fullmatch(esta) and not quien if es else _VERBOS.fullmatch(esta) or antes == "se" or palabras[i].endswith("ó") or quien and esta.endswith("o")
        ):
            verbo = True
        elif not (verbo or es or cosa) and re.match("cuant|que$", pregunta) and (  # «cuántos habitantes tiene Machala» es de Machala
            salto := next((j for j in range(i + 1, min(i + 4, len(limpias))) if limpias[j] in ("hay", "se") or _VERBOS.fullmatch(limpias[j])), 0)
        ):
            i, verbo = salto, limpias[salto] != "se"
        else:
            break
        i += 1
    hasta = next(  # «SQL Server fue creado en 2026»
        (j for j in range(i + 1, len(limpias) - 1) if limpias[j] in _ES | {"se"} and (_HECHO.fullmatch(limpias[j + 1]) or _VERBOS.fullmatch(limpias[j + 1]))),
        # «En qué año GTA 6 salió»: el verbo quedó al final
        len(limpias) - (len(limpias) > i + 1 and pregunta != "" and not verbo and (_VERBOS.fullmatch(limpias[-1]) is not None or palabras[-1].rstrip("?!.").endswith("ó"))),
    )
    dicho = " ".join(palabras[i:hasta]).strip(" ¿?¡!.,;:«»\"'()")
    dicho = _sin_tiempo(dicho)
    return dicho if raices(dicho) else ""


# Lo que suele decir la página cuando contesta eso: la ficha pone «Lanzamiento inicial», no «fue creado».
_DE_CREACION = (
    "lanzamiento inicial aparecio creacion creado creada fundacion fundado fundada estreno estrenada publicado publicada publicacion inauguracion inaugurado "
    "origen inicio inventor inventado desarrollado"
)
_EDAD = r"\b(?:cuantos anos (?:tiene|cumpl\w+)|(?:que|cual es (?:la|su)) edad)\b"
_DICE = {
    r"\b(?:crea\w*|creo|invent\w+|fund\w+|lanz\w+|sali[oó]|sale|estren\w+|apareci\w+|public\w+|inaugur\w+|empez\w+|descubri\w+)\b": _DE_CREACION,
    r"\bquien\w*\b.*\b(?:cre\w+|invent\w+|hizo|desarroll\w+|fund\w+|disen\w+)\b": "autor creador creadores desarrollador disenado fundador fundadores fundado inventor invento patente patento arquitecto creado",
    r"\bquien(?:es)? (?:es|son) (?:el|la|los|las)\b": "titular actual cargo ocupa",
    r"\bnaci\w+": "nacimiento nacio nacido nacida",
    _EDAD: f"nacimiento nacio nacido nacida {_DE_CREACION}",
    r"\b(?:muri\w+|fallec\w+|muerte)\b": "fallecimiento fallecio murio muerte defuncion",
    r"\b(?:cuesta\w*|precio\w*|vale[n]?|cuanto sale)\b": "precio precios cuesta dolares usd valor desde",
    r"\b(?:habitantes|poblacion|viven?|gente)\b": "poblacion habitantes hab censo total",
    r"\bgan[oó]\b|\bcampe\w+": "campeon campeona gano ganador vencio final titulo",
    r"\bescri\w+|\bautor\w*": "autor novela escrita escrito escritor obra",
    r"\bdirig\w+": "director dirigida direccion",
    r"\b(?:interpret|protagoni)\w+|\bactu(?:o|a|aba|aron)\b|\bact(?:or|riz)\b": "actor actriz reparto protagonistas interpretado",
    r"\b(?:canta|compuso)\b": "cantante interprete artista cancion compositor",
    r"\bmet(?:io|ieron)\b|\bgol(?:es)?\b": "gol goles anoto marco goleador",
    r"\bindependi\w+": "independencia independizo emancipacion independiente",
    r"\bmide|\baltura|\balt[oa]\b": "altura altitud metros longitud",
    r"\b(?:sintomas?|signos)\b": "sintomas fiebre dolor signos",
    r"\brequisitos?|\btramite\w*|\bsacar\b": "requisitos documentos copia cedula turno costo",
}
_DE_VERBO = {
    "independiz": "independencia", "invent": "invención", "descubri": "descubrimiento", "fund": "fundación", "murio": "muerte", "murie": "muerte",
    "nacio": "nacimiento", "elig": "elección", "gano": "ganador", "ganar": "ganador", "estren": "estreno", "construy": "construcción", "creo": "creador",
    "cread": "creación", "dirig": "director", "escrib": "autor", "escrit": "autor", "pinto": "pintor", "canta": "canción", "compus": "compositor",
    "interpret": "reparto", "adopt": "adopción", "salio": "lanzamiento", "lanz": "lanzamiento", "metio": "goles",
}
_QUE_COSA = set(raices("año años edad fecha siglo día mes década país ciudad lugar provincia"))
_ANO, _CUANDO = re.compile(r"\b(?:1\d|20)\d\d\b|\bsiglo\b"), re.compile(r"\b(?:cuando|(?:en|de|desde) que (?:ano|fecha|siglo|dia|mes|decada|epoca)|a que (?:edad|hora)|hace cuanto|fecha)\b")
_ANOS = re.compile(r"\(\d+ años\)|\bhace \d+ años")  # la ficha dice «24 de junio de 1987 (39 años)»
_NUMERO, _CUANTO = re.compile(r"\d"), re.compile(r"\bcuant[oa]s?\b|\bprecios?\b|\ba como\b")
_NOMBRE, _QUIEN = re.compile(r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+ [A-ZÁÉÍÓÚÑ]|: [A-ZÁÉÍÓÚÑ]"), re.compile(r"\bquien(?:es)?\b")
_QUIEN_OCUPA = re.compile(r"\bquien(?:es)? (?:es|son) (?:el|la|los|las) (?:actual(?:es)? |nuev[oa]s? )?(?!que\b)(\w+)")
_QUE_ES = re.compile(r"\b(?:que|quien|quienes) (?:es|son|era|fue|significa)\b|\bde que trata|\b(?:hablame|informacion|info|datos)\b")
_MONEDA = r"(?:euro|dolar|pesos|soles|yen|yuan|bitcoin|libras esterlinas)"
# «¿Quién es el papa?», «¿cuántos habitantes tiene Ecuador?», «¿cuánto cuesta un iPhone?»: lo que se sabe hoy quizá mañana no vale.
CAMBIA = re.compile(
    r"\bquien(?:es)? (?:es|son) (?:(?:el|la|los|las) )?(?:actual(?:es)? |nuev[oa]s? )?(?:papa(?! de)|rey|reina|(?:vice)?president[ea]"
    r"|alcalde(?:sa)?|gobernadora?|prefect[oa]|ministr[oa]|primer[a]? ministr[oa]|canciller|ceo|rectora?|duen[oa]|entrenadora?|campeon(?:a|es)?)\b"
    r"|\b(?:mas|lo|ultim[oa]s?) (?:nuev|recient|modern|version|model|iphone|celular)\w*|\bactual(?:es|mente)?\b|\bhoy en dia\b"
    r"|\bmas (?:ric|rapid|alt|vendid|poblad)[oa]s? del mundo\b|\b(?:habitantes|poblacion|salario (?:basico|minimo))\b"
    rf"|\b(?P<una>{_MONEDA})\w*\b.*\b(?!(?P=una)){_MONEDA}\w*|\ba (?:como|cuanto) esta (?:el|la) (?:cambio|{_MONEDA})"
    r"|^(?!.*(?:\d|\b(?:funcion|codigo|programa|clase|variable|columna|archivo|guarda\w*)\b))"  # «guárdame la función precio»
    r"(?=.*\b(?:precio|cuanto (?:cuesta|vale|gana)n?)\b)"
)
_PRECIO = re.compile(r"\bcuanto (?:cuesta|vale)n?\b|\bprecios?\b")
DE_AHORA = re.compile(rf"\b(?:{_TIEMPO}|noticias?|titulares|ultima hora|recientes?|ultim[oa]s?|que (?:paso|esta pasando|hay de nuevo))\b|\b202[5-9]\b")
DE_NOTICIAS = re.compile(
    r"\W*(?:(?:y|oye|dime|dame|a ver|cuentame|cuales son|que hay de|hay|quiero|busca\w*|muestrame|leeme|en internet)\W+)*(?:las? |los )?(?:ultimas? |principales )?"
    rf"(?:(?:noticias?|titulares|ultima hora|que noticias hay)\b(?P<de>.*)|que (?:esta pasando|hay de nuevo|ha pasado|paso)"
    rf"(?P<donde>(?: (?:{_TIEMPO}|(?:en|por) (?:el )?(?:mundo|ecuador|pais)))*)\W*)"
)


@lru_cache(32)
def _en_el_cargo(cargo):
    """Cómo se dice quién lo ocupa: «desde el 15 de mayo de 2023», «2023 | presente», «el alcalde de Machala, Darío Macas»."""
    cargo, nombre = rf"(?i:{re.escape(cargo[:7])}\w*)", r"[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+ (?:de |del |la )*[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+"
    return re.compile(
        rf"\b(?i:desde (?:el )?\d|(?:actualidad|presente|en el cargo)\b)|\b{cargo}\b(?: de(?:l| la| los)? [\w ]{{3,30}}?)?(?: \([^)]*\))?[,:]? {nombre}"
        rf"|{nombre}, (?:(?i:actual|el|la) )*{cargo}\b"
    )


@dataclass
class Pregunta:
    """Lo que hace falta saber de ella para encontrarle respuesta."""

    texto: str
    tema: str = ""
    del_tema: list = field(default_factory=list)  # las raíces de aquello de lo que habla
    otras: list = field(default_factory=list)  # las demás que dicen algo: «capital», «habitantes»
    dice: set = field(default_factory=set)  # las que suele traer la respuesta
    contesta: object = None  # cómo se ve un dato que la contesta: un año, un número, un nombre
    que_es: bool = False
    de_ahora: bool = False
    cargo: bool = False  # pregunta quién ocupa un puesto

    def __post_init__(self):
        normal = normalizar(self.texto)
        self.tema = self.tema or tema(self.texto) or limpia(self.texto)
        self.del_tema = raices(self.tema)
        self.otras = [raiz for raiz in raices(_sin_tiempo(limpia(self.texto))) if raiz not in self.del_tema and raiz not in _QUE_COSA]
        cuando = _CUANDO.search(normal)
        dicen = [palabras for patron, palabras in _DICE.items() if re.search(patron, normal)]
        self.dice = {raiz for palabras in dicen for raiz in raices(palabras)} | set(() if dicen else self.otras) | ({"fecha"} if cuando else set())
        self.dice |= _ATRIBUTOS & set(self.del_tema)  # «capital de Loja»: la ficha dice «Capital: Loja»
        if cuando and not (dicen or self.otras):  # «¿de qué año es Titanic?»
            self.dice |= set(raices(_DE_CREACION))
        ocupa = _QUIEN_OCUPA.search(normal)
        self.contesta = _en_el_cargo(ocupa[1]) if ocupa else next((dato for pide, dato in ((_CUANDO, _ANO), (re.compile(_EDAD), _ANOS), (_CUANTO, _NUMERO), (_QUIEN, _NOMBRE)) if pide.search(normal)), None)
        self.cargo = bool(ocupa)
        self.que_es = bool(_QUE_ES.search(normal))
        self.de_ahora = bool(DE_AHORA.search(normal) or CAMBIA.search(normal) or _PRECIO.search(normal))

    def con_todo(self):
        """El tema y lo demás que dice, como lo diría un título: de «¿quién inventó la bombilla?», «bombilla invención»."""
        otras = (palabra for palabra in re.findall(r"\w{4,}", limpia(self.texto)) if set(raices(palabra)) & set(self.otras))
        como = (next((nombre for verbo, nombre in _DE_VERBO.items() if normalizar(palabra).startswith(verbo)), palabra) for palabra in otras)
        return " ".join(dict.fromkeys([*self.tema.split(), *como]))

    def nombres(self):
        """Cómo se podría llamar su artículo, del más completo al menos: «El Padrino» no es «Padrino», «capital de Manabí» está en «Manabí» y «gol de
        España en la final del Mundial 2026», en «Mundial 2026»."""
        con_el = re.search(rf"\b(?:el|la|los|las|the) {re.escape(self.tema)}", limpia(self.texto), re.IGNORECASE)
        partes = re.split(r"\s+(?:de|del|en|al?)\s+(?:(?:el|la|los|las)\s+)?", self.tema)
        finales = [self.tema[self.tema.rindex(parte) :] for parte in partes[1:] if len(raices(parte)) > 0 and len(parte) > 3]
        provincia = _PROVINCIA.fullmatch(normalizar(self.tema))
        return list(dict.fromkeys(filter(None, (provincia and _PROVINCIAS[provincia[1]], self.tema, con_el and con_el[0], *finales))))


# --- Encontrar dónde leer


@dataclass
class Pagina:
    direccion: str
    titulo: str = ""
    resumen: str = ""
    fecha: str = ""
    puntos: float = 0.0
    texto: str = ""


def _cubre(rareza, buscadas, texto):
    """Qué parte de lo que se busca está ahí, contando más las palabras raras. De 0 a 1."""
    hay = set(texto)
    return sum(rareza[raiz] for raiz in buscadas if raiz in hay) / (sum(rareza[raiz] for raiz in buscadas) or 1)


def _frescura(fecha, dias=45):
    """1 si es de hoy y 0 si es de hace más de esos días. La fecha del índice es la del último cambio."""
    try:
        return max(0.0, 1 - (date.today() - date.fromisoformat(fecha[:10])).days / dias)
    except ValueError:
        return 0.0


def _del_indice(catalogo, pregunta, rareza):
    """Las que por su dirección o su título parecen hablar de eso."""
    paginas, temas = [], {sitio: tema for sitio, tema, *_ in rastreador.sitios()}
    for direccion, titulo, resumen, fecha, sitio, dichas in catalogo.buscar([*pregunta.del_tema, *pregunta.otras], 80):
        dichas = dichas.split()
        if (cubre := _cubre(rareza, pregunta.del_tema, dichas)) < (0.75 if len(pregunta.del_tema) < 4 else 0.6):
            continue  # de «Jorge Icaza», «Fiorella Icaza» no
        pide = max(_cubre(rareza, pregunta.otras, dichas), 0.8 * bool(pregunta.dice & set(dichas)))
        # Entre dos que lo dicen todo, la que habla solo de eso: «/metafora/» antes que «/20-ejemplos-de-metafora-y-simil/».
        puntos = (0.65 * cubre + 0.35 * pide if pregunta.otras else cubre) + 0.12 * len(set(pregunta.del_tema) & set(dichas)) / (len(dichas) or 1)
        if pregunta.de_ahora:
            puntos += 0.25 * _frescura(fecha)
        elif temas.get(sitio) in DIARIOS:  # cuentan lo que pasó un día, no qué es o quién fue
            puntos -= 0.25
        paginas.append(Pagina(direccion, titulo, resumen, fecha, puntos))
    return paginas


def _de_wikipedia(catalogo, pregunta, rareza, texto):
    """(páginas, cómo se escribe)."""
    nombres = pregunta.nombres()
    if not (ya := catalogo and catalogo.pedida(clave := "|".join([texto, *nombres]))):
        ya = internet.articulos(texto, nombres, espera=PLAZO)
        if catalogo:
            catalogo.guardar_pedida(clave, ya)
    paginas, suyos = [], _anos(pregunta.texto)
    relacion = [raiz for raiz in raices(texto) if raiz not in pregunta.del_tema]
    for lugar, (titulo, direccion, coincide, exacto) in enumerate(ya[0]):
        del_titulo = set(raices(titulo))
        dichas = del_titulo | set(raices(coincide))
        sobran, comparte = len(del_titulo - set(pregunta.del_tema)), del_titulo & set(pregunta.del_tema)
        # «La Bombilla» lleva al «Parque de la Bombilla (Ciudad de México)», y «Bombilla (utensilio)» es otra cosa.
        if exacto and not (comparte and sobran > 2) or "(" not in titulo and comparte and comparte == del_titulo == set(pregunta.del_tema):
            puntos = EXACTO - 0.1 * (len(set(pregunta.del_tema) - del_titulo) > 1)
        else:
            solo_de_eso = 0.4 + 0.6 * len(comparte) / (len(del_titulo) or 1)
            puntos = 0.1 + 0.5 * _cubre(rareza, pregunta.del_tema, dichas) + 0.35 * solo_de_eso * _cubre(rareza, pregunta.del_tema, del_titulo) - 0.04 * lugar
            if relacion and set(relacion) <= del_titulo:  # «Descubrimiento de América», si preguntan en qué año se descubrió
                puntos += 0.3 * _cubre(rareza, pregunta.del_tema, del_titulo) - 0.05 * len(del_titulo - {*relacion, *pregunta.del_tema})
            if suyos and (otros := _anos(titulo)) and not suyos & otros:  # la final de 2010 no es la de 2026
                puntos -= 0.5
        # «Titanic», la película, dice quién la dirigió. Y hay un Los Ríos en cada país.
        paginas.append(Pagina(direccion, titulo, coincide, "", puntos + 0.15 * bool(pregunta.dice & dichas) + 0.1 * ("ecuador" in dichas)))
    return paginas, ya[1]


def _anos(texto):
    return set(re.findall(r"\b(?:1[89]|20)\d\d\b", texto))


_pedidos = {}  # titulares: cuándo se pidieron por última vez


def pedir_titulares():
    """Empieza a bajar los del momento, de todos los diarios a la vez. No pide los que tiene frescos."""
    faltan = [(sitio, tema, donde) for sitio, tema, donde, _ in rastreador.sitios() if donde and time.time() - _pedidos.get(donde, 0) > FRESCOS]
    llegan = queue.SimpleQueue()

    def pedir(sitio, tema, donde):
        try:
            llegan.put((sitio, tema, donde, internet.bajar(donde, 6)))
        except ValueError:
            llegan.put((sitio, tema, donde, ""))

    for uno in faltan:
        threading.Thread(target=pedir, args=uno, daemon=True).start()
    return llegan, len(faltan), time.monotonic()


def anotar_titulares(catalogo, pedidos, espera=3.5):
    """Los que ya llegaron. Al más lento no se le espera: sus noticias también las cuentan los otros."""
    llegan, cuantos, empezo = pedidos
    for _ in range(cuantos):
        try:
            sitio, tema, donde, xml = llegan.get(timeout=max(0.01, empezo + espera - time.monotonic()))
        except queue.Empty:
            break
        if xml:
            catalogo.anotar(sitio, tema, rastreador.leer_mapa(xml)[1])
            _pedidos[donde] = time.time()


# --- Leer


def _leer(catalogo, paginas, horas, otra_vez=True):
    """De varios sitios a la vez, pero a cada uno una página por vez. Las que ya leyó hace poco no se piden otra vez.

    Si el sitio pide esperar un poco y no hay otra cosa que leer, espera.
    """
    leidas, por_sitio, llegan, falta = [], {}, queue.SimpleQueue(), 0
    for pagina in paginas:
        if ya := catalogo and catalogo.leida(pagina.direccion, horas):
            pagina.titulo, pagina.texto = ya[0] or pagina.titulo, ya[1]
            leidas.append(pagina)
        else:
            por_sitio.setdefault(urlsplit(pagina.direccion).hostname, []).append(pagina)
    empezo = time.monotonic()

    def pedir(suyas):
        for pagina in suyas:
            try:
                llegan.put((pagina, *internet.texto_de(pagina.direccion, PLAZO)[:2], ""))
            except ValueError as error:
                llegan.put((pagina, "", "", error))
            if time.monotonic() - empezo > PLAZO:
                return

    for suyas in por_sitio.values():
        threading.Thread(target=pedir, args=(suyas,), daemon=True).start()
    for _ in range(sum(map(len, por_sitio.values()))):
        try:
            pagina, titulo, texto, error = llegan.get(timeout=max(0.01, empezo + (BASTA if len(leidas) > 1 else PLAZO) - time.monotonic()))
        except queue.Empty:
            break
        if texto:
            pagina.titulo, pagina.texto = titulo or pagina.titulo, texto
            leidas.append(pagina)
            if catalogo:
                catalogo.guardar_leida(pagina.direccion, pagina.titulo, texto[:60_000])
        elif isinstance(error, internet.Despacio):
            falta = error.segundos
        elif catalogo and re.search(r"contestó 4(?:04|10)", str(error)):
            catalogo.quitar(pagina.direccion)
    if not leidas and falta:
        if not otra_vez or falta > PACIENCIA:
            raise internet.Despacio(falta)
        time.sleep(falta)
        return _leer(catalogo, paginas, horas, otra_vez=False)
    return leidas


# «Bombilla puede referirse a…»: no explica nada, solo lleva a otras.
_LLEVA_A_OTRAS = re.compile(r"\b(?:puede[n]? (?:referirse|hacer referencia)|hace referencia) a\b", re.IGNORECASE)
_RUIDO = re.compile(  # lo que rodea a las noticias
    r"(?:publicado por|creado:|actualizado:|foto:|suscr[ií]b\w+|te (?:puede|podr[ií]a) interesar|lea tambi[eé]n|m[aá]s noticias|comparte|s[ií]guenos|redacci[oó]n|log in|advertisement|newsletter)",
    re.IGNORECASE,
)


_SIGUE = re.compile(r"[-•(]|desde |hasta |y ", re.IGNORECASE)  # «• Total | 288 072 hab.» sigue a «Población (2022)»


def _de_a_uno(renglones):
    """«Alcalde; Vicealcaldesa | Aquiles Álvarez; Tatiana Coronel» son dos datos: así se sabe cuál es de cuál."""
    for renglon in renglones:
        nombre, _, valor = renglon.partition(" | ")
        nombres, valores = nombre.split("; "), valor.split("; ")
        yield from (f"{uno} | {otro}" for uno, otro in zip(nombres, valores)) if len(nombres) == len(valores) > 1 else (renglon,)


def _ficha(renglones):
    """Los datos del cuadro que abre un artículo, cada uno entero: «Lanzamiento: 19 de noviembre de 2026»."""
    datos = []
    for renglon in _de_a_uno(renglones):
        if datos and _SIGUE.match(renglon) and len(datos[-1]) < 200:
            datos[-1] += ("; " if " | " in datos[-1] or ": " in datos[-1] else ": ") + renglon.lstrip("-• ").replace(" | ", ": ")
        else:
            datos.append(renglon.replace(" | ", ": "))
    return [dato for dato in datos if ": " in dato]


def _con_sus_listas(renglones):
    """«Los síntomas incluyen:» y, en el mismo renglón, cuáles son."""
    juntos, en_lista = [], False
    for renglon in renglones:
        es_punto = renglon.startswith("- ")
        if es_punto and en_lista and len(juntos[-1]) + len(renglon) < 450:
            juntos[-1] += f"{' ' if juntos[-1].endswith(':') else '; '}{renglon[2:]}"
        else:
            juntos.append(renglon)
        en_lista = es_punto or renglon.endswith(":")
    return juntos


def _trozos(texto):
    """Párrafos de hasta unas 450 letras, cada uno con el título de su parte: [(título, trozo, si es de la ficha)]."""
    renglones = [renglon.strip() for renglon in re.split(r"\n+", texto) if renglon.strip()]
    largos = [i for i, renglon in enumerate(renglones[:80]) if len(renglon) > 120 and " | " not in renglon]
    # La ficha termina en el primer párrafo. A veces antes hay otro renglón largo, que describe la foto.
    hasta = next((i for i in largos[:3] if sum(" | " in renglon for renglon in renglones[:i]) > 2), 0)
    parte, trozos = "", [("", dato, True) for dato in _ficha([renglon for renglon in renglones[:hasta] if len(renglon) <= 120 or " | " in renglon])]
    renglones = renglones[hasta:]
    for renglon in _con_sus_listas(renglones):
        if renglon.startswith("#"):
            parte = renglon.strip("# ")
        elif len(renglon) > 600:
            junto = ""
            for frase in re.split(r"(?<=[.!?]) (?=[A-ZÁÉÍÓÚÑ¿¡\d«])", renglon):
                if junto and len(junto) + len(frase) > 450:
                    trozos.append((parte, junto, False))
                    junto = ""
                junto = f"{junto} {frase}".strip()
            trozos.append((parte, junto, False))
        elif not _RUIDO.match(renglon):
            trozos.append((parte, renglon, False))
    return trozos


def _lo_que_contesta(pregunta, pagina, rareza):
    """[(puntos, lugar, trozo, si contesta)]: cuánto dice de eso cada parte de la página."""
    titulo, buscadas = raices(pagina.titulo), [*pregunta.del_tema, *pregunta.otras]
    primero, puntuados = True, []
    for lugar, (parte, trozo, de_la_ficha) in enumerate(_trozos(pagina.texto)):
        dichas = raices(trozo)
        if len(trozo) < 12 or not dichas:
            continue
        propio, cerca = _cubre(rareza, buscadas, dichas), _cubre(rareza, buscadas, [*dichas, *titulo, *raices(parte)])
        puntos = propio + 0.6 * (cerca - propio)
        if de_la_ficha and not pregunta.dice & set(raices(trozo.partition(":")[0])):  # de ella solo importa el dato que preguntan
            puntos *= 0.4
        if len(trozo) < 60 and not de_la_ficha and not re.search(r"\d", trozo):  # el nombre de una foto o de un botón
            puntos *= 0.5
        dice = bool(pregunta.dice & set(raices(trozo.partition(":")[0]) if de_la_ficha else dichas))
        if pregunta.cargo:
            contesta = dice = bool(pregunta.contesta.search(trozo)) and (de_la_ficha or dice or bool(set(pregunta.del_tema) & set(dichas)))
        else:
            contesta = dice and bool(pregunta.contesta and pregunta.contesta.search(trozo))
        # Quién ocupa un cargo lo dice mejor la ficha: «Daniel Noboa: Desde el 23 de noviembre de 2023».
        puntos += 0.3 * dice + ((1.6 if pregunta.cargo else 0.7) if de_la_ficha else 0.4) * contesta
        if len(trozo) > 120 and not de_la_ficha and (primero or not parte):  # el primer párrafo dice qué es, y los que siguen, lo principal
            puntos, primero = puntos + (0.6 if pregunta.que_es and primero else 0.25 if primero else 0.15), False
        if parte and len(parte) < 80 and _cubre(rareza, pregunta.del_tema, raices(parte)) > _cubre(rareza, pregunta.del_tema, dichas):
            trozo = f"{parte}: {trozo}"  # «España se proclamó campeona» es del «Mundial 2026»
        puntuados.append((puntos, lugar, trozo, contesta))
    return puntuados


def _juntar(pregunta, leidas, rareza):
    """([(página, lo que dice)], si alguna contesta de verdad): lo mejor de todas, sin repetir y sin pasarse de lo que cabe."""
    todos = []
    for i, pagina in enumerate(leidas):
        if len(pagina.texto) < 3000 and _LLEVA_A_OTRAS.search(pagina.texto[:400]):
            continue
        vale = 0.7 + 0.3 * pagina.puntos + 0.15 * pregunta.de_ahora * _frescura(pagina.fecha)
        todos += [(puntos * vale, i, lugar, trozo, contesta) for puntos, lugar, trozo, contesta in _lo_que_contesta(pregunta, pagina, rareza)]
    todos.sort(key=lambda uno: -uno[0])
    if not todos or todos[0][0] < MINIMO:
        return [], False
    elegidos, libre, por_pagina, vistos = [], CABE_UN_DATO if pregunta.contesta else CABE, {}, []
    for puntos, i, lugar, trozo, _ in todos:
        if puntos < 0.45 * todos[0][0]:
            break
        dichas, corto = set(raices(trozo)), _recortar(trozo, 450)
        if len(corto) > libre or por_pagina.get(i, 0) + len(corto) > POR_PAGINA or any(len(dichas & otras) > 0.8 * len(dichas) for otras in vistos):
            continue
        elegidos.append((i, lugar, corto))
        vistos.append(dichas)
        por_pagina[i] = por_pagina.get(i, 0) + len(corto)
        libre -= len(corto)
    contestan = not pregunta.contesta or any(contesta for *_, contesta in todos[:6])
    paginas = dict.fromkeys(i for i, *_ in elegidos)  # en el orden de su mejor parte
    return [(leidas[i], "\n".join(trozo for cual, _, trozo in (elegidos if pregunta.contesta else sorted(elegidos)) if cual == i)) for i in paginas], contestan


def _recortar(texto, largo):
    if len(texto) <= largo:
        return texto
    corte = texto.rfind(". ", largo // 2, largo)
    return texto[: corte + 1 if corte > 0 else largo] + " […]"


# --- Lo que usa el agente


def respaldo(dato, pregunta, direcciones, a_la_letra=False):
    """El trozo de esas páginas que trae ese dato hablando de lo que se preguntó, o «». Si además de recordarlo está escrito, es cierto.

    `a_la_letra`: solo vale si lo dice con las palabras de la pregunta. «Python 3 se publicó en 2008» no prueba que se creara ese año.
    """
    pregunta = Pregunta(pregunta)
    pedidas, sobre = _letras_de(dato), {raiz[:6] for raiz in [*pregunta.otras, *(() if a_la_letra else pregunta.dice)]}
    if not pedidas or not (catalogo := _catalogo()):
        return ""
    try:
        for direccion in direcciones:
            titulo, texto = catalogo.leida(direccion, 24 * 14) or ("", "")
            for parte, trozo, _ in _trozos(texto):
                if pedidas & _letras_de(trozo) and len(pedidas & _letras_de(trozo)) >= 0.5 * len(pedidas):
                    dichas, tema = raices(trozo), set(pregunta.del_tema)
                    comparte = tema & {*dichas, *raices(f"{titulo} {parte}")}
                    # Del «río más largo de Ecuador», que nombre al Amazonas y a Ecuador no prueba nada: tiene que decir que es el más largo.
                    if comparte and (sobre & {raiz[:6] for raiz in dichas} if sobre else comparte == tema):
                        return trozo
    finally:
        catalogo.cerrar()
    return ""


def _letras_de(dato):
    """Lo que no puede cambiar de un dato: sus años o sus cifras y, si no trae, sus nombres."""
    return set(re.findall(r"\b\d{3,}\b", dato)) or set(re.findall(r"\d+", dato)) or {normalizar(nombre) for nombre in re.findall(r"\b[A-ZÁÉÍÓÚÑ]\w{3,}", dato)}


def _catalogo():
    """El índice, o None si no se puede abrir: entonces queda Wikipedia."""
    try:
        return Catalogo()
    except sqlite3.Error:
        return None


def olvidar():
    """Borra qué buscó y qué leyó, que también dice de qué hablaban. El índice de los sitios se queda."""
    with contextlib.suppress(sqlite3.Error):
        if catalogo := _catalogo():
            catalogo.olvidar()
            catalogo.cerrar()


def buscar(texto):
    """Lo que dicen las páginas que mejor contestan: su título, su dirección y las partes que vienen al caso."""
    if not (texto := " ".join(texto.split())[:300]):
        raise ValueError("falta decir qué hay que buscar")
    catalogo = _catalogo()
    try:
        if DE_NOTICIAS.fullmatch(normalizar(texto)) and (hallados := _noticias(catalogo, texto)):
            return "\n\n".join(f"{titulo}\n{direccion} ({cuando(fecha)})\n{resumen}".strip() for titulo, direccion, fecha, resumen in hallados)
        return _buscar(Pregunta(texto), catalogo)
    finally:
        if catalogo:
            catalogo.cerrar()


def _buscar(pregunta, catalogo):
    pregunta, paginas, rareza, fallo = _donde(pregunta, catalogo)
    horas, leidas = 1 if pregunta.de_ahora else 24 * 14, []
    leidas += _leer(catalogo, _elegir(paginas, pregunta, leidas), horas)
    hallado, contestan = _juntar(pregunta, leidas, rareza)
    if not contestan:  # otra vuelta: las que quedaban o, si ninguna página tiene todas las palabras, solo con el tema
        otras = _elegir(paginas, pregunta, leidas)
        try:
            if isinstance(fallo, internet.Despacio) and fallo.segundos <= PACIENCIA:
                time.sleep(fallo.segundos)
                otras, fallo = _elegir(_de_wikipedia(catalogo, pregunta, rareza, pregunta.con_todo())[0], pregunta, leidas), None
            elif not otras and not fallo and pregunta.otras:
                otras = _elegir(_de_wikipedia(catalogo, pregunta, rareza, pregunta.tema)[0], pregunta, leidas)
        except ValueError as error:
            fallo = error
        if otras:
            leidas += _leer(catalogo, otras, horas)
            hallado, _ = _juntar(pregunta, leidas, rareza)
    if not hallado:
        if fallo and not leidas:
            raise fallo
        return NADA.format(pregunta.tema)
    return "\n\n".join(
        f"{pagina.titulo or pagina.direccion}\n{pagina.direccion}{f' ({pagina.fecha[:10]})' if pagina.fecha and pregunta.de_ahora else ''}\n{dice}" for pagina, dice in hallado
    )


def _elegir(paginas, pregunta, leidas):
    """Cuáles leer ahora, sin las ya leídas: de Wikipedia, dos, que cuentan sus consultas; del resto, las que más se acercan."""
    ya = {pagina.direccion for pagina in leidas}
    paginas = sorted((pagina for pagina in paginas if pagina.direccion not in ya and pagina.puntos >= 0.5), key=lambda pagina: -pagina.puntos)
    if not paginas:
        return []
    suyas = [pagina for pagina in paginas if ".wikipedia.org/" in pagina.direccion][:2]
    suyas = [pagina for pagina in suyas if pagina.puntos >= 0.7 * suyas[0].puntos]
    demas = [pagina for pagina in paginas if ".wikipedia.org/" not in pagina.direccion and pagina.puntos >= 0.6 * paginas[0].puntos]
    if pregunta.de_ahora:  # lo de estos días lo cuentan antes los diarios
        return sorted([*suyas, *demas], key=lambda pagina: -pagina.puntos)[:A_LEER]
    return [*suyas, *demas[:2]]


def _donde(pregunta, catalogo):
    """(la pregunta, ya bien escrita; páginas; rareza de cada palabra; por qué falló Wikipedia, si falló)."""
    pedidos = pedir_titulares() if catalogo and pregunta.de_ahora else None
    rareza = _rareza(catalogo, pregunta)
    paginas, suyas, sugerencia, fallo = [], [], "", None
    try:
        suyas, sugerencia = _de_wikipedia(catalogo, pregunta, rareza, pregunta.con_todo())
        sugerencia = " ".join(sugerencia.split()[: len(pregunta.tema.split())])  # sin lo que se le sumó al tema
    except ValueError as error:
        fallo = error
    if pedidos:  # llegan mientras contesta Wikipedia
        anotar_titulares(catalogo, pedidos)
    paginas = _del_indice(catalogo, pregunta, rareza) if catalogo else []
    try:
        bien_escrita = _PROVINCIA.fullmatch(normalizar(pregunta.tema))  # y «capital de bolivar» no es «capital de Bolivia»
        if sugerencia and not bien_escrita and _se_llama(pregunta, rareza, [*paginas, *suyas]) < 0.9:  # «sql sever» es «sql server»
            corregida = Pregunta(pregunta.texto, sugerencia)
            corregida.otras = [raiz for raiz in corregida.otras if raiz not in pregunta.del_tema]
            otra_rareza = _rareza(catalogo, corregida)
            otras = _del_indice(catalogo, corregida, otra_rareza) if catalogo else []
            otras += _de_wikipedia(catalogo, corregida, otra_rareza, corregida.con_todo())[0]
            if _se_llama(corregida, otra_rareza, otras) >= 0.9:
                return corregida, otras, otra_rareza, None
    except ValueError as error:
        fallo = error
    return pregunta, paginas + suyas, rareza, fallo


def _se_llama(pregunta, rareza, paginas):
    """Si hay alguna página que se llame así, y no solo que lo nombre: de 0 a 1."""
    return max((_cubre(rareza, pregunta.del_tema, raices(f"{p.titulo} {palabras_de(p.direccion)}")) for p in paginas), default=0)


def _rareza(catalogo, pregunta):
    """Cuánto pesa cada palabra. En «síntomas del dengue» pesa «dengue»: la página del dengue también trae sus síntomas."""
    buscadas = [*pregunta.del_tema, *pregunta.otras]
    rareza = catalogo.rareza(buscadas) if catalogo else dict.fromkeys(buscadas, 1.0)
    if set(pregunta.del_tema) <= _ATRIBUTOS:
        return rareza
    return {raiz: peso * (0.35 if raiz in _ATRIBUTOS else 1) for raiz, peso in rareza.items()}


# --- Noticias

_DE_TODO = set(raices("noticia noticias titulares hoy ayer ultima ultimas hora dia recientes reciente actual actualidad importantes nuevo pasado pasando semana mundo ecuador pais nacional nacionales internacional internacionales"))
_DEL_MUNDO = re.compile(r"\b(?:mundo|mundial(?:es)?|internacional(?:es)?)\b")


def _noticias(catalogo, texto, cuantas=7):
    """Los titulares del momento: primero lo que cuentan varios diarios a la vez. [(título, dirección, fecha, resumen)]"""
    if not catalogo:
        return []
    anotar_titulares(catalogo, pedir_titulares())
    pide = DE_NOTICIAS.fullmatch(normalizar(texto))
    normal = pide["de"] or pide["donde"] or ""
    buscadas = [raiz for raiz in raices(normal) if raiz not in _DE_TODO]
    generales = "mundo" if _DEL_MUNDO.search(normal) else "noticias"
    sitios = [] if buscadas else [sitio for sitio, tema, *_ in rastreador.sitios() if tema == generales]
    desde = f"{datetime.now() - timedelta(days=4 if buscadas else 1):%Y-%m-%d %H:%M}"
    filas = [
        (titulo, direccion, sitio.removeprefix("www."), fecha, resumen, set(raices(titulo)))
        for direccion, titulo, resumen, fecha, sitio, _ in catalogo.buscar(buscadas, 400, desde, sitios) if titulo
    ]

    def parecidas(una, otra):
        return len(una[5] & otra[5]) >= max(3, 0.4 * min(len(una[5]), len(otra[5])))

    puntos = {fila[1]: (len({otra[2] for otra in filas if otra[2] != fila[2] and parecidas(fila, otra)}), fila[3]) for fila in filas}
    elegidas, por_sitio = [], {}
    for fila in sorted(filas, key=lambda fila: puntos[fila[1]], reverse=True):
        if por_sitio.get(fila[2], 0) < 3 and not any(parecidas(fila, otra) for otra in elegidas):
            elegidas.append(fila)
            por_sitio[fila[2]] = por_sitio.get(fila[2], 0) + 1
        if len(elegidas) == cuantas:
            break
    return [(titulo, direccion, fecha, resumen) for titulo, direccion, _, fecha, resumen, _ in elegidas]


def cuando(fecha):
    """«2026-12-27 16:46»: «hoy a las 16:46», «ayer» o «25 de diciembre»."""
    dia = date.fromisoformat(fecha[:10])
    hace = (date.today() - dia).days
    if hace <= 0:
        return f"hoy a las {fecha[11:16]}" if fecha[11:16] else "hoy"
    return "ayer" if hace == 1 else f"{dia.day} de {MESES[dia.month - 1]}"


# Cada página que devuelve `buscar`: su título, su dirección, quizá la fecha, y lo que dice.
_PARTE = re.compile(r"^(?P<titulo>.+)\n(?P<direccion>https://\S+)(?: \((?P<fecha>[^)\n]*)\))?(?:\n(?P<dice>(?:.+\n?)*))?", re.MULTILINE)


def partes(resultado):
    """[(título, dirección, fecha, lo que dice)] de lo que devolvió `buscar`."""
    return [(_sin_sitio(p["titulo"]), p["direccion"], p["fecha"] or "", (p["dice"] or "").strip()) for p in _PARTE.finditer(resultado)]


def _sin_sitio(titulo):
    """«Machala - Wikipedia, la enciclopedia libre» es «Machala»."""
    return re.sub(r"\s+[-|·–]\s+(?:Wikipedia.*|[^-|·–]{3,30})$", "", titulo) or titulo


def sitio(direccion):
    return re.sub(r"^(?:www|es|m)\.", "", urlsplit(direccion).hostname or "")


def noticias(texto):
    """[(título, dirección, fecha, resumen)] de lo que pidió, o una lista vacía si no pidió noticias o no hay."""
    if not DE_NOTICIAS.fullmatch(normalizar(texto)):
        return []
    catalogo = _catalogo()
    try:
        return _noticias(catalogo, texto)
    finally:
        if catalogo:
            catalogo.cerrar()
