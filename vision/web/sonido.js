// El micrófono y el altavoz. Todo pasa dentro de esta PC: la página no puede conectarse a ningún otro lado.

const HERCIOS = 16000; // lo que usan los modelos que escuchan
const SILENCIO_FINAL = 1.1; // segundos callado para dar por terminada la frase
const ESPERA = 8; // segundos sin oír nada antes de rendirse
const MAXIMO = 60;
const ANTES = 0.3; // segundos que se guardan de antes de empezar a hablar, para no cortar la primera sílaba

function volumen(muestras) {
  let suma = 0;
  for (const m of muestras) suma += m * m;
  return Math.sqrt(suma / muestras.length);
}

function hacerWav(trozos, hercios) {
  const muestras = trozos.reduce((n, t) => n + t.length, 0);
  const datos = new DataView(new ArrayBuffer(44 + muestras * 2));
  const letras = (lugar, texto) => [...texto].forEach((c, i) => datos.setUint8(lugar + i, c.charCodeAt()));
  letras(0, "RIFF");
  datos.setUint32(4, 36 + muestras * 2, true);
  letras(8, "WAVEfmt ");
  datos.setUint32(16, 16, true);
  datos.setUint16(20, 1, true); // sin comprimir
  datos.setUint16(22, 1, true); // un canal
  datos.setUint32(24, hercios, true);
  datos.setUint32(28, hercios * 2, true);
  datos.setUint16(32, 2, true);
  datos.setUint16(34, 16, true);
  letras(36, "data");
  datos.setUint32(40, muestras * 2, true);
  let lugar = 44;
  for (const trozo of trozos) {
    for (const m of trozo) {
      datos.setInt16(lugar, Math.max(-1, Math.min(1, m)) * 32767, true);
      lugar += 2;
    }
  }
  return datos.buffer;
}

export class Microfono {
  solo = true; // termina por su cuenta cuando la persona se queda callada
  nombre = ""; // el del micrófono que eligió Windows
  #apertura = null;
  #toma = null; // la grabación en curso
  #nivel = 0;
  #ruido = 0.01; // lo que se oye cuando nadie habla; se va ajustando
  #cuarto = null; // los volúmenes, mientras mide el ruido

  /** Para conversar, el navegador limpia el sonido y le sube el volumen. Para copiar una voz hace falta tal cual es: `fiel`. */
  constructor({ hercios = HERCIOS, fiel = false } = {}) {
    Object.assign(this, { hercios, fiel });
  }

  /** Cuánto ruido hay sin que nadie hable, para distinguir después una voz baja. */
  async oirElCuarto(segundos) {
    await this.#abrir();
    this.#cuarto = [];
    await new Promise((seguir) => setTimeout(seguir, segundos * 1000));
    const oidos = this.#cuarto.sort((a, b) => a - b);
    this.#cuarto = null;
    return (this.#ruido = oidos[oidos.length >> 1] ?? this.#ruido); // el del medio: un golpe suelto no cuenta
  }

  nivel() {
    return this.#toma ? this.#nivel : 0;
  }

  /** Lo último que oyó, para dibujarlo. Con null no está escuchando. */
  onda() {
    return this.#toma?.trozos.at(-1) ?? null;
  }

  /** Devuelve el WAV, null si no se oyó a nadie, o undefined si se canceló. Antes de hablar `minimo` segundos, espera más callado. */
  grabar({ espera = ESPERA, silencio = SILENCIO_FINAL, minimo = 0 } = {}) {
    this.cancelar();
    return new Promise((fin, fallar) => {
      const toma = (this.#toma = { trozos: [], conVoz: 0, callado: 0, hablado: 0, total: 0, oyo: false, espera, silencio, minimo, fin });
      this.#abrir().catch((error) => {
        if (this.#toma === toma) this.#toma = null;
        fallar(error);
      });
    });
  }

  terminar() {
    const toma = this.#toma;
    if (!toma?.total) this.solo = true; // soltaron la tecla antes de que abriera el micrófono
    else this.#cerrarToma(toma.oyo ? hacerWav(toma.trozos, this.hercios) : null);
  }

  cancelar() {
    this.#cerrarToma(undefined);
  }

  /** Apaga el micrófono de verdad: Windows deja de mostrar que está en uso. */
  cerrar() {
    this.cancelar();
    this.#apertura?.then(({ entrada, contexto }) => {
      entrada.getTracks().forEach((pista) => pista.stop());
      contexto.close();
    }, () => {});
    this.#apertura = null;
  }

  #cerrarToma(resultado) {
    const toma = this.#toma;
    this.#toma = null;
    this.#nivel = 0;
    toma?.fin(resultado);
  }

  #abrir() {
    this.#apertura ??= this.#iniciar();
    this.#apertura.catch(() => { this.#apertura = null; }); // para poder intentarlo otra vez
    return this.#apertura;
  }

  async #iniciar() {
    const entrada = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: !this.fiel, noiseSuppression: !this.fiel, autoGainControl: !this.fiel },
    });
    this.nombre = entrada.getAudioTracks()[0].label;
    const contexto = new AudioContext({ sampleRate: this.hercios });
    await contexto.audioWorklet.addModule("grabadora.js");
    const nodo = new AudioWorkletNode(contexto, "grabadora");
    nodo.port.onmessage = ({ data }) => this.#recibir(data);
    contexto.createMediaStreamSource(entrada).connect(nodo);
    return { entrada, contexto };
  }

  #recibir(trozo) {
    this.#cuarto?.push(volumen(trozo));
    const toma = this.#toma;
    if (!toma) return;
    const segundos = trozo.length / this.hercios;
    const fuerza = volumen(trozo);
    const habla = fuerza > Math.max(this.fiel ? 0.002 : 0.012, this.#ruido * 3);
    if (!habla) this.#ruido += (fuerza - this.#ruido) * 0.05;
    this.#nivel = Math.min(1, fuerza * (this.fiel ? 14 : 7)); // sin que el navegador le suba el volumen, llega más bajo
    toma.total += segundos;
    toma.conVoz = habla ? toma.conVoz + segundos : Math.max(0, toma.conVoz - segundos / 4);
    toma.callado = habla ? 0 : toma.callado + segundos;
    if (toma.oyo && habla) toma.hablado += segundos;
    toma.oyo ||= toma.conVoz > 0.18; // un golpe en la mesa dura menos
    toma.trozos.push(trozo);
    if (!toma.oyo) toma.trozos.splice(0, toma.trozos.length - Math.ceil((ANTES + 0.2) / segundos));
    const callo = this.solo && (toma.oyo ? toma.callado > (toma.hablado < toma.minimo ? 2.5 : toma.silencio) : toma.total > toma.espera);
    if (callo || (toma.oyo && toma.total > MAXIMO)) this.terminar();
  }
}

