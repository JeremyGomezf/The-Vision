import json
import unittest
from unittest.mock import patch

from vision import al_momento, internet

LUGARES = [
    {"name": "Machala", "country_code": "AO", "country": "Angola", "latitude": 1, "longitude": 1},
    {"name": "Machala", "country_code": "EC", "country": "Ecuador", "latitude": -3.26, "longitude": -79.96},
]
TIEMPO = {
    "current": {"temperature_2m": 27.6, "apparent_temperature": 32.1, "weather_code": 2},
    "daily": {
        "time": [f"2026-12-{dia}" for dia in range(25, 32)], "weather_code": [2, 61, 95, 3, 0, 0, 0], "temperature_2m_max": [30.4] * 7,
        "temperature_2m_min": [22.2] * 7, "precipitation_probability_max": [10, 80, None, 0, 0, 0, 0],
    },
}
CAMBIO = {"rates": {"USD": 1, "EUR": 0.85, "COP": 3800, "PEN": 3.4, "JPY": 156.0}}


class AlMomento(unittest.TestCase):
    def test_sabe_que_le_preguntan(self):
        for texto, es in (
            ("¿Qué clima hace en Cuenca?", "clima"), ("va a llover mañana en Quito?", "clima"), ("clima de Loja", "clima"), ("¿Va a llover?", al_momento.FALTA),
            ("¿Qué temperatura tiene el procesador?", ""), ("¿Qué clima tiene la selva?", ""), ("¿A cómo está el euro?", "cambio"), ("100 dólares en soles", "cambio"),
            ("¿A cómo está el dólar en Colombia?", "cambio"), ("¿A cuánto está el dólar?", ""), ("Tengo 100 dólares y gasté 20 euros, ¿cuánto queda?", ""), ("Hola", ""),
        ):
            with self.subTest(texto):
                self.assertEqual(al_momento.pide(texto), es)

    def clima(self, texto, lugares=LUGARES):
        with patch.object(internet, "bajar", side_effect=[json.dumps({"results": lugares}), json.dumps(TIEMPO)]) as self.bajar:
            return al_momento.contestar(texto)

    def test_el_clima_de_la_ciudad_de_aqui(self):
        dicho, fuente = self.clima("¿Qué clima hace en Machala?")
        self.assertEqual(dicho, (
            "En Machala hay 28 °C, aunque se siente como 32, y está algo nublado. Hoy: entre 22 y 30 °C, algo nublado, 10 % de probabilidad de lluvia."
        ))
        self.assertEqual(fuente, al_momento.DEL_CLIMA)
        self.assertIn("latitude=-3.26", self.bajar.call_args.args[0])  # hay otra en Angola
        self.assertTrue(self.clima("¿va a llover mañana en Machala?")[0].startswith("Mañana en Machala: entre 22 y 30 °C, con lluvia ligera, 80 %"))
        semana = self.clima("clima de Machala este fin de semana")[0]
        self.assertEqual([renglon[2:].split(":")[0] for renglon in semana.splitlines() if renglon.startswith("- ")], ["Sábado", "Domingo"])
        with self.assertRaisesRegex(ValueError, "no conozco ninguna ciudad"):
            self.clima("¿Qué clima hace en Narnia?", [])
        self.assertEqual(al_momento.contestar("¿Va a llover?"), (al_momento.QUE_CIUDAD, ""))

    def test_el_cambio_de_moneda(self):
        for texto, dice in (
            ("¿A cómo está el euro?", "1 euro es 1,18 dólares, al cambio de hoy."), ("¿Cuántos euros son 1.500 dólares?", "1 500 dólares son 1 275 euros, al cambio de hoy."),
            ("100 dólares en soles", "100 dólares son 340 soles, al cambio de hoy."), ("¿A cómo está el dólar en Colombia?", "1 dólar es 3 800 pesos colombianos, al cambio de hoy."),
            ("¿cuánto es un yen en dólares?", "1 yen es 0,00641 dólares, al cambio de hoy."),
        ):
            with self.subTest(texto), patch.object(internet, "bajar", return_value=json.dumps(CAMBIO)):
                self.assertEqual(al_momento.contestar(texto), (dice, al_momento.DEL_CAMBIO))

    def test_si_el_servicio_contesta_cualquier_cosa_se_explica(self):
        with patch.object(internet, "bajar", return_value="<html>"), self.assertRaisesRegex(ValueError, "no entiendo"):
            al_momento.contestar("¿A cómo está el euro?")


if __name__ == "__main__":
    unittest.main()
