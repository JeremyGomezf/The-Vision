import { acomodar, guardar, gustos, ponerVoces, prepararAjustes } from "./ajustes.js";
import { ZONAS, llenar, olvidarUsos } from "./bandeja.js";
import { colorear, copiar, escribir } from "./escrito.js";
import { flotar, sePuedeFlotar } from "./flotante.js";
import { capturar, preparar } from "./fotos.js";
import { crearLinea } from "./linea.js";
import { crearGrabacion } from "./mi-voz.js";
import { crearNucleo } from "./nucleo.js";
import { unirRotulos } from "./rotulos.js";
import { Altavoz, Microfono } from "./sonido.js";
import { sinZoom } from "./zoom.js";

const $ = (id) => document.getElementById(id);
const charla = $("charla"), campo = $("texto"), fotos = $("fotos");

// La clave llega tras el # de la dirección y se guarda solo mientras la ventana esté abierta.
const clave = location.hash.slice(1) || sessionStorage.clave || "";
sessionStorage.clave = clave;
history.replaceState(null, "", "/");

let usado = 0; // cuándo fue el último pedido

async function pedir(ruta, datos, señal, cabeceras) {
  if (datos !== undefined) usado = Date.now();
  const talCual = datos === undefined || datos instanceof ArrayBuffer || datos instanceof Blob;
  const respuesta = await fetch(ruta, {
    method: datos === undefined ? "GET" : "POST",
    headers: { "X-Vision": clave, ...cabeceras },
    body: talCual ? datos : JSON.stringify(datos),
    signal: señal,
  });
  if (respuesta.ok) return respuesta;
  const { error } = await respuesta.json().catch(() => ({}));
  throw new Error(error ?? "Vision no respondió. Cierra esta ventana y vuelve a abrirla.");
}

// --- Qué está pasando

const microfono = new Microfono();
const altavoz = new Altavoz(
  async (texto, voz = gustos.quien) => (await pedir("/voz", { texto, voz, velocidad: gustos.velocidad })).arrayBuffer(),
  () => { callado = performance.now(); refrescar(); },
  () => grabadas,
);
let despierta = false, cargando = false, turno = null, permiso = null, entendiendo = false, aviso = "";
let haciendo = "", trabajando = false, inicio = 0; // en qué va el pedido, si ya usó algo de la PC y desde cuándo
let grupo = "", señalado = ""; // las neuronas que se encargan de este pedido, y las del rótulo que tiene el cursor encima
let zona = "", repetidos = []; // la zona que eligió al empezar, y lo que suele pedir
let grabando = ""; // «activa» cuando le estás hablando; «espera» en manos libres, hasta oír su nombre
let hayVoz = true, grabadas = false, libres = false, ultimo = ""; // si hay voces grabadas, las de Windows no hacen falta
let callado = -1e9; // cuándo terminó de sonar la última frase
let sobre = 0; // hasta cuándo mostrar que se puede soltar el archivo que están arrastrando

const grabacion = crearGrabacion({
  pedir, eventos,
  alCambiar: () => refrescar(),
  alSalir: (mensaje) => {
    document.body.classList.toggle("con-charla", charla.children.length > 0);
    if (mensaje) avisar(mensaje instanceof DOMException ? porQueNoOye(mensaje) : mensaje.message ?? mensaje);
    else refrescar();
  },
  alArmar: (voces, nombre) => {
    const otra = grabadas && gustos.quien !== nombre; // la voz que ya usaba sigue siendo la suya: la nueva solo da una muestra
    hayVoz = grabadas = true;
    ponerVoces(voces, otra ? gustos.quien : nombre);
    guardar({ voz: true });
    altavoz.decir(otra ? `Listo, así sueno con la voz de ${nombre}.` : "Listo, ya hablo con tu voz. ¿Qué tal sueno?", nombre);
    if (otra) avisar(`Ya tengo la voz de ${nombre}. Para usarla, elígela en Ajustes`, 15); // se lee al terminar la muestra
    else refrescar();
  },
});

function grabarVoz(nombre) {
  if (libres) $("libres").click(); // un solo micrófono a la vez
  microfono.cancelar();
  detener();
  document.body.classList.remove("con-charla");
  grabacion.abrir(nombre).catch((error) => avisar(error.message));
}

function nivel() {
  if (grabacion.abierta) return grabacion.microfono.nivel();
  if (grabando === "activa") return microfono.nivel();
  return altavoz.nivel() || microfono.nivel() * 0.3; // en manos libres se nota apenas que está oyendo
}

