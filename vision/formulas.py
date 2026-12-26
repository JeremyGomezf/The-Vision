"""Fórmulas que se leen. Los modelos las escriben en LaTeX aunque se les pida que no: aquí pasan a símbolos normales.

    $x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$   →   x = (−b ± √(b² − 4ac)) / (2a)
"""
import re

_PARES = """
times × cdot · ast · div ÷ pm ± mp ∓ approx ≈ simeq ≈ sim ~ neq ≠ ne ≠ leq ≤ le ≤ geq ≥ ge ≥ lt < gt > ll ≪ gg ≫ equiv ≡
propto ∝ to → rightarrow → longrightarrow → xrightarrow → mapsto → Rightarrow ⇒ implies ⇒ leftarrow ← iff ⇔ Leftrightarrow ⇔
leftrightarrow ↔ rightleftharpoons ⇌ infty ∞ sum Σ prod Π int ∫ oint ∮ partial ∂ nabla ∇ circ ° degree ° angle ∠ perp ⊥
in ∈ notin ∉ subset ⊂ subseteq ⊆ cup ∪ cap ∩ forall ∀ exists ∃ emptyset ∅ neg ¬ land ∧ lor ∨ ldots … cdots … dots … vdots ⋮
mid | vert | prime ′ hbar ℏ sin sen arcsin arcsen sinh senh lim lím max máx min mín
alpha α beta β gamma γ delta δ epsilon ε varepsilon ε zeta ζ eta η theta θ lambda λ mu μ nu ν xi ξ pi π rho ρ sigma σ tau τ
phi φ varphi φ chi χ psi ψ omega ω Gamma Γ Delta Δ Theta Θ Lambda Λ Xi Ξ Pi Π Sigma Σ Phi Φ Psi Ψ Omega Ω
""".split()
SIMBOLOS = dict(zip(_PARES[::2], _PARES[1::2])) | {"quad": " ", "qquad": " "} | dict.fromkeys(
    "left right big Big bigg Bigg bigl bigr displaystyle textstyle limits nolimits nonumber small large Large LARGE huge "
    "Huge".split(), ""
)
ARRIBA = str.maketrans("0123456789+-=()abcdefghijklmnoprstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ")
ABAJO = str.maketrans("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")
MEDIOS = {"1/2": "½", "1/3": "⅓", "2/3": "⅔", "1/4": "¼", "3/4": "¾"}
ENCIMA = {"bar": "\u0304", "overline": "\u0304", "hat": "\u0302"}
YA = str.maketrans("\ue000\ue001\ue002\ue003", "{}^_")  # signos que van de verdad: se apartan para no leerlos como órdenes

# Las órdenes que llevan algo entre llaves. Se resuelven de adentro hacia afuera: su grupo ya no tiene otras llaves.
_GRUPO, _GRUPO_O_LETRA = r"\s*\{([^{}]*)\}", r"\s*(?:\{([^{}]*)\}|([^\s{}\\]))"
_CON_GRUPO = r"[dtc]?frac|sqrt|bar|overline|hat|(?:text|math|operatorname|boxed|underline|vec|mbox)[a-z]*"
_ORDEN = re.compile(rf"\\(?!(?:{_CON_GRUPO})(?![a-zA-Z]))([a-zA-Z]+)\*?\s*")
_FRACCION = re.compile(rf"\\[dtc]?frac{_GRUPO_O_LETRA}{_GRUPO_O_LETRA}")
_RAIZ = re.compile(rf"\\sqrt\s*(?:\[([^\]]*)\])?{_GRUPO_O_LETRA}")
_ADORNO = re.compile(rf"\\({'|'.join(ENCIMA)}){_GRUPO_O_LETRA}")
_LETRA = re.compile(rf"\\(?:text|math|operatorname|boxed|underline|vec|mbox)[a-z]*{_GRUPO_O_LETRA}")
_ELEVADO, _BAJADO = re.compile(rf"\^{_GRUPO_O_LETRA}"), re.compile(rf"_{_GRUPO_O_LETRA}")

