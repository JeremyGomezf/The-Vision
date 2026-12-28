# Reglas para cualquier agente o persona que trabaje aquí

## Proyecto
The Vision: asistente de IA local en consola (Python 3.10+, Ollama). Equipo: Jeremy, Donovan.

## Reglas que no se rompen
- Sin APIs de pago. El modelo corre solo en la propia PC, con Ollama. A internet sale únicamente `vision/internet.py`, para
  que su buscador lea páginas `https` (los sitios de `vision/sitios.txt`, Wikipedia y las que le den) y para el clima y el cambio
  de monedas. Solo salen las palabras de la búsqueda: nunca notas, documentos ni archivos.
- Solo la librería estándar de Python, salvo que el equipo apruebe otra cosa en `docs/DECISIONES.md`.
- El agente pide permiso antes de escribir, ejecutar o entrar a internet. Los cambios de una tarea dentro de `trabajo/` se
  pueden aprobar de una vez, y cada persona puede apagar esas preguntas en su PC. Borrar y ejecutar se preguntan siempre.
- Nada de claves, datos personales, grabaciones de voz, modelos ni `vision.db` en Git.
- El código, comentarios y mensajes van en español.

## Cómo trabajar
1. Lee `docs/TAREAS.md` y toma una sola tarea.
2. Crea una rama `nombre/tarea`. No se hace push directo a `main`.
3. Propón un plan corto antes de tocar código.
4. Escribe o ajusta la prueba.
5. Ejecuta `python -m unittest discover -s tests -v`. Si falla, no está terminado.
6. Abre un pull request. Otro integrante lo revisa y lo aprueba.

## Dónde está cada cosa
- `vision/` código, `tests/` pruebas, `docs/` arquitectura, decisiones y tareas.