export class Altavoz {
  #contexto = null;
  #cola = [];
  #sonando = null;
  #tanda = 0; // cambia al callarse: lo que se pidió antes ya no suena
  #muestras = new Float32Array(512);

  /** `pedirAudio(texto, voz)` devuelve un WAV; `alTerminar` se llama cuando ya no queda nada por decir. Si es `natural()`, suena sin eco. */
  constructor(pedirAudio, alTerminar, natural = () => false) {
    Object.assign(this, { pedirAudio, alTerminar, natural });
  }

  get hablando() {
    return this.#cola.length > 0 || this.#sonando !== null;
  }

  onda() {
    if (!this.#sonando) return null;
    this.medidor.getFloatTimeDomainData(this.#muestras);
    return this.#muestras;
  }

  nivel() {
    const onda = this.onda();
    return onda ? Math.min(1, volumen(onda) * 4.5) : 0;
  }

  /** Un eco muy corto que vuelve sobre sí mismo: le da a la voz un tono metálico. */
  #preparar() {
    const c = (this.#contexto = new AudioContext());
    this.entrada = c.createGain();
    this.medidor = c.createAnalyser();
    this.medidor.fftSize = 512;
    const eco = c.createDelay(0.05), vuelta = c.createGain(), mezcla = c.createGain(), final = c.createDynamicsCompressor();
    eco.delayTime.value = 0.009;
    vuelta.gain.value = 0.38;
    mezcla.gain.value = 0.45;
    this.directa = final;
    this.entrada.connect(final);
    this.entrada.connect(eco).connect(vuelta).connect(eco);
    eco.connect(mezcla).connect(final);
    final.connect(this.medidor).connect(c.destination);
  }

  /** Dos notas cortas y suaves: «te oí», sin tener que mirar la ventana. */
  pitar() {
    if (!this.#contexto) this.#preparar();
    const c = this.#contexto;
    [660, 880].forEach((hercios, i) => {
      const nota = c.createOscillator(), fuerza = c.createGain(), cuando = c.currentTime + i * 0.07;
      nota.frequency.value = hercios;
      fuerza.gain.setValueAtTime(0.05, cuando);
      fuerza.gain.exponentialRampToValueAtTime(0.0001, cuando + 0.12);
      nota.connect(fuerza).connect(c.destination);
      nota.start(cuando);
      nota.stop(cuando + 0.12);
    });
  }

  /** Pide el audio enseguida, aunque todavía esté sonando la frase anterior: así no hay pausas entre frases. */
  decir(texto, voz) {
    if (!this.#contexto) this.#preparar();
    const audio = this.pedirAudio(texto, voz).then((wav) => this.#contexto.decodeAudioData(wav));
    audio.catch(() => {}); // se atiende al llegar su turno
    this.#cola.push(audio);
    if (!this.#sonando) this.#seguir(this.#tanda);
  }

  async #seguir(tanda) {
    this.#sonando = {};
    while (tanda === this.#tanda && this.#cola.length) {
      try {
        const audio = await this.#cola.shift();
        if (tanda !== this.#tanda) return;
        await this.#sonar(audio);
      } catch (error) {
        console.warn("No se pudo decir una frase:", error);
      }
    }
    if (tanda !== this.#tanda) return;
    this.#sonando = null;
    this.alTerminar();
  }

  async #sonar(audio) {
    await this.#contexto.resume();
    const fuente = this.#contexto.createBufferSource();
    fuente.buffer = audio;
    const natural = this.natural(); // con la voz de la persona, el eco y el tono grave la harían sonar a otra
    fuente.playbackRate.value = natural ? 1 : 0.96;
    fuente.connect(natural ? this.directa : this.entrada);
    this.#sonando = fuente;
    await new Promise((resolver) => {
      fuente.onended = resolver;
      fuente.start();
    });
  }

  callar() {
    this.#tanda++;
    this.#cola = [];
    this.#sonando?.stop?.();
    this.#sonando = null;
  }
}
