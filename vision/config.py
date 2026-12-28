import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# Con «localhost», Windows prueba primero por IPv6 y pierde 2 segundos en cada llamada.
OLLAMA = os.environ.get("VISION_OLLAMA", "http://127.0.0.1:11434")
MODELOS = {
    "general": os.environ.get("VISION_GENERAL", "gemma4:e4b"),
    "codigo": os.environ.get("VISION_CODIGO", "gpt-oss:20b"),
    "revisor": os.environ.get("VISION_REVISOR", "gemma4:e4b"),
    "estudio": os.environ.get("VISION_ESTUDIO", "gemma4:e4b"),  # escribe tus guías: aquí conviene uno que piense
    "embeddings": os.environ.get("VISION_EMBED", "embeddinggemma"),
    "oido": os.environ.get("VISION_OIDO", "gemma4:e4b"),  # tiene que aceptar audio
}
PROPIO = "vision"  # el nuestro: `motor.hacer_propio` lo arma con el que conversa. Es el único nombre que se muestra
VOZ = os.environ.get("VISION_VOZ", "Raul")  # parte del nombre de una voz instalada; Sabina es la otra de México
CONTEXTO = int(os.environ.get("VISION_CONTEXTO", "8192"))  # tokens; súbelo si tu PC aguanta
# Con cuántos hilos piensa; 0, los que elija Ollama. En una laptop sin tarjeta gráfica, usarlos todos puede ser más rápido: mídelo.
HILOS = int(os.environ.get("VISION_HILOS", "0"))
CARGA = {"num_ctx": CONTEXTO, **({"num_thread": HILOS} if HILOS else {})}  # siempre los mismos: si cambian, Ollama lo carga otra vez
MANTENER = os.environ.get("VISION_MANTENER", "30m")  # cuánto espera Ollama antes de soltar el modelo si no se usa
TURNOS_EN_MEMORIA = 12
MAX_PASOS_AGENTE = 12
# Con «libre» no pregunta por lo que se puede deshacer ni para buscar en internet. Se elige en `mi-pc.cmd`, en cada PC.
PERMISOS = os.environ.get("VISION_PERMISOS", "preguntar")
INTERNET = os.environ.get("VISION_INTERNET", "si") != "no"  # con «no» contesta solo con lo que hay en la PC
# Wikipedia deja 10 consultas por minuto a un programa anónimo y 200 al que dice cómo escribirle a quien lo usa: un correo, una página o
# un usuario de Wikipedia. Es opcional, se elige en `mi-pc.cmd` y no se le manda a nadie más.
CONTACTO = os.environ.get("VISION_CONTACTO", "").strip()
DOCUMENTOS = RAIZ / "documentos"  # lo que la IA puede leer como referencia
TRABAJO = RAIZ / "trabajo"  # única carpeta donde el agente toca archivos
MI_VOZ = Path(os.environ.get("VISION_MI_VOZ", RAIZ / "mi-voz"))  # las grabaciones con que habla con tu voz; no se suben a Git
BASE_DATOS = RAIZ / "vision.db"
BUSCADOR = RAIZ / "buscador.db"  # el índice del buscador: se vuelve a hacer solo si lo borras
IDENTIDAD = RAIZ / "identidad.md"  # quién es y cómo habla: se cambia ahí, no en el código
MI_IDENTIDAD = RAIZ / "mi-identidad.md"  # lo que quieras sumarle solo en esta PC; no se sube a Git
