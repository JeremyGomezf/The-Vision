import unittest
from unittest.mock import patch

from tests import apoyo
from vision import al_momento, averiguar, buscador, certeza, config, internet, ollama
from vision.averiguar import Duda
from vision.texto import normalizar

# Por qué se busca cada una. Son de las que hace la gente, muchas tal como las escribió.
MOTIVOS = """momento|¿Qué clima hace en Quito?;clima en guayaquil;a cuanto esta el euro;¿va a llover mañana en Loja?;¿cómo está el clima?;100 dolares a pesos colombianos
noticias|noticias de hoy;¿qué noticias hay?;que esta pasando en el mundo;dame las últimas noticias de Ecuador;noticias de fútbol
cambia|¿quién es el presidente de Ecuador?;cuanto cuesta un iphone 17;¿cuántos habitantes tiene Machala?;¿cuándo juega Barcelona?;¿quién ganó el mundial 2026?
cambia|requisitos para sacar la licencia de conducir;¿cuándo sale GTA 6?;feriados 2027 en Ecuador;los mejores celulares de este año?;¿cuándo es la final de la Champions?
alguien|¿quién es Ibai Llanos?;quien fue eloy alfaro;quien es messi
algo|¿qué es la fotosíntesis?;que es docker;háblame de la guerra del Cenepa;que sabes de Huasipungo;¿qué son los agujeros negros?
dato|quien creo sql sever?;no no, en que año fue creado sql server, no pierdas el hilo;¿Cuál es la capital de Mongolia?;¿quién escribió Huasipungo?;cuanto mide el chimborazo
afirma|sql server fue creado en el 2026?;¿Ecuador se independizó en 1822?
|hola;quien eres?;¿quién te creó?;que eres?;hazme un poema sobre el mar;¿qué me recomiendas comer?;¿cuánto es 15 x 3?;¿cuánto falta para mi examen?;¿qué hora es en Tokio?
|escribe un correo a mi jefe;¿qué dice mi documento?;resume redes.pdf;¿cuál es la diferencia entre RAM y ROM?;¿por qué el cielo es azul?;¿cómo se hace el encebollado?
|abre la calculadora;dime un chiste;gracias;¿cuándo es navidad?;¿cómo se dice perro en inglés?;¿qué tengo pendiente?;estoy triste;¿en qué año?;¿y él?;¿por dónde empiezo?"""


class Pantalla:
    pensar = False
    de_chat = False

    def __init__(self):
        self.dicho, self.pasos, self.fuentes = "", [], []

    def mostrar(self, texto):
        self.dicho += texto

    def paso(self, texto):
        self.pasos.append(texto)

    def citar(self, fuentes):
        self.fuentes = [titulo for titulo, _ in fuentes]


class CuandoHaceFalta(unittest.TestCase):
    def test_por_que_se_busca(self):
        for renglon in MOTIVOS.splitlines():
            esperado, _, frases = renglon.partition("|")
            for frase in frases.split(";"):
                with self.subTest(frase):
                    self.assertEqual(averiguar.motivo(frase), esperado)

    def test_como_se_pide(self):
        for patron, si, no in (
            (averiguar.BUSCALO, ("búscalo", "busca tu en internet", "averígualo por favor", "no, busca bien"), ("busca mejor", "busca pan", "busca eso en mi carpeta")),
            (averiguar.NO_LE_CREE, ("¿seguro?", "no, eso no es cierto", "te equivocas", "¿de dónde sacaste eso?", "eso está mal, busca en internet"), ("¿es seguro invertir?", "estoy seguro")),
            (averiguar.EN_GOOGLE, ("búscalo en google",), ("busca en internet", "búscalo")),
            (averiguar.Y_ALGO_MAS, ("busca quién fue Bolívar y guárdamelo",), ("busca quién fue Bolívar y Sucre",)),
        ):
            for frase in (*si, *no):
                with self.subTest(frase):
                    self.assertEqual(bool(patron.search(normalizar(frase)) if patron is averiguar.Y_ALGO_MAS else patron.fullmatch(normalizar(frase))), frase in si)
        for frase, que in (
            ("busca tu en internet cuando fue creado sql server", "cuando fue creado sql server"), ("averigua cuánto cuesta un pasaje a Quito", "cuanto cuesta un pasaje a quito"),
            ("busca pan en la lista", None), ("busca suma en tarea.py", None), ("busca mi examen", None), ("busca en google perros", None),
        ):
            with self.subTest(frase):
                hallado = averiguar.PIDE.fullmatch(normalizar(frase))
                self.assertEqual(hallado and hallado["que"], que)

    def test_sabe_si_no_dijo_de_que_habla(self):
        for frases, falta in (
            (("¿y en qué año?", "¿y el de Quito?", "¿cómo se llama su esposa?", "¿y mañana?", "cuando murio", "¿quién lo creó?", "¿cuánto cuesta?", "¿quién metió el gol?"), True),
            (("y ahora hazme un poema", "¿cuál es la capital de Perú?", "gracias", "¿y tú?", "¿y por qué?", "explícame eso"), False),
        ):
            for frase in frases:
                with self.subTest(frase):
                    self.assertEqual(averiguar._le_falta(frase), falta)


