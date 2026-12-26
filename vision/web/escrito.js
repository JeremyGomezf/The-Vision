// Convierte la respuesta en elementos de la página. Nunca usa innerHTML: lo que escribe un modelo no es de fiar.

const DENTRO = /(`[^`\n]+`|\*\*[^*\n]+\*\*|(?<![\w*])\*[^*\s][^*\n]*\*(?![\w*]))/;

function crear(etiqueta, ...hijos) {
  const nodo = document.createElement(etiqueta);
  nodo.append(...hijos);
  return nodo;
}

function enLinea(texto) {
  return texto.split(DENTRO).filter(Boolean).map((parte) => {
    if (parte.length > 2 && parte.startsWith("`") && parte.endsWith("`")) return crear("code", parte.slice(1, -1));
    if (parte.length > 4 && parte.startsWith("**") && parte.endsWith("**")) return crear("strong", parte.slice(2, -2));
    if (parte.length > 2 && DENTRO.test(parte)) return crear("em", parte.slice(1, -1));
    return parte;
  });
}

// --- Código a colores: basta con reconocer comentarios, textos, números y palabras propias de varios lenguajes

const CON_NUMERAL = ["", "py", "python", "bash", "sh", "powershell", "gdscript", "yaml", "toml", "r", "ruby"];
const TEXTOS = String.raw`"""[^]*?"""|'''[^]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|` + "`(?:\\\\.|[^`\\\\])*`";
const PALABRAS = "and|as|async|await|break|case|catch|class|const|continue|def|del|do|elif|else|enum|except|export|extends|false|"
  + "False|finally|for|foreach|from|fun|func|function|global|if|import|in|interface|is|lambda|let|new|None|not|null|or|override|"
  + "pass|private|public|raise|return|self|static|string|switch|this|throw|true|True|try|using|val|var|void|when|while|with|yield|"
  + "SELECT|FROM|WHERE|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|JOIN|LEFT|INNER|ON|GROUP|ORDER|BY|HAVING|LIMIT|AND|OR|NOT|AS|IN|COUNT|SUM";

export function colorear(texto, lenguaje = "") {
  const comentario = lenguaje === "sql" ? "--.*" : CON_NUMERAL.includes(lenguaje) ? "#.*" : String.raw`\/\/.*|\/\*[^]*?\*\/`;
  const partes = new RegExp(String.raw`(${comentario})|(${TEXTOS})|\b(\d[\w.]*)\b|\b(${PALABRAS})\b`, "g");
  const nodos = [];
  let hasta = 0;
  for (const parte of texto.matchAll(partes)) {
    const clase = ["comentario", "cadena", "numero", "palabra"][parte.slice(1).findIndex(Boolean)];
    nodos.push(texto.slice(hasta, parte.index), Object.assign(crear("span", parte[0]), { className: clase }));
    hasta = parte.index + parte[0].length;
  }
  return [...nodos, texto.slice(hasta)];
}

export async function copiar(boton, texto) {
  await navigator.clipboard.writeText(texto);
  boton.classList.add("hecho");
  setTimeout(() => boton.classList.remove("hecho"), 1500);
}

function codigo(lineas, lenguaje) {
  const texto = lineas.join("\n");
  const boton = crear("button", "Copiar");
  boton.type = "button";
  boton.onclick = () => copiar(boton, texto);
  const caja = crear("div", crear("div", crear("span", lenguaje || "código"), boton), crear("pre", crear("code", ...colorear(texto, lenguaje))));
  caja.className = "codigo";
  return caja;
}

function tabla(lineas) {
  const filas = lineas.filter((l) => !/^[\s|:-]+$/.test(l)).map((l) => l.trim().replace(/^\||\|$/g, "").split("|"));
  const caja = crear("div", crear("table", ...filas.map((celdas, i) => (
    crear("tr", ...celdas.map((celda) => crear(i ? "td" : "th", ...enLinea(celda.trim()))))))));
  caja.className = "tabla";
  return caja;
}

export function escribir(destino, texto) {
  const nodos = [], lineas = texto.split("\n");
  let parrafo = [], sangria = 0; // la de los puntos de la lista: los que tengan más van dentro del anterior
  const cerrar = () => {
    if (parrafo.length) nodos.push(crear("p", ...parrafo.flatMap((l, i) => (i ? [crear("br"), ...enLinea(l)] : enLinea(l)))));
    parrafo = [];
  };
  for (let i = 0; i < lineas.length; i++) {
    const linea = lineas[i];
    const lista = linea.match(/^(\s*)(?:[-*•]|(\d+)[.)])\s+(.*)/);
    const titulo = linea.match(/^(#{1,6})\s+(.*)/);
    const cerca = linea.match(/^\s*```\s*([\w+#-]*)/);
    const cita = linea.match(/^\s*>\s?(.*)/);
    if (cerca) {
      cerrar();
      const dentro = [];
      while (++i < lineas.length && !/^\s*```/.test(lineas[i])) dentro.push(lineas[i]);
      nodos.push(codigo(dentro, cerca[1].toLowerCase()));
    } else if (/^\s*\|.*\|\s*$/.test(linea)) {
      cerrar();
      const filas = [linea];
      while (i + 1 < lineas.length && /^\s*\|/.test(lineas[i + 1])) filas.push(lineas[++i]);
      nodos.push(tabla(filas));
    } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(linea)) {
      cerrar();
      nodos.push(crear("hr"));
    } else if (lista) {
      cerrar();
      const [, margen, numero, punto] = lista, tipo = numero ? "ol" : "ul", anterior = nodos.at(-1);
      const dentro = margen.length > sangria + 1 && anterior?.matches("ul, ol") && anterior.lastElementChild;
      let esta = dentro ? dentro.lastElementChild : anterior;
      if (esta?.localName !== tipo) {
        esta = crear(tipo);
        if (numero) esta.start = Number(numero);
        if (dentro) dentro.append(esta);
        else nodos.push(esta);
      }
      if (!dentro) sangria = margen.length;
      esta.append(crear("li", ...enLinea(punto)));
    } else if (titulo) {
      cerrar();
      nodos.push(crear(`h${Math.min(titulo[1].length + 2, 5)}`, ...enLinea(titulo[2])));
    } else if (cita) {
      cerrar();
      if (nodos.at(-1)?.localName !== "blockquote") nodos.push(crear("blockquote"));
      nodos.at(-1).append(crear("p", ...enLinea(cita[1])));
    } else if (linea.trim()) {
      parrafo.push(linea);
    } else {
      cerrar();
    }
  }
  cerrar();
  destino.replaceChildren(...nodos);
}
