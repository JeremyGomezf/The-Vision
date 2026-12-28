// Lo que cada persona acomoda a su gusto. Se guarda en esta PC, junto a la ventana.

const $ = (id) => document.getElementById(id);
const AGREGAR = "+"; // ninguna voz se puede llamar así

export const gustos = {
  quien: "", velocidad: 0, letra: 100, pensar: false, ...JSON.parse(localStorage.gustos ?? "{}"),
  voz: false, // cada vez empieza callado: la voz se enciende cuando la quieras escuchar
};

export function guardar(cambios = {}) {
  Object.assign(gustos, cambios);
  localStorage.gustos = JSON.stringify(gustos);
  document.documentElement.style.fontSize = `${gustos.letra}%`; // todo se mide en rem: crece junto
}

/** «Habla más despacio», «cambia tu voz»: lo mismo que mover los controles, pero pedido en la conversación. */
export function acomodar({ velocidad = 0, letra = 0, otra = false, voz = gustos.voz, pensar = gustos.pensar, quien: cual }) {
  $("velocidad").value = gustos.velocidad + velocidad; // el control no deja pasarse de sus límites
  $("letra").value = gustos.letra + letra;
  const quien = $("quien");
  if (otra) quien.selectedIndex = (quien.selectedIndex + 1) % (quien.length - 1); // la última es para agregar una
  if (cual) quien.value = cual;
  guardar({ voz, pensar, quien: quien.value, velocidad: Number($("velocidad").value), letra: Number($("letra").value) });
}

/** El menú de voces: las que hay y, al final, agregar otra. */
export function ponerVoces(voces, cual = gustos.quien) {
  const elegida = voces.includes(cual) ? cual : voces[0] ?? "";
  $("quien").replaceChildren(...voces.map((nombre) => new Option(nombre)), new Option("Agregar una voz…", AGREGAR));
  $("quien").value = elegida;
  if (elegida) guardar({ quien: elegida });
}

/** `probar()` dice una frase con la voz elegida; `olvidar()` borra lo guardado, y `grabar()` empieza a grabar la voz de alguien. */
export function prepararAjustes({ voces }, probar, olvidar, grabar) {
  ponerVoces(voces);
  $("velocidad").value = gustos.velocidad;
  $("letra").value = gustos.letra;
  $("quien").onchange = () => {
    if ($("quien").value !== AGREGAR) {
      guardar({ quien: $("quien").value });
      return probar();
    }
    $("quien").value = gustos.quien;
    $("ajustes").close();
    grabar();
  };
  $("velocidad").onchange = () => { guardar({ velocidad: Number($("velocidad").value) }); probar(); };
  $("letra").oninput = () => guardar({ letra: Number($("letra").value) });
  $("abrir-ajustes").onclick = () => $("ajustes").showModal();
  $("cerrar-ajustes").onclick = () => $("ajustes").close();
  $("ajustes").onclose = () => { delete $("olvidar").dataset.seguro; $("olvidar").textContent = "Borrar historial y notas"; };
  $("olvidar").onclick = () => { // el primer clic pregunta y el segundo borra
    if ($("olvidar").dataset.seguro) {
      $("ajustes").close();
      olvidar();
    } else {
      $("olvidar").dataset.seguro = "si";
      $("olvidar").textContent = "¿Borrar todo? No se puede deshacer";
    }
  };
}
