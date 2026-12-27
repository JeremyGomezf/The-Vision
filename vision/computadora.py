"""Lo que The Vision hace en tu PC fuera de sus carpetas: abrir y cerrar cosas, mover el sonido y el brillo, bloquearla o
apagarla, y decir cómo está todo.

Solo abre lo que ya está en tu menú Inicio, tus carpetas personales o una página web. Nunca ejecuta una orden
escrita por el modelo. Por ahora es solo para Windows.
"""
import contextlib
import csv
import ctypes
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import webbrowser
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import quote_plus

from . import config
from .texto import DIAS, NUMEROS, fecha_larga, normalizar

# Como las llama la gente y como las llama Windows.
CARPETAS = {
    "descargas": "shell:Downloads", "documentos": "shell:Personal", "escritorio": "shell:Desktop",
    "imagenes": "shell:My Pictures", "musica": "shell:My Music", "videos": "shell:My Video",
    "trabajo": str(config.TRABAJO),
}
APODOS = {
    "vs code": "visual studio code", "vscode": "visual studio code", "cmd": "simbolo del sistema",
    "google chrome": "chrome", "whatsapp web": "whatsapp", "wasap": "whatsapp", "guasap": "whatsapp",
    "navegador": "www.google.com", "internet": "www.google.com",
}
# Si no están instalados, se abren en el navegador.
PAGINAS = {
    "facebook": "www.facebook.com", "gmail": "mail.google.com", "google": "www.google.com",
    "instagram": "www.instagram.com", "netflix": "www.netflix.com", "spotify": "open.spotify.com",
    "tiktok": "www.tiktok.com", "whatsapp": "web.whatsapp.com", "youtube": "www.youtube.com",
}
SOBRA = re.compile(r"^(?:(?:el|la|los|las|mi|mis|un|una|programa|aplicacion|app|juego|carpeta|pagina|de|del) )+")
# Sin «https://» solo cuentan las terminaciones conocidas: «tarea.py» es un archivo, no una página.
PAGINA = re.compile(
    r"https?://((?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?)"
    r"|((?:[a-z0-9-]+\.)+(?:com|org|net|edu|gob|gov|info|io|dev|app|tv|ai|ec|es|mx|ar|co|pe|cl)(?:/\S*)?)",
    re.IGNORECASE,
)
# Con doble clic se leen. Todo lo demás, como un .py o un .html, podría ejecutar algo.
SE_LEEN = {".txt", ".md", ".csv", ".docx", ".xlsx", ".pptx", ".pdf"}
# Las mismas teclas de sonido que traen muchos teclados, y qué se cuenta de cada una. Tiene que decir justo lo que pasó:
# con un «Listo.» a secas, el modelo decía que había puesto la canción que le pidieron, o que bajó el brillo.
TECLAS = {
    "subir": (0xAF, "Subí el volumen."),
    "bajar": (0xAE, "Bajé el volumen."),
    "silenciar": (0xAD, "Pulsé la tecla de silencio."),
    "pausar": (0xB3, "Pulsé pausa."),
    "seguir": (0xB3, "Pulsé reproducir."),
    "siguiente": (0xB0, "Pasé a la siguiente canción."),
    "anterior": (0xB1, "Volví a la canción anterior."),
}
NIVELES = {"maximo": "100", "tope": "100", "la mitad": "50", "minimo": "10"}  # «el brillo al máximo»
BRILLO_MINIMO = 10  # con menos, algunas pantallas quedan negras


def _powershell(orden):
    """Solo para órdenes escritas en este archivo, nunca por la persona ni por el modelo."""
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         f"$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.Encoding]::UTF8; {orden}"],
        capture_output=True, timeout=30, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
    ).stdout


# --- Abrir


@lru_cache
def _programas():
    """Nombre e identificador de lo que hay en el menú Inicio, sin los desinstaladores."""
    try:
        salida = _powershell("Get-StartApps | ConvertTo-Json -Compress")
        programas = {programa["Name"]: programa["AppID"] for programa in json.loads(salida)}
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ValueError(f"no pude leer el menú Inicio ({error})") from error
    return {n: i for n, i in programas.items() if not normalizar(n).startswith(("desinstalar", "uninstall"))}