class Entender(unittest.TestCase):
    def entender(self, texto, *dichos, completa="", **mas):
        """`dichos`: lo que venían hablando, una vez cada quien."""
        averiguar._completar.cache_clear()
        historial = [{"role": "assistant" if i % 2 else "user", "content": dicho} for i, dicho in enumerate(dichos)]
        with patch.object(ollama, "chat", return_value={"content": completa}) as self.chat:
            return averiguar.entender("m", texto, historial, **mas)

    def test_completa_con_lo_que_venian_hablando(self):
        antes = "¿quién creó SQL Server?", "Microsoft."
        duda = self.entender("y en que año?", *antes, completa="¿En qué año se creó SQL Server?")
        self.assertEqual((duda.pregunta, duda.motivo), ("En qué año se creó SQL Server", "dato"))
        self.assertIn("Microsoft.", self.chat.call_args.args[1][-1]["content"])
        self.assertIsNone(self.entender("¿y tú?", *antes))
        self.assertIsNone(self.entender("¿y en qué año?"))  # nadie dijo de qué
        self.chat.assert_not_called()

    def test_si_lo_piden_o_no_le_creen_vuelve_a_lo_ultimo(self):
        antes = "¿cuándo nació Messi?", "En 1990."
        self.assertEqual(self.entender("búscalo", *antes), Duda("cuándo nació Messi", "pide"))
        self.assertEqual(self.entender("eso está mal", *antes), Duda("cuándo nació Messi", "duda", "En 1990."))
        self.assertEqual(self.entender("busca en internet", *antes, "no, eso está mal", "Perdón.").pregunta, "cuándo nació Messi")
        self.assertIsNone(self.entender("eso está mal", "hola", "Hola."))  # no hay nada que comprobar
        self.assertEqual(self.entender("búscalo"), Duda("", "pide"))

    def test_lo_que_afirma_se_pregunta_sin_afirmar(self):
        """Buscando «se creó en 2026», encontraba 2026 por todas partes."""
        self.assertEqual(self.entender("sql server fue creado en el 2026?"), Duda("¿En qué año sql server fue creado?", "afirma", "sql server fue creado en el 2026"))

    def test_si_falta_la_ciudad_la_espera(self):
        self.assertEqual(self.entender("en Loja", "¿va a llover?", al_momento.QUE_CIUDAD), Duda("va a llover en Loja", "momento"))

    def test_si_habla_de_sus_documentos_no_sale_a_internet(self):
        antes = "¿cuánto vendí en enero?", "120 dólares."
        self.assertIsNone(self.entender("¿y en febrero?", *antes, con_lo_suyo=True))
        self.assertIsNone(self.entender("¿quién escribió Huasipungo?", con_lo_suyo=True))
        self.assertEqual(self.entender("¿qué clima hace en Quito?", con_lo_suyo=True).motivo, "momento")

    def test_si_contesto_que_no_sabe_lo_busca(self):
        def no_sabe(texto, respuesta="No tengo información sobre eso."):
            return averiguar.por_no_saber("m", texto, [], respuesta)

        self.assertEqual(no_sabe("¿quién escribió Huasipungo?"), Duda("quién escribió Huasipungo", "no sabe"))
        self.assertIsNone(no_sabe("¿quién escribió Huasipungo?", "Jorge Icaza."))
        for texto in "¿por dónde empiezo?", "¿dónde lo conecto?", "¿cuándo es mi examen?", "¿quién soy?":  # no está en ninguna página
            with self.subTest(texto):
                self.assertIsNone(no_sabe(texto))


PAGINA = ("Metrovía - Wikipedia", "https://es.wikipedia.org/wiki/Metrov%C3%ADa", "", "La Metrovía se inauguró el 30 de julio de 2006.")
HALLADO = f"{PAGINA[0]}\n{PAGINA[1]}\n{PAGINA[3]}"


