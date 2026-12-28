"""Que lo que contesta se vea escrito como en sus ejemplos (ver `identidad.md`).

El modelo los sigue casi siempre. Si ahí escribe como en un chat, en minúscula y sin abrir las preguntas, esto quita lo que se le escapa.
"""
ABREN = str.maketrans("", "", "¿¡")


def es_de_chat(respuestas):
    """Si escribe así en sus ejemplos."""
    letras = [next((letra for letra in respuesta if letra.isalpha()), "") for respuesta in respuestas]
    return bool(letras) and "¿" not in "".join(respuestas) and sum(letra.islower() for letra in letras) > len(letras) / 2


class DeChat:
    """Quita «¿», «¡» y el punto final de los renglones que empiezan en minúscula, conforme llegan.

    Un correo o un cuento empiezan en mayúscula, así que quedan como están. El código tampoco se toca.
    """

    def __init__(self):
        self.empieza = ""  # el comienzo del renglón, hasta ver si la primera letra es minúscula…
        self.quita = None  # …que todavía no se sabe
        self.punto = False  # hay un punto sin mostrar: si con él termina el renglón, sobra…
        self.seguidos = False  # …pero los tres de «espera...» no
        self.en_codigo = False

    def __call__(self, pedazo):
        return "".join(map(self._letra, pedazo))

    def _letra(self, letra):
        if letra == "\n":
            if self.empieza.lstrip().startswith("```"):
                self.en_codigo = not self.en_codigo
            sale, self.empieza, self.quita, self.punto, self.seguidos = self.empieza, "", None, False, False
            return sale + letra
        if self.quita is None:
            self.empieza += letra
            if not letra.isalpha() or self.empieza.lstrip().startswith("```"):
                return ""
            self.quita, sale, self.empieza = letra.islower() and not self.en_codigo, self.empieza, ""
            return sale.translate(ABREN) if self.quita else sale
        if not self.quita:
            return letra
        if letra == "." and not (self.punto or self.seguidos):
            self.punto = True
            return ""
        self.seguidos = letra == "."
        sale, self.punto = "." * self.punto + letra.translate(ABREN), False
        return sale

    def terminar(self):
        """Lo que quedó esperando: un renglón sin letras, como «42»."""
        sale, self.empieza = self.empieza, ""
        return sale


def de_chat(texto):
    """Lo mismo, con el texto entero."""
    pasa = DeChat()
    return pasa(texto) + pasa.terminar()
