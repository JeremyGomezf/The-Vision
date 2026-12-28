"""Convierte texto en voz, con las voces que ya trae Windows o con las que se grabaron en esta PC: sin internet y sin instalar nada."""
import base64
import contextlib
import io
import re
import subprocess
import sys
import threading
import unicodedata
import wave

from . import config, mi_voz, senal, voz_propia
from .formulas import ABAJO, ARRIBA

HERCIOS = 22050
FRASE_MINIMA = 12  # letras: con menos se espera a la siguiente, para que «1.» o «Sr.» no suenen sueltos

# Un solo PowerShell queda abierto y convierte cada línea que recibe: arrancarlo en cada frase tardaría segundos.
# El 16 de Speak significa «no es XML»: así el texto no puede dar órdenes al sintetizador.
GUION = r"""
$ErrorActionPreference = 'Stop'
$voces = @()
foreach ($raiz in 'Speech_OneCore', 'Speech') {
    $clase = New-Object -ComObject SAPI.SpObjectTokenCategory
    $clase.SetId("HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\$raiz\Voices", $false)
    foreach ($voz in $clase.EnumerateTokens()) {
        $idioma = [Convert]::ToInt32($voz.GetAttribute('Language').Split(';')[0], 16)
        if (($idioma -band 0x3FF) -eq 0x0A) { $voces += $voz }
    }
}
[Console]::Out.WriteLine(($voces | ForEach-Object { $_.GetDescription() }) -join '|')
$habla = New-Object -ComObject SAPI.SpVoice
while ($null -ne ($linea = [Console]::In.ReadLine())) {
    $cual, $velocidad, $texto = $linea.Split(' ')
    $habla.Voice = $voces[[int]$cual]
    $habla.Rate = [int]$velocidad
    $sonido = New-Object -ComObject SAPI.SpMemoryStream
    $sonido.Format.Type = 22
    $habla.AudioOutputStream = $sonido
    [void]$habla.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($texto)), 16)
    [Console]::Out.WriteLine([Convert]::ToBase64String($sonido.GetData()))
}
"""


class ErrorVoz(Exception):
    pass


class Voz:
    """Las voces grabadas o, si no hay ninguna, las de Windows en español. Se abren la primera vez que se usan, y otra vez si se cierran."""

    def __init__(self):
        self._propias = {}  # carpeta: (cuándo se armó, la voz, o None si quedó dañada)
        self._voces = {}  # nombre: su número en el guion
        self._proceso = None
        self._turno, self._cargando = threading.Lock(), threading.Lock()

    def preparar(self):
        """Los nombres de las voces. Si hay grabadas, solo esas. Si no, primero la de config.py: tarda unos segundos la primera vez."""
        if self._propia():
            self.cerrar()  # las de Windows ya no hacen falta
            return list(mi_voz.listas())
        with self._turno:
            self._abrir()
        return sorted(self._voces, key=lambda nombre: config.VOZ.casefold() not in nombre.casefold())

    def _propia(self, nombre=""):
        """La voz grabada con ese nombre o, si no está, la primera que sirva. None si no hay ninguna."""
        listas = mi_voz.listas()
        with self._cargando:
            return next(filter(None, map(self._abierta, sorted(listas.values(), key=lambda lugar: lugar != listas.get(nombre)))), None)

    def _abierta(self, lugar):
        try:
            cuando = (lugar / "voz.json").stat().st_mtime_ns
        except OSError:
            return None
        if self._propias.get(lugar, (0, None))[0] != cuando:  # la armó de nuevo, con más frases
            self._propias[lugar] = cuando, None
            with contextlib.suppress(OSError, ValueError, KeyError, IndexError):
                self._propias[lugar] = cuando, voz_propia.abrir(lugar)
        return self._propias[lugar][1]

    def _abrir(self):
        if self._proceso and self._proceso.poll() is None:
            return
        self._soltar()
        if sys.platform != "win32":
            raise ErrorVoz("La voz incluida solo funciona en Windows.")
        try:
            self._proceso = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", GUION],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="ascii", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as error:
            raise ErrorVoz(f"No pude abrir la voz de Windows ({error})") from error
        self._voces = {}
        for numero, descripcion in enumerate(filter(None, self._leer().split("|"))):
            nombre = descripcion.split(" - ")[0].removeprefix("Microsoft ").removesuffix(" Desktop")
            self._voces.setdefault(nombre, numero)  # algunas vienen dos veces: primero la más nueva
        if not self._voces:
            self._soltar()
            raise ErrorVoz("Windows no tiene una voz en español. Se agrega en Configuración > Hora e idioma > Voz.")

    def _leer(self):
        if not (linea := self._proceso.stdout.readline()):
            self._soltar()
            raise ErrorVoz("La voz de Windows se cerró.")
        return linea.strip()

    def sintetizar(self, texto, voz="", velocidad=0):
        """Devuelve el audio en formato WAV. La velocidad va de -10 a 10."""
        if propia := self._propia(voz):
            if self._proceso:  # la acaba de grabar
                self.cerrar()
            return senal.escribir(propia.decir(texto, max(-10, min(10, int(velocidad)))))
        nombres = self.preparar()
        numero = self._voces[voz if voz in nombres else nombres[0]]
        with self._turno:
            self._abrir()
            try:
                pedido = base64.b64encode(texto.encode()).decode()
                self._proceso.stdin.write(f"{numero} {max(-10, min(10, int(velocidad)))} {pedido}\n")
                self._proceso.stdin.flush()
            except OSError as error:
                self._soltar()
                raise ErrorVoz("La voz de Windows se cerró.") from error
            muestras = base64.b64decode(self._leer())
        archivo = io.BytesIO()
        with wave.open(archivo, "wb") as salida:
            salida.setnchannels(1)
            salida.setsampwidth(2)
            salida.setframerate(HERCIOS)
            salida.writeframes(muestras)
        return archivo.getvalue()

    def _soltar(self):
        proceso, self._proceso = self._proceso, None
        if proceso:
            proceso.kill()
            proceso.wait()
            for canal in proceso.stdin, proceso.stdout:
                try:
                    canal.close()
                except OSError:
                    pass  # quedaba algo por enviar a un proceso que ya no está

    def cerrar(self):
        with self._turno:
            self._soltar()