class Averiguarlo(unittest.TestCase):
    INAUGURO = Duda("en qué año se inauguró la Metrovía", "dato")

    def resolver(self, duda, *dice, creo="", seguro=0.0, escrito="", hallado=HALLADO, hay_internet=True, aprobar=apoyo.si, **mas):
        """`dice`: lo que contesta el modelo cada vez que se lo consulta. `hallado`: lo que encuentra el buscador, o por qué no pudo."""
        faltan = list(dice)

        def chat(modelo, mensajes, al_token=None, **_):
            self.pedidos.append([mensaje["content"] for mensaje in mensajes])
            texto = faltan.pop(0)
            for letra in texto if al_token else "":
                al_token(letra)
            return {"content": texto}

        self.pedidos, self.pantalla, self.hecho = [], Pantalla(), []
        with (
            patch.object(ollama, "chat", chat), patch.object(config, "INTERNET", hay_internet), patch.object(certeza, "de_una", return_value=(creo, seguro)),
            patch.object(averiguar.rastreador, "al_dia"), patch.object(buscador, "respaldo", return_value=escrito), patch.object(buscador, "buscar") as self.buscar,
        ):
            self.buscar.side_effect = hallado if isinstance(hallado, Exception) else [hallado]
            respuesta = averiguar.resolver("m", duda, "reglas", aprobar, self.pantalla, self.hecho, **mas)
        self.assertEqual(respuesta, self.pantalla.dicho.strip())
        return respuesta

    def test_lo_que_sabe_sin_dudar_no_lo_busca(self):
        self.assertEqual(self.resolver(self.INAUGURO, "Fue en 2006.", creo="2006", seguro=1.0), "Fue en 2006.")
        self.buscar.assert_not_called()
        self.assertEqual(self.pantalla.fuentes, [])

    def test_si_duda_lo_busca_y_dice_de_donde(self):
        self.assertEqual(self.resolver(self.INAUGURO, "30 de julio de 2006", "Se inauguró el 30 de julio de 2006.", creo="2004", seguro=0.4), "Se inauguró el 30 de julio de 2006.")
        self.assertIn(PAGINA[3], self.pedidos[0][1])
        self.assertEqual(self.pantalla.fuentes, ["Metrovía"])
        self.assertEqual([mensaje.get("tool_name") for mensaje in self.hecho], [None, "buscar_en_internet"])
        historial = [{"role": "user", "content": "¿en qué año se inauguró la Metrovía?"}, *self.hecho, {"role": "assistant", "content": "En 2006."}]
        self.assertEqual(averiguar.de_donde("¿de dónde sacaste eso?", historial, Pantalla()), "Lo leí en wikipedia.org.")
        self.assertEqual(averiguar.de_donde("¿quién la hizo?", historial, Pantalla()), "")

    def test_no_muestra_una_cifra_que_no_leyo(self):
        """Le agregaba fechas y precios de su cosecha."""
        dicho = self.resolver(self.INAUGURO, "2006", "Se inauguró en 2006. Costó 45 millones de dólares. El contenido no dice más. ¡Listo!")
        self.assertEqual(dicho, "Se inauguró en 2006. ¡Listo!")
        self.assertEqual(self.resolver(self.INAUGURO, "1998"), averiguar.NO_LO_ENCONTRE)  # el dato mismo se lo inventó
        self.assertEqual(self.resolver(self.INAUGURO, "2006", "Fue en 1998."), "2006.")  # si lo cuenta mal, queda el dato

    def test_lo_que_recordaba_y_esta_escrito_no_lo_lee_otra_vez(self):
        self.assertEqual(self.resolver(self.INAUGURO, "Fue en 2006.", creo="2006", seguro=0.9, escrito=PAGINA[3]), "Fue en 2006.")
        self.assertNotIn(PAGINA[3], " ".join(self.pedidos[0]))

    def test_si_no_lo_encuentra_lo_dice(self):
        self.assertEqual(self.resolver(self.INAUGURO, "No está."), averiguar.NO_LO_ENCONTRE)
        self.assertEqual(self.pantalla.fuentes, [])
        self.assertEqual(self.resolver(self.INAUGURO, hallado=buscador.NADA.format("Metrovía")), averiguar.NO_LO_ENCONTRE)
        self.assertIn("Creo que la respuesta es 2004", self.resolver(self.INAUGURO, "No está.", creo="2004", seguro=0.95))

    def test_si_no_pudo_buscar_dice_por_que(self):
        pide = Duda("quién creó Linux", "pide")
        self.assertEqual(self.resolver(pide, aprobar=apoyo.no), averiguar.SIN_PERMISO)
        self.assertEqual(self.resolver(pide, hay_internet=False), averiguar.SIN_INTERNET)
        self.assertEqual(self.resolver(pide, hallado=ValueError("no hay internet")), averiguar.SIN_INTERNET)
        self.assertEqual(self.resolver(pide, hallado=internet.Despacio(90)), averiguar.QUE_ESPERE)
        self.assertEqual(self.resolver(Duda("", "pide")), averiguar.QUE_BUSCO)
        self.assertEqual(self.resolver(Duda("qué es Docker", "algo"), hay_internet=False), "")  # que conteste con lo que sabe

    def test_sin_internet_dice_un_dato_solo_si_siempre_dice_el_mismo(self):
        for repite, dice, queda in (
            (("2006", True), ["Fue en 2006."], "Fue en 2006."), (("2004", False), [], averiguar.CREO_QUE.format("2004")), ((None, False), [], averiguar.NO_INVENTO),
        ):
            with self.subTest(repite), patch.object(certeza, "comprobar", return_value=repite):
                self.assertEqual(self.resolver(self.INAUGURO, *dice, hay_internet=False), queda)

    def test_si_era_cierto_lo_decide_el_programa(self):
        """El modelo le daba la razón a cualquiera."""
        for afirma, por, pide in (
            ("se inauguró en 2006", "afirma", averiguar.SI_ES), ("se inauguró en 1998", "afirma", averiguar.NO_ES), ("En 2006.", "duda", averiguar.ACERTO), ("En 1998.", "duda", averiguar.FALLO),
        ):
            with self.subTest(afirma, por=por):
                self.resolver(Duda(self.INAUGURO.pregunta, por, afirma), "2006", "Fue en 2006.")
                self.assertEqual(self.pedidos[1][-1], pide.format(afirma))
        for dato, antes, iguales in ("Jorge Icaza", "Lo escribió Icaza, Jorge.", True), ("288 072", "Tiene 288.072.", True), ("Microsoft", "Oracle", False), ("En 1989", "24 de abril de 1989", True):
            with self.subTest(dato):
                self.assertEqual(averiguar._coinciden(dato, antes), iguales)

    def test_primero_mira_lo_que_ya_tiene(self):
        """El dato está en sus documentos: no hace falta internet."""
        self.assertEqual(self.resolver(self.INAUGURO, "2006", "Fue en 2006.", biblioteca=[("transporte.md", PAGINA[3])]), "Fue en 2006.")
        self.buscar.assert_not_called()

    def test_escribe_como_la_persona(self):
        with patch.object(Pantalla, "de_chat", True):
            self.resolver(self.INAUGURO, "fue en 2006", creo="2006", seguro=1.0)
        self.assertTrue(self.pedidos[0][-1].endswith(averiguar.DE_CHAT))

    def test_el_clima_y_las_noticias_no_necesitan_modelo(self):
        with patch.object(al_momento, "contestar", return_value=("En Quito hay 15 °C.", al_momento.DEL_CLIMA)):
            self.assertEqual(self.resolver(Duda("¿qué clima hace en Quito?", "momento")), "En Quito hay 15 °C.")
        self.assertEqual(self.pantalla.fuentes, ["open-meteo.com"])
        self.assertEqual(self.resolver(Duda("¿va a llover?", "momento")), al_momento.QUE_CIUDAD)
        self.assertEqual(self.resolver(Duda("¿qué clima hace en Quito?", "momento"), hay_internet=False), averiguar.SIN_INTERNET)
        self.assertEqual(self.resolver(Duda("¿a cómo está el euro?", "momento"), hay_internet=False), "")  # más o menos lo sabe
        titulares = [(f"Titular {i}", f"https://www.uno.com/{i}", "2024-12-25", "") for i in range(1, 6)]
        with patch.object(buscador, "noticias", return_value=titulares):
            self.assertIn("1. Titular 1 (uno.com, 25 de diciembre)", self.resolver(Duda("noticias", "noticias")))
            dicho = self.resolver(Duda("noticias", "noticias"), hablado=True)  # en voz alta, tres y sin de dónde
        self.assertEqual(dicho.splitlines()[-1], "3. Titular 3")


if __name__ == "__main__":
    unittest.main()
