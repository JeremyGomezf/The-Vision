# The Vision

Asistente de IA en consola que corre en tu PC: sin claves, sin pagos y sin APIs de terceros.
Usa modelos abiertos a través de Ollama.

## Instalar

1. Instala [Ollama](https://ollama.com) y Python 3.10 o superior.
2. Descarga los modelos:

       ollama pull gemma4:e4b
       ollama pull gpt-oss:20b
       ollama pull embeddinggemma

3. En esta carpeta ejecuta:

       python -m vision

Si tu PC no puede con gpt-oss, usa Gemma para todo. En PowerShell:

    $env:VISION_CODIGO="gemma4:e4b"; python -m vision

## Uso

| Comando | Qué hace |
| --- | --- |
| texto normal | conversa; elige el modelo según la pregunta |
| `/indexar` | lee la carpeta `documentos` para responder sobre ella |
| `/agente <tarea>` | crea, lee y ejecuta archivos en `trabajo`, con tu permiso |
| `/programar <archivo.py> <pedido>` | un modelo planifica, otro programa y otro revisa |
| `/recordar <dato>` | nota permanente |
| `/olvidar` | borra historial y notas |

## Cuidado

`ejecutar_python` corre código escrito por un modelo con los permisos de tu usuario. La carpeta
`trabajo` limita qué archivos tocan las herramientas, pero **no encierra** al programa que se ejecuta.
Lee el archivo antes de responder `s`.

## Comparar modelos

    python -m evaluacion gemma4:e4b otro-modelo

Pasa 20 preguntas por cada modelo (sin nombres, usa los de `vision/config.py`) y guarda aciertos,
segundos y respuestas en `evaluacion/resultados/`. Necesita `embeddinggemma`. La nota busca palabras
clave, así que lee las respuestas antes de decidir.

## Pruebas

    python -m unittest discover -s tests -v
