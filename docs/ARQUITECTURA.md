# Arquitectura

consola (`cli.py`) o ventana (`app.py`) -> selector (`router.py`) -> agente (`agente.py`) -> modelo local (`ollama.py`)

La ventana es una página que sirve `app.py` y que se abre con Google Chrome (o Edge, si no está), sin barra de direcciones. Lo que dices
entra por `oido.py`, y cada frase de la respuesta sale por `voz.py` sin esperar a que termine de escribirse.

pregunta -> `averiguar.py` (¿hay que buscarlo?) -> `buscador.py` (qué páginas leer) -> `internet.py` (leerlas) -> modelo ->
respuesta con sus fuentes

El buscador es propio. `rastreador.py` recorre cada doce horas los sitios de `sitios.txt` y anota sus páginas en un índice,
`catalogo.py`, que vive en `buscador.db`. Con la pregunta se eligen unas pocas, se leen a la vez y al modelo le llegan solo las
partes que vienen al caso. El clima y el cambio de monedas los contesta `al_momento.py`, sin modelo.

grabaciones -> `cortes.py` (dónde está cada sonido) -> `voz_propia.py` (elige pedazos y los une) -> `voz.py`

Así habla con la voz de quien lo usa. `fonemas.py` dice qué sonidos lleva una frase y `senal.py` mide el timbre y el tono.

documentos -> `lector.py` (texto por páginas) -> `rag.py` (trozos y vectores en `vision.db`) -> agente

Para una pregunta se buscan los trozos que más se parecen. Para un resumen o una guía, `estudio.py` lee el documento
entero: si no cabe de una vez, toma apuntes por partes y trabaja con ellos. Si el documento es un Excel, los trozos no
alcanzan para «¿quién vendió más?»: `tablas.py` pasa las hojas a una base que solo vive en la memoria, el modelo escribe
la consulta y la cuenta la hace SQLite.

Las fotos no pasan por ahí: la página las prepara (`web/fotos.js`) y van con la pregunta, directo al modelo que conversa.

| Archivo | Responsabilidad | Dueño |
| --- | --- | --- |
| cli.py, router.py, memoria.py | consola, elección de modelo, historial | Jeremy |
| ollama.py, rag.py | hablar con Ollama; índice de documentos y búsqueda | Donovan |
| conocimientos.py | los vectores ya calculados de los textos que comparte el equipo | Jeremy |
| lector.py, estudio.py | sacar el texto de Word, Excel, PowerPoint y PDF; resúmenes y guías | Donovan |
| oficina.py, word.py, excel.py, diapositivas.py | crear documentos de Word, hojas de Excel y presentaciones a partir de Markdown | Donovan |
| tablas.py | contestar con la tabla entera de un Excel | Donovan |
| ejecucion.py, calculadora.py, medidas.py, texto.py | correr programas y avisar qué tocan; hacer cuentas, también con fechas, horas y medidas; comparar textos | Donovan |
| agenda.py | las notas con fecha: qué día es cada una, cuánto falta y qué toca hoy | Donovan |
| internet.py | pedir una página y sacarle el texto: lo único que sale de la PC | Jeremy |
| averiguar.py | decidir cuándo no basta con lo que sabe, y contestar con lo que leyó sin inventar | Jeremy |
| buscador.py, catalogo.py, rastreador.py, sitios.txt | el buscador: qué leer, el índice y el recorrido por los sitios | Jeremy |
| al_momento.py | el clima y el cambio de monedas, sin modelo | Jeremy |
| estilo.py | que lo que contesta se vea escrito como sus ejemplos | Jeremy |
| certeza.py | comprobar si el modelo de verdad sabe una fecha o un nombre, o se lo está inventando | Donovan |
| formulas.py | pasar las fórmulas de LaTeX a símbolos normales, incluso mientras llega la respuesta | Donovan |
| agente.py, herramientas.py, programador.py, tests/ | acciones, equipo de modelos, pruebas | Donovan |
| app.py, web/, motor.py | ventana: servidor, página con el núcleo, y preparar Ollama, sus modelos y la memoria que ocupan | Donovan |
| voz.py, oido.py | hablar, con las voces grabadas o con las de Windows; entender lo que dices con un modelo de Ollama | Donovan |
| mi_voz.py, frases.txt | guardar las frases que alguien lee para prestarle su voz, cada voz en su carpeta | Jeremy |
| fonemas.py, senal.py, cortes.py, voz_propia.py | armar su voz con esas grabaciones y hablar con ella | Jeremy |
| computadora.py | abrir y cerrar programas, abrir páginas, manejar el sonido y el brillo, bloquear y apagar la PC, la hora aquí y en otras ciudades, y cómo está la PC | Donovan |
| evaluacion/ | preguntas y tareas para comparar modelos; usa `agente.py` y `rag.py` tal como el programa | Donovan |

## Seguridad

Un documento o un archivo puede traer texto escrito para manipular al modelo. Por eso la protección está en el
código y no depende de que el modelo obedezca:

- Los documentos viajan en un turno anterior a la pregunta, entre etiquetas que cambian cada vez: nunca con las reglas del
  sistema ni al final, porque un modelo pequeño obedece lo último que leyó. Lo que el agente lee de un archivo también va
  marcado. Aun así, alguno puede colar una frase en un resumen; lo que no puede es hacer algo sin permiso.
- Después de leer algo así o de mirar una imagen, cada acción que necesita permiso la revisa antes una segunda opinión
  que no lo vio (`agente._lo_pidio`). Frena casi todo, no todo: la última palabra es el permiso.
- `herramientas.resolver` es la única puerta a los archivos: nada sale de `trabajo`. A `documentos` solo entra lo que la
  persona suelta en la ventana (`rag.agregar`) y las guías que acepta guardar.
- Todo lo que cambia algo pasa por `herramientas.autorizar`, que muestra qué va a pasar y anota la respuesta.
- `computadora.abrir` solo abre programas instalados, las carpetas personales o una página `https`. Nunca ejecuta una
  orden escrita por el modelo: las de PowerShell están escritas en el código.
- Apagar, reiniciar o suspender la PC no es una herramienta del modelo: solo ocurre si la persona lo dice con esas palabras y
  después da el permiso con un clic.
- A internet sale solo `internet.py`. Cuando Vision averigua algo por su cuenta sale la pregunta, y si no se entendía sola, con lo
  que le faltaba de esa conversación. Cuando es el modelo quien pide buscar o leer, no depende de que se porte bien:
  `agente._no_sale` frena una búsqueda con palabras que solo están en las notas o los archivos, y una dirección que nadie escribió
  ni salió de una página ya leída.
  Compara palabras de cuatro letras o más y números: lo que se ve en una foto no lo puede comparar.
  Tampoco entra a la red de la casa ni sigue una página que lleva a otro sitio, y de lo que lee quita lo que está escondido.
- La ventana escucha solo en 127.0.0.1 y cada pedido lleva una clave que cambia en cada arranque: ni otra PC de la red
  ni otra página abierta en el navegador pueden darle órdenes. La página tampoco puede: se lo
  prohíbe su propia cabecera (`app.CABECERAS`).
- Un programa ejecutado **sí** puede salir de `trabajo`: lo único que lo frena es que leas el código antes de aprobar.

Actualiza este archivo en el mismo pull request que cambie la estructura.