# --- De texto escrito a texto hablado

CODIGO = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
ENLACE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
DIRECCION = re.compile(r"https?://\S+|www\.\S+")
CITA = re.compile(r"\s*\([^()]*\.(?:pdf|docx|xls[xm]|pptx|txt|md|csv)\b[^()]*\)", re.IGNORECASE)  # «(redes.pdf, página 3)»
POR = re.compile(r"(?<=[\w)]) \* (?=[\w(])")
MARCAS_AL_INICIO = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+•]\s+)", re.MULTILINE)
LINEA_SIN_PALABRAS = re.compile(r"^[\s|:*_=-]*$|^\s*\|.*\|\s*$", re.MULTILINE)  # separadores y tablas
ENFASIS = re.compile(r"\*{1,3}|(?<!\w)_{1,2}|_{1,2}(?!\w)|~~|`")
NOMBRE_DE_ARCHIVO = re.compile(r"(?<=\w)_(?=\w)")  # «juego_serpiente.py», sin decir «guion bajo»
# La voz de Windows se salta casi todos estos signos: «2π» sonaba «dos», y «H₂O», «hache o».
SIGNOS = {
    "×": " por ", "·": " por ", "÷": " entre ", " / ": " entre ", "−": " menos ", "±": " más menos ", "√": " raíz de ",
    "∛": " raíz cúbica de ", "≈": " aproximadamente ", "≠": " distinto de ", "≤": " menor o igual que ",
    "≥": " mayor o igual que ", "→": ", ", "⇒": ", entonces ", "∞": " infinito ", "∑": " suma de ", "Σ": " suma de ",
    "∫": " integral de ", "∈": " en ", "½": " un medio ", "⅓": " un tercio ", "⅔": " dos tercios ", "¼": " un cuarto ",
    "¾": " tres cuartos ", "\u0304": " promedio ", "&": " y ",
}
ELEVADO = re.compile(f"[{''.join(map(chr, ARRIBA.values()))}]+")
DE_ARRIBA, DE_ABAJO = ({signo: letra for letra, signo in tabla.items()} for tabla in (ARRIBA, ABAJO))
SUBINDICE = re.compile(f"[{''.join(chr(signo) for letra, signo in ABAJO.items() if chr(letra).isalpha())}]+")
MAS = re.compile(r"(?<=[\w)]) ?\+ ?(?=[\w(])")  # «a + b», pero no «C++»
MENOS = re.compile(r"(?<=\d) - (?=\d)")  # «10-15», sin espacios, es «10 a 15»
ABSOLUTO = re.compile(r"\|(?!\s)([^|\n]{1,20})(?<!\s)\|")
EXPONENTES = {"2": " al cuadrado ", "3": " al cubo "}
UNIDAD = re.compile(r"(?<=\d) ?(k|c|m)?m(²|³|/s²?)(?!\w)")
FUNCION = re.compile(r"\b([fghP])('?)\((\w)(?:\|(\w))?\)")  # f(x), f'(x), P(A|B)
GRIEGA = re.compile(r"[α-ωΑ-Ω]")


