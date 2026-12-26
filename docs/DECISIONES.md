# Decisiones

Una línea por decisión: fecha, qué se decidió y por qué.

- 2026-12-22: todo local con Ollama, sin APIs, para no depender de servicios externos.
- 2026-12-22: primero consola, después app.
- 2026-12-23: los documentos van con la pregunta y no con las reglas del sistema, para que un archivo no pueda darle órdenes al modelo.
- 2026-12-23: un programa se da por bueno cuando cumple ejemplos que la persona aprobó, no cuando otro modelo dice que está bien.
- 2026-12-23: el agente guarda una copia antes de cambiar o borrar, para que equivocarse no cueste nada.
- 2026-12-24: el índice de documentos va en SQLite y se busca comparándolos todos en Python, sin una base de vectores: con 10 000 trozos tarda medio segundo.
- 2026-12-24: los PDF se leen con el lector que ya trae Windows, para no agregar una librería. En otros sistemas no se leen.
- 2026-12-24: de un Excel, cada fila se lee con los títulos de sus columnas, «Vendedor: Ana | Enero: 120», para que un trozo suelto se entienda.
- 2026-12-24: los Word se escriben sin librerías y llevan dentro su texto original, para poder corregirlos. Uno que hizo la persona no se toca: perdería su formato.
- 2026-12-25: los Excel y las presentaciones también se escriben sin librerías, a partir de Markdown. Las cuentas las hace el programa con fórmulas y solo se aceptan las que suman celdas: otras pueden abrir una página o un programa.
- 2026-12-26: «haz una presentación sobre el agua» no habla de una que ya tenga, así que se busca solo «el agua». Antes le llegaba la lista de documentos, creía que le faltaban datos y dejaba huecos como «[Se necesitan datos]» en 7 de cada 9 archivos. De una tabla, «crea un Excel con los cinco mejores» se consulta como «dame los cinco mejores, con sus números».