const moverNucleo = crearNucleo($("nucleo").firstElementChild, nivel);
const moverLinea = crearLinea($("linea"), () => (grabacion.abierta ? grabacion.microfono : grabando ? microfono : altavoz).onda());
let moverFlotante = null, dicho = ""; // la ventanita, si está abierta, y la última frase de la respuesta
unirRotulos($("lamina"), moverNucleo.lugar, (cual) => { señalado = cual; refrescar(); });

// Qué neuronas se encienden, según lo que pides o lo que está haciendo.
const SE_ENCARGA = {
  cuentas: /\d\s*(%|[-+*/x×÷]\s*\d)|\b(cu[aá]nt[oa]s?|calcula|suma|promedio|tabla|excel|kilos|libras)/i,
  crear: /\b(haz|h[aá]zme|crea|escribe|programa|program|planific|corrig|revisando|guarda|cambia|ejecut|dise[nñ]a|dibuja)/i,
  pc: /\b(pc|computadora|volumen|brillo|abre|abr[ií]|cierra|minimiza|apaga|reinicia|suspende|bloquea|m[uú]sica|la hora|carpeta)\b/i,
  palabras: /\b(qu[eé]|qui[eé]n|cu[aá]ndo|d[oó]nde|expl[ií]ca|resum|le[ií]|leyendo|bus[cq]|documento|apuntes|gu[ií]a)/i,
};
const quienSeEncarga = (texto) => Object.keys(SE_ENCARGA).find((cual) => SE_ENCARGA[cual].test(texto)) ?? "";

function estado() {
  if (!despierta) return "dormido";
  if (grabacion.abierta) return grabacion.estado;
  if (sobre) return "soltar";
  if (grabando === "activa") return "escuchando";
  if (permiso) return "permiso";
  // Entre una frase y la siguiente sigue hablando: si no, el núcleo iba y venía en cada pausa.
  if (altavoz.hablando || turno && !trabajando && performance.now() - callado < 4000) return "hablando";
  return entendiendo || turno ? "pensando" : "reposo";
}

function refrescar() {
  const ahora = estado();
  const titulos = {
    dormido: "Despertando…",
    soltar: "Suéltalo aquí",
    escuchando: "Te escucho",
    permiso: "Necesito tu permiso",
    hablando: "Hablando",
    pensando: entendiendo ? "Entendiendo…" : trabajando ? "Trabajando…" : "Pensando…",
    reposo: aviso || (zona ? ZONAS[zona][0] : libres ? "Di «Vision» y lo que necesites" : charla.children.length ? "¿Algo más?" : "¿En qué te ayudo?"),
  };
  const pistas = {
    soltar: "PDF, Word, Excel, PowerPoint, texto o una foto. No sale de tu PC",
    escuchando: microfono.solo ? "Al terminar, quédate callado y lo envío" : "Suelta para enviar",
    pensando: [gustos.pensar && !entendiendo ? "Infinity" : "", cargando ? "Todavía estoy cargando el modelo" : entendiendo ? "" : haciendo, tiempo()].filter(Boolean).join(" · "),
    hablando: "Esc para que se calle",
    reposo: cargando ? "Cargando el modelo. Ya puedes pedir algo, pero la primera respuesta tarda"
      : zona ? "Toca una, o dímelo con tus palabras"
      : libres ? "El micrófono está abierto. Lo que no empiece por su nombre se descarta" : "Mantén la barra espaciadora y habla, o escríbelo",
  };
  document.body.dataset.estado = ahora;
  document.title = permiso ? "Necesito tu permiso · Vision" : "Vision"; // se lee en la barra de tareas
  $("estado").textContent = grabacion.abierta ? grabacion.titulo : titulos[ahora];
  $("pista").textContent = (grabacion.abierta ? grabacion.pista : pistas[ahora]) ?? "";
  // Como en los chats del teléfono: con el campo vacío hay un micrófono; al escribir, el botón de enviar.
  const oyendo = grabando === "activa", vacio = !campo.value.trim(), conFotos = fotos.children.length > 0;
  $("enviar").hidden = oyendo || !(ocupada() || !vacio || conFotos);
  $("hablar").hidden = !oyendo && (ocupada() || !vacio); // con una foto sola están los dos: se puede preguntar hablando
  $("enviar").classList.toggle("ocupada", ocupada() && vacio && !conFotos);
  $("enviar").ariaLabel = $("enviar").title = ocupada() && vacio && !conFotos ? "Detener" : "Enviar";
  campo.placeholder = conFotos ? "¿Qué quieres saber?" : "Pídeme algo";
  $("voz").ariaPressed = String(gustos.voz);
  $("pensar").ariaPressed = String(gustos.pensar);
  $("libres").ariaPressed = String(libres);
  const encendido = ahora === "pensando" ? grupo : ahora === "reposo" ? señalado || zona : "";
  moverNucleo(ahora, encendido);
  moverLinea(ahora);
  moverFlotante?.(ahora, permiso ? "Toca para ver el permiso" : titulos[ahora], ahora === "reposo" || ahora === "hablando" ? dicho : "", encendido);
}

