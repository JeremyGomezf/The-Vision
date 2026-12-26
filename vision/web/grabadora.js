// Corre en el hilo de audio del navegador: junta el sonido en trozos y los pasa a la página.
registerProcessor("grabadora", class extends AudioWorkletProcessor {
  constructor() {
    super();
    this.trozo = new Float32Array(512);
    this.lleno = 0;
  }

  process([entrada]) {
    for (const muestra of entrada[0] ?? []) {
      this.trozo[this.lleno++] = muestra;
      if (this.lleno === this.trozo.length) {
        this.port.postMessage(this.trozo.slice());
        this.lleno = 0;
      }
    }
    return true;
  }
});
