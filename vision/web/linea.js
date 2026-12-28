// La línea entre lo que tú pones y lo que hace él. Ahí se ve tu voz en claro, la suya en rojo y, mientras piensa, los impulsos que la recorren.

const PUNTOS = 200;
const IMPULSOS = [[0, 0.31], [0.4, 0.24], [0.73, 0.37]]; // dónde empieza cada uno y qué parte del camino hace por segundo
const FORMA = [[0, 0], [0.25, -0.12], [0.42, 1], [0.6, -0.5], [0.8, 0.12], [1, 0]]; // la de una neurona al dispararse

function descarga(x) {
  if (x <= 0 || x >= 1) return 0;
  const i = FORMA.findIndex(([hasta]) => hasta > x), [[a, de], [b, al]] = [FORMA[i - 1], FORMA[i]], t = (x - a) / (b - a);
  return de + (al - de) * t * t * (3 - 2 * t);
}

/** `onda()` devuelve el sonido de este momento, o null si no hay. Devuelve la función que cambia de estado. */
export function crearLinea(lienzo, onda) {
  const papel = lienzo.getContext("2d"), calma = matchMedia("(prefers-reduced-motion: reduce)");
  const estilo = getComputedStyle(document.documentElement), color = (nombre) => estilo.getPropertyValue(`--${nombre}`).trim();
  const altura = new Float32Array(PUNTOS);
  let estado = "dormido", antes = 0, tiempo = 0, fuerza = 1, quieta = false;

  function dibujar(instante) {
    requestAnimationFrame(dibujar);
    const paso = (instante - antes) / 1000;
    if (paso < 0.03 || document.hidden) return;
    antes = instante;
    const sonido = onda(), piensa = estado === "pensando" && !calma.matches;
    if (quieta && !sonido && !piensa) return; // nada que mover: no se vuelve a dibujar
    tiempo += Math.min(paso, 0.1);

    let tope = 0.02, mayor = 0;
    for (const m of sonido ?? []) tope = Math.max(tope, Math.abs(m));
    fuerza += (Math.min(1, tope * 8) / tope - fuerza) * 0.2; // la voz baja también se ve
    for (let i = 0; i < PUNTOS; i++) {
      const x = i / (PUNTOS - 1);
      let meta = 0;
      if (sonido) meta = sonido[Math.floor(x * (sonido.length - 1))] * fuerza * Math.sin(Math.PI * x) ** 1.5;
      else if (piensa) for (const [desde, prisa] of IMPULSOS) meta += descarga((x - ((desde + tiempo * prisa) % 1.2) + 0.07) / 0.07) * 0.75;
      altura[i] += (meta - altura[i]) * (piensa ? 1 : 0.55);
      mayor = Math.max(mayor, Math.abs(altura[i]));
    }

    const densidad = devicePixelRatio, ancho = Math.round(lienzo.clientWidth * densidad), alto = Math.round(lienzo.clientHeight * densidad);
    if (lienzo.width !== ancho || lienzo.height !== alto) Object.assign(lienzo, { width: ancho, height: alto });
    papel.clearRect(0, 0, ancho, alto);
    papel.beginPath();
    for (let i = 0; i < PUNTOS; i++) papel.lineTo(i / (PUNTOS - 1) * ancho, alto / 2 - altura[i] * alto * 0.45);
    const tinta = papel.createLinearGradient(0, 0, ancho, 0), viva = color(estado === "hablando" ? "rojo-claro" : "texto"), apagada = color("rojo");
    tinta.addColorStop(0, apagada);
    if (sonido) for (const lugar of [0.25, 0.75]) tinta.addColorStop(lugar, viva);
    else if (piensa) {
      const donde = IMPULSOS.map(([desde, prisa]) => (desde + tiempo * prisa) % 1.2 - 0.035).filter((x) => x > 0.03 && x < 0.97).sort((a, b) => a - b);
      for (const x of donde) for (const [lejos, cual] of [[-0.03, apagada], [0, color("verde-claro")], [0.03, apagada]]) tinta.addColorStop(x + lejos, cual);
    }
    tinta.addColorStop(1, apagada);
    papel.strokeStyle = tinta;
    papel.lineJoin = "round";
    for (const [grueso, claridad] of mayor > 0.02 ? [[7, 0.14], [1.5, 1]] : [[1, 1]]) {
      papel.lineWidth = grueso * densidad;
      papel.globalAlpha = claridad;
      papel.stroke();
    }
    quieta = mayor < 0.005 && !sonido && !piensa;
  }
  new ResizeObserver(() => { quieta = false; }).observe(lienzo);
  requestAnimationFrame(dibujar);

  return (nuevo) => {
    if (nuevo === estado) return;
    estado = nuevo;
    quieta = false;
  };
}
