// Es una aplicación, no una página: no se acerca ni se aleja. La letra se agranda en Ajustes.

/** Frena Ctrl con la rueda, el pellizco del panel táctil y Ctrl con + o -. El de los dedos lo frena `estilo.css`.
 *  Ctrl+0 queda libre: si la ventana ya estaba agrandada, la devuelve a su tamaño. */
export function sinZoom(ventana) {
  ventana.addEventListener("wheel", (evento) => { if (evento.ctrlKey) evento.preventDefault(); }, { passive: false });
  ventana.addEventListener("keydown", (evento) => {
    if ((evento.ctrlKey || evento.metaKey) && "+-=_*".includes(evento.key)) evento.preventDefault();
  });
}