def _unidad(m):
    metros = {"k": "kilómetros", "c": "centímetros", "m": "milímetros"}.get(m[1], "metros")
    return f" {metros} " + {
        "²": "cuadrados", "³": "cúbicos", "/s": "por segundo", "/s²": "por segundo al cuadrado",
    }[m[2]]


def _funcion(m):
    return f"{m[1]}{' prima' * bool(m[2])} de {m[3]}" + f" dado {m[4]}" * bool(m[4])


def _elevado(m):
    exponente = m[0].translate(DE_ARRIBA)
    return EXPONENTES.get(exponente) or f" a la {exponente.replace('-', 'menos ')} "


def _griega(m):
    nombre = unicodedata.name(m[0]).split()[-1].lower()  # «GREEK SMALL LETTER PHI»
    return f" {nombre.replace('ph', 'f').replace('rh', 'r')} "


def _en_palabras(texto):
    """Las fórmulas, como las diría un profesor: «x²» es «x al cuadrado»."""
    texto = ABSOLUTO.sub(r" valor absoluto de \1", FUNCION.sub(_funcion, UNIDAD.sub(_unidad, texto)))
    texto = SUBINDICE.sub(lambda m: f" sub {m[0].translate(DE_ABAJO)}", MENOS.sub(" menos ", MAS.sub(" más ", texto)))
    for signo, palabra in SIGNOS.items():
        texto = texto.replace(signo, palabra)
    return GRIEGA.sub(_griega, ELEVADO.sub(_elevado, texto.translate(DE_ABAJO)))


def para_decir(texto):
    """Quita lo que se escribe pero no se dice: código, tablas, enlaces, citas, asteriscos y emojis."""
    texto = CITA.sub("", CODIGO.sub("\n", texto))
    texto = DIRECCION.sub("el enlace que ves en pantalla", ENLACE.sub(r"\1", texto))
    texto = MARCAS_AL_INICIO.sub("", LINEA_SIN_PALABRAS.sub("", texto))
    texto = _en_palabras(NOMBRE_DE_ARCHIVO.sub(" ", ENFASIS.sub("", POR.sub(" por ", texto))))
    texto = "".join(c for c in texto if c == "°" or unicodedata.category(c) not in ("So", "Sk", "Cs", "Co", "Cn", "Cf")
                    and not 0xFE00 <= ord(c) <= 0xFE0F)
    # Cada renglón es una idea: sin punto, la voz los leería de corrido.
    renglones = (" ".join(renglon.split()) for renglon in texto.splitlines())
    return " ".join(r if r[-1] in ".,;:!?…" else f"{r}." for r in renglones if re.search(r"\w", r))


class Frases:
    """Junta los pedazos de una respuesta y entrega frases completas, para hablar antes de que termine."""

    CORTE = re.compile(r"(?<=[.!?…:;])[\"»”)\]*]*\s+|\n")

    def __init__(self):
        self._pendiente = ""

    def agregar(self, pedazo):
        self._pendiente += pedazo
        listas, inicio = [], 0
        while corte := self._siguiente_corte(inicio):
            if frase := para_decir(self._pendiente[inicio:corte]):
                listas.append(frase)
            inicio = corte
        self._pendiente = self._pendiente[inicio:]
        return listas

    def _siguiente_corte(self, inicio):
        for corte in self.CORTE.finditer(self._pendiente, inicio):
            trozo = self._pendiente[inicio:corte.end()]
            if trozo.count("```") % 2:  # en medio de un bloque de código: se espera a que se cierre
                continue
            if sum(map(str.isalpha, trozo)) >= FRASE_MINIMA or "```" in trozo:
                return corte.end()
        return None

    def terminar(self):
        """Lo que quedó sin punto final."""
        resto, self._pendiente = para_decir(self._pendiente), ""
        return [resto] if resto else []
