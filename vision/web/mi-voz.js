// Grabar tu voz, frase por frase, para que hable con ella. Las grabaciones se quedan en esta PC.

import { Microfono } from "./sonido.js";

const $ = (id) => document.getElementById(id);

/** `alCambiar` vuelve a dibujar la ventana, `alSalir` recibe qué contarle a la persona y `alArmar` avisa que ya hay voz. */
export function crearGrabacion({ pedir, eventos, alCambiar, alSalir, alArmar }) {
  const lugar = $("grabacion"), [cuenta, barra, frase, atras, saltar, salir, empieza] = [
    ".cuenta span", "progress", ".frase", ".atras", ".saltar", ".salir", ".empieza",
  ].map((cual) => lugar.querySelector(cual));
  const microfono = new Microfono({ hercios: 24000, fiel: true });
  const yo = { abierta: false, estado: "reposo", titulo: "", pista: "", microfono, abrir, tecla };
  let datos = {}, hechas = new Set(), actual = 0, nuevas = 0, tanda = 0; // la tanda cambia al salir: lo que estaba grabando ya no vale

  function decir(estado, titulo, pista) {
    Object.assign(yo, { estado, titulo, pista });
    alCambiar();
  }

  function paso(cual) {
    lugar.dataset.paso = cual;
    [atras.hidden, saltar.hidden, empieza.hidden] = [cual !== "leer", cual !== "leer", cual !== "inicio"];
    salir.textContent = cual === "leer" ? "Terminar" : cual === "armar" ? "Volver a la ventana" : "Ahora no";
  }

  /** La que toca: la primera sin grabar desde `lugar`, o la primera que haya quedado atrás. */
  function siguiente(desde) {
    const faltan = datos.frases.map((_, i) => i).filter((i) => !hechas.has(i));
    return faltan.find((i) => i >= desde) ?? faltan[0] ?? datos.frases.length;
  }

  async function abrir() {
    datos = await (await pedir("/frases")).json();
    hechas = new Set(datos.hechas);
    nuevas = 0;
    const total = datos.frases.length, minutos = Math.ceil(datos.segundos.reduce((suma, s) => suma + s + 2, 0) / 60);
    yo.abierta = true;
    document.body.classList.add("grabando-voz");
    lugar.hidden = false;
    paso("inicio");
    cuenta.textContent = `${hechas.size} de ${total}`;
    barra.value = hechas.size / total;
    if (hechas.size) decir("reposo", "Seguimos donde quedamos", `Ya leíste ${hechas.size} de ${total} frases`);
    else decir("reposo", "Voy a aprender tu voz", `Lees ${total} frases cortas: unos ${minutos} minutos`);
    empieza.textContent = hechas.size === total ? "Grabar todo otra vez" : hechas.size ? "Seguir" : "Empezar";
    empieza.focus();
  }

  async function leer() {
    const esta = ++tanda;
    if (hechas.size === datos.frases.length) hechas.clear();
    actual = siguiente(0);
    paso("leer");
    mostrar();
    try {
      decir("reposo", "Un momento en silencio", "Estoy oyendo el ruido del cuarto");
      const ruido = await microfono.oirElCuarto(1.2);
      let titulo = "Te escucho", pista = "Lee la frase con tu voz de siempre";
      if (/bluetooth|hands-free/i.test(microfono.nombre)) pista = "Ese micrófono Bluetooth suena a teléfono. Si puedes, usa el de la PC";
      else if (ruido > 0.012) pista = "Hay ruido en el cuarto. Si puedes, apaga el ventilador o la música";
      while (esta === tanda && actual < datos.frases.length) {
        const cual = actual;
        mostrar();
        decir("escuchando", titulo, pista);
        const wav = await microfono.grabar({ espera: 12, silencio: 0.9, minimo: datos.segundos[cual] * 0.5 });
        [titulo, pista] = ["Te escucho", ""];
        if (wav === null) pista = "No te oigo. Acércate un poco al micrófono y lee la frase";
        if (!wav || cual !== actual || esta !== tanda) continue; // no habló, salió o cambió de frase con las flechas
        const { problema } = await (await pedir("/grabacion", wav, undefined, { "X-Frase": encodeURIComponent(datos.frases[cual]) })).json();
        if (cual !== actual || esta !== tanda) continue;
        if (problema) {
          [titulo, pista] = ["Otra vez", problema];
          continue;
        }
        hechas.add(cual);
        nuevas++;
        if (hechas.size === datos.bastante) pista = "Con estas ya puedo hablar con tu voz. Si sigues, va a sonar mejor";
        actual = siguiente(cual + 1);
      }
      if (esta === tanda) await terminar();
    } catch (error) {
      if (esta === tanda) cerrar(error);
    }
  }

  function mostrar() {
    const { frases } = datos;
    cuenta.textContent = `Frase ${Math.min(actual + 1, frases.length)} de ${frases.length}`;
    barra.value = hechas.size / frases.length;
    if (frase.textContent !== frases[actual] && frases[actual]) {
      frase.textContent = frases[actual];
      frase.getAnimations().forEach((animacion) => { animacion.cancel(); animacion.play(); }); // entra como la primera
    }
    atras.disabled = !actual;
  }

  function mover(cuantas) {
    if (lugar.dataset.paso !== "leer") return;
    actual = Math.max(0, Math.min(datos.frases.length - 1, actual + cuantas));
    microfono.cancelar();
  }

  async function terminar() {
    tanda++;
    microfono.cerrar();
    if (!nuevas) return cerrar();
    if (hechas.size < datos.minimo) return cerrar(`Llevas ${hechas.size} frases. Desde ${datos.minimo} ya puedo hablar con tu voz: di «graba mi voz» y seguimos`);
    paso("armar");
    [barra.value, cuenta.textContent] = [0, "0 %"];
    decir("pensando", "Armando tu voz", hechas.size < datos.bastante ? "Con más frases va a sonar mejor: puedes seguir otro día" : "Tarda un par de minutos");
    for await (const { tipo, parte, texto } of eventos(await pedir("/armar", {}))) {
      if (tipo === "error") throw new Error(texto);
      if (tipo === "avance") [barra.value, cuenta.textContent] = [parte, `${Math.round(parte * 100)} %`];
    }
    cerrar();
    alArmar();
  }

  function cerrar(mensaje = "") {
    tanda++;
    microfono.cerrar();
    if (yo.abierta) {
      yo.abierta = false;
      document.body.classList.remove("grabando-voz");
      lugar.hidden = true;
    }
    alSalir(mensaje);
  }

  function tecla(evento) {
    if (evento.key === "Escape") salir.click();
    else if (evento.key === "ArrowLeft") mover(-1);
    else if (evento.key === "ArrowRight") mover(1);
    else return;
    evento.preventDefault();
  }

  empieza.onclick = leer;
  atras.onclick = () => mover(-1);
  saltar.onclick = () => mover(1);
  salir.onclick = () => (lugar.dataset.paso === "leer" ? terminar().catch(cerrar) : cerrar());
  return yo;
}
