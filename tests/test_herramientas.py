import unittest
from unittest.mock import patch

from apoyo import ConCarpeta, si
from vision import herramientas


class Rutas(ConCarpeta):
    def test_una_ruta_de_red_no_llega_a_conectarse(self):
        """Comprobar «\\\\servidor\\x» bastaría para que Windows le mande tus credenciales a ese servidor."""
        comprobadas = []

        def resolve(ruta, *_, **__):
            comprobadas.append(str(ruta))
            return ruta

        with patch("pathlib.Path.resolve", autospec=True, side_effect=resolve):
            for ruta in ("\\\\servidor\\x", "//servidor/x", "\\\\?\\UNC\\servidor\\x"):
                self.assertTrue(herramientas.usar("leer", {"archivo": ruta}, si).startswith("error"))
        self.assertFalse([r for r in comprobadas if "servidor" in r])


if __name__ == "__main__":
    unittest.main()