_FILAS = re.compile(r"\\begin\{([a-z]*matrix|cases|array)\}(?:\{[^{}]*\})?(.*?)\\end\{\1\}", re.DOTALL)
# Lo que se entiende sin paréntesis: 2, 3.5, x², Δt, P(B), masa. Los de adentro ya están resueltos.
_SIMPLE = re.compile(r"\d+(?:[.,]\d+)?|[Δd∂]?[^\W\d_][⁰-₎ᵃ-ᶻ²³¹ⁿ\u0302\u0304]*|[^\W\d_]{4,}|[^\W\d_]+\([^()]*\)")
_SUMA = re.compile(r"(?!^)[-+±∓=<>→≈]")
_RELACION = re.compile(r"[ \t]*([=≈≠≤≥<>×·÷→⇒⇔↔⇌∈∉∝≡])[ \t]*")
_ENTRE_DOS = re.compile(r"(?<=[^\s(\[=≈≠≤≥<>×·÷→⇒±+−/,;:|])[ \t]*([+−±∓])[ \t]*(?=\S)")  # en «−b» no hay nada antes

# Código, que no se toca, las cuatro maneras de marcar una fórmula, «\$», que es dinero, y «mi\_archivo.txt».
_PARTES = re.compile(
    r"(```.*?(?:```|\Z)|`[^`\n]+`)|\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)|\$(?![\s).,;:])([^$\n`]{1,300}?)(?<![\s\\])\$(?![\dA-Z_])|\\[$_]",
    re.DOTALL,
)
_ES_FORMULA = re.compile(r"[\\^_=+*/<>|()]|^\S{1,12}$")  # «cuesta 5$, o 6$» no lo es
# Una que todavía no se cierra. «$25 de descuento» no lo es, ni la que nunca termina.
_ABIERTA = re.compile(
    r"(?:\$\$|\\[(\[])[\s\S]{0,1500}\Z|\$(?![\s).,;:]|\d[\d.,]*[^\s$]?\s+[^\W\d_]+\s)[^\n]{0,300}\Z|\\\Z|`+\Z"
)


def _junto(texto):
    texto = texto.strip()
    return texto if _SIMPLE.fullmatch(texto) else f"({texto})"


def _fraccion(m):
    arriba, abajo = (m[1] or m[2] or "").strip(), (m[3] or m[4] or "").strip()
    if _SUMA.search(re.sub(r"\([^()]*\)", "", arriba)):  # «m₁ m₂ / r²» se entiende igual sin paréntesis
        arriba = f"({arriba})"
    return MEDIOS.get(f"{arriba}/{abajo}") or f"{arriba} / {_junto(abajo)} "


def _raiz(m):
    indice = (m[1] or "2").strip()
    signo = {"2": "√", "3": "∛", "4": "∜"}.get(indice) or f"{indice.translate(ARRIBA)}√"
    return signo + _junto(m[2] or m[3] or "")


def _adorno(m):
    texto = m[2] or m[3] or ""
    return texto + ENCIMA[m[1]] * (len(texto) == 1)


def _elevar(m):
    texto = (m[1] or m[2] or "").strip()
    if texto in ("°", "′", "*"):
        return texto.replace("*", "∗")
    return texto.translate(ARRIBA) if all(ord(c) in ARRIBA for c in texto) else f"\ue002{_junto(texto)}"


def _bajar(m):
    texto = (m[1] or m[2] or "").strip()
    if all(ord(c) in ABAJO for c in texto):
        return texto.translate(ABAJO)
    if re.search(r"\W", texto):
        return f"({texto})"  # lím(x → 0)
    suelta = len(texto) == 1 and not re.search(r"[^\W\d_]{2}$", m.string[: m.start()])
    return texto if suelta else f"\ue003{texto}"  # Ec, pero log_b


def _filas(m):
    """Una matriz, [1, 2; 3, 4], o los casos de una función."""
    filas = [re.sub(r"\s*&\s*", " " if m[1] == "cases" else ", ", fila.strip()) for fila in m[2].split("\\\\")]
    return f"[{'; '.join(filter(None, filas))}]"


