// Lo que se le puede pedir, por zonas, y lo que cada persona usa más. Donde hay «…» queda escrito para completarlo; lo demás
// se cumple al tocarlo.

export const ZONAS = {
  crear: ["¿Qué creamos?", [
    ["Presentación", "Haz una presentación sobre …"], ["Word", "Haz un documento de Word sobre …"], ["Excel", "Crea un Excel con …"],
    ["Correo", "Escribe un correo para …"], ["Programa", "Hazme un programa que …"], ["Recordatorio", "Recuerda que …"],
  ]],
  cuentas: ["¿Qué calculamos?", [
    ["Cuenta", "¿Cuánto es …?"], ["Porcentaje", "¿Cuánto es el 15 % de …?"], ["Promedio", "¿Cuál es el promedio de …?"],
    ["Días que faltan", "¿Cuántos días faltan para el …?"], ["Qué día cae", "¿Qué día cae el …?"], ["Kilos a libras", "¿Cuántas libras son … kilos?"],
  ]],
  palabras: ["¿Qué te explico?", [
    ["Explicar", "Explícame …"], ["Corregir", "Corrige este texto: …"], ["Traducir", "Traduce al inglés: …"],
    ["Resumir", "Resume este texto: …"], ["Guía de estudio", "Hazme una guía de estudio sobre …"], ["Buscar", "Busca en internet …"],
  ]],
  pc: ["¿Qué hago en tu PC?", [
    ["Música", "Pon música de …"], ["Clima", "¿Qué clima hace en …?"], ["Noticias", "¿Qué noticias hay hoy?"],
    ["Abrir", "Abre …"], ["Volumen", "Pon el volumen al …"], ["Recortar pantalla", "Toma una captura de pantalla"],
  ]],
  ver: ["¿Qué miramos?", [
    ["Foto", "foto"], ["Documento", "documento"], ["Ventana", "ventana"],
    ["Mis apuntes", "¿Qué dicen mis apuntes sobre …?"], ["Mis documentos", "¿Qué documentos tengo?"], ["Mis pendientes", "¿Qué tengo pendiente?"],
  ]],
};
// Lo que más se le pide a un asistente, mientras no se sepa qué usa más esta persona.
const CASI_TODOS = ["Explícame …", "Corrige este texto: …", "Pon música de …", "¿Qué clima hace en …?"];

const usos = JSON.parse(localStorage.usos ?? "{}");

export function olvidarUsos() {
  for (const pedido of Object.keys(usos)) delete usos[pedido];
  delete localStorage.usos;
}

const porUso = (a, b) => (usos[b] ?? 0) - (usos[a] ?? 0);

/** Los botones de una zona o, sin zona, los `cuantos` que más pide: `repetidos` son los pedidos que ya hizo varias veces. */
export function llenar(caja, zona, repetidos, cuantos, alElegir) {
  let botones;
  if (zona) {
    botones = ZONAS[zona][1].toSorted(([, a], [, b]) => porUso(a, b));
  } else {
    const tocados = Object.keys(usos).filter((pedido) => pedido.includes(" ")).sort(porUso);
    botones = [...new Set([...repetidos, ...tocados, ...CASI_TODOS])].slice(0, cuantos).map((pedido) => [pedido, pedido]);
  }
  caja.replaceChildren(...botones.map(([texto, pedido]) => {
    // Los puntos al final avisan que falta completar algo.
    const nombre = zona && pedido.includes("…") ? `${texto}…` : texto.replace(/:? …$/, "…");
    const boton = Object.assign(document.createElement("button"), { type: "button", textContent: nombre, title: zona ? "" : pedido });
    boton.onclick = () => {
      usos[pedido] = (usos[pedido] ?? 0) + 1;
      localStorage.usos = JSON.stringify(usos);
      alElegir(pedido);
    };
    return boton;
  }));
}
