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
| `/indexar` | lee lo nuevo de la carpeta `documentos` (texto, Word, Excel, PowerPoint y PDF) para responder sobre ella |
| `/agente <tarea>` | trabaja con los archivos de `trabajo`: lee, busca, calcula, crea, cambia, mueve, borra y ejecuta. Pide permiso para todo lo que cambia algo |
| `/programar <archivo.py> <pedido>` | un modelo planifica, otro programa y otro revisa; lo prueba con ejemplos que tú apruebas y corrige lo que falle. Si el archivo ya existe, lo modifica |
| `/recordar <dato>` | nota permanente |
| `/olvidar` | borra historial y notas |

Los documentos ya leídos se guardan en `vision.db`: la próxima vez solo se leen los que cambiaron. Los PDF se leen con el
lector que trae Windows, así que en otros sistemas solo entiende texto, Word, Excel y PowerPoint. Un PDF escaneado es una
foto y no tiene texto que leer.

En Windows, `/agente` también abre programas y páginas, maneja el sonido y el brillo y dice cómo está la PC. Crea documentos
de Word, hojas de Excel y presentaciones, y sabe qué día cae cada fecha.

**`identidad.md`** dice quién es y cómo habla. La primera parte, hasta la línea en blanco, va siempre: déjala corta,
porque con más que leer usa peor las herramientas. Lo demás lo recuerda cuando le preguntan por sí misma: escríbelo en
primera persona, como lo diría ella.

## Cuidado

`/agente` y `/programar` pueden correr código escrito por un modelo con los permisos de tu usuario. La carpeta
`trabajo` limita qué archivos tocan las herramientas, pero **no encierra** al programa que se ejecuta.

Antes de cada permiso ves el código, o qué cambia, y un aviso si parece delicado: por ejemplo, si borra
archivos o se conecta a internet. El aviso también mira los archivos de la carpeta que el programa importa, pero
es una ayuda, no una garantía: lee antes de responder `s`. Ctrl+C detiene el programa sin cerrar The Vision.

## Si el agente se equivoca

Antes de cambiar o borrar un archivo guarda una copia (las 20 últimas de cada uno) en `trabajo/.vision/respaldos`.
Para volver atrás: `/agente restaura notas.txt`. Lo que aprobaste y lo que negaste queda en
`trabajo/.vision/registro.jsonl`. Lo que cambie un programa mientras se ejecuta **no** tiene respaldo.

## Comparar modelos

    python -m evaluacion gemma4:e4b otro-modelo

Pasa 20 preguntas y 8 tareas del agente por cada modelo (sin nombres, usa los de `vision/config.py`) y guarda
aciertos, segundos y respuestas en `evaluacion/resultados/`. Necesita `embeddinggemma`. Las tareas se hacen en una
carpeta temporal y nunca ejecutan código. La nota de las preguntas busca palabras clave, así que lee las
respuestas antes de decidir.

## Pruebas

    python -m unittest discover -s tests -v
