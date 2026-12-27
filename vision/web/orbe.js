// La esfera de puntos: una malla que vibra con la voz, polvo fino entre medio, un corazón de luz y motas alrededor.

const ONDAS = 7; // cuántas pueden cruzar la esfera a la vez
const VIDA = 2.4; // segundos que dura cada una

const VERTICES = `
attribute vec4 punto; // dónde va y de qué parte es: 0 malla, 1 polvo, 2 corazón, 3 motas
uniform float tiempo, giro, nivel, agitacion, radio, tamano, unido, encima;
uniform vec2 raton;
uniform vec4 ondas[${ONDAS}]; // hacia dónde nace, con la fuerza como largo, y cuántos segundos lleva
varying float brillo, cerca;

float vaiven(vec3 p, float t) { return sin(p.x * 3.1 + t) * sin(p.y * 2.7 - t * 1.3) * sin(p.z * 3.7 + t * .7); }
mat2 girar(float a) { return mat2(cos(a), sin(a), -sin(a), cos(a)); }

void main() {
  float parte = punto.w, largo = length(punto.xyz);
  float azar = fract(sin(dot(punto.xyz, vec3(12.99, 78.23, 37.72))) * 43758.55);
  bool malla = parte < .5, polvo = parte > .5 && parte < 1.5, corazon = parte > 1.5 && parte < 2.5;
  vec3 d = punto.xyz / largo;
  d.xz *= girar((malla || polvo ? giro : corazon ? giro * -2.2 : giro * (.5 + azar)) - raton.x * .5);
  d.yz *= girar(.34 + raton.y * .4);

  float onda = 0.;
  for (int i = 0; i < ${ONDAS}; i++) {
    float fuerza = length(ondas[i].xyz);
    if (fuerza > .001) {
      float frente = acos(clamp(dot(d, ondas[i].xyz / fuerza), -1., 1.)) - ondas[i].w * 2.1;
      onda += fuerza * smoothstep(0., .3, ondas[i].w) * exp(-frente * frente * 15. - ondas[i].w * 1.1);
    }
  }
  float empuje = .022 * vaiven(d * 1.2, tiempo * .6) + agitacion * .07 * vaiven(d * 3.3, tiempo * 1.6)
    + nivel * .22 * vaiven(d * 2.1, tiempo * 2.);
  float lejania = largo * radio * (1. + .014 * sin(tiempo * 1.2));
  if (corazon) lejania *= 1. + nivel * .9 + agitacion * .25 + .08 * sin(tiempo * 1.2);
  else if (malla || polvo) lejania += empuje + min(onda, 1.) * .1 + (polvo ? (azar - .5) * .05 : 0.);
  vec3 p = d * lejania;

  // Dormida es una nube de puntos sueltos; al despertar, cada uno llega a su lugar a su propio tiempo.
  vec3 suelto = d * (.55 + azar * 1.15) + .16 * vec3(sin(tiempo * .5 + azar * 40.), cos(tiempo * .4 + azar * 55.), 0.);
  p = mix(suelto, p, smoothstep(azar * .55, azar * .55 + .45, unido));

  float lejos = p.z + 3.4;
  gl_Position = vec4(p.xy * 2.15 / lejos, 0., 1.);
  float toque = encima * exp(-9. * dot(gl_Position.xy - raton * 2., gl_Position.xy - raton * 2.));
  cerca = smoothstep(1.05, -1.05, p.z);
  brillo = mix(.1, 1., cerca) * (.72 + .28 * sin(tiempo * 2.1 + azar * 44.)) + (onda * 1.5 + toque * .5) * (.25 + cerca);
  brillo *= malla ? 1. : polvo ? .7 : corazon ? .6 + nivel * .8 + agitacion * .3 : .5;
  brillo *= smoothstep(1., .74, length(gl_Position.xy)); // que nada se corte en el borde del lienzo
  float talla = malla ? 1. : polvo ? .52 : corazon ? .7 : .45 + azar * .5;
  gl_PointSize = tamano * talla * (.75 + azar * .5) * (1. + nivel * .5 + onda * .7) / lejos;
}`;

const COLOR = `
precision mediump float;
uniform vec3 color, fondo;
uniform float fuerza, redondo;
varying float brillo, cerca;
void main() {
  float a = brillo * fuerza;
  if (redondo > .5) {
    float r = length(gl_PointCoord - .5);
    a *= .45 * smoothstep(.5, .1, r) + .75 * smoothstep(.27, .12, r); // un punto nítido con su resplandor
  }
  vec3 tono = mix(fondo, color, smoothstep(.15, .75, cerca));
  tono = mix(tono, vec3(1., .96, .86), clamp(brillo - 1.05, 0., .75)); // lo más encendido tira a blanco
  gl_FragColor = vec4(tono * a, a);
}`;