def _orden(m):
    simbolo, sigue = SIMBOLOS.get(m[1], m[1]), m.string[m.end() : m.end() + 1]
    separar = (len(simbolo) > 1 or simbolo in "ΣΠ∫") and sigue not in ("", "(", "^", "_", ")")  # «cos θ», pero «2π»
    return simbolo + " " * separar


def _simbolos(formula):
    """Una fórmula, ya sin sus marcas."""
    texto = re.sub(r"\\(?:begin|end)\s*\{[^{}]*\}(?:\{[^{}]*\})?", " ", _FILAS.sub(_filas, formula))
    texto = re.sub(r"\\\\(?:\[[^\]]*\])?", "\n", texto).replace("\\{", "\ue000").replace("\\}", "\ue001")
    texto = re.sub(r"\\[,;:! ]|(?<!\\)&", " ", texto)
    texto = _ORDEN.sub(_orden, re.sub(r"\\([%$#&])", r"\1", texto.replace("\\_", "\ue003")))
    antes = None
    while texto != antes:
        antes = texto
        texto = _ADORNO.sub(_adorno, _LETRA.sub(lambda m: m[1] or m[2] or "", texto))
        texto = _BAJADO.sub(_bajar, _ELEVADO.sub(_elevar, texto))
        texto = _FRACCION.sub(_fraccion, _RAIZ.sub(_raiz, texto))
    texto = re.sub(r"[\\{}]", "", texto).translate(YA).replace("-", "−").replace("*", "·")
    texto = _ENTRE_DOS.sub(r" \1 ", _RELACION.sub(r" \1 ", texto))
    texto = re.sub(r"[ \t]+([\],.;:)])", r"\1", re.sub(r"([\[(])[ \t]+", r"\1", texto))
    return "\n".join(" ".join(linea.split()) for linea in texto.split("\n") if linea.strip())


def _parte(m):
    if m[1]:
        return m[1]
    if m[5] is not None:
        return _simbolos(m[5]) if _ES_FORMULA.search(m[5]) else m[0]
    if m[4] is not None:
        return _simbolos(m[4])
    if m[0] == "\\$":
        return "$"
    if m[0] == "\\_":  # sobra, salvo en una ruta: C:\Users\_copias
        return m[0] if re.search(r"\b[A-Za-z]:(?:\\\S*)?\Z", m.string[: m.start()]) else "_"
    marca = "" if m.string[: m.start()].endswith("*") else "**"  # va sola en su renglón: es la importante
    return "\n".join(f"{marca}{linea}{marca}" for linea in _simbolos(m[2] or m[3]).split("\n"))


def en_simbolos(texto):
    """El mismo texto con sus fórmulas en símbolos normales. No toca el código."""
    return _PARTES.sub(_parte, texto) if "$" in texto or "\\" in texto else texto


class EnVivo:
    """Hace lo mismo con una respuesta que llega por pedazos: retiene cada fórmula hasta que está completa."""

    def __init__(self, al_token):
        self.al_token = al_token
        self._texto = ""  # los renglones que todavía pueden cambiar
        self._dicho = 0  # cuántas letras suyas ya se entregaron, contadas con las fórmulas en símbolos

    def __call__(self, pedazo):
        self._texto += pedazo
        listo = self._texto.rstrip("$")  # según lo que venga después, abre o cierra una fórmula, o es dinero
        tapado = _PARTES.sub(lambda m: " " * len(m[0]), listo)  # sin el código ni las fórmulas completas
        if abierta := _ABIERTA.search(tapado):
            listo = listo[: abierta.start()]
        self.al_token(self._nuevo(listo))  # aunque no haya nada que mostrar: así se puede detener mientras tanto
        if corte := tapado.rfind("\n", 0, len(listo)) + 1:  # se olvida lo terminado, o cada pedazo costaría más
            self._dicho -= len(en_simbolos(self._texto[:corte]))
            self._texto = self._texto[corte:]

    def terminar(self):
        if resto := self._nuevo(self._texto):
            self.al_token(resto)

    def _nuevo(self, texto):
        texto, desde = en_simbolos(texto), self._dicho
        self._dicho = max(desde, len(texto))
        return texto[desde:]
