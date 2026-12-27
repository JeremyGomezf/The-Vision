// El orbe en una ventanita que queda encima de las demás, para hablarle sin cambiar de programa.

import { crearOrbe } from "./orbe.js";

export const sePuedeFlotar = "documentPictureInPicture" in window;

/** Abre la ventanita y devuelve la función que la pone al día. `teclas` atiende igual que la ventana grande. */
export async function flotar({ nivel, presionar, soltar, teclas, alCerrar }) {
  const ventana = await documentPictureInPicture.requestWindow({ width: 220, height: 280 });
  const hoja = ventana.document;
  const crear = (etiqueta, datos) => Object.assign(hoja.createElement(etiqueta), datos);
  hoja.title = "The Vision";
  hoja.documentElement.lang = "es";
  hoja.head.append(crear("link", { rel: "stylesheet", href: new URL("estilo.css", location) }));
  hoja.body.className = "flotante";
  const orbe = crear("button", { id: "orbe", type: "button", ariaLabel: "Hablar" });
  const titulo = crear("p", { id: "estado" }), frase = crear("p", { id: "pista" });
  const lienzo = orbe.appendChild(crear("canvas"));
  hoja.body.append(orbe, titulo, frase);
  const mover = crearOrbe(lienzo, nivel);

  orbe.addEventListener("pointerdown", (evento) => {
    if (evento.button) return;
    orbe.setPointerCapture(evento.pointerId);
    presionar();
  });
  orbe.addEventListener("pointerup", soltar);
  orbe.addEventListener("pointercancel", soltar);
  ventana.addEventListener("keydown", teclas);
  ventana.addEventListener("keyup", teclas);
  ventana.addEventListener("pagehide", alCerrar);

  return (estado, texto, detalle) => {
    hoja.body.dataset.estado = estado;
    titulo.textContent = texto;
    frase.textContent = detalle;
    mover(estado);
  };
}