function tiempo() {
  const segundos = Math.round((performance.now() - inicio) / 1000);
  if (segundos < 5) return "";
  return segundos < 60 ? `${segundos} s` : `${Math.floor(segundos / 60)} min ${segundos % 60} s`;
}

const ocupada = () => Boolean(turno || altavoz.hablando || entendiendo);

function avisar(texto, segundos = 7) {
  aviso = texto;
  refrescar();
  clearTimeout(avisar.reloj);
  avisar.reloj = setTimeout(() => { aviso = ""; refrescar(); }, segundos * 1000);
}

// --- La conversación

function crear(etiqueta, clase, texto = "") {
  return Object.assign(document.createElement(etiqueta), { className: clase, textContent: texto });
}

const calma = matchMedia("(prefers-reduced-motion: reduce)");

/** Con la primera línea, el núcleo se encoge y se mueve para dejarle lugar a la conversación. */
function conCharla(hay) {
  if (document.body.classList.contains("con-charla") === hay) return;
  const nucleo = $("nucleo"), antes = nucleo.getBoundingClientRect();
  document.body.classList.toggle("con-charla", hay);
  refrescar();
  bajar(true);
  const { x, y, width } = nucleo.getBoundingClientRect();
  if (calma.matches || document.hidden || !width) return;
  // Se mueve el mismo dibujo. Con una transición de la página, el navegador le tomaba fotos y parpadeaba.
  const desde = `translate(${antes.x - x}px, ${antes.y - y}px) scale(${antes.width / width})`;
  nucleo.animate({ transform: [desde, "none"], transformOrigin: ["0 0", "0 0"] }, { duration: 500, easing: "cubic-bezier(.2, .8, .2, 1)" });
}

function poner(nodo) {
  charla.querySelector(".actual")?.classList.remove("actual"); // el paso anterior ya terminó
  charla.append(nodo);
  conCharla(true);
  bajar(true);
  return nodo;
}

const agregar = (etiqueta, clase, texto) => poner(crear(etiqueta, clase, texto));

/** Lo que dice la persona. */
function agregarMio(texto, clase = "") {
  const mio = crear("div", "mio");
  mio.append(crear("div", clase, texto));
  return poner(mio).firstElementChild;
}

function agregarAcciones(texto, frases) {
  const acciones = $("acciones").content.firstElementChild.cloneNode(true);
  const [copia, repite] = acciones.children;
  copia.onclick = () => copiar(copia, texto);
  repite.hidden = !hayVoz || !frases.length;
  repite.onclick = () => { altavoz.callar(); frases.forEach((frase) => altavoz.decir(frase)); refrescar(); };
  poner(acciones);
}

/** De dónde lo sacó. Se abren en el navegador de siempre, no en esta ventana. */
function agregarFuentes(paginas) {
  const caja = crear("nav", "fuentes");
  caja.ariaLabel = "Fuentes";
  paginas.forEach(({ titulo, direccion, sitio }, i) => {
    const texto = paginas.length > 3 ? `${i + 1}. ${sitio}` : titulo && titulo !== sitio ? `${titulo} · ${sitio}` : sitio; // los titulares ya se leen arriba
    const enlace = Object.assign(crear("a", "", texto), { href: direccion, title: titulo });
    enlace.onclick = (evento) => {
      evento.preventDefault();
      pedir("/enlace", { direccion }).catch((error) => avisar(error.message));
    };
    caja.append(enlace);
  });
  poner(caja);
}

/** Sigue la respuesta, salvo que la persona haya subido a leer algo. */
function bajar(siempre) {
  if (siempre || lejos() < 120) charla.scrollTop = charla.scrollHeight;
}
const lejos = () => charla.scrollHeight - charla.scrollTop - charla.clientHeight;
charla.addEventListener("scroll", () => { $("bajar").hidden = lejos() < 240; });
$("bajar").onclick = () => charla.scrollTo({ top: charla.scrollHeight, behavior: calma.matches ? "auto" : "smooth" });

