// El núcleo de Vision, dibujado con luz: anillos rotos llenos de circuitos (JARVIS), una membrana arrugada con un estallido al
// centro (Ultron) y, adentro, una red de neuronas que se mandan impulsos. Se enciende el grupo que está trabajando.

export const GRUPOS = ["crear", "cuentas", "palabras", "ver", "pc"];
const ONDAS = 6; // cuántas pueden recorrer la red a la vez
const VIDA = 1.6; // segundos que dura cada una
const GIROS = 9; // lo que se mueve por su cuenta: 0 la red, 1 a 7 los anillos, 8 la membrana
const LENTE = 3, LEJOS = 4.6;

// --- Azar que siempre sale igual: así es la misma red cada vez que se abre

function dados(semilla) {
  return () => {
    semilla = (semilla + 0x6d2b79f5) | 0;
    let t = Math.imul(semilla ^ (semilla >>> 15), 1 | semilla);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const unitario = ([x, y, z]) => { const l = Math.sqrt(x * x + y * y + z * z) || 1; return [x / l, y / l, z / l]; };
const mas = ([x, y, z], [a, b, c], k = 1) => [x + a * k, y + b * k, z + c * k];
const lejos = ([x, y, z], [a, b, c]) => Math.sqrt((x - a) ** 2 + (y - b) ** 2 + (z - c) ** 2);
const mezcla = (a, b, t) => a + (b - a) * t;

// --- Los trazos: todo lo que es una línea o un punto de luz

const ANILLO = 0, NERVIO = 1, CUERPO = 2, RAYO = 3, ESQUIRLA = 4;

class Trazos {
  datos = [];
  azar = dados(11);

  cualquiera() { return unitario([this.azar() - 0.5, this.azar() - 0.5, this.azar() - 0.5]); }

  /** `desde` y `hasta`: en qué parte de su camino va, para que un impulso lo recorra. `grupo`: con cuál se enciende. */
  poner(a, b, { ancho = 1, brillo = 1, giro = 0, tipo = ANILLO, desde = 0, hasta = 1, suerte = this.azar(), grupo = -1 }) {
    this.datos.push(...a, ...b, ancho, brillo, giro, tipo, desde, hasta, suerte, grupo);
  }

  camino(puntos, como) {
    const n = puntos.length - 1, suerte = this.azar();
    for (let i = 0; i < n; i++) this.poner(puntos[i], puntos[i + 1], { suerte, ...como, desde: i / n, hasta: (i + 1) / n });
  }
}

/** Una rama que crece torciéndose, se afina y se parte en dos. `va` y `total` cuentan el camino desde el cuerpo de la neurona. */
function crecer(t, desde, rumbo, largo, ancho, partidas, como, va = 0, total = largo * 1.9) {
  const { azar } = t, pasos = Math.max(2, Math.round(largo / 0.032));
  let p = desde, d = rumbo;
  for (let i = 0; i < pasos; i++) {
    d = unitario(mas(d, t.cualquiera(), 0.34));
    const q = mas(p, d, largo / pasos), fino = ancho * (1 - 0.4 * i / pasos);
    t.poner(p, q, { ...como, ancho: fino, desde: va / total, hasta: (va + largo / pasos) / total });
    va += largo / pasos;
    p = q;
  }
  if (!partidas) return;
  const lado = t.cualquiera();
  for (const s of [1, -1]) crecer(t, p, unitario(mas(d, lado, s * (0.45 + azar() * 0.35))), largo * (0.55 + azar() * 0.3), ancho * 0.6, partidas - 1, como, va, total);
}

// Hacia dónde queda cada grupo de neuronas, en el orden de GRUPOS. A la derecha es +x, arriba +y y hacia ti +z.
const LUGARES = [[-0.58, 0.54, 0.34], [0.66, 0.46, 0.28], [-0.78, -0.18, 0.32], [0.62, -0.46, 0.38], [-0.12, -0.8, 0.34]];

function neuronas(t) {
  const { azar } = t, todas = [];
  const cabe = (p, aparte) => todas.every((n) => lejos(n.p, p) > aparte);
  // Primero las de cada grupo, juntas; después las sueltas, por toda la esfera.
  LUGARES.forEach((centro, grupo) => {
    for (let k = 0, intentos = 0; k < 7 && intentos < 200; intentos++) {
      const p = mas(centro, t.cualquiera(), azar() * 0.3);
      if (lejos(p, [0, 0, 0]) < 0.92 && cabe(p, 0.13)) { todas.push({ p, grupo }); k++; }
    }
  });
  for (let intentos = 0; todas.length < 62 && intentos < 900; intentos++) {
    const p = t.cualquiera().map((v) => v * 0.9 * Math.cbrt(0.06 + azar() * 0.94));
    if (cabe(p, 0.2)) todas.push({ p, grupo: -1 });
  }
  for (const n of todas) {
    const grande = 0.65 + azar() * 0.6, suerte = azar(), como = { tipo: NERVIO, brillo: 0.5, grupo: n.grupo };
    t.poner(n.p, n.p, { ancho: 7 * grande, brillo: 0.34, tipo: CUERPO, suerte, grupo: n.grupo });
    t.poner(n.p, n.p, { ancho: 3 * grande, brillo: 1.15, tipo: CUERPO, suerte, grupo: n.grupo });
    const ramas = 4 + Math.floor(azar() * 3);
    for (let k = 0; k < ramas; k++) crecer(t, n.p, t.cualquiera(), (0.075 + azar() * 0.07) * grande, 2 * grande, 2, { ...como, suerte: azar() });
  }
  // Los axones: cada una llega a sus vecinas más cercanas y, a veces, a una del otro lado.
  const unir = (a, b, brillo) => {
    const d = lejos(a.p, b.p), pasos = Math.ceil(d / 0.045), codo = mas(a.p.map((v, e) => (v + b.p[e]) / 2), t.cualquiera(), d * 0.22), camino = [];
    for (let i = 0; i <= pasos; i++) {
      const s = i / pasos, p = a.p.map((v, e) => (1 - s) ** 2 * v + 2 * s * (1 - s) * codo[e] + s * s * b.p[e]);
      camino.push(i && i < pasos ? mas(p, t.cualquiera(), 0.006) : p);
    }
    const grupo = a.grupo === b.grupo ? a.grupo : -1;
    t.camino(camino, { ancho: 1.1, brillo, tipo: NERVIO, grupo });
    for (const i of [2, 3, 5]) if (camino[pasos - i]) t.poner(camino[pasos - i], camino[pasos - i], { ancho: 1.9, brillo: brillo * 1.5, tipo: CUERPO, grupo });
  };
  todas.forEach((a, i) => {
    const cerca = todas.filter((b) => b !== a).sort((x, y) => lejos(a.p, x.p) - lejos(a.p, y.p));
    for (const b of cerca.slice(0, 3)) if (todas.indexOf(b) > i || azar() < 0.4) unir(a, b, 0.42);
    if (azar() < 0.4) unir(a, cerca[8 + Math.floor(azar() * 30)], 0.26);
    if (azar() < 0.5 || a.grupo >= 0 && azar() < 0.6) unir(a, { p: [0, 0, 0], grupo: a.grupo }, 0.36); // y al centro
    if (a.grupo >= 0) puente(t, a);
  });
}

/** Lo que une lo vivo con la máquina: un nervio que sale de su neurona y, al cruzar la membrana, se vuelve circuito. */
function puente(t, { p, grupo }) {
  const { azar } = t, en = (r, a) => [Math.cos(a) * r, Math.sin(a) * r, p[2] * (1.5 - r)];
  let a = Math.atan2(p[1], p[0]) + (azar() - 0.5) * 0.5, r = 0.94;
  const sale = en(r, a), codo = mas(p.map((v, e) => (v + sale[e]) / 2), t.cualquiera(), 0.08), camino = [];
  for (let i = 0; i <= 7; i++) {
    const s = i / 7;
    camino.push(mas(p.map((v, e) => (1 - s) ** 2 * v + 2 * s * (1 - s) * codo[e] + s * s * sale[e]), t.cualquiera(), i % 7 ? 0.007 : 0));
  }
  for (let k = 3 + Math.floor(azar() * 3); k > 0; k--) { // derecho hacia afuera, y un tramo de costado
    r += 0.03 + azar() * 0.075;
    camino.push(en(r, a));
    const largo = (azar() - 0.5) * 0.36, pasos = Math.ceil(Math.abs(largo) / 0.05);
    for (let i = 1; i <= pasos; i++) camino.push(en(r, a + largo * i / pasos));
    a += largo;
  }
  if (azar() < 0.5) camino.reverse(); // unos traen y otros llevan
  t.camino(camino, { ancho: 1.25, brillo: 0.75, tipo: NERVIO, grupo });
  for (const punta of [en(r, a), sale]) t.poner(punta, punta, { ancho: 2.6, brillo: 1, tipo: CUERPO, grupo });
}

/** El centro: una neurona enorme cuyas ramas salen disparadas hacia la membrana. */
function estallido(t) {
  const { azar } = t;
  for (let k = 0; k < 15; k++) crecer(t, [0, 0, 0], t.cualquiera(), 0.2 + azar() * 0.1, 2.7, 3, { tipo: NERVIO, brillo: 0.62, suerte: azar() });
  for (let k = 0; k < 90; k++) {
    const d = t.cualquiera(), largo = 0.08 + azar() ** 2 * 0.6, suerte = azar();
    for (let i = 0; i < 3; i++) t.poner(d.map((v) => v * largo * i / 3), d.map((v) => v * largo * (i + 1) / 3), { ancho: 1 - i * 0.2, brillo: 0.5, tipo: RAYO, desde: i / 3, hasta: (i + 1) / 3, suerte });
  }
}

function anillos(t) {
  const { azar } = t, en = (r, a, z = 0) => [Math.cos(a) * r, Math.sin(a) * r, z];
  // Nada va parejo: hay lados cargados de luz y otros casi vacíos.
  const carga = (a, f) => Math.max(0, 0.42 + 0.34 * Math.sin(a * 2 + f) + 0.28 * Math.sin(a * 3 - f * 1.7) + 0.2 * Math.sin(a * 7 + f * 3));
  const arco = (r, desde, largo, ancho, brillo, giro, rugoso = 0, forma = null) => {
    const pasos = Math.max(2, Math.ceil(Math.abs(largo) / 0.04)), f = azar() * 9, camino = [];
    for (let i = 0; i <= pasos; i++) {
      const s = i / pasos, a = desde + largo * s;
      const tiembla = rugoso * (Math.sin(a * 23 + f) * 0.5 + Math.sin(a * 57 + f * 2) * 0.35 + (azar() - 0.5) * 1.1);
      camino.push(en(r + tiembla + (forma?.(s) ?? 0), a, rugoso * Math.sin(a * 11 + f)));
    }
    t.camino(camino, { ancho, brillo, giro });
  };
  // Circuitos que caminan por su anillo: un tramo a lo largo, un salto hacia afuera o adentro, otro tramo.
  const circuito = (r, a, giro, fuerza) => {
    let radio = r + (azar() - 0.5) * 0.1;
    const sentido = azar() < 0.5 ? -1 : 1;
    for (let i = 2 + Math.floor(azar() * 4); i > 0; i--) {
      const largo = (0.03 + azar() * 0.12) * sentido, salto = (azar() - 0.5) * 0.1;
      arco(radio, a, largo, 0.8 + azar() * 0.7, (0.3 + azar() * 0.7) * fuerza, giro);
      a += largo;
      t.poner(en(radio, a), en(radio + salto, a), { ancho: 0.8, brillo: (0.3 + azar() * 0.6) * fuerza, giro });
      if (azar() < 0.4) t.poner(en(radio + salto, a), en(radio + salto, a), { ancho: 2, brillo: 1.3 * fuerza, giro });
      radio += salto;
    }
  };
  // El anillo grande: una costa quebrada, en tres trozos.
  for (const [desde, largo] of [[0.5, 2.5], [3.25, 1.35], [4.85, 1.45]]) {
    arco(1.1, desde, largo, 1.7, 1.2, 1, 0.042);
    arco(1.115, desde + 0.04, largo * 0.95, 1, 0.8, 1, 0.05);
    arco(1.08, desde, largo * 0.85, 0.9, 0.7, 1, 0.055);
    arco(1.04, desde + 0.2, largo * 0.6, 0.8, 0.45, 1, 0.02);
  }
  for (let k = 0; k < 150; k++) { const a = azar() * 7; circuito(1.11, a, 1, carga(a, 1.4)); }
  // Más afuera, un arco suelto sostenido por costillas.
  arco(1.35, 3.2, 1.75, 1.3, 0.95, 2, 0.02);
  arco(1.365, 3.3, 1.2, 0.8, 0.6, 2, 0.035);
  for (let a = 3.22; a < 4.95; a += 0.085 + azar() * 0.06) {
    const desde = 1.13 + azar() * 0.05, hasta = azar() < 0.3 ? 1.42 : 1.3 + azar() * 0.05, brillo = 0.4 + azar() * 0.7;
    for (const d of [0, 0.016]) t.poner(en(desde, a + d), en(hasta, a + d), { ancho: 1, brillo, giro: 2 });
    t.poner(en(hasta, a - 0.012), en(hasta, a + 0.03), { ancho: 1.6, brillo: brillo * 1.4, giro: 2 });
    t.poner(en(mezcla(desde, hasta, 0.5), a), en(mezcla(desde, hasta, 0.5), a + 0.016), { ancho: 1.4, brillo, giro: 2 });
  }
  // Arriba, una cinta de muchas hebras.
  for (let k = 0; k < 17; k++) arco(1.17 + k * 0.009, 0.95 + azar() * 0.5, 1 + azar() * 0.75, 0.8, 0.22 + azar() * 0.5, 3, 0.004);
  for (let k = 0; k < 40; k++) circuito(1.25, 0.7 + azar() * 1.9, 3, 0.8);
  for (let k = 0; k < 46; k++) t.poner(en(1.34, 1.1 + k * 0.021), en(k % 6 ? 1.36 : 1.39, 1.1 + k * 0.021), { ancho: 0.7, brillo: 0.5, giro: 3 });
  // Los que se cruzan inclinados, como un giroscopio.
  for (const [giro, r] of [[4, 1.2], [5, 0.99]]) {
    for (let k = 0; k < 4; k++) arco(r, k * 1.6 + azar() * 0.5, 0.7 + azar() * 0.6, 1.1, 0.4 + azar() * 0.5, giro, 0.006);
    for (let k = 0; k < 70; k++) { const a = azar() * 7; circuito(r, a, giro, carga(a, giro) * 0.8); }
  }
  // El brazo que rodea el centro sin tocarlo, y los que entran en espiral hasta él. Son cintas: delgadas en las puntas.
  const cinta = (hebras, giro, desde, largo, r, ancho, brillo) => {
    for (let h = 0; h < hebras; h++) {
      const lado = h / hebras - 0.5 + (azar() - 0.5) * 0.06;
      arco(0, desde + (azar() - 0.5) * 0.12, largo, 0.8, brillo * (0.4 + azar() * 0.9), giro, 0.003, (s) => r(s) + lado * ancho * (0.25 + Math.sin(Math.PI * s)));
    }
  };
  cinta(26, 6, 1.35, 3.7, (s) => 0.68 + 0.26 * s * s - 0.12 * Math.sin(Math.PI * s), 0.13, 0.5);
  cinta(12, 6, 5.6, -3.1, (s) => mezcla(1.02, 0.2, s ** 0.7), 0.1, 0.42);
  cinta(12, 7, 0.35, -2.7, (s) => mezcla(1.02, 0.22, s ** 0.7), 0.1, 0.42);
  for (const [r, largo, brillo] of [[0.12, 5.2, 1], [0.145, 4, 0.8], [0.19, 5.6, 0.7], [0.2, 2.4, 0.9], [0.27, 4.4, 0.55]]) arco(r, azar() * 7, largo, 1.3, brillo, 7, 0.003);
  // Virutas de luz, casi todas acostadas: es lo que más se le reconoce.
  for (let k = 0; k < 1500; k++) {
    const a = azar() * 2 * Math.PI, fuerza = carga(a, 4.1);
    if (azar() > fuerza) continue;
    const alto = (azar() - 0.5) * 0.7, r = 1.02 + azar() ** 1.6 * 0.36, p = [Math.cos(a) * r * Math.cos(alto), Math.sin(a) * r * Math.cos(alto), Math.sin(alto) * r];
    const largo = 0.012 + azar() ** 3 * 0.13, hacia = azar() < 0.82 ? [largo, 0, 0] : [0, largo * 0.6, 0], brillo = (0.25 + azar() ** 4 * 1.5) * fuerza;
    t.poner(p, mas(p, hacia), { ancho: 0.9 + azar(), brillo });
    if (azar() < 0.25) t.poner(mas(p, [0.006, 0.014, 0]), mas(mas(p, hacia), [0.01, 0.014, 0]), { ancho: 0.8, brillo: brillo * 0.7 });
  }
}

/** Esquirlas en grupos alrededor, como si algo se hubiera roto y siguiera flotando ahí. */
function esquirlas(t) {
  const { azar } = t;
  for (let g = 0; g < 9; g++) {
    const centro = t.cualquiera(), corre = t.cualquiera(), r = 1.04 + azar() * 0.3;
    for (let k = 0; k < 70; k++) {
      const d = unitario(mas(centro, t.cualquiera(), azar() * 0.6)), p = d.map((v) => v * (r + (azar() - 0.5) * 0.24));
      t.poner(p, mas(p, unitario(mas(corre, t.cualquiera(), 0.4)), 0.012 + azar() ** 2 * 0.06), { ancho: 0.8 + azar() * 1.1, brillo: 0.25 + azar() * 0.6, tipo: ESQUIRLA });
    }
  }
}

/** Una esfera de triángulos casi iguales: un icosaedro con cada cara partida en cuatro, `veces` veces. */
function esfera(veces) {
  const f = (1 + Math.sqrt(5)) / 2;
  const puntos = [[-1, f, 0], [1, f, 0], [-1, -f, 0], [1, -f, 0], [0, -1, f], [0, 1, f], [0, -1, -f], [0, 1, -f],
    [f, 0, -1], [f, 0, 1], [-f, 0, -1], [-f, 0, 1]].map(unitario);
  let caras = [0, 11, 5, 0, 5, 1, 0, 1, 7, 0, 7, 10, 0, 10, 11, 1, 5, 9, 5, 11, 4, 11, 10, 2, 10, 7, 6, 7, 1, 8, 3, 9, 4, 3, 4, 2,
    3, 2, 6, 3, 6, 8, 3, 8, 9, 4, 9, 5, 2, 4, 11, 6, 2, 10, 8, 6, 7, 9, 8, 1];
  for (let i = 0; i < veces; i++) {
    const mitades = new Map(), nuevas = [];
    const mitad = (a, b) => {
      const clave = a < b ? a * 65536 + b : b * 65536 + a;
      if (!mitades.has(clave)) mitades.set(clave, puntos.push(unitario(mas(puntos[a], puntos[b]))) - 1);
      return mitades.get(clave);
    };
    for (let k = 0; k < caras.length; k += 3) {
      const [a, b, c] = [caras[k], caras[k + 1], caras[k + 2]], ab = mitad(a, b), bc = mitad(b, c), ca = mitad(c, a);
      nuevas.push(a, ab, ca, b, bc, ab, c, ca, bc, ab, bc, ca);
    }
    caras = nuevas;
  }
  return { puntos: new Float32Array(puntos.flat()), caras: new Uint16Array(caras) };
}

// --- Los programas de la tarjeta gráfica

const COMUN = `#version 300 es
precision highp float;
uniform mat3 giros[${GIROS}];
uniform float tiempo, nivel, animo, unido, agitacion, apertura, blanco; // nivel: el volumen de ahora; animo: lo movido que viene todo
uniform vec3 ondas[${ONDAS}]; // segundos que lleva cada una, su fuerza y si va hacia afuera (1) o hacia adentro (-1)
uniform float grupos[5];
const vec3 VIVO = vec3(1., .08, .36), CLARO = vec3(1., .7, .8), VINO = vec3(.62, .03, .4), IMPULSO = vec3(.1, 1., .5);
vec4 mirar(vec3 p) { return vec4(p.xy * ${LENTE.toFixed(2)}, 0., ${LEJOS.toFixed(2)} - p.z); }
float azarDe(vec3 p) { return fract(sin(dot(p, vec3(12.99, 78.23, 37.72))) * 43758.55); }
float ondaEn(vec3 p) {
  float suma = 0., r = length(p);
  for (int i = 0; i < ${ONDAS}; i++) {
    float frente = r - (ondas[i].z > 0. ? ondas[i].x * 1.1 : 1.25 - ondas[i].x * 1.1);
    suma += ondas[i].y * exp(-frente * frente * 60. - ondas[i].x * 1.2);
  }
  return suma;
}
// Una potencia de un número apenas menor que cero no existe, y basta un punto así para que el resplandor deje negra toda la imagen.
float alza(float x, float n) { return pow(clamp(x, 0., 1.), n); }
float vaiven(float x) { return .5 + .5 * sin(x); }
vec3 aclarar(vec3 luz) { return mix(luz, dot(luz, vec3(.45, .3, .3)) * vec3(1.05, .98, 1.02), blanco * .85); }`;

const RUIDO = `
uniform float capa;
uniform highp sampler3D azares; // un cubo de números al azar
float ruido(vec3 q) {
  vec3 i = floor(q), f = q - i;
  return textureLod(azares, (i + f * f * (3. - 2. * f) + .5) / 16., 0.).r * 2. - 1.;
}
// Papel arrugado: los dobleces quedan donde el azar cambia de signo.
vec3 deDoblez(vec3 d) { return d * 1.5 + vec3(0., tiempo * .045, capa * 7.3); }
float doblez(vec3 q) { return 1. - abs(ruido(q)) * 1.5; }`;

const VELO_V = `${COMUN}${RUIDO}
layout(location = 0) in vec3 lugar;
out vec3 n, p, d;
out float sale, onda;
vec3 bulto(vec3 d) {
  vec3 q = deDoblez(d);
  float gorda = doblez(q), fina = doblez(q * 2.7 + 3.1);
  return d * (.84 + capa * .06 + gorda * gorda * .15 + fina * fina * .05 * gorda + .13 * ruido(d * .9 + vec3(4.4, 1. - tiempo * .03, capa * 2.))
    + nivel * .12 * ruido(d * 3. + tiempo * 1.7) + apertura * .2);
}
void main() {
  d = normalize(lugar);
  vec3 a = normalize(cross(d, vec3(.31, .9, .2))), b = cross(d, a);
  vec3 q = bulto(d), qa = bulto(normalize(d + a * .02)) - q, qb = bulto(normalize(d + b * .02)) - q;
  onda = ondaEn(q);
  sale = smoothstep(.3, 1., unido * 1.2 - azarDe(floor(d * 5.)) * .2);
  p = giros[8] * q;
  n = giros[8] * cross(qa, qb);
  gl_Position = mirar(p);
}`;

const VELO_F = `${COMUN}${RUIDO}
in vec3 n, p, d;
in float sale, onda;
out vec4 color;
void main() {
  vec3 q = deDoblez(normalize(d)), cara = n / max(length(n), 1e-6);
  float borde = clamp(1. - abs(dot(cara, normalize(vec3(0., 0., ${LEJOS.toFixed(2)}) - p))), 0., 1.);
  float canto = alza(borde, 3.), filo = alza(borde, 12.);
  float cresta = alza(doblez(q), 22.) + .5 * alza(doblez(q * 2.7 + 3.1), 26.) * max(doblez(q), 0.);
  float brillo = alza(dot(cara, vec3(-.45, .62, .64)), 7.); // la luz que resbala por un pliegue
  vec3 luz = VINO * (canto * .13 + brillo * .07) + VIVO * (filo + cresta * (.1 + .5 * borde)) + CLARO * (filo * filo * 1.9 + cresta * borde * borde * .7)
    + mix(VIVO, CLARO, .5) * onda * (canto * .7 + cresta * .4 + .015);
  float orilla = smoothstep(0., 1., (1. - borde) / max(fwidth(borde), .0001) * .7); // se apaga justo al terminar: así no se ve dentada
  color = vec4(aclarar(luz) * orilla * sale * (gl_FrontFacing ? 1. : .45), 0.);
}`;

const TRAZO_V = `${COMUN}
layout(location = 0) in vec2 esquina;
layout(location = 1) in vec3 a;
layout(location = 2) in vec3 b;
layout(location = 3) in vec4 como; // ancho, brillo, giro, tipo
layout(location = 4) in vec4 mas; // en qué parte de su camino empieza y termina, su azar y su grupo
uniform vec2 tamano; // del lienzo, en puntos de la pantalla
uniform float grosor;
out vec2 en;
flat out vec2 largo;
out float brillo, camino, cerca;
flat out float tipo, azar, vivo;
vec3 colocar(vec3 q, float s) {
  if (tipo < .5) q *= 1. + apertura * .14 + nivel * .035;
  else if (tipo < 2.5) q *= 1. + apertura * .12 + nivel * .05 + .008 * sin(tiempo * 1.1 + q.x * 5.);
  else if (tipo < 3.5) q *= .5 + nivel * 1.1 + agitacion * .3 + .12 * sin(tiempo * 2.3 + azar * 40.);
  else q += (apertura * .3 + nivel * .1 + .03 * sin(tiempo * .7 + azar * 30.)) * normalize(q);
  if (unido < .999) { // antes de despertar, todo está regado; cada trazo llega a su propio tiempo
    float llega = smoothstep(azar * .6, azar * .6 + .4, unido);
    q = mix(q * (1.35 + azar * .9) + .2 * vec3(sin(tiempo * .4 + azar * 40.), cos(tiempo * .5 + azar * 55.), 0.), q, llega);
  }
  return giros[int(como.z + .5)] * q;
}
void main() {
  tipo = como.w; azar = mas.z;
  int grupo = int(mas.w + .5);
  float otro = max(max(max(grupos[0], grupos[1]), max(grupos[2], grupos[3])), grupos[4]);
  vivo = mas.w < -.5 ? 0. : grupos[grupo];
  vec3 pa = colocar(a, mas.x), pb = colocar(b, mas.y);
  vec4 ca = mirar(pa), cb = mirar(pb);
  vec2 sa = ca.xy / ca.w * tamano * .5, sb = cb.xy / cb.w * tamano * .5, d = sb - sa;
  float l = length(d);
  d = l > .001 ? d / l : vec2(1., 0.);
  float ancho = max(como.x * grosor, .8), orilla = ancho * 2.6;
  vec2 punto = mix(sa, sb, esquina.x) + d * (esquina.x * 2. - 1.) * orilla + vec2(-d.y, d.x) * esquina.y * orilla;
  gl_Position = vec4(punto / tamano * 2., 0., 1.);
  en = vec2(mix(-orilla, l + orilla, esquina.x), esquina.y * orilla);
  largo = vec2(l, ancho);
  camino = mix(mas.x, mas.y, esquina.x);
  cerca = smoothstep(-1.1, 1., (pa.z + pb.z) * .5);
  brillo = como.y * min(1., como.x * grosor / .8) * mix(.1, 1., cerca);
  if (tipo > .5 && tipo < 2.5) brillo *= (1. - .45 * otro * (1. - vivo)) * (1. + vivo * 1.3) * (1. + ondaEn(a) * 2.2);
}`;

const TRAZO_F = `${COMUN}
in vec2 en;
flat in vec2 largo;
in float brillo, camino, cerca;
flat in float tipo, azar, vivo;
out vec4 color;
void main() {
  float d = length(vec2(en.x - clamp(en.x, 0., largo.x), en.y)) / largo.y;
  float a = exp(-d * d * 1.7) * brillo, tapa = 0.;
  vec3 luz;
  if (tipo < .5) { // por los anillos pasa la luz de un lado a otro, despacio
    float pasa = vaiven(tiempo * (.4 + azar * .7) + azar * 60. + camino * 5.);
    luz = mix(VINO, VIVO, azar) * mix(.62, 1., pasa) * (.75 + agitacion * .3 + nivel * .4) + CLARO * alza(pasa, 4.) * .22;
  } else if (tipo < 1.5) { // un impulso recorre el nervio, y descansa. Tapa lo de atrás: sumado al magenta se vería blanco
    float ritmo = tiempo * .4 + azar * 5., sorteo = fract(azar * 7.31 + floor(ritmo) * .618);
    float activo = 1. - smoothstep(-.12, .12, sorteo - (.1 + animo * .5 + vivo * .4)); // entra y sale de a poco, no de golpe
    float x = camino - (1.2 - fract(ritmo) * 1.5), pulso = activo * exp(-x * x * 160.) * smoothstep(.15, .5, brillo);
    luz = mix(mix(VIVO, CLARO, .3 * cerca), VINO, camino * .75) * (.8 + agitacion * .4) * (1. - pulso) + IMPULSO * pulso * 3.2;
    tapa = min(1., pulso * 1.5) * exp(-d * d * .9);
  } else if (tipo < 2.5) {
    float late = alza(vaiven(tiempo * (.7 + azar) + azar * 70.), 6.) * (.4 + animo * .4 + vivo * .5);
    luz = mix(mix(VIVO, CLARO, exp(-d * d * 3.)) * (.9 + agitacion * .4), IMPULSO * 1.5, late);
    tapa = late * exp(-d * d * 1.2) * min(1., brillo);
  } else if (tipo < 3.5) luz = mix(CLARO, VIVO, camino) * (1. - camino) * (1.1 + nivel * 1.2 + agitacion * .4);
  else luz = mix(VIVO, CLARO, azar * azar) * (.5 + .5 * alza(vaiven(tiempo * (.4 + azar * .6) + azar * 50.), 2.));
  color = vec4(aclarar(luz) * a, tapa);
}`;

const TELA_V = `#version 300 es
out vec2 uv;
void main() { uv = vec2(gl_VertexID << 1 & 2, gl_VertexID & 2); gl_Position = vec4(uv * 2. - 1., 0., 1.); }`;
const BAJAR_F = `#version 300 es
precision highp float;
in vec2 uv; uniform sampler2D foto; uniform vec2 paso; out vec4 color;
void main() {
  vec3 luz = texture(foto, uv).rgb * .25;
  for (int i = 0; i < 4; i++) luz += texture(foto, uv + paso * vec2(i & 1, i >> 1) * 2. - paso).rgb * .1875;
  color = vec4(clamp(luz, 0., 60.), 0.);
}`;
const SUBIR_F = `#version 300 es
precision highp float;
in vec2 uv; uniform sampler2D foto; uniform vec2 paso; out vec4 color;
void main() {
  vec3 luz = texture(foto, uv).rgb * .25;
  for (int i = -1; i < 2; i += 2) luz += (texture(foto, uv + paso * vec2(i, 0)).rgb + texture(foto, uv + paso * vec2(0, i)).rgb) * .125
    + (texture(foto, uv + paso * vec2(i, 1)).rgb + texture(foto, uv + paso * vec2(i, -1)).rgb) * .0625;
  color = vec4(luz, 0.);
}`;
const FINAL_F = `#version 300 es
precision highp float;
in vec2 uv; uniform sampler2D foto, resplandor; uniform float halo; out vec4 color;
void main() {
  vec3 luz = 1. - exp(-(texture(foto, uv).rgb + texture(resplandor, uv).rgb * halo) * 1.35);
  luz *= smoothstep(1., .84, length(uv * 2. - 1.)); // que nada se corte en el borde del lienzo
  color = vec4(luz, max(luz.r, max(luz.g, luz.b)));
}`;

function programa(gl, vertices, colores) {
  const p = gl.createProgram();
  for (const [tipo, codigo] of [[gl.VERTEX_SHADER, vertices], [gl.FRAGMENT_SHADER, colores]]) {
    const parte = gl.createShader(tipo);
    gl.shaderSource(parte, codigo);
    gl.compileShader(parte);
    if (!gl.getShaderParameter(parte, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(parte));
    gl.attachShader(p, parte);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  const u = {};
  for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
    const { name } = gl.getActiveUniform(p, i);
    u[name.replace("[0]", "")] = gl.getUniformLocation(p, name);
  }
  return { p, u };
}

// --- Cómo está en cada momento

const NADIE = [0, 0, 0, 0, 0];
// `cada`: segundos entre ondas cuando no hay sonido; `sentido`: si salen del centro o entran; `orden`: 1 si los anillos se alinean.
const ESTADOS = {
  dormido: { unido: 0.12, agitacion: 0, apertura: 0, orden: 0, blanco: 0, vueltas: 0.3, cada: 0, sentido: 1, grupos: NADIE },
  reposo: { unido: 1, agitacion: 0.05, apertura: 0, orden: 0, blanco: 0, vueltas: 1, cada: 5, sentido: 1, grupos: NADIE },
  escuchando: { unido: 1, agitacion: 0.12, apertura: 0, orden: 0.7, blanco: 0, vueltas: 0.5, cada: 0, sentido: -1, grupos: [0, 0, 0.8, 0, 0] },
  pensando: { unido: 1, agitacion: 0.8, apertura: 0.05, orden: 0, blanco: 0, vueltas: 2.5, cada: 1.1, sentido: 1, grupos: [0.6, 0, 0.3, 0, 0] },
  hablando: { unido: 1, agitacion: 0.2, apertura: 0, orden: 0.2, blanco: 0, vueltas: 1.2, cada: 0, sentido: 1, grupos: [0, 0, 0.5, 0, 0] },
  soltar: { unido: 1, agitacion: 0.4, apertura: 1, orden: 0.3, blanco: 0, vueltas: 2, cada: 0.6, sentido: -1, grupos: [0, 0, 0, 1, 0] },
  permiso: { unido: 1, agitacion: 0, apertura: 0, orden: 1, blanco: 1, vueltas: 0, cada: 0, sentido: 1, grupos: NADIE },
};

const girarX = (a) => [1, 0, 0, 0, Math.cos(a), Math.sin(a), 0, -Math.sin(a), Math.cos(a)];
const girarY = (a) => [Math.cos(a), 0, -Math.sin(a), 0, 1, 0, Math.sin(a), 0, Math.cos(a)];
const girarZ = (a) => [Math.cos(a), Math.sin(a), 0, -Math.sin(a), Math.cos(a), 0, 0, 0, 1];
/** Un giro después de otro, por columnas como los quiere la tarjeta. */
const por = (a, b) => [0, 1, 2].flatMap((c) => [0, 1, 2].map((f) => a[f] * b[c * 3] + a[3 + f] * b[c * 3 + 1] + a[6 + f] * b[c * 3 + 2]));

let hecho = null; // se calcula una vez, aunque haya dos lienzos
function formas() {
  if (hecho) return hecho;
  const t = new Trazos();
  for (const parte of [anillos, neuronas, estallido, esquirlas]) parte(t);
  return (hecho = { velo: esfera(5), trazos: new Float32Array(t.datos) });
}

/** Todo lo que vive en la tarjeta gráfica. Si ella se reinicia se pierde, y hay que armarlo otra vez. */
function armar(gl) {
  const conRango = gl.getExtension("EXT_color_buffer_float") ?? gl.getExtension("EXT_color_buffer_half_float");
  const { velo, trazos } = formas();
  const pinta = { velo: programa(gl, VELO_V, VELO_F), trazo: programa(gl, TRAZO_V, TRAZO_F),
    bajar: programa(gl, TELA_V, BAJAR_F), subir: programa(gl, TELA_V, SUBIR_F), final: programa(gl, TELA_V, FINAL_F) };

  const cargar = (datos, a = gl.ARRAY_BUFFER) => { gl.bindBuffer(a, gl.createBuffer()); gl.bufferData(a, datos, gl.STATIC_DRAW); };
  const leer = (donde, cuantos, salto = 0, desde = 0, cada = 0) => {
    gl.enableVertexAttribArray(donde);
    gl.vertexAttribPointer(donde, cuantos, gl.FLOAT, false, salto, desde);
    gl.vertexAttribDivisor(donde, cada);
  };
  const deVelo = gl.createVertexArray(), deTrazos = gl.createVertexArray(), vacio = gl.createVertexArray();
  gl.bindVertexArray(deVelo);
  cargar(velo.puntos);
  leer(0, 3);
  cargar(velo.caras, gl.ELEMENT_ARRAY_BUFFER);
  gl.bindVertexArray(deTrazos);
  cargar(new Float32Array([0, -1, 1, -1, 0, 1, 1, 1]));
  leer(0, 2);
  cargar(trazos);
  [[1, 3, 0], [2, 3, 12], [3, 4, 24], [4, 4, 40]].forEach(([donde, cuantos, desde]) => leer(donde, cuantos, 56, desde, 1));
  gl.bindTexture(gl.TEXTURE_3D, gl.createTexture());
  gl.texStorage3D(gl.TEXTURE_3D, 1, gl.R8, 16, 16, 16);
  const azar = dados(5);
  gl.texSubImage3D(gl.TEXTURE_3D, 0, 0, 0, 0, 16, 16, 16, gl.RED, gl.UNSIGNED_BYTE, Uint8Array.from({ length: 4096 }, () => azar() * 256));
  gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); // con alfa 0 se suma; los impulsos, que llevan alfa, tapan

  // El dibujo va primero a una foto con más rango de luz; de ella sale el resplandor, cada vez más chico y más borroso.
  // Sin suavizado de la tarjeta, que tardaba cuatro veces más: cada trazo ya trae sus bordes suaves.
  const nueva = (l) => {
    const foto = gl.createTexture(), marco = gl.createFramebuffer();
    gl.bindTexture(gl.TEXTURE_2D, foto);
    gl.texStorage2D(gl.TEXTURE_2D, 1, conRango ? gl.RGBA16F : gl.RGBA8, l, l);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    for (const eje of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, eje, gl.CLAMP_TO_EDGE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, marco);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, foto, 0);
    return { foto, marco, lado: l };
  };
  const guardadas = new Map(); // la de al abrir y la de conversar: hacerlas de nuevo en cada cambio de tamaño se notaba
  function fotos(lado) {
    if (!guardadas.has(lado)) {
      if (guardadas.size > 1) {
        for (const { foto, marco } of [...guardadas.values()].flat()) { gl.deleteTexture(foto); gl.deleteFramebuffer(marco); }
        guardadas.clear();
      }
      const todas = [nueva(lado)];
      for (let l = lado >> 1; l > 6 && todas.length < 7; l >>= 1) todas.push(nueva(l));
      guardadas.set(lado, todas);
    }
    return guardadas.get(lado);
  }
  return { pinta, deVelo, deTrazos, vacio, fotos, caras: velo.caras.length, cuantos: trazos.length / 14 };
}

/**
 * Dibuja el núcleo en `lienzo`. `nivel()` devuelve el volumen de 0 a 1.
 * Devuelve la función que cambia de estado: `mover("pensando", "cuentas")`. `mover.lugar(grupo)` dice dónde se ve cada uno.
 */
export function crearNucleo(lienzo, nivel) {
  // «low-power»: en las laptops con dos tarjetas deja la potente libre para los modelos.
  const abrir = () => lienzo.getContext("webgl2", { antialias: false, powerPreference: "low-power" });
  let gl = abrir(), pieza = gl && armar(gl);
  if (!gl) return Object.assign(() => {}, { lugar: () => null }); // sin WebGL queda el resplandor de la hoja de estilos

  // Con la PC muy ocupada, Windows o Chrome pueden reiniciar la tarjeta gráfica: el dibujo quedaba en negro hasta abrir la ventana
  // otra vez. Mientras vuelve se ve el resplandor de la hoja de estilos.
  function vigilar() {
    lienzo.addEventListener("webglcontextlost", (evento) => {
      evento.preventDefault(); // sin esto no la devuelven
      pieza = null;
      lienzo.style.visibility = "hidden";
      setTimeout(() => { if (!pieza) estrenar(); }, 4000);
    });
    lienzo.addEventListener("webglcontextrestored", revivir);
  }
  function revivir() {
    try {
      pieza = armar(gl);
    } catch { // se volvió a caer mientras se armaba
      pieza = null;
    }
  }
  /** Si no la devolvieron, con un lienzo nuevo. Si tampoco se puede, se prueba más tarde. */
  function estrenar() {
    const nuevo = lienzo.cloneNode();
    nuevo.style.visibility = "hidden";
    lienzo.replaceWith(nuevo);
    lienzo = nuevo;
    vigilar();
    if ((gl = abrir())) revivir();
    if (!pieza) setTimeout(() => { if (!pieza) estrenar(); }, 15000);
  }
  vigilar();

  const hoja = lienzo.ownerDocument, ventana = hoja.defaultView; // puede estar en la ventanita flotante
  const quieto = matchMedia("(prefers-reduced-motion: reduce)");
  const ahora = { ...ESTADOS.dormido, unido: 0, nivel: 0, promedio: 0, animo: 0, raton: [0, 0] };
  const ondas = new Float32Array(ONDAS * 3), giros = new Float32Array(GIROS * 9), angulos = Array(GIROS).fill(0);
  let meta = ESTADOS.dormido, grupo = -1, tiempo = 0, antes = 0, turno = 0, sinOnda = 0, raton = [0, 0], medido = 0, desde = 0;

  ventana.addEventListener("pointermove", ({ clientX, clientY }) => { // mira hacia donde está el cursor
    const { x, y, width } = lienzo.getBoundingClientRect();
    if (!width) return;
    raton = [(clientX - x) / width - 0.5, (clientY - y) / width - 0.5].map((v) => Math.max(-0.6, Math.min(0.6, v)));
  });
  hoja.addEventListener("pointerleave", () => { raton = [0, 0]; });

  function nace(fuerza) {
    ondas.set([0, fuerza, meta.sentido], turno * 3);
    turno = (turno + 1) % ONDAS;
    sinOnda = 0;
  }

  /** Una pasada por toda la foto: lee `de` y escribe en `a`. */
  function pasada({ p, u }, de, a, sumar) {
    gl.useProgram(p);
    gl.bindFramebuffer(gl.FRAMEBUFFER, a?.marco ?? null);
    gl.viewport(0, 0, a?.lado ?? lienzo.width, a?.lado ?? lienzo.width);
    gl.bindTexture(gl.TEXTURE_2D, de.foto);
    gl.uniform2f(u.paso ?? null, 1 / de.lado, 1 / de.lado);
    if (sumar) gl.enable(gl.BLEND); else gl.disable(gl.BLEND);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  function avanzar(paso) {
    const hacia = (de, a, prisa) => de + (a - de) * (1 - Math.exp(-prisa * paso));
    for (const dato of ["agitacion", "apertura", "orden", "blanco", "vueltas"]) ahora[dato] = hacia(ahora[dato], meta[dato], 3.5);
    ahora.grupos = ahora.grupos.map((v, i) => hacia(v, grupo < 0 ? meta.grupos[i] : i === grupo ? 1 : 0, 4));
    ahora.raton = ahora.raton.map((v, i) => hacia(v, raton[i], 4));
    ahora.unido += Math.max(-paso, Math.min(paso * 0.6, meta.unido - ahora.unido));

    const volumen = nivel() || 0, ritmo = quieto.matches ? 0.12 : 1; // un solo «no es un número» dejaba todo en negro
    ahora.nivel = hacia(ahora.nivel, volumen, volumen > ahora.nivel ? 9 : 3.5); // sigue la voz, sin dar un golpe de luz en cada sílaba
    ahora.promedio = hacia(ahora.promedio, volumen, 3);
    ahora.animo = hacia(ahora.animo, ahora.agitacion + volumen * 0.6, 1.2);
    tiempo += paso * ritmo * (0.8 + ahora.agitacion);
    sinOnda += paso;
    for (let i = 0; i < ondas.length; i += 3) if ((ondas[i] += paso) > VIDA) ondas[i + 1] = 0;
    const golpe = volumen - ahora.promedio; // una sílaba fuerte levanta una onda
    if (!quieto.matches && golpe > 0.06 && sinOnda > 0.45) nace(Math.min(0.9, 0.35 + golpe * 1.5));
    else if (!quieto.matches && meta.cada && sinOnda > meta.cada) nace(meta.cada > 2 ? 0.45 : 0.8);

    const [mx, my] = ahora.raton, suelto = 1 - ahora.orden;
    giros.set(por(girarX(0.12 + my * 0.45), girarY(0.42 * Math.sin(tiempo * 0.13) + mx * 0.6)), 0);
    giros.set(por(girarX(0.1 + my * 0.3), girarY(tiempo * 0.03 + mx * 0.4)), 72);
    for (let i = 1; i < 8; i++) {
      angulos[i] += paso * ritmo * ahora.vueltas * (i % 2 ? 0.045 : -0.06) * (1 + i * 0.15);
      const cae = (i > 5 ? 0.25 : 0.16 + (i * 0.37) % 0.5) * suelto, hacia = i * 2.4 + Math.sin(tiempo * 0.1 + i) * 0.3;
      giros.set(por(por(girarX(cae * Math.cos(hacia) + my * 0.3), girarY(cae * Math.sin(hacia) + mx * 0.4)), girarZ(angulos[i])), i * 9);
    }
  }

  function dibujar(instante) {
    ventana.requestAnimationFrame(dibujar);
    const paso = Math.min((instante - antes) / 1000, 0.1); // cada ventana lleva su propio reloj: por eso empieza en 0
    // Mientras piensa va a la mitad de cuadros: la PC es para el modelo. El detalle no cambia, que se notaba en cada salto.
    if (paso < (meta === ESTADOS.pensando || !hoja.hasFocus() ? 0.03 : 0.012)) return;
    antes = instante;
    avanzar(paso);

    if (!pieza) return;

    // El tamaño del lienzo cambia solo cuando la ventana ya se quedó quieta: al estirarla se borraba en cada cuadro.
    const justo = Math.max(16, Math.round(Math.min(1100, lienzo.clientWidth * Math.min(ventana.devicePixelRatio, 2)) / 4) * 4);
    if (justo !== medido) [medido, desde] = [justo, instante];
    if (lienzo.width !== medido && (instante - desde > 200 || lienzo.width === 300)) lienzo.width = lienzo.height = medido;
    const lado = lienzo.width, { pinta, deVelo, deTrazos, vacio, caras, cuantos } = pieza, todas = pieza.fotos(lado);
    gl.bindFramebuffer(gl.FRAMEBUFFER, todas[0].marco);
    gl.viewport(0, 0, lado, lado);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    for (const { p, u } of [pinta.velo, pinta.trazo]) {
      gl.useProgram(p);
      for (const dato of ["nivel", "animo", "unido", "agitacion", "apertura", "blanco"]) gl.uniform1f(u[dato] ?? null, ahora[dato]);
      gl.uniform1f(u.tiempo, tiempo);
      gl.uniform1fv(u.grupos ?? null, ahora.grupos);
      gl.uniform3fv(u.ondas, ondas);
      gl.uniformMatrix3fv(u.giros, false, giros);
      if (p === pinta.velo.p) {
        gl.bindVertexArray(deVelo);
        for (const capa of [0, 1]) {
          gl.uniform1f(u.capa, capa);
          gl.drawElements(gl.TRIANGLES, caras, gl.UNSIGNED_SHORT, 0);
        }
      } else {
        gl.bindVertexArray(deTrazos);
        gl.uniform2f(u.tamano, lado, lado);
        gl.uniform1f(u.grosor, lado / 620);
        gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, cuantos);
      }
    }
    gl.bindVertexArray(vacio);
    for (let i = 1; i < todas.length; i++) pasada(pinta.bajar, todas[i - 1], todas[i], false);
    for (let i = todas.length - 1; i > 1; i--) pasada(pinta.subir, todas[i], todas[i - 1], true);
    gl.useProgram(pinta.final.p);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, todas[1].foto);
    gl.activeTexture(gl.TEXTURE0);
    gl.uniform1i(pinta.final.u.resplandor, 1);
    gl.uniform1f(pinta.final.u.halo, 0.2 + ahora.nivel * 0.12);
    pasada(pinta.final, todas[0], null, false);
    if (lienzo.style.visibility) lienzo.style.visibility = ""; // ya hay algo que mostrar
    lienzo.parentElement.style.setProperty("--nivel", ahora.nivel.toFixed(3));
  }
  ventana.requestAnimationFrame(dibujar);

  /** Dónde se ve un grupo, en partes del lienzo (0 a 1), para que un rótulo lo señale. */
  function lugar(nombre) {
    const [x, y, z] = LUGARES[GRUPOS.indexOf(nombre)], [px, py, pz] = [0, 1, 2].map((f) => giros[f] * x + giros[3 + f] * y + giros[6 + f] * z);
    return [0.5 + px * LENTE / 2 / (LEJOS - pz), 0.5 - py * LENTE / 2 / (LEJOS - pz)];
  }

  return Object.assign((estado, nombre) => {
    meta = ESTADOS[estado] ?? ESTADOS.reposo;
    grupo = GRUPOS.indexOf(nombre);
  }, { lugar });
}