const ORO = [0.96, 0.69, 0.22], VERDE = [0.12, 0.5, 0.38];
const FRENTE = () => [0, 0, -1], ATRAS = () => [0, 0, 1], CUALQUIERA = () => unitario([0, 0, 0].map(() => Math.random() - 0.5));
// `cada`: segundos entre ondas cuando no hay sonido; `nacen`: de dónde salen.
const ESTADOS = {
  dormido: { color: [0.5, 0.55, 0.51], fondo: [0.2, 0.3, 0.26], agitacion: 0, vueltas: 0.05, radio: 0.8, unido: 0, cada: 0, fuerza: 0, nacen: FRENTE },
  reposo: { color: ORO, fondo: VERDE, agitacion: 0, vueltas: 0.1, radio: 0.86, unido: 1, cada: 4.5, fuerza: 0.3, nacen: CUALQUIERA },
  escuchando: { color: [1, 0.9, 0.7], fondo: [0.2, 0.62, 0.48], agitacion: 0.1, vueltas: 0.05, radio: 0.8, unido: 1, cada: 0, fuerza: 0, nacen: ATRAS },
  pensando: { color: ORO, fondo: VERDE, agitacion: 0.75, vueltas: 0.65, radio: 0.8, unido: 1, cada: 0.42, fuerza: 0.75, nacen: CUALQUIERA },
  hablando: { color: [1, 0.77, 0.32], fondo: VERDE, agitacion: 0.12, vueltas: 0.18, radio: 0.86, unido: 1, cada: 0, fuerza: 0, nacen: FRENTE },
  soltar: { color: [1, 0.85, 0.55], fondo: [0.2, 0.62, 0.48], agitacion: 0.3, vueltas: 0.9, radio: 0.94, unido: 1, cada: 0.5, fuerza: 0.6, nacen: ATRAS },
  permiso: { color: [0.96, 0.4, 0.3], fondo: [0.4, 0.09, 0.09], agitacion: 0, vueltas: 0.03, radio: 0.82, unido: 1, cada: 1.8, fuerza: 0.45, nacen: FRENTE },
};

function unitario(v) {
  const largo = Math.hypot(...v) || 1;
  return v.map((x) => x / largo);
}

/** Parte cada triángulo de un icosaedro en cuatro, `veces` veces, y devuelve los puntos y las aristas. */
function gema(veces) {
  const t = (1 + Math.sqrt(5)) / 2;
  const puntos = [[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
    [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]].map(unitario);
  let caras = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6],
    [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]];
  const mitades = new Map();
  const mitad = (a, b) => {
    const clave = a < b ? `${a},${b}` : `${b},${a}`;
    if (!mitades.has(clave)) mitades.set(clave, puntos.push(unitario(puntos[a].map((x, i) => x + puntos[b][i]))) - 1);
    return mitades.get(clave);
  };
  for (let i = 0; i < veces; i++) {
    caras = caras.flatMap(([a, b, c]) => {
      const [ab, bc, ca] = [mitad(a, b), mitad(b, c), mitad(c, a)];
      return [[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]];
    });
  }
  const aristas = new Set(caras.flatMap(([a, b, c]) => [[a, b], [b, c], [c, a]].map((l) => l.sort((x, y) => x - y).join())));
  return { puntos, aristas: new Uint16Array([...aristas].flatMap((l) => l.split(",").map(Number))) };
}

/** Puntos repartidos por igual en una esfera (cada uno gira el ángulo áureo), a la distancia que diga `largo()`. */
function nube(cuantos, parte, largo) {
  return Array.from({ length: cuantos }, (_, i) => {
    const y = 1 - (2 * i + 1) / cuantos, ancho = Math.sqrt(1 - y * y), l = largo();
    return [Math.cos(i * 2.39996) * ancho * l, y * l, Math.sin(i * 2.39996) * ancho * l, parte];
  });
}

