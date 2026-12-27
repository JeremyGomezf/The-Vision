import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from vision import computadora, config, motor


class Ollama(BaseHTTPRequestHandler):
    """Responde lo mismo que el de verdad y anota lo que le piden."""

    pedidos = []
    descarga = []
    contesta = {}  # {ruta: lo que responde}
    soltando = 0  # cuántas veces más dirá que el modelo sigue cargado

    def log_message(self, *_):
        pass

    def _responder(self, *lineas):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"".join(json.dumps(linea).encode() + b"\n" for linea in lineas))

    def do_GET(self):
        if self.path == "/api/ps":
            self.pedidos.append(("/api/ps", {}))
            Ollama.soltando -= 1
            self._responder({"models": [{"name": "b:4b"}] if Ollama.soltando >= 0 else []})
        else:
            self._responder({"models": [{"name": "a:latest"}, {"name": "b:4b"}]})

    def do_POST(self):
        self.pedidos.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self._responder(*(self.descarga if self.path == "/api/pull" else [self.contesta.get(self.path, {})]))


class Motor(unittest.TestCase):
    def setUp(self):
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        parche = patch.multiple(
            config, OLLAMA=f"http://127.0.0.1:{servidor.server_port}", MODELOS={"general": "b:4b", "revisor": "b:4b"})
        parche.start()
        self.addCleanup(parche.stop)
        Ollama.pedidos.clear()

    def test_que_hay_instalado(self):
        self.assertEqual(motor.instalados(), {"a", "b:4b"})
        with patch.object(config, "OLLAMA", "http://127.0.0.1:9"):
            self.assertIsNone(motor.instalados())

    def test_usa_los_modelos_que_ya_estan(self):
        """El que falta se cambia por el mejor de los que hay. Solo falta algo si no hay ninguno que converse."""
        def elegir(*hay, **pedidos):
            with patch.object(config, "MODELOS", {"embeddings": "embeddinggemma", **pedidos}):
                return motor.elegir(set(hay)), {rol: m for rol, m in config.MODELOS.items() if rol != "embeddings"}

        pedidos = {"general": "gemma4:e4b", "codigo": "gpt-oss:20b", "oido": "gemma4:e4b"}
        dos = "gemma4:e2b", "embeddinggemma"
        self.assertEqual(elegir(*dos, **pedidos), ([], dict.fromkeys(pedidos, "gemma4:e2b")))
        self.assertEqual(elegir("gemma4:e4b", "gpt-oss:20b", *dos, **pedidos), ([], pedidos))
        # Otro cualquiera también conversa, pero para oír hace falta uno que entienda audio.
        self.assertEqual(elegir("otro:4b", *dos, **pedidos)[1]["general"], "gemma4:e2b")
        self.assertEqual(elegir("otro:4b", "embeddinggemma", **pedidos), ([], dict.fromkeys(pedidos, "otro:4b")))
        self.assertEqual(elegir("embeddinggemma", **pedidos)[0], ["gemma4:e4b"])
        self.assertEqual(elegir(**pedidos)[0], ["gemma4:e4b", "embeddinggemma"])

    def test_arma_su_propio_modelo(self):
        """Con nuestro nombre y nuestra identidad, a partir del que conversa. Los demás papeles no cambian."""
        identidad = config.IDENTIDAD.read_text(encoding="utf-8").strip()
        hecho = {"details": {"parent_model": "b:4b"}, "system": identidad}
        for contesta, lo_arma, queda in (
            ({"/api/create": {"status": "success"}}, True, "the-vision"),  # la primera vez
            ({"/api/show": hecho}, False, "the-vision"),  # ya estaba
            ({"/api/show": hecho | {"system": "Eres otra."}, "/api/create": {"status": "success"}}, True, "the-vision"),
            ({"/api/show": {"details": {"parent_model": "a"}, "system": identidad}, "/api/create": {"status": "success"}}, True, "the-vision"),
            ({}, True, "b:4b"),  # si no se puede, sigue con el de base
        ):
            modelos = {"general": "b:4b", "oido": "b:4b", "codigo": "otro", "embeddings": "e"}
            with self.subTest(contesta), patch.object(config, "MODELOS", modelos), patch.object(Ollama, "contesta", contesta):
                Ollama.pedidos.clear()
                motor.hacer_propio()
                self.assertEqual(modelos, {"general": queda, "oido": queda, "codigo": "otro", "embeddings": "e"})
                armados = [datos for ruta, datos in Ollama.pedidos if ruta == "/api/create"]
                self.assertEqual([(a["model"], a["from"], a["system"]) for a in armados], [("the-vision", "b:4b", identidad)] * lo_arma)
        Ollama.pedidos.clear()
        with patch.object(config, "MODELOS", {"general": "the-vision"}):
            motor.hacer_propio()
        self.assertEqual(Ollama.pedidos, [])
        with patch.object(config, "MODELOS", {"general": "b:4b"}):  # si borraron el de base, el propio sigue sirviendo
            self.assertEqual(motor.elegir({"the-vision"}), [])
            self.assertEqual(config.MODELOS["general"], "the-vision")

    def test_carga_con_el_mismo_contexto_que_usa_al_conversar(self):
        motor.cargar("b:4b")  # con otro, Ollama lo cargaría de nuevo en la primera pregunta
        self.assertEqual(Ollama.pedidos, [("/api/generate", {"model": "b:4b", "options": {"num_ctx": config.CONTEXTO}, "keep_alive": "30m"})])

    def test_al_salir_descarga_cada_modelo_una_vez(self):
        motor.soltar()
        self.assertEqual(Ollama.pedidos, [("/api/generate", {"model": "b:4b", "keep_alive": 0})])

    def test_si_la_memoria_esta_casi_llena_empieza_de_cero(self):
        with patch.object(computadora, "memoria") as memoria:
            # Recién empieza, o hay de sobra, o no se sabe, o todavía están conversando.
            for turnos, hay, en_pausa in (9, (1, 16), True), (10, (8, 16), True), (10, None, True), (10, (1, 16), False):
                memoria.return_value = hay
                self.assertFalse(motor.aliviar(turnos, en_pausa))
            self.assertEqual(Ollama.pedidos, [])
            for hay, en_pausa in ((1, 16), True), ((0.5, 16), False):
                Ollama.pedidos.clear()
                memoria.return_value, Ollama.soltando = hay, 2
                self.assertTrue(motor.aliviar(10, en_pausa))
                suelta, *mira, carga = Ollama.pedidos  # no lo carga otra vez hasta que termina de soltarlo
                self.assertEqual((suelta[1]["keep_alive"], mira, carga[1]["model"]), (0, [("/api/ps", {})] * 3, "b:4b"))

    def test_cuenta_el_avance_de_la_descarga(self):
        Ollama.descarga = [{"status": "pulling manifest"}, {"total": 10}, {"total": 10, "completed": 4}, {"status": "success"}]
        self.assertEqual([e["hecho"] for e in motor.descargar("b:4b")], [0, 4])
        Ollama.descarga = [{"error": "no existe"}]
        self.assertEqual(list(motor.descargar("x")), [{"tipo": "error", "texto": "No se pudo descargar: no existe"}])

    def test_sin_ollama_instalado_no_intenta_abrirlo(self):
        with patch.object(motor.shutil, "which", return_value=None):
            self.assertIsNone(motor.encender())


if __name__ == "__main__":
    unittest.main()
