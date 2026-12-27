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
PROPIO = "the-vision"  # el nuestro: `motor.hacer_propio` lo arma con el que conversa. Es el único nombre que se muestra
VOZ = os.environ.get("VISION_VOZ", "Raul")  # parte del nombre de una voz instalada; Sabina es la otra de México
CONTEXTO = int(os.environ.get("VISION_CONTEXTO", "8192"))  # tokens; súbelo si tu PC aguanta
MANTENER = os.environ.get("VISION_MANTENER", "30m")  # cuánto espera Ollama antes de soltar el modelo si no se usa
TURNOS_EN_MEMORIA = 12
MAX_PASOS_AGENTE = 12
# Con «libre» no pregunta por lo que se puede deshacer ni para entrar a internet. Se elige en `mi-pc.cmd`, en cada PC.
PERMISOS = os.environ.get("VISION_PERMISOS", "preguntar")
DOCUMENTOS = RAIZ / "documentos"  # lo que la IA puede leer como referencia
TRABAJO = RAIZ / "trabajo"  # única carpeta donde el agente toca archivos
BASE_DATOS = RAIZ / "vision.db"
IDENTIDAD = RAIZ / "identidad.md"  # quién es y cómo habla: se cambia ahí, no en el código
MI_IDENTIDAD = RAIZ / "mi-identidad.md"  # lo que quieras sumarle solo en esta PC; no se sube a Git