function programa(gl) {
  const p = gl.createProgram();
  for (const [tipo, codigo] of [[gl.VERTEX_SHADER, VERTICES], [gl.FRAGMENT_SHADER, COLOR]]) {
    const parte = gl.createShader(tipo);
    gl.shaderSource(parte, codigo);
    gl.compileShader(parte);
    gl.attachShader(p, parte);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  return p;
}

/** Dibuja la esfera en `lienzo`. `nivel()` devuelve el volumen de 0 a 1. Devuelve la función que cambia de estado. */
export function crearOrbe(lienzo, nivel) {
  // «low-power»: en las laptops con dos tarjetas deja la potente libre para los modelos.
  const gl = lienzo.getContext("webgl", { antialias: true, powerPreference: "low-power" });
  if (!gl) return () => {}; // sin WebGL queda el resplandor de la hoja de estilos
  const p = programa(gl);
  const u = Object.fromEntries(["tiempo", "giro", "nivel", "agitacion", "radio", "tamano", "unido", "encima", "raton", "ondas",
    "color", "fondo", "fuerza", "redondo"].map((nombre) => [nombre, gl.getUniformLocation(p, nombre)]));
  const { puntos, aristas } = gema(3);
  const todos = [
    ...puntos.map((v) => [...v, 0]),
    ...nube(1500, 1, () => 1),
    ...nube(320, 2, () => 0.08 + 0.3 * Math.sqrt(Math.random())),
    ...nube(200, 3, () => 1.2 + 0.45 * Math.random()),
  ];
  gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(todos.flat()), gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, aristas, gl.STATIC_DRAW);
  const punto = gl.getAttribLocation(p, "punto");
  gl.enableVertexAttribArray(punto);
  gl.vertexAttribPointer(punto, 4, gl.FLOAT, false, 0, 0);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);

  const hoja = lienzo.ownerDocument, ventana = hoja.defaultView; // puede estar en la ventanita flotante
  const quieto = matchMedia("(prefers-reduced-motion: reduce)");
  const ahora = { ...ESTADOS.dormido, nivel: 0, promedio: 0, raton: [0, 0], encima: 0 };
  const ondas = new Float32Array(ONDAS * 4);
  let meta = ESTADOS.dormido, tiempo = 0, giro = 0, antes = performance.now(), turno = 0, sinOnda = 0;
  let raton = [0, 0], encima = false;

  ventana.addEventListener("pointermove", ({ clientX, clientY }) => { // mira hacia donde está el cursor
    const { x, y, width } = lienzo.getBoundingClientRect();
    raton = [(clientX - x) / width - 0.5, 0.5 - (clientY - y) / width].map((v) => Math.max(-0.5, Math.min(0.5, v)));
    encima = Math.hypot(...raton) < 0.4;
  });
  hoja.addEventListener("pointerleave", () => { raton = [0, 0]; encima = false; });

  function nace(fuerza) {
    ondas.set([...meta.nacen().map((v) => v * fuerza), 0], turno * 4);
    turno = (turno + 1) % ONDAS;
    sinOnda = 0;
  }

  function dibujar(instante) {
    ventana.requestAnimationFrame(dibujar);
    const paso = Math.min((instante - antes) / 1000, 0.1);
    // Unos 60 cuadros por segundo aunque la pantalla admita más, y la mitad si nadie la está mirando.
    if (paso < (meta === ESTADOS.reposo && !hoja.hasFocus() ? 0.03 : 0.012)) return;
    antes = instante;
    const hacia = (de, a, prisa) => de + (a - de) * (1 - Math.exp(-prisa * paso));
    for (const dato of ["agitacion", "vueltas", "radio"]) ahora[dato] = hacia(ahora[dato], meta[dato], 4);
    for (const dato of ["color", "fondo"]) ahora[dato] = ahora[dato].map((c, i) => hacia(c, meta[dato][i], 5));
    ahora.raton = ahora.raton.map((v, i) => hacia(v, raton[i], 5));
    ahora.encima = hacia(ahora.encima, encima ? 1 : 0, 6);
    ahora.unido += Math.max(-paso, Math.min(paso * 0.55, meta.unido - ahora.unido));

    const volumen = nivel(), ritmo = quieto.matches ? 0.15 : 1;
    ahora.nivel = hacia(ahora.nivel, volumen, volumen > ahora.nivel ? 22 : 7); // sube rápido y baja suave
    ahora.promedio = hacia(ahora.promedio, volumen, 3);
    tiempo += paso * ritmo * (0.8 + ahora.agitacion * 1.4);
    giro += paso * ritmo * ahora.vueltas;
    sinOnda += paso;
    for (let i = 0; i < ondas.length; i += 4) {
      ondas[i + 3] += paso;
      if (ondas[i + 3] > VIDA) ondas.fill(0, i, i + 4);
    }
    const golpe = volumen - ahora.promedio; // cada sílaba fuerte levanta una onda
    if (!quieto.matches && golpe > 0.06 && sinOnda > 0.15) nace(Math.min(1, 0.35 + golpe * 2));
    else if (!quieto.matches && meta.cada && sinOnda > meta.cada) nace(meta.fuerza);

    const lado = Math.round(lienzo.clientWidth * Math.min(ventana.devicePixelRatio, 2));
    if (lienzo.width !== lado) lienzo.width = lienzo.height = lado;
    gl.viewport(0, 0, lado, lado);
    gl.clear(gl.COLOR_BUFFER_BIT);
    for (const dato of ["nivel", "agitacion", "radio", "unido", "encima"]) gl.uniform1f(u[dato], ahora[dato]);
    for (const dato of ["color", "fondo"]) gl.uniform3fv(u[dato], ahora[dato]);
    gl.uniform2fv(u.raton, ahora.raton);
    gl.uniform4fv(u.ondas, ondas);
    gl.uniform1f(u.tiempo, tiempo);
    gl.uniform1f(u.giro, giro);
    gl.uniform1f(u.tamano, lado * 0.04);
    gl.uniform1f(u.redondo, 0);
    gl.uniform1f(u.fuerza, (0.2 + ahora.nivel * 0.2) * Math.max(0, ahora.unido * 2 - 1)); // las líneas, cuando ya hay esfera
    gl.drawElements(gl.LINES, aristas.length, gl.UNSIGNED_SHORT, 0);
    gl.uniform1f(u.redondo, 1);
    gl.uniform1f(u.fuerza, 1);
    gl.drawArrays(gl.POINTS, 0, todos.length);
    lienzo.parentElement.style.setProperty("--nivel", ahora.nivel.toFixed(3));
  }
  ventana.requestAnimationFrame(dibujar);
  return (estado) => { meta = ESTADOS[estado] ?? ESTADOS.reposo; };
}