async function* eventos(respuesta) {
  const lector = respuesta.body.pipeThrough(new TextDecoderStream()).getReader();
  let resto = "";
  for (let { value, done } = await lector.read(); !done; { value, done } = await lector.read()) {
    const lineas = (resto + value).split("\n");
    resto = lineas.pop();
    for (const linea of lineas) yield JSON.parse(linea);
  }
}

/** `documentos` son los nombres de los que acaba de soltar: se muestran en lugar de la orden que los lee. */
async function preguntar(texto, documentos) {
  detener();
  const este = (turno = new AbortController());
  const imagenes = documentos ? [] : [...fotos.querySelectorAll("img")];
  const franjas = imagenes.length === 1 ? imagenes[0].franjas : []; // con varias no cabrían en lo que el modelo recuerda
  charla.querySelector(".ideas")?.remove();
  if (documentos) for (const nombre of documentos) agregarMio(nombre, "documento");
  else {
    const mio = agregarMio(texto);
    if (imagenes.length) mio.prepend(crear("div", "vistas"));
  }
  if (imagenes.length) {
    charla.querySelector(".mio:last-child .vistas").append(...imagenes);
    fotos.replaceChildren();
    bajar(true);
  }
  let nodo = null, escrito = "", frases = [], ideas = {}, porGrabar = false;
  haciendo = dicho = señalado = "";
  elegirZona("");
  trabajando = false;
  callado = -1e9;
  grupo = imagenes.length ? "ver" : documentos ? "palabras" : quienSeEncarga(texto);
  inicio = performance.now();
  const reloj = setInterval(refrescar, 1000);
  refrescar();
  try {
    const base64 = (direccion) => direccion.split(",")[1];
    const datos = {
      texto, voz: gustos.voz && hayVoz, pensar: gustos.pensar,
      imagenes: imagenes.map(({ src }) => base64(src)), franjas: franjas.map(base64),
    };
    for await (const evento of eventos(await pedir("/mensaje", datos, este.signal))) {
      if (evento.tipo === "texto") {
        nodo ??= agregar("article", "suyo");
        escribir(nodo, (escrito += evento.texto));
        bajar();
      } else if (evento.tipo === "borra") { // dijo que hizo algo y no era verdad: lo intenta de nuevo
        nodo?.remove();
        [nodo, escrito, frases] = [null, "", []];
        altavoz.callar();
      } else if (evento.tipo === "frase") {
        if (!permiso) frases.push((dicho = evento.texto)); // la pregunta de un permiso no se repite al volver a escuchar
        trabajando = false; // ya está contestando
        if (gustos.voz) altavoz.decir(evento.texto);
      } else if (evento.tipo === "paso") {
        haciendo = evento.texto;
        trabajando = true;
        grupo = quienSeEncarga(evento.texto) || grupo;
        agregar("p", "paso actual", evento.texto);
        [nodo, escrito, frases] = [null, "", []]; // lo que diga después va debajo de este paso
      } else if (evento.tipo === "permiso") {
        mostrarPermiso(evento);
        [nodo, escrito, frases] = [null, "", []];
      } else if (evento.tipo === "fuentes") {
        agregarFuentes(evento.paginas);
      } else if (evento.tipo === "ideas") {
        ideas = evento.opciones;
      } else if (evento.tipo === "gusto") { // «habla más despacio»: la respuesta ya suena así
        acomodar(evento);
        if (!gustos.voz) altavoz.callar();
        if (evento.otra && $("quien").length < 3) avisar("Windows solo tiene una voz en español");
      } else if (evento.tipo === "olvidado") {
        sinRastro();
      } else if (evento.tipo === "grabar") {
        porGrabar = evento;
      } else if (evento.tipo === "modelo") {
        haciendo = "";
      } else if (evento.tipo === "error") {
        agregar("p", "error", evento.texto);
      }
      refrescar();
    }
    if (nodo) agregarAcciones(escrito, frases);
    sugerir(ideas);
  } catch (error) {
    if (error.name === "AbortError") agregar("p", "paso", "Lo detuviste.");
    else agregar("p", "error", error.message);
  }
  clearInterval(reloj);
  charla.querySelector(".actual")?.classList.remove("actual");
  if (turno === este) turno = null;
  refrescar();
  if (porGrabar) grabarVoz(porGrabar.nombre);
}

/** Lo que suele venir después, a un clic. Desaparece con el siguiente pedido. */
function sugerir(ideas) {
  const caja = crear("div", "ideas");
  for (const [corta, pedido] of Object.entries(ideas)) caja.appendChild(crear("button", "", corta)).onclick = () => preguntar(pedido);
  if (caja.children.length) poner(caja);
}

