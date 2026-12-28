// El núcleo en una ventanita que queda encima de las demás, para hablarle sin cambiar de programa.

import { crearNucleo } from "./nucleo.js";
import { sinZoom } from "./zoom.js";

export const sePuedeFlotar = "documentPictureInPicture" in window;

/** Abre la ventanita y devuelve la función que la pone al día. `teclas` atiende igual que la ventana grande. */
export async function flotar({ nivel, presionar, soltar, teclas, alCerrar }) {
  const ventana = await documentPictureInPicture.requestWindow({ width: 220, height: 280 });
  const hoja = ventana.document;
  const crear = (etiqueta, datos) => Object.assign(hoja.createElement(etiqueta), datos);
  hoja.title = "Vision";
  hoja.documentElement.lang = "es";
  hoja.head.append(crear("link", { rel: "stylesheet", href: new URL("estilo.css", location) }));
  hoja.body.className = "flotante";
  const nucleo = crear("button", { id: "nucleo", type: "button", ariaLabel: "Hablar" });
  const titulo = crear("p", { id: "estado" }), frase = crear("p", { id: "pista" });
  const lienzo = nucleo.appendChild(crear("canvas"));
  hoja.body.append(nucleo, titulo, frase);
  const mover = crearNucleo(lienzo, nivel);

  nucleo.addEventListener("pointerdown", (evento) => {
    if (evento.button) return;
    nucleo.setPointerCapture(evento.pointerId);
    presionar();
  });
  nucleo.addEventListener("pointerup", soltar);
  nucleo.addEventListener("pointercancel", soltar);
  ventana.addEventListener("keydown", teclas);
  ventana.addEventListener("keyup", teclas);
  ventana.addEventListener("pagehide", alCerrar);
  sinZoom(ventana);

  return (estado, texto, detalle, grupo) => {
    hoja.body.dataset.estado = estado;
    titulo.textContent = texto;
    frase.textContent = detalle;
    mover(estado, grupo);
  };
}
