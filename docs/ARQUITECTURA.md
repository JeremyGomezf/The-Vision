# Arquitectura

consola (`cli.py`) -> selector (`router.py`) -> agente (`agente.py`) -> modelo local (`ollama.py`)

| Archivo | Responsabilidad | Dueño |
| --- | --- | --- |
| cli.py, router.py, memoria.py | consola, elección de modelo, historial | Jeremy |
| ollama.py, rag.py | modelos y documentos | Adrian |
| ejecucion.py, texto.py | correr programas y avisar qué tocan; comparar textos y números | Donovan |
| agente.py, herramientas.py, programador.py, tests/ | acciones, equipo de modelos, pruebas | Donovan |
| evaluacion/ | 20 preguntas para comparar modelos; usa `agente.py` y `rag.py` tal como el programa | Donovan |

Actualiza este archivo en el mismo pull request que cambie la estructura.