/** Una orden que no se muestra en la conversación. Devuelve lo que contestó el servidor. */
async function ordenar(texto) {
  const respuesta = [];
  for await (const evento of eventos(await pedir("/mensaje", { texto }))) respuesta.push(evento);
  return respuesta;
}

function nueva() {
  detener();
  fotos.replaceChildren();
  $("seguir").hidden = !charla.children.length; // por si la cerró sin querer
  charla.replaceChildren();
  elegirZona("");
  conCharla(false);
  ordenar("/nueva").catch((error) => avisar(error.message));
  campo.focus();
}

/** Lo que la página recuerda por su cuenta: qué pide más y la conversación de antes. */
function sinRastro() {
  olvidarUsos();
  repetidos = [];
  $("seguir").hidden = true;
  elegirZona("");
}

async function seguir() {
  const { mensajes } = (await ordenar("/seguir")).find(({ tipo }) => tipo === "anterior") ?? { mensajes: [] };
  for (const { role, content } of mensajes) {
    if (role === "user") agregarMio(content);
    else escribir(agregar("article", "suyo"), content);
  }
  agregar("p", "corte", "Seguimos desde aquí");
}

function detener() {
  altavoz.callar();
  if (permiso) permiso.cerrar("Sin respuesta");
  if (turno) {
    pedir("/detener", {}).catch(() => {});
    turno.abort();
    turno = null;
  }
  refrescar();
}

// --- Permisos

function detallar(caja, clave, valor, archivo = "") {
  const lenguaje = archivo.endsWith(".py") && "python";
  if (clave.startsWith("OJO")) {
    caja.append(crear("p", "ojo", `Ojo, este programa ${valor}.`));
  } else if (clave === "contenido" && /\.(docx|md)$/i.test(archivo)) {
    escribir(caja.appendChild(crear("div", "hoja suyo")), valor); // como va a quedar, no con los símbolos de Markdown
  } else if (valor.includes("\n") || valor.length > 90) {
    const texto = caja.appendChild(crear("pre", /\.(docx|md|txt)$/i.test(archivo) ? "corrido" : ""));
    for (const linea of valor.replace(/^\n|\n$/g, "").split("\n")) {
      const renglon = texto.appendChild(crear("span", clave === "cambios" ? { "+": "entra", "-": "sale" }[linea[0]] ?? "" : ""));
      renglon.append(...(lenguaje && clave !== "cambios" ? colorear(linea, lenguaje) : [linea]), "\n");
    }
  } else {
    caja.append(crear("p", "", `${clave}: ${valor}`));
  }
}

function mostrarPermiso({ id, pregunta, detalle, abrible, dado, tarea }) {
  const tarjeta = $("permiso").content.firstElementChild.cloneNode(true);
  tarjeta.querySelector("h2").textContent = pregunta;
  // Las advertencias van primero, y lo que ya dice la pregunta no se repite.
  const datos = Object.entries(detalle).filter(([c, v]) => !["archivo", "origen", "destino"].includes(c) || !pregunta.includes(v));
  datos.sort(([a], [b]) => b.startsWith("OJO") - a.startsWith("OJO"));
  for (const [clave, valor] of datos) detallar(tarjeta.querySelector(".detalle"), clave, valor, detalle.archivo);
  const cerrar = (resultado) => {
    const decision = crear("p", "decision", resultado);
    if (abrible && resultado === "Permitido") {
      decision.appendChild(crear("button", "", abrible)).onclick = () => pedir("/abrir", { id }).catch((error) => avisar(error.message));
    }
    tarjeta.querySelector(".botones").replaceWith(decision);
    tarjeta.classList.add("resuelta");
    permiso = null;
    refrescar();
  };
  const responder = (permitir, toda = false) => {
    altavoz.callar();
    cerrar(permitir ? "Permitido" : "No permitido");
    pedir("/permiso", { id, permitir, toda }).catch((error) => agregar("p", "error", error.message));
  };
  tarjeta.querySelector(".si").onclick = () => responder(true);
  tarjeta.querySelector(".no").onclick = () => responder(false);
  tarjeta.querySelector(".toda").onclick = () => responder(true, true);
  tarjeta.querySelector(".toda").hidden = !tarea;
  if (dado) { // ya lo había aprobado: solo se cuenta qué hizo
    poner(tarjeta);
    cerrar("Permitido");
    return;
  }
  permiso = { cerrar };
  poner(tarjeta);
  tarjeta.focus({ preventScroll: true }); // a la tarjeta, no al botón: la barra espaciadora no debe aprobar nada
}