def _registrado(nombre):
    """Dónde está un programa que no sale en el menú Inicio, como a veces Chrome: Windows también lo anota aquí."""
    import winreg  # solo existe en Windows

    for raiz in winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE:
        with contextlib.suppress(OSError):
            ruta = winreg.QueryValue(raiz, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{nombre}.exe")
            return ruta.strip('"')
    return None


def _parecidos(buscado, nombres):
    if buscado in nombres or len(buscado) < 3:
        return [buscado] if buscado in nombres else []
    palabra = re.compile(rf"\b{re.escape(buscado)}")
    return (
        [n for n in nombres if n.startswith(buscado)]
        or [n for n in nombres if palabra.search(n)]
        # «calculadra» es Calculadora, pero «documento» no es Documentation, el manual de VLC.
        or difflib.get_close_matches(buscado, nombres, n=1, cutoff=0.85)
    )


def encontrar(nombre):
    """Convierte lo que pidió la persona en (nombre claro, qué se abre). No abre nada."""
    buscado = SOBRA.sub("", normalizar(nombre)).strip(" .")
    buscado = APODOS.get(buscado, buscado)
    if pagina := PAGINA.fullmatch(nombre.strip()) or PAGINA.fullmatch(buscado):
        direccion = f"https://{pagina[1] or pagina[2]}"
        return direccion, direccion
    if buscado in CARPETAS:
        return f"la carpeta {buscado}", CARPETAS[buscado]
    programas = {normalizar(n): n for n in _programas()}
    if parecidos := _parecidos(buscado, programas):
        elegido = programas[min(parecidos, key=len)]  # «word» es Word, no WordPad
        return elegido, f"shell:AppsFolder\\{_programas()[elegido]}"
    if re.fullmatch(r"[a-z0-9 ]+", buscado) and (ruta := _registrado(buscado)):
        return buscado.capitalize(), ruta
    if buscado in PAGINAS:
        return f"https://{PAGINAS[buscado]}", f"https://{PAGINAS[buscado]}"
    raise ValueError(f"no encuentro «{nombre}» en el menú Inicio; si es una página web, hace falta su dirección")


def abrir(nombre):
    claro, direccion = encontrar(nombre)
    if direccion.startswith("https://"):
        webbrowser.open(direccion)
    else:
        subprocess.Popen(["explorer.exe", direccion])
    return f"Abriendo {claro.removeprefix('https://').removeprefix('www.')}."


def abrir_reloj():
    """Prometía avisar más tarde, y solo sabe contestar. El reloj de Windows avisa aunque The Vision esté cerrada."""
    subprocess.Popen(["explorer.exe", "ms-clock:"])
    return "Yo solo contesto cuando me hablas, no puedo avisarte después. Te abrí el Reloj de Windows para que lo pongas ahí."


def capturar():
    """El recorte de Windows. The Vision no mira la pantalla por su cuenta: la persona elige qué parte y se la pega."""
    subprocess.Popen(["explorer.exe", "ms-screenclip:"])
    return "Elige qué parte de la pantalla quieres. Después pégala aquí con Ctrl+V y la miramos."


def buscar_en_internet(texto):
    webbrowser.open(f"https://www.google.com/search?q={quote_plus(texto)}")
    return "Te abrí la búsqueda en Google. Yo no la veo, pero si me pegas la dirección de una página y me pides que la lea, te la resumo."


def buscar_en_youtube(texto):
    webbrowser.open(f"https://www.youtube.com/results?search_query={quote_plus(texto)}")
    return "Te la busqué en YouTube: elige cuál."


def boton_para(ruta):
    """Lo que la ventana puede ofrecer con un archivo que acaba de guardar."""
    if sys.platform != "win32":
        return None
    return "Abrir" if ruta.suffix.lower() in SE_LEEN else "Ver en su carpeta"


def mostrar(ruta):
    """Abre un documento con su programa. Si no es para leer, solo lo enseña en su carpeta."""
    if not ruta.is_file():
        raise ValueError(f"{ruta.name} ya no está ahí")
    if ruta.suffix.lower() in SE_LEEN:
        os.startfile(ruta)
    else:
        subprocess.Popen(f'explorer.exe /select,"{ruta}"')


# --- Ventanas

PEDIR_CIERRE = 0x0010  # WM_CLOSE: lo mismo que pulsar la X, así cada programa pregunta si quieres guardar
TECLA_SIN_USO = 0xE8
VENTANA = {"cerrar": "", "minimizar": "Minimicé {}.", "traer": "Traje {} al frente."}


def _ventanas():
    """(identificador, título, programa) de las que salen en la barra de tareas."""
    from ctypes import wintypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    abiertas = []

    def programa(ventana):
        quien, ruta, largo = wintypes.DWORD(), ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        user32.GetWindowThreadProcessId(ventana, ctypes.byref(quien))
        if not (proceso := wintypes.HANDLE(kernel32.OpenProcess(0x1000, False, quien))):  # 0x1000: solo ver cuál es
            return ""
        kernel32.QueryFullProcessImageNameW(proceso, 0, ruta, ctypes.byref(largo))
        kernel32.CloseHandle(proceso)
        return ruta.value.rpartition("\\")[2].rpartition(".")[0]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def ver(numero, _):
        ventana, titulo, oculta = wintypes.HWND(numero), ctypes.create_unicode_buffer(512), wintypes.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(ventana, 14, ctypes.byref(oculta), 4)  # las suspendidas dicen ser visibles
        de_otra = user32.GetWindow(ventana, 4) or user32.GetWindowLongW(ventana, -20) & 0x80
        # Cerrar el escritorio, que también es una ventana, abre el menú de apagar.
        if user32.IsWindowVisible(ventana) and not oculta.value and not de_otra and numero != user32.GetShellWindow():
            if user32.GetWindowTextW(ventana, titulo, 512):
                abiertas.append((numero, titulo.value, programa(ventana)))
        return True

    user32.EnumWindows(ver, 0)
    return abiertas


def _a_la_ventana(numero, accion):
    """Devuelve si Windows lo aceptó: a un programa abierto como administrador no se le puede pedir nada."""
    from ctypes import wintypes

    user32, ventana = ctypes.windll.user32, wintypes.HWND(numero)
    if accion == "cerrar":
        return bool(user32.PostMessageW(ventana, PEDIR_CIERRE, 0, 0))
    if accion == "minimizar":
        user32.ShowWindow(ventana, 6)
        return bool(user32.IsIconic(ventana))
    if user32.IsIconic(ventana):
        user32.ShowWindow(ventana, 9)
    # Sin una tecla de por medio, Windows no deja que un programa ponga otro delante. Esta no hace nada: con Alt quedaba
    # abierto el menú de la ventana, y después no obedecía al pedirle que se cerrara.
    _pulsar(TECLA_SIN_USO)
    return bool(user32.SetForegroundWindow(ventana))


def encontrar_ventana(nombre):
    """Convierte lo que dijo la persona en (nombre claro, sus ventanas). Mira el programa, no lo que tenga abierto dentro."""
    buscado = SOBRA.sub("", normalizar(nombre)).strip(" .")
    buscado = APODOS.get(buscado, buscado)
    suyas = defaultdict(dict)
    for numero, titulo, programa in _ventanas():
        if titulo.rpartition(" · ")[2] == "Vision":  # la suya la abre un navegador: «cierra Edge» la cerraba también
            continue
        # «Carta - Word», «Notas: Bloc de notas». Spotify pone ahí la canción: por eso cuenta también el nombre del programa.
        final = re.split(r" [-–—] |: ", titulo.replace("\u200b", ""))[-1]
        for suyo in final, programa:
            suyas[normalizar(suyo)][numero] = suyo
    if not (parecidos := _parecidos(buscado, [suyo for suyo in suyas if suyo])):
        raise ValueError(f"no veo ninguna ventana de «{nombre}»")
    elegidas = suyas[min(parecidos, key=len)]
    return next(iter(elegidas.values())), list(elegidas)


def ventana(accion, nombre):
    accion = normalizar(accion)
    if accion not in VENTANA:
        raise ValueError(f"no conozco «{accion}»; puede ser {', '.join(VENTANA)}")
    claro, numeros = encontrar_ventana(nombre)
    if accion == "traer":
        numeros = numeros[:1]
    if not all([_a_la_ventana(numero, accion) for numero in numeros]):
        raise ValueError(f"Windows no me dejó {accion} {claro}")
    if accion != "cerrar":
        return VENTANA[accion].format(claro)
    cuantas = f" con sus {len(numeros)} ventanas" if len(numeros) > 1 else ""
    return f"Le pedí a {claro} que se cierre{cuantas}. Si sigue ahí, mira su ventana: puede tener algo sin guardar."


# --- Bloquear y apagar

ENERGIA = {
    "suspender": "Suspendo la PC en unos segundos.",
    "reiniciar": "Reinicio la PC en unos segundos. Si algún programa tiene algo sin guardar, Windows te va a preguntar.",
    "apagar": "Apago la PC en unos segundos. Si algún programa tiene algo sin guardar, Windows te va a preguntar.",
}
DESPEDIDA = 4  # segundos, para que alcance a decirlo


def _bloquear():
    return ctypes.windll.user32.LockWorkStation()


def bloquear():
    if not _bloquear():
        raise ValueError("Windows no me dejó bloquear la PC")
    return "Bloqueé la PC."


def energia(accion):
    """Solo se llama después de un clic de la persona. No es una herramienta del modelo: ni siquiera puede pedirlo."""
    if accion not in ENERGIA:
        raise ValueError(f"no conozco «{accion}»; puede ser {', '.join(ENERGIA)}")

    def hacer():
        if accion == "suspender":
            ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
        else:  # con un tiempo mayor que 0, Windows cierra todo a la fuerza y se pierde lo que no guardaste
            subprocess.Popen(["shutdown.exe", "/s" if accion == "apagar" else "/r", "/t", "0"])

    threading.Timer(DESPEDIDA, hacer).start()
    return ENERGIA[accion]


# --- Sonido y brillo


def _pulsar(tecla, veces=1):
    for _ in range(veces):
        ctypes.windll.user32.keybd_event(tecla, 0, 0, 0)
        ctypes.windll.user32.keybd_event(tecla, 0, 2, 0)  # 2: soltarla


def mostrar_escritorio():
    teclas = 0x5B, 0x44  # Windows + D
    for tecla, soltar in *((t, 0) for t in teclas), *((t, 2) for t in reversed(teclas)):
        ctypes.windll.user32.keybd_event(tecla, 0, soltar, 0)
    return "Minimicé las ventanas. Con Windows + D vuelven."


def sonido(accion):
    accion = normalizar(accion).strip(" %.")
    accion = NIVELES.get(accion, accion)
    if accion.isdecimal() and int(accion) <= 100:  # cada pulsación mueve dos puntos: se baja del todo y se sube
        _pulsar(TECLAS["bajar"][0], 50)
        _pulsar(TECLAS["subir"][0], int(accion) // 2)
        return f"Volumen al {accion} %."
    if accion not in TECLAS:
        raise ValueError(f"no conozco «{accion}»; puede ser un número de 0 a 100, {', '.join(TECLAS)}")
    tecla, hecho = TECLAS[accion]
    _pulsar(tecla, 5 if accion in ("subir", "bajar") else 1)
    return hecho


def poner_musica():
    return f"{sonido('seguir')} Si no suena nada, dime cuál quieres, como «pon música de Karol G», y te la busco."


def brillo(cuanto):
    """El de la pantalla de una laptop. Una pantalla externa no deja cambiarlo desde Windows."""
    cuanto = normalizar(cuanto).strip(" %.")
    cuanto = NIVELES.get(cuanto, cuanto)
    if not (cuanto.isdecimal() and int(cuanto) <= 100 or cuanto in ("subir", "bajar")):
        raise ValueError(f"no conozco «{cuanto}»; puede ser un número de 0 a 100, subir o bajar")
    nuevo = {"subir": "$actual + 20", "bajar": "$actual - 20"}.get(cuanto, cuanto)
    try:
        quedo = _powershell(
            "$actual = @(Get-CimInstance -Namespace root/WMI WmiMonitorBrightness)[0].CurrentBrightness; "
            f"$nuevo = [Math]::Min(100, [Math]::Max({BRILLO_MINIMO}, {nuevo})); "
            "Get-CimInstance -Namespace root/WMI WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName "
            "WmiSetBrightness -Arguments @{Timeout = 1; Brightness = $nuevo} | Out-Null; $nuevo"
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("esta pantalla no deja cambiar el brillo desde Windows") from error
    return f"Brillo al {quedo.decode().strip()} %."


# --- Cómo está todo


def despierta(si):
    """Con True, la PC no se suspende sola hasta que este mismo hilo llame con False. La pantalla sí se puede apagar."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if si else 0x80000000)


def hora(ahora=None):
    ahora = ahora or datetime.now()
    momento = next(m for h, m in ((6, "madrugada"), (12, "mañana"), (19, "tarde"), (24, "noche")) if ahora.hour < h)
    numero = ahora.hour % 12 or 12
    return f"{'Es la' if numero == 1 else 'Son las'} {numero}:{ahora:%M} de la {momento}."


_CUANTOS = rf"(?:\d{{1,3}}|{'|'.join(NUMEROS)})"
# «3 horas y media», «hora y cuarto», «dos horas y 20 minutos», «media hora», «90 minutos»
_RATO = rf"(?:{_CUANTOS} )?(?:horas?|minutos?|media hora|cuarto de hora)(?: y (?:media|cuarto|{_CUANTOS}(?: minutos?)?))?"
MINUTOS = {"hora": 60, "minuto": 1, "media": 30, "cuarto": 15}


def hora_dentro_de(rato):
    """El modelo acertaba, pero disculpándose: «parece que mi calculadora se confundió»."""
    rato = re.sub(r"(media|cuarto)(?: de)? hora", r"\1", normalizar(rato))
    rato = re.sub(rf"( y {_CUANTOS})$", r"\1 minutos", rato)
    partes = re.findall(rf"(?:\b({_CUANTOS}) )?({'|'.join(MINUTOS)})", rato)
    sera = datetime.now() + timedelta(minutes=sum(int(NUMEROS.get(cuantos, cuantos or 1)) * MINUTOS[que] for cuantos, que in partes))
    otro_dia = f" del {DIAS[sera.weekday()]} {sera.day}" if sera.date() != date.today() else ""
    return f"{hora(sera)[:-1].replace('Son', 'Serán').replace('Es', 'Será')}{otro_dia}."


def _diferencia(zona):
    """Lo que se le suma a la hora universal en esa zona, con el horario de verano. Lo sabe una biblioteca de Windows."""
    icu, fallo, conocida = ctypes.WinDLL("icu"), ctypes.c_int(), ctypes.c_byte()
    icu.ucal_getCanonicalTimeZoneID(
        zona, -1, ctypes.create_unicode_buffer(128), 128, ctypes.byref(conocida), ctypes.byref(fallo))
    if fallo.value > 0 or not conocida.value:
        raise ValueError(f"no conozco la zona «{zona}»; escríbela así: Europe/Madrid")
    icu.ucal_open.restype = ctypes.c_void_p
    calendario = ctypes.c_void_p(icu.ucal_open(zona, -1, b"es", 0, ctypes.byref(fallo)))
    milisegundos = sum(icu.ucal_get(calendario, campo, ctypes.byref(fallo)) for campo in (15, 16))  # la zona y el verano
    icu.ucal_close(calendario)
    return timedelta(milliseconds=milisegundos)


def hora_en(zona):
    """El modelo sabe en qué zona está cada ciudad, pero calculaba mal la hora."""
    ahora = datetime.now(timezone(_diferencia(zona.strip())))
    return f"Allá {hora(ahora)[0].lower()}{hora(ahora)[1:-1]} del {DIAS[ahora.weekday()]} {ahora.day}."


class _Bateria(ctypes.Structure):
    _fields_ = [("enchufada", ctypes.c_ubyte), ("estado", ctypes.c_ubyte), ("porcentaje", ctypes.c_ubyte),
                ("ahorro", ctypes.c_ubyte), ("segundos", ctypes.c_ulong), ("segundos_llena", ctypes.c_ulong)]


class _Memoria(ctypes.Structure):
    _fields_ = [("largo", ctypes.c_ulong), ("uso", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                ("libre", ctypes.c_ulonglong), ("otros", ctypes.c_ulonglong * 5)]


def _tarjeta():
    """Solo NVIDIA: es la que trae un programa para consultarla."""
    try:
        datos = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
        nombre, uso, usada, total, grados = datos.splitlines()[0].split(", ")
        ocupada = f"{int(usada) / 1024:.1f} de {int(total) / 1024:.1f} GB ocupados"
        return [f"tarjeta gráfica {nombre}: {uso} % de uso, {ocupada}, {grados} °C"]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return []


def _espacio(que, libre, total):
    """Lo dice con palabras si queda menos de la décima parte: el modelo llamaba «bastante» a 1 GB de 15."""
    poco = f", queda poco ({libre / total:.0%})" if libre < total / 10 else ""
    return f"{que}: {libre / 2**30:.1f} GB libres de {total / 2**30:.0f}{poco}"


def memoria():
    """(bytes libres, bytes en total), o None si no se sabe."""
    datos = _Memoria(largo=ctypes.sizeof(_Memoria))
    if sys.platform == "win32" and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(datos)):
        return datos.libre, datos.total
    return None


# Con los nombres de sus procesos no se entiende de quién son.
SON_DE = {
    **dict.fromkeys(("svchost", "dwm", "explorer", "Memory Compression", "System", "SearchHost"), "Windows"),
    **dict.fromkeys(("TiWorker", "TrustedInstaller"), "las actualizaciones de Windows"), "MsMpEng": "el antivirus de Windows",
    **dict.fromkeys(("llama-server", "ollama"), "yo mismo"), **dict.fromkeys(("msedge", "msedgewebview2"), "Edge"),
}


def que_ocupa(cuantos=5):
    """Los programas que más memoria usan ahora, sumando todos sus procesos: Chrome abre decenas."""
    try:
        lista = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh"], capture_output=True, timeout=20, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout.decode("ascii", "ignore")
    except (OSError, subprocess.SubprocessError):
        return "No pude ver qué programas usan más memoria."
    usan = Counter()
    for proceso in csv.reader(lista.splitlines()):
        if len(proceso) == 5:  # el nombre, y al final «123,456 K»
            nombre = proceso[0].removesuffix(".exe")
            usan[SON_DE.get(nombre, nombre)] += int(re.sub(r"\D", "", proceso[4]) or 0)
    mas = ", ".join(f"{nombre} {kb / 2**20:.1f} GB" for nombre, kb in usan.most_common(cuantos))
    return f"lo que más memoria usa: {mas}"


def _procesador(segundos=0.3):
    """Cuánto trabaja, comparando dos veces los contadores de Windows: lo que estuvo libre y todo lo que pasó."""
    def leer():
        contadores = [ctypes.c_ulonglong() for _ in range(3)]  # libre, del sistema (que incluye lo libre) y de los programas
        ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, contadores))
        return contadores[0].value, contadores[1].value + contadores[2].value

    antes = leer()
    time.sleep(segundos)
    libre, todo = (b - a for a, b in zip(antes, leer()))
    return [f"procesador: {1 - libre / todo:.0%} ocupado"] if todo else []


def estado_pc():
    datos, bateria = [hora()], _Bateria()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(bateria)) and bateria.porcentaje <= 100:
        datos.append(f"batería: {bateria.porcentaje} %, {'enchufada' if bateria.enchufada == 1 else 'sin enchufar'}")
    datos += _procesador()
    if hay := memoria():
        datos.append(_espacio("memoria", *hay))
    for letra in "CDEFGHIJ":
        try:
            uso = shutil.disk_usage(f"{letra}:\\")
        except OSError:
            continue  # no existe, o es un lector vacío
        datos.append(_espacio(f"disco {letra}", uso.free, uso.total))
    return "\n".join(datos + _tarjeta())


# --- Órdenes que no necesitan un modelo: se cumplen al momento, también si la tarjeta gráfica está ocupada

_POCO = r"(?: un poco| mas)*"
_AUDIO = rf"{_POCO}(?: el| al| la| a la)? (?:volumen|sonido|musica|cancion)"
_BRILLO = rf"{_POCO}(?: el| al)? brillo(?: (?:de|a) (?:la|mi) (?:pantalla|laptop|pc|computadora))?{_POCO}"
_PUEDES = r"(?:(?:me )?(?:puedes|podrias) )?"
_BUSCA = r"(?:busca|buscame|buscar|buscarme)"
_PON = r"(?:pon|ponme|poner|ponerme|reproduce|quiero (?:oir|escuchar))"
_CANCION = (
    r"(?:una |la |las )?(?:cancion(?:es)?|musica) (?!anterior|siguiente|otra vez|de nuevo|mas |(?:en|a) (?:la|el|mi|un)\b).+"
)
_NIVEL = rf"(?:al?|en) (\d{{1,3}}|{'|'.join(NIVELES)})(?: ?%| por ciento)?"
_WEB = r"en (?:internet|google|la web)"
# «Busca pan en la lista» es en sus archivos, y «busca eso y guárdamelo» son varias cosas: les toca al modelo.
_NO_ES_DE_LA_WEB = (
    r"(?!.*\b(?:mis?|tus?|notas?|listas?|archivos?|carpetas?|documentos?|pdf|word|excel|apuntes|tareas?|texto|palabras?|codigo|funcion"
    r"|errores|escritorio|descargas|wikipedia|youtube|dice|aqui|ahi|es[oae]|est[oe])\b|.*\S\.\w|.*https?:"
    r"|.* y (?:haz|crea|guarda|escribe|resume|explica|\w+(?:me|lo|la|los|las))\b)"
)
_CUANDO = (
    r"(?:en (?:\d+|un|una|media|dos|tres|cinco|diez|quince|veinte|treinta) (?:segundo|minuto|hora)s?"
    r"|a las? (?:\d+|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce))"
)
_EQUIPO = r"(?:la |mi |el |esta )?(?:pc|compu|computadora|computador|laptop|equipo|ordenador)"
_VENTANA_DE = r"(?:la ventana de |las ventanas de )?"
ORDENES = {
    rf"{_PUEDES}(?:{_BUSCA} {_WEB}|googlea|googlear) (.+)|{_PUEDES}{_BUSCA} (.+) {_WEB}": buscar_en_internet,
    rf"{_PUEDES}(?:{_BUSCA}|{_PON}) en youtube (.+)|{_PUEDES}(?:{_BUSCA}|{_PON}) (.+) en youtube": buscar_en_youtube,
    rf"{_PUEDES}{_BUSCA} {_NO_ES_DE_LA_WEB}(.{{3,120}})": buscar_en_internet,
    rf"{_PUEDES}{_PON}(?: algo de| un poco de| la)? musica": poner_musica,
    rf"{_PUEDES}{_PON} ({_CANCION})|{_PUEDES}ponme (algo de .+)"
    r"|reproduce (?!\w+ (?:archivo|video|audio|grabacion)\b|\S+\.\w+$)(.+)": buscar_en_youtube,
    rf"{_PUEDES}(?:pon|crea|programa|activa)(?:me|r|rme)? (?:una |un |el |la )?(?:alarma|temporizador|cronometro|despertador)\b.*"
    rf"|{_PUEDES}(?:avis|recuerd|record|despiert|despert)(?:ame|arme|ar)\b.*\b{_CUANDO}\b.*": abrir_reloj,
    rf"{_PUEDES}(?:toma|haz|saca|tomar|hacer|sacar)(?:me)? una (?:captura|foto)(?: de| a)? (?:la |mi )?pantalla|{_PUEDES}captura(?:r)? la pantalla":
        capturar,
    rf"{_PUEDES}minimiza(?:r)? (?:todo|(?:todas )?las ventanas)|(?:muestra|muestrame|ensename) el escritorio": mostrar_escritorio,
    rf"{_PUEDES}(?:abre|abreme|abrir|abrirme) (.+)": abrir,
    rf"{_PUEDES}(?:cierra|cierrame|cerrar|cerrarme) {_VENTANA_DE}(.+)": lambda nombre: ventana("cerrar", nombre),
    rf"{_PUEDES}(?:minimiza|minimizar) {_VENTANA_DE}(.+)": lambda nombre: ventana("minimizar", nombre),
    rf"{_PUEDES}(?:trae|traer|pon|poner|pasa|pasar) {_VENTANA_DE}(.+) (?:al frente|adelante)": lambda nombre: ventana("traer", nombre),
    rf"{_PUEDES}bloquea(?:r|me)? (?:{_EQUIPO}|la pantalla|la sesion)": bloquear,
    r"que horas? (?:es|son)|dime la hora": hora,
    rf"(?:a )?que horas? (?:sera|seran|va a ser|van a ser|es) (?:en|dentro de) ({_RATO})": hora_dentro_de,
    r"(?:hoy )?que (?:dia|fecha) (?:es|estamos|tenemos)(?: hoy)?|(?:a|en) que (?:dia |fecha )?estamos(?: hoy)?|dime la fecha":
        lambda: f"Hoy es {fecha_larga(date.today())}.",
    rf"(?:(?:pon|ponle|sube|baja|deja) )?(?:el )?volumen {_NIVEL}": sonido,
    rf"sube(?:le)?{_AUDIO}|subele{_POCO}|pon (?:la )?musica mas (?:alt[oa]|fuerte|duro)": lambda: sonido("subir"),
    rf"baja(?:le)?{_AUDIO}|bajale{_POCO}|pon (?:la )?musica mas (?:baj[oa]|bajito|suave)": lambda: sonido("bajar"),
    rf"silencia{_AUDIO}|quita(?: el)? (?:volumen|sonido)|silencio": lambda: sonido("silenciar"),
    rf"(?:pausa|deten|para|quita|apaga){_AUDIO}|pausa|pon pausa": lambda: sonido("pausar"),
    rf"(?:sigue|continua|reanuda)(?: con)?{_AUDIO}": lambda: sonido("seguir"),
    r"(?:pon |pasa a )?(?:la )?siguiente cancion|(?:pon )?otra cancion|(?:cambia(?: de)?|pasa|salta)(?: la| esta)? cancion":
        lambda: sonido("siguiente"),
    r"(?:pon |vuelve a )?(?:la )?cancion anterior": lambda: sonido("anterior"),
    rf"(?:(?:pon|ponle|sube|baja|deja) )?(?:el )?brillo(?: de la pantalla)? {_NIVEL}": brillo,
    rf"sube(?:le)?{_BRILLO}": lambda: brillo("subir"),
    rf"baja(?:le)?{_BRILLO}": lambda: brillo("bajar"),
}


PIDE_ENERGIA = {
    rf"{_PUEDES}(?:apaga|apagar|apagame) {_EQUIPO}": "apagar",
    rf"{_PUEDES}(?:reinicia|reiniciar|reiniciame) {_EQUIPO}": "reiniciar",
    rf"{_PUEDES}(?:(?:suspende|suspender|duerme) {_EQUIPO}|(?:pon|poner) {_EQUIPO} a dormir)": "suspender",
}


def _sin_adornos(texto):
    """Compuesto y con espacios simples mide lo mismo que normalizado: así se busca «este año», no «este ano»."""
    return " ".join(re.sub(r"[¿?¡!,;]|\.$|\bpor favor\b", " ", unicodedata.normalize("NFC", texto)).split())


def energia_pedida(texto):
    """Si pide apagar, reiniciar o suspender la PC, cuál; si no, None. Hay que pedirle permiso antes de hacerlo."""
    if sys.platform != "win32":
        return None
    dicho = normalizar(_sin_adornos(texto))
    return next((accion for patron, accion in PIDE_ENERGIA.items() if re.fullmatch(patron, dicho)), None)


def orden_directa(texto):
    """Cumple una orden sencilla y devuelve qué decir, o None si le toca al modelo.

    No pide permiso: lo que abre lo dijo la persona con esas palabras, no lo decidió un modelo.
    """
    if sys.platform != "win32":
        return None
    texto = _sin_adornos(texto)
    for patron, cumplir in ORDENES.items():
        if orden := re.fullmatch(patron, normalizar(texto)):
            datos = [texto[slice(*orden.span(i + 1))] for i, dato in enumerate(orden.groups()) if dato]
            try:
                return cumplir(*datos)
            except ValueError:
                return None  # «abre el archivo de notas» no es un programa: que lo resuelva el modelo
    return None
