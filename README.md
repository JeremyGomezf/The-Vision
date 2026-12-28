# The Vision

Asistente de IA que corre en tu PC, en consola o en una ventana con voz: sin claves, sin pagos y sin APIs de
terceros. Usa modelos abiertos a través de Ollama y, una vez descargados, funciona sin internet. Si hay, averigua lo que no sabe
con un buscador propio.

## Instalar

1. Instala [Ollama](https://ollama.com) y [Python](https://www.python.org/downloads/) 3.10 o superior. En el
   instalador de Python marca «Add python.exe to PATH».
2. Descarga esta carpeta: botón verde «Code» > «Download ZIP», y descomprímela.
3. En Windows, haz doble clic en `The Vision.cmd`. La primera vez ofrece descargar los modelos: unos 7 GB.

Va cómoda con una tarjeta gráfica de 6 GB. Si la tuya tiene menos, o no tienes, abre siempre `The Vision liviana.cmd`: es lo
mismo con un modelo más pequeño, `gemma4:e2b`, y descarga unos 5 GB. Sin tarjeta gráfica necesita unos 5 GB de memoria
libres y tarda más en empezar a contestar. Sabe menos datos de memoria y se equivoca más con los Excel; cuánto, está en
`docs/EQUIPOS.md`.

## Ventana con voz (Windows)

Se abre con `The Vision.cmd` o con `python -m vision.app`. Abre Ollama si está cerrado y al cerrarla deja libre la
tarjeta gráfica. Le basta con `gemma4:e4b` y `embeddinggemma`: si no tienes gpt-oss, programa el mismo modelo que
conversa.

- **Tocar:** los cinco botones que rodean al núcleo («Crear», «Calcular», «Explicar», «Tu PC» y «Mirar») muestran lo que se
  puede pedir en cada uno. Si terminan en «…», falta que completes la frase. Al abrir salen los que más usas.
- **Hablar:** mantén la barra espaciadora (o el núcleo) mientras hablas. Con un toque corto, termina cuando te callas.
- **Escribir** también funciona. `Esc` la calla o detiene lo que esté haciendo.
- **Manos libres:** escucha siempre, pero solo atiende lo que empieza por «Vision». Lo demás se descarta.
- **Infinity** (la gema): razona antes de contestar y tarda alrededor del doble. En nuestras pruebas acertó casi lo
  mismo: úsalo cuando una respuesta no te convenza.

Pídele las cosas con tus palabras, sin comandos:

- **Documentos:** suelta en la ventana un archivo de texto, Word, Excel, PowerPoint o PDF y pregúntale. Dice en qué página
  está lo que responde. También «resúmelo» y «hazme una guía de estudio». De un Excel hace las cuentas con la tabla
  entera: «¿quién vendió más en el año?», «¿cuántos reprobaron?».
- **Fotos y capturas:** suéltalas, pégalas con Ctrl+V (la captura se toma con Win+Shift+S) o muéstrale una ventana con
  el botón de la pantalla. Después pregunta: «¿qué dice aquí?», «¿por qué falla este código?». Las mira mientras dura
  la conversación y no las guarda. En la foto de una tabla grande puede leer la celda de al lado: mejor dale el Excel.
- **Archivos:** «crea una nota con la lista del súper», «agrega café a la lista», «haz una copia», «haz un documento de Word
  con las reglas del laboratorio». Trabaja en la carpeta `trabajo`. Para ver lo que guardó: «ábrelo», o el botón «Abrir».
- **Presentaciones y hojas de cálculo:** «haz una presentación sobre el agua», «crea un Excel con mis gastos: luz 20, agua
  10 e internet 35». Salen con diseño y con las sumas hechas con fórmulas, y se corrigen igual: «agrégale el teléfono».
- **Programas:** «hazme un juego de adivinar un número».
- **Cuentas, fechas y medidas:** «¿cuánto es el 12 % de 80?», «entro a las 8:45 y salgo a las 17:30, ¿cuántas horas son?»,
  «¿cuántos días hay entre el 3 de marzo y el 10 de agosto?», «¿cuántas libras son 80 kilos?». Las hace el programa: el
  modelo solo decide qué hay que calcular.
- **La PC:** «abre Word», «cierra Word», «minimiza Chrome», «trae Spotify al frente», «bloquea la PC», «abre descargas»,
  «sube el volumen», «baja el brillo», «pausa la música», «toma una captura»,
  «¿qué hora es?». Se cumplen al momento, sin pasar por un modelo. También «¿por qué está lenta mi PC?».
- **Apagar:** «apaga la PC», «reinicia la PC», «suspende la PC». Siempre pide un clic antes, y no cierra a la fuerza lo que
  tengas sin guardar.
- **Internet:** lo que no sabe, y lo que cambia, lo averigua sin que se lo pidas: «¿quién es el alcalde de Machala?», «¿cuánto
  cuesta un iPhone 17?», «¿qué noticias hay hoy?», «¿va a llover mañana en Loja?», «¿a cómo está el euro?». Debajo de la
  respuesta salen las páginas de donde lo sacó, y se abren con un clic. También «búscalo», «eso está mal», «busca quién fue
  Manuela Sáenz y guárdame un resumen» o «lee https://… y dime qué dice». Sin internet lo dice y contesta con lo que sabe.
- **Google y YouTube:** «búscalo en Google» lo abre en tu navegador, y «pon una canción de Karol G», en YouTube. Lo que sale ahí
  no lo ve.
- **Recordar:** «recuerda que mi examen es el viernes», «¿qué tengo pendiente?», «olvida lo del examen». Anota la fecha
  entera y sabe cuánto falta. No suena como una alarma: al abrir la ventana muestra lo de hoy y lo de mañana.
- **A tu gusto:** «habla más despacio», «cambia tu voz», «pon la letra más grande». También está en Ajustes. La voz empieza
  apagada cada vez que se abre: se prende con el botón «Voz». La ventana no hace zoom, para que no se agrande sin querer.

Los permisos se dan siempre con un clic, nunca con la voz: así una tele encendida no puede aprobar nada. «Sí a toda la tarea»
aprueba de una vez los demás cambios de ese pedido dentro de `trabajo`, que siempre tienen respaldo.

Para cambiar algo solo en esta PC, crea `mi-pc.cmd` junto a `The Vision.cmd` con los nombres que aparecen en
`vision/config.py`:

    set VISION_VOZ=Sabina
    set VISION_ESTUDIO=gpt-oss:20b
    set VISION_PERMISOS=libre
    set VISION_HILOS=8

Con `VISION_PERMISOS=libre` ya no pregunta para guardar, cambiar o mover archivos de `trabajo`, abrir programas ni entrar a
internet. Borrar, ejecutar un programa u olvidar tus notas lo pregunta siempre, porque no se puede deshacer.

`VISION_HILOS` dice con cuántos hilos del procesador piensa. Sin tarjeta gráfica puede ir más rápido con todos: en `docs/EQUIPOS.md`
está cuánto. Con `VISION_INTERNET=no` no sale a internet para nada.

Si tu PC tiene 16 GB de memoria o menos, ejecuta una sola vez `setx LLAMA_ARG_CACHE_RAM 1024` y reinicia Ollama: así no
llena la memoria con conversaciones pasadas.

## Que hable con tu voz

Sin hacer nada, habla con las voces en español de Windows (Configuración > Hora e idioma > Voz). Para que hable con la tuya, elige
«Agregar una voz…» en Ajustes, o di «graba mi voz»: pones tu nombre, te muestra frases cortas, las lees y con ellas la arma. Desde
25 frases ya habla, con 40 suena bien (unos cuatro minutos) y con todas, mejor. Puedes parar y seguir otro día.

En una misma PC puede haber varias, cada una en su carpeta: `mi-voz/<nombre>/`. Agregar una no toca las grabaciones de las otras ni
cambia la voz que está en uso. Para cambiarla, elígela en Ajustes o di «usa la voz de Ana». Con una grabada, las de Windows ya no salen.

La voz sale de pedazos de tus grabaciones: lo que leíste entero suena entero, y en lo demás a veces se nota una unión. Graba en un
cuarto callado y sin audífonos Bluetooth, que suenan a teléfono. En un `frases.txt` dentro de tu carpeta puedes sumar, una por línea,
las que quieras que diga perfectas. Todo queda en tu PC y no se sube a Git. Para llevar una voz a otra PC, copia su carpeta; para
quitarla, bórrala. No se la pases a cualquiera: con ella se puede imitar a esa persona.

## Su buscador

No le pregunta a Google ni a ningún otro: esos piden una clave o le cierran la puerta a los programas. Hace lo mismo en chiquito. Al
usarlo, y no más de una vez cada doce horas, `vision/rastreador.py` recorre los sitios de `vision/sitios.txt` y anota qué páginas
tienen. Cuando preguntas, lee las que vienen al caso, junto con las de Wikipedia. Le hace caso a lo que cada sitio permite (su
`robots.txt`) y va sin apuro.

- Para sumar un sitio, agrega su línea en `vision/sitios.txt` y ejecuta `python -m vision.rastreador`.
- El índice es `buscador.db`: queda en tu PC y se arma otra vez si lo borras. «Olvida todo» borra también lo que buscaste.
- Wikipedia deja diez consultas por minuto. Si dices cómo escribirte (`VISION_CONTACTO`, un correo o una página), deja doscientas.
- El clima es de [Open-Meteo](https://open-meteo.com) y el cambio de monedas, de
  [ExchangeRate-API](https://www.exchangerate-api.com).

## Enseñarle lo que no sabe

El modelo no aprende conversando: lo que lo hace tuyo es lo que le das a leer. Es pequeño y de Ecuador sabe poco. Si le
preguntas una fecha o un nombre y no está seguro, lo busca en internet en vez de inventarlo.

- **`documentos/`** es su biblioteca. Lo que sueltas en la ventana queda ahí, y también puedes copiar carpetas enteras.
  Solo vuelve a leer lo que cambia. Nada de esta carpeta se sube a Git, salvo `documentos/conocimientos/`.
- **`documentos/conocimientos/`** es lo que comparte todo el equipo, con una carpeta por tema. Cada texto empieza diciendo su
  `Fuente:` y su `Licencia:`, y tiene que ser libre o propio. Ya trae Ecuador, programación, redes y Python, y no hay que
  esperar a que los lea. Si cambias o agregas uno, ejecuta `python -m vision.conocimientos` y sube también `vectores.json`.
- **Guías:** «hazme una guía de estudio de redes.pdf» lee el documento entero, lo piensa con calma y deja un Word en
  `documentos/guias`. Desde entonces responde también con esa guía. Si no hay documentos sobre el tema la escribe de
  memoria y lo avisa al principio: eso no le enseña nada nuevo, así que compruébala. Otro modelo puede escribirlas:
  `VISION_ESTUDIO`.
- **`identidad.md`** dice quién es y cómo habla. La primera parte, hasta la línea en blanco, va siempre: déjala corta,
  porque con más que leer usa peor las herramientas. Lo demás lo recuerda cuando le preguntan por sí mismo: escríbelo en
  primera persona, como lo diría él. En «Así hablo» van ejemplos, con `>` delante de lo que dice la persona: de ahí aprende
  a hablar mejor que de cualquier instrucción.
- **`mi-identidad.md`** se suma a la anterior solo en tu PC, y no se sube a Git. Créala tú, con la misma forma: arriba, cómo
  quieres que te hable; después de una línea en blanco, lo que debe saber de ti. Si trae su «Así hablo», usa esos ejemplos y no
  los del equipo: pon ahí cómo contestarías tú.

Los PDF se leen con el lector que trae Windows, así que en otros sistemas solo entiende texto, Word, Excel y PowerPoint. Un PDF
escaneado es una foto y no tiene texto que leer. Un Word, un Excel o una presentación que hiciste o cambiaste tú no los
toca, para no dañar su formato: guarda su versión con otro nombre.

## Consola

    ollama pull gemma4:e4b
    ollama pull embeddinggemma
    ollama pull gpt-oss:20b
    python -m vision

Si tu PC no puede con gpt-oss, usa Gemma para todo. En PowerShell:

    $env:VISION_CODIGO="gemma4:e4b"; python -m vision

| Comando | Qué hace |
| --- | --- |
| texto normal | conversa; elige el modelo según la pregunta |
| `/indexar` | lee la carpeta `documentos` para responder sobre ella |
| `/agente <tarea>` | trabaja con los archivos de `trabajo`: lee, busca, calcula, crea, cambia, mueve, borra y ejecuta. Pide permiso para todo lo que cambia algo |
| `/programar <archivo.py> <pedido>` | un modelo planifica, otro programa y otro revisa; lo prueba con ejemplos que tú apruebas y corrige lo que falle. Si el archivo ya existe, lo modifica |
| `/recordar <dato>` | nota permanente |
| `/olvidar` | borra historial, notas y lo que buscó en internet |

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

## Créditos

Vision usa su propio modelo, `vision`. Se arma solo la primera vez que abres la ventana: nuestra identidad
(`identidad.md`), nuestro nombre y nuestros ajustes, sobre un modelo abierto. La meta es entrenar uno propio. Por ahora el de base
es Gemma 4, de Google, con licencia Apache 2.0, que permite adaptarlo y ponerle otro nombre si se dice de dónde sale.