// --- Documentos y fotos: se sueltan en la ventana, se eligen con el clip o se pegan

/** Las fotos esperan encima del campo hasta que pregunten algo. */
function ponerFoto({ entera, franjas }) {
  if (fotos.children.length === 4) throw new Error("solo puedo mirar cuatro a la vez");
  const boton = Object.assign(crear("button", ""), { type: "button", title: "Quitar", ariaLabel: "Quitar la imagen" });
  boton.appendChild(Object.assign(crear("img", ""), { src: entera, alt: "Imagen que le muestras", franjas }));
  boton.onclick = () => { boton.remove(); refrescar(); };
  fotos.append(boton);
  campo.focus();
  refrescar();
}

async function darArchivos(archivos) {
  const nombres = [];
  for (const archivo of despierta ? archivos : []) {
    try {
      if (archivo.type.startsWith("image/")) {
        ponerFoto(await preparar(archivo));
        continue;
      }
      if (archivo.size > 100e6) throw new Error("pesa más de 100 MB");
      const datos = await pedir("/documento", archivo, undefined, { "X-Nombre": encodeURIComponent(archivo.name) });
      nombres.push((await datos.json()).nombre);
    } catch (error) {
      agregar("p", "error", `No pude leer ${archivo.name}: ${error.message}.`);
    }
  }
  if (nombres.length) await preguntar(`/documento ${nombres.join("|")}`, nombres);
}

const traeArchivos = (evento) => evento.dataTransfer?.types.includes("Files");
addEventListener("dragover", (evento) => {
  if (!traeArchivos(evento)) return;
  evento.preventDefault(); // sin esto, el navegador abriría el archivo en lugar de la página
  clearTimeout(sobre);
  sobre = setTimeout(() => { sobre = 0; refrescar(); }, 200); // llega muchas veces por segundo mientras siga encima
  if (document.body.dataset.estado !== "soltar") refrescar();
});
addEventListener("drop", (evento) => {
  if (!traeArchivos(evento)) return;
  evento.preventDefault();
  darArchivos([...evento.dataTransfer.files]);
});
addEventListener("paste", (evento) => {
  const { files } = evento.clipboardData;
  if (!files.length || evento.clipboardData.getData("text")) return; // de Excel llega el texto y, además, su foto
  evento.preventDefault();
  darArchivos([...files]);
});
const TODOS = $("archivos").accept;
function pedirArchivos(cuales = TODOS) {
  $("archivos").accept = cuales;
  $("archivos").click();
}
$("adjuntar").onclick = () => pedirArchivos();
$("archivos").onchange = () => {
  darArchivos([...$("archivos").files]);
  $("archivos").value = ""; // para poder elegir otra vez el mismo
};
$("pantalla").onclick = async () => {
  try {
    ponerFoto(await capturar());
  } catch (error) {
    if (error.name !== "NotAllowedError") avisar(`No pude ver la ventana: ${error.message}`); // ese es que se arrepintió
  }
};

// --- Hablarle

function porQueNoOye(error) {
  if (error.name === "NotAllowedError") return "No tengo permiso para usar el micrófono";
  if (error.name === "NotFoundError") return "No encuentro ningún micrófono";
  return `El micrófono no respondió (${error.message})`;
}

async function oir(wav) {
  return (await pedir("/oir", wav)).json();
}

const pausa = (milisegundos) => new Promise((seguir) => setTimeout(seguir, milisegundos));

async function escuchar() {
  if (!despierta) return;
  microfono.cancelar(); // la escucha de manos libres, si estaba
  detener();
  grabando = "activa";
  refrescar();
  let texto = "";
  try {
    const wav = await microfono.grabar();
    grabando = "";
    if (wav === undefined) return; // lo canceló
    if (!wav) return avisar("No te escuché");
    if (gustos.voz) altavoz.pitar();
    entendiendo = true;
    refrescar();
    ({ texto } = await oir(wav));
    if (!texto) avisar("No entendí lo que dijiste");
  } catch (error) {
    avisar(error instanceof DOMException ? porQueNoOye(error) : error.message);
  } finally {
    grabando = "";
    entendiendo = false;
    if (!libres) microfono.cerrar();
    refrescar();
  }
  if (texto) await preguntar(texto);
}

