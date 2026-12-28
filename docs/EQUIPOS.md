# Equipos

| Integrante | RAM | Tarjeta gráfica | Modelo que le funciona | Segundos por respuesta |
| --- | --- | --- | --- | --- |
| Jeremy | 32 GB | Intel Iris Xe integrada: todo corre en el procesador, un i7-1185G7 | gemma4:e2b (27 de 28 en la evaluación) | 3.2, y empieza a contestar en 1. Si piensa antes, 23 |
| Donovan | 16 GB | RTX 3060 Laptop, 6 GB | gemma4:e4b para todo | 0.6 (la primera, hasta 75: carga desde un disco externo) |

Sin tarjeta gráfica, prueba con cuántos hilos va más rápido (`VISION_HILOS`). En la PC de Jeremy, que tiene 4 núcleos y 8 hilos,
el modelo escribe 11 tokens por segundo con lo que elige Ollama (4 hilos), 12 con 6 y 13 con 8.

## Con menos de 6 GB de tarjeta gráfica, o sin ella

`The Vision liviana.cmd` usa `gemma4:e2b`. Esto se midió en la PC de Donovan (procesador Ryzen 9 6900HX) imitando una más
débil. Con un procesador más viejo tardará más: si la pruebas en la tuya, anótalo arriba.

| PC imitada | Lo que ocupa | Empieza a contestar | Crea una presentación en |
| --- | --- | --- | --- |
| Tarjeta de 4 GB | 3 GB de la tarjeta y 3 de RAM | 1 s | 2 s |
| Tarjeta de 2 GB | 1.4 GB de la tarjeta y 4.2 de RAM | 3 s | 24 s |
| Sin tarjeta, 8 hilos | 4.6 GB de RAM | 3 a 7 s | 24 s |
| Sin tarjeta, 4 hilos | 4.3 GB de RAM | 4 a 14 s | 36 s |

Qué se pierde al cambiar de modelo:

| Prueba | `gemma4:e4b` | `gemma4:e2b` |
| --- | --- | --- |
| Evaluación del equipo | 28 de 28 | 27 de 28 |
| Pedidos de todos los días, hablando | 63 de 64 | 30 de 32 |
| Preguntas sobre un PDF | 116 de 120 | 114 de 120 |
| Preguntas sobre un Excel, hablando | 46 de 46 | 38 de 46 |
| Fechas y nombres de memoria: se equivoca muy seguro | 1 de 96, las más difíciles | 9 de 82, algunas fáciles |

Los datos que más falla son los de Ecuador: dijo que su primer presidente fue Sucre.
