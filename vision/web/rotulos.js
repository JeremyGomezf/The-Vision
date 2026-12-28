// Los rótulos alrededor del núcleo: qué se le puede pedir, con un hilo hasta las neuronas que se encargan de eso.

const PUNTA = 7; // radio del aro que marca las neuronas
const entre = (menor, valor, mayor) => Math.max(menor, Math.min(mayor, valor));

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
      // Sale del lado del botón que mira a las neuronas, sin llegar a las esquinas.
      const derecha = izquierda + ancho, porElLado = Math.max(izquierda - x, x - derecha) > Math.max(arriba - y, y - abajo);
      const [deX, deY] = porElLado ? [x > derecha ? derecha : izquierda, entre(arriba + 12, y, abajo - 12)]
        : [entre(izquierda + 12, x, derecha - 12), y > abajo ? abajo : arriba];
      const largo = Math.hypot(x - deX, y - deY) || 1, fin = [x - (x - deX) / largo * PUNTA, y - (y - deY) / largo * PUNTA];
      hilo.classList.toggle("elegido", rotulo.ariaPressed === "true");
      hilo.setAttribute("d", `M${deX} ${deY}L${fin}M${x - PUNTA} ${y}a${PUNTA} ${PUNTA} 0 1 0 ${2 * PUNTA} 0a${PUNTA} ${PUNTA} 0 1 0 ${-2 * PUNTA} 0`);
    }
  }
  new ResizeObserver(medir).observe(lamina);
  for (const { rotulo } of hilos) new ResizeObserver(medir).observe(rotulo);
  requestAnimationFrame(seguir);
}