/** Manos libres: oye todo, pero solo atiende lo que empieza por su nombre. Lo demás no se muestra ni se guarda. */
async function escucharSiempre() {
  let sinNombre = 0; // hasta cuándo se puede seguir la conversación sin repetir «Vision»
  while (libres) {
    if (ocupada() || grabando) {
      await pausa(250); // mientras habla no escucha: se contestaría sola
      continue;
    }
    try {
      grabando = "espera";
      microfono.solo = true;
      const wav = await microfono.grabar({ espera: Infinity });
      if (grabando === "espera") grabando = "";
      if (!wav || !libres) continue;
      const { texto, llamado } = await oir(wav);
      const pedido = llamado ?? (performance.now() < sinNombre ? texto : null);
      if (pedido === null || !libres || ocupada() || grabando) continue;
      if (pedido && gustos.voz) altavoz.pitar();
      if (pedido) await preguntar(pedido);
      else altavoz.decir("¿Sí?");
      while (ocupada()) await pausa(250);
      sinNombre = performance.now() + 10_000;
    } catch (error) {
      libres = false;
      grabando = "";
      avisar(error instanceof DOMException ? porQueNoOye(error) : error.message);
    }
  }
  if (!grabando) microfono.cerrar();
  refrescar();
}

/** Mantener presionado graba hasta soltar; un toque corto graba hasta que te quedes callado. */
let desde = 0;
function presionar() {
  if (grabacion.abierta) return;
  if (grabando === "activa") return microfono.terminar();
  calentar();
  desde = performance.now();
  microfono.solo = false;
  escuchar();
}
function soltar() {
  if (!desde) return;
  if (performance.now() - desde > 400) microfono.terminar();
  else microfono.solo = true;
  desde = 0;
  refrescar();
}

// --- Botones y teclas

for (const boton of [$("nucleo"), $("hablar")]) {
  boton.addEventListener("pointerdown", (evento) => {
    if (evento.button) return;
    boton.setPointerCapture(evento.pointerId);
    presionar();
  });
  boton.addEventListener("pointerup", soltar);
  boton.addEventListener("pointercancel", soltar);
}

$("libres").onclick = () => {
  libres = !libres && despierta;
  if (libres) escucharSiempre();
  else if (grabando === "espera") microfono.cancelar();
  refrescar();
};

$("flotar").hidden = !sePuedeFlotar;
$("flotar").onclick = async () => {
  if (moverFlotante) return documentPictureInPicture.window?.close();
  moverFlotante = await flotar({
    nivel, soltar, teclas,
    presionar: () => (permiso ? window.focus() : presionar()), // los permisos se leen y se dan en la ventana grande
    alCerrar: () => { moverFlotante = null; refrescar(); },
  });
  refrescar();
};

$("voz").onclick = () => {
  guardar({ voz: !gustos.voz });
  if (!gustos.voz) altavoz.callar();
  refrescar();
};

$("pensar").onclick = () => { guardar({ pensar: !gustos.pensar }); refrescar(); };
$("nueva").onclick = nueva;
$("seguir").onclick = () => seguir().catch((error) => avisar(error.message));
for (const rotulo of document.querySelectorAll(".rotulo")) rotulo.onclick = () => elegirZona(rotulo.dataset.grupo === zona ? "" : rotulo.dataset.grupo);

/** Enciende sus neuronas y muestra lo que se puede pedir ahí. Sin zona, lo que la persona usa más. */
function elegirZona(cual) {
  zona = cual;
  for (const rotulo of document.querySelectorAll(".rotulo")) rotulo.ariaPressed = String(rotulo.dataset.grupo === zona);
  document.body.classList.toggle("en-zona", Boolean(zona));
  llenar($("bandeja"), zona, repetidos, $("seguir").hidden ? 4 : 3, (pedido) => {
    if (pedido === "foto") return pedirArchivos("image/*");
    if (pedido === "documento") return pedirArchivos(TODOS.replace("image/*,", ""));
    if (pedido === "ventana") return $("pantalla").click();
    if (!pedido.includes("…")) return preguntar(pedido);
    campo.value = pedido.replace("…", ""); // la persona lo completa donde estaban los puntos
    campo.focus();
    campo.setSelectionRange(pedido.indexOf("…"), pedido.indexOf("…"));
    campo.oninput();
  });
  refrescar();
}

$("pedido").onsubmit = (evento) => {
  evento.preventDefault();
  const texto = campo.value.trim() || (fotos.children.length ? "¿Qué ves en la imagen?" : "");
  if (!texto) return ocupada() && detener();
  if (!despierta) return;
  ultimo = texto;
  campo.value = "";
  preguntar(texto);
};

campo.oninput = () => { calentar(); refrescar(); };

