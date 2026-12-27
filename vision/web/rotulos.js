// Los rótulos alrededor del núcleo: qué se le puede pedir, con un hilo hasta las neuronas que se encargan de eso.

const PUNTA = 7; // radio del aro que marca las neuronas

/** `lugar(grupo)` dice dónde se ven ahora esas neuronas; `encender(grupo)` avisa cuál rótulo está señalado, o "". */
export function unirRotulos(lamina, lugar, encender) {
  const dibujo = lamina.querySelector("svg"), lienzo = lamina.querySelector("canvas");
  const hilos = [...lamina.querySelectorAll(".rotulo")].map((rotulo) => {
    const hilo = dibujo.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "path"));
    const marcar = (señalado) => {
      hilo.classList.toggle("señalado", señalado);
      encender(señalado ? rotulo.dataset.grupo : "");
    };
    for (const llega of ["pointerenter", "focus"]) rotulo.addEventListener(llega, () => marcar(true));
    for (const sale of ["pointerleave", "blur", "click"]) rotulo.addEventListener(sale, () => marcar(false));
    return { rotulo, hilo };
  });
  let nucleo = null;

  // La repisa va bajo el texto si el rótulo está más arriba que sus neuronas, y encima si está más abajo.
  function medir() {
    const base = lamina.getBoundingClientRect(), caja = lienzo.getBoundingClientRect();
    nucleo = caja.width && { x: caja.x - base.x, y: caja.y - base.y, lado: caja.width };
    for (const dato of hilos) {
      const { x, y, width, height } = dato.rotulo.getBoundingClientRect();
      Object.assign(dato, { ancho: width, izquierda: x - base.x, arriba: y - base.y, abajo: y - base.y + height });
    }
  }

  function seguir() {
    requestAnimationFrame(seguir);
    if (!nucleo || document.hidden || !hilos[0].ancho) return;
    for (const { rotulo, hilo, ancho, izquierda, arriba, abajo } of hilos) {
      const parte = lugar(rotulo.dataset.grupo);
      if (!parte) return;
      const [x, y] = parte.map((v, i) => (i ? nucleo.y : nucleo.x) + v * nucleo.lado);
      const repisa = (arriba + abajo) / 2 < y ? abajo : arriba, derecha = izquierda + ancho;
      const codo = Math.max(izquierda, Math.min(derecha, x));
      const largo = Math.hypot(x - codo, y - repisa) || 1, fin = [x - (x - codo) / largo * PUNTA, y - (y - repisa) / largo * PUNTA];
      hilo.setAttribute("d", `M${izquierda} ${repisa}H${derecha}M${codo} ${repisa}L${fin}M${x - PUNTA} ${y}a${PUNTA} ${PUNTA} 0 1 0 ${2 * PUNTA} 0a${PUNTA} ${PUNTA} 0 1 0 ${-2 * PUNTA} 0`);
    }
  }
  new ResizeObserver(medir).observe(lamina);
  for (const { rotulo } of hilos) new ResizeObserver(medir).observe(rotulo);
  requestAnimationFrame(seguir);
}
