/** Prepara fotos y capturas para que el modelo las mire. Todo pasa en esta página: no salen de la PC. */

const DETALLE = 645_120; // píxeles que alcanza a ver el modelo en cada imagen: las más grandes las reduce
const FRANJAS = 4, ALTO = 0.29; // de cada una. Se pisan un poco, para que ningún renglón quede cortado en todas

/** Una franja del dibujo, en una dirección «data:» y con no más de `pixeles`. */
function pintar(dibujo, desde, alto, pixeles) {
  const escala = Math.min(1, Math.sqrt(pixeles / (dibujo.width * alto)));
  const lienzo = document.createElement("canvas");
  lienzo.width = Math.round(dibujo.width * escala);
  lienzo.height = Math.round(alto * escala);
  const pincel = lienzo.getContext("2d");
  pincel.imageSmoothingQuality = "high";
  pincel.fillStyle = "#fff"; // debajo de las que tienen partes transparentes
  pincel.fillRect(0, 0, lienzo.width, lienzo.height);
  pincel.drawImage(dibujo, 0, desde, dibujo.width, alto, 0, 0, lienzo.width, lienzo.height);
  return lienzo.toDataURL("image/jpeg", 0.9);
}

/**
 * Recibe un archivo o un cuadro de video. Lo devuelve entero y, si tiene más detalle del que el modelo ve de una vez,
 * también ampliado por franjas: así lee la letra pequeña de una captura o de una página.
 */
export async function preparar(origen) {
  const dibujo = await createImageBitmap(origen).catch(() => { throw new Error("no es una imagen que pueda abrir"); });
  const { width, height } = dibujo, alto = height * ALTO;
  const cuantas = width * height > 1.5 * DETALLE ? FRANJAS : 0;
  return {
    entera: pintar(dibujo, 0, height, 2 * DETALLE),
    franjas: Array.from({ length: cuantas }, (_, i) => pintar(dibujo, ((height - alto) * i) / (FRANJAS - 1), alto, DETALLE)),
  };
}

/** El navegador pregunta qué ventana mostrar. Se toma un solo cuadro y se deja de mirar. */
export async function capturar() {
  const flujo = await navigator.mediaDevices.getDisplayMedia({ video: true });
  const video = Object.assign(document.createElement("video"), { srcObject: flujo, muted: true });
  try {
    await video.play();
    await new Promise((seguir) => setTimeout(seguir, 400)); // que se cierre antes el cuadro donde se elige
    return await preparar(video);
  } finally {
    for (const pista of flujo.getTracks()) pista.stop();
  }
}
