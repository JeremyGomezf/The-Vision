# Arquitectura

consola (`cli.py`) -> selector (`router.py`) -> agente (`agente.py`) -> modelo local (`ollama.py`)

documentos -> `lector.py` (texto por páginas) -> `rag.py` (trozos y vectores en `vision.db`) -> agente

| Archivo | Responsabilidad | Dueño |
| --- | --- | --- |
| cli.py, router.py, memoria.py | consola, elección de modelo, historial | Jeremy |
| ollama.py, rag.py | hablar con Ollama; índice de documentos y búsqueda | Adrian y Donovan |
| lector.py | sacar el texto de Word, Excel, PowerPoint y PDF | Donovan |
| oficina.py, word.py, excel.py, diapositivas.py | crear documentos de Word, hojas de Excel y presentaciones a partir de Markdown | Donovan |
| ejecucion.py, calculadora.py, texto.py | correr programas y avisar qué tocan; hacer cuentas; comparar textos | Donovan |
| agente.py, herramientas.py, programador.py, tests/ | acciones, equipo de modelos, pruebas | Donovan |
| evaluacion/ | preguntas y tareas para comparar modelos; usa `agente.py` y `rag.py` tal como el programa | Donovan |

## Seguridad

Un documento o un archivo puede traer texto escrito para manipular al modelo. Por eso la protección está en el
código y no depende de que el modelo obedezca:

- Los documentos viajan con la pregunta, entre etiquetas que cambian cada vez, y nunca con las reglas del sistema.
- `herramientas.resolver` es la única puerta a los archivos: nada sale de `trabajo`.
- Todo lo que cambia algo pasa por `herramientas.autorizar`, que muestra qué va a pasar y anota la respuesta.
- Un programa ejecutado **sí** puede salir de `trabajo`: lo único que lo frena es que leas el código antes de aprobar.

Actualiza este archivo en el mismo pull request que cambie la estructura.