/** La barra espaciadora para hablar y Esc para callarla, también desde la ventanita. */
function teclas(evento) {
  if (evento.type === "keyup") return evento.key === " " && soltar();
  if (evento.key === " " && !evento.repeat) presionar();
  if (evento.key === "Escape") {
    if (zona) elegirZona("");
    microfono.cancelar();
    detener();
  }
}

addEventListener("keydown", (evento) => {
  if ($("ajustes").open) return;
  if (grabacion.abierta) return grabacion.tecla(evento);
  const enBoton = document.activeElement?.closest("button") && document.activeElement !== $("nucleo");
  if (evento.key === "Escape") {
    teclas(evento);
  } else if (evento.key === " " && !campo.value && !enBoton) {
    evento.preventDefault();
    teclas(evento);
  } else if (evento.key === "Enter" && !evento.shiftKey && document.activeElement === campo) {
    evento.preventDefault();
    $("pedido").requestSubmit();
  } else if (evento.key === "ArrowUp" && ultimo && !campo.value && document.activeElement === campo) {
    evento.preventDefault();
    campo.value = ultimo; // para corregir o repetir lo último
    refrescar();
  } else if (evento.key.length === 1 && !evento.ctrlKey && !evento.altKey && !evento.metaKey && !enBoton) {
    campo.focus(); // cualquier letra empieza a escribir
  }
});
addEventListener("keyup", teclas);
sinZoom(window);
// Con el ratón, el botón no se queda con la barra espaciadora.
addEventListener("click", (evento) => { if (evento.detail) evento.target.closest?.("button")?.blur(); });

// --- Al abrir

async function despertar() {
  const datos = await (await pedir("/estado")).json();
  hayVoz = datos.voces.length > 0;
  grabadas = datos.grabadas;
  $("seguir").hidden = !datos.anterior;
  $("agenda").textContent = datos.agenda.length ? `Me pediste recordar: ${datos.agenda.join("; ")}` : "";
  prepararAjustes(datos, () => { altavoz.callar(); altavoz.decir("Así sueno. ¿Qué te parece?"); }, () => {
    nueva();
    ordenar("/olvidar").then(() => { sinRastro(); avisar("Borré el historial, tus notas y lo que busqué"); });
  }, () => grabarVoz());
  repetidos = datos.repetidos;
  despierta = true;
  elegirZona("");
  if (!datos.ollama) agregar("p", "error", "Ollama no responde. Si no lo tienes, instálalo desde ollama.com. Después vuelve a abrir esta ventana.");
  else if (datos.faltan.length) ofrecerDescarga(datos.faltan);
  else await cargar();
}

/** Pasa el modelo del disco a la tarjeta gráfica. Si ya estaba, es inmediato. */
async function cargar() {
  const reloj = setTimeout(() => { cargando = true; refrescar(); }, 500);
  await pedir("/cargar", { voz: gustos.voz && hayVoz }).catch(() => {}); // si falla, se verá al hacer la primera pregunta
  clearTimeout(reloj);
  cargando = false;
  refrescar();
}

/** Ollama suelta el modelo a la media hora sin usarlo. Si ya pasó, se va cargando mientras escribes o hablas. */
function calentar() {
  if (despierta && !ocupada() && Date.now() - usado > 1_750_000) cargar();
}

const gigas = (bytes) => (bytes / 1e9).toLocaleString("es", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** Los modelos se bajan una sola vez, con Ollama. Después ya no hace falta internet. */
function ofrecerDescarga(modelos) {
  const tarjeta = $("descarga").content.firstElementChild.cloneNode(true);
  const [boton, barra, detalle] = ["button", "progress", ".avance"].map((cual) => tarjeta.querySelector(cual));
  boton.onclick = async () => {
    boton.hidden = true;
    barra.hidden = false;
    try {
      for (const [i, modelo] of modelos.entries()) {
        const parte = modelos.length > 1 ? `Parte ${i + 1} de ${modelos.length}` : "Descargando";
        detalle.textContent = `${parte}…`;
        for await (const { tipo, texto, hecho, total } of eventos(await pedir("/descargar", { modelo }))) {
          if (tipo === "error") throw new Error(texto);
          barra.value = hecho / total;
          detalle.textContent = `${parte}: ${gigas(hecho)} de ${gigas(total)} GB`;
        }
      }
      tarjeta.replaceChildren(crear("p", "", "Todo listo. Ya puedes hablarme."));
      cargar();
    } catch (error) {
      detalle.textContent = error.message;
      barra.hidden = true;
      boton.hidden = false;
      boton.textContent = "Intentar otra vez";
    }
  };
  poner(tarjeta);
}

guardar();
refrescar();
despertar().catch((error) => { $("estado").textContent = error.message; });
