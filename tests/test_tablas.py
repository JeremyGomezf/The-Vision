import unittest
from pathlib import Path
from unittest.mock import patch

from vision import lector, ollama, tablas

VENTAS = ("Ventas", ["Vendedor", "Ciudad", "Enero", "Febrero", "Marzo"], [
    ["Ana Núñez", "Quito", 120, 80, None], ["Luis Vera", "Quito", 95, 300.5, 10], ["Sumaya Paz", "Loja", 1, 2, 3], ["TOTAL", None, 216, 382.5, 13],
], True)


class Tablas(unittest.TestCase):
    def consultar(self, *escrito, hojas=(VENTAS,), pregunta="¿Quién vendió más?", **datos):
        """Lo que se le da al modelo que contesta, si el que consulta escribe eso."""
        tablas._leer.cache_clear()
        with patch.object(lector, "tablas", return_value=hojas) as self.leer, patch.object(ollama, "chat") as chat:
            chat.side_effect = [{"content": texto} for texto in escrito]
            resultado = tablas.consultar(pregunta, Path(__file__), **datos)
        self.pedidos = [llamada.args[1] for llamada in chat.call_args_list]  # la misma lista, que va creciendo
        self.tablas = self.pedidos[0][1]["content"] if self.pedidos else ""
        return resultado

    def test_la_cuenta_la_hace_sqlite(self):
        resultado = self.consultar("```sql\nSELECT SUM(enero), COUNT(*) AS cuantos\nFROM ventas;\n```\nSuma enero.")
        self.assertEqual(
            resultado, "Ya se calculó, con todas las filas de la tabla, la respuesta a «¿Quién vendió más?»:\n"
            "SUM(enero): 216 | cuantos: 3\n"  # la fila TOTAL no se suma otra vez, y «Sumaya» no es una suma
            "(Consulta usada: SELECT SUM(enero), COUNT(*) AS cuantos FROM ventas)",
        )
        self.assertIn("ventas(vendedor, ciudad, enero, febrero, marzo), 3 filas", self.tablas)
        self.assertIn("  'Ana Núñez', 'Quito', 120, 80, None", self.tablas)
        self.assertNotIn("Antes preguntó", self.tablas)
        self.consultar("NO", antes="¿Cuánto vendió Ana?")
        self.assertIn("Antes preguntó: ¿Cuánto vendió Ana?\nPregunta: ¿Quién vendió más?", self.tablas)
        self.assertIn("la respuesta a «¿Cuánto vendió Ana? ¿Quién vendió más?»", self.consultar("SELECT 1", antes="¿Cuánto vendió Ana?"))
        resultado = self.consultar("SELECT enero / 7, marzo / enero, enero - 120, 'sí' FROM ventas WHERE ciudad = 'Loja' OR marzo > 9")
        self.assertIn("\nenero / 7: 13.5714 | marzo / enero: 0.1053 (o sea, 10.53 %) | enero - 120: -25 | 'sí': sí\n", resultado)
        self.assertIn("\n0.25: 0.25\n", self.consultar("SELECT 0.25"))

    def test_los_nombres_se_encuentran_como_los_escriba(self):
        for condicion in "= 'ana nunez'", "LIKE '%NÚÑEZ%'", "LIKE 'ana_n%'", "IN ('Ana Nuñez')":
            with self.subTest(condicion):
                self.assertIn("\nfebrero: 80\n", self.consultar(f"SELECT febrero FROM ventas WHERE vendedor {condicion}"))
        self.assertTrue(self.consultar("SELECT enero FROM ventas WHERE vendedor LIKE 'ana'").startswith(tablas.NINGUNA))

    def test_puede_comparar_columnas(self):
        resultado = self.consultar(
            "SELECT columna, SUM(valor) AS total FROM ventas_por_columna WHERE ciudad = 'Quito' GROUP BY columna ORDER BY total DESC LIMIT 1"
        )
        self.assertIn("\ncolumna: Febrero | total: 380.5\n", resultado)
        self.assertIn("ventas_por_columna(vendedor, ciudad, columna, valor)", self.tablas)
        for pregunta, nombra in (
            ("¿En qué mes vendió más Ana?", False), ("¿Quién vendió más en marzo?", True), ("¿Cómo le fue en los tres meses?", False),
        ):  # si ya dice la columna, la otra tabla solo confunde al modelo
            with self.subTest(pregunta):
                self.consultar("NO", pregunta=pregunta)
                self.assertEqual("ventas_por_columna" in self.tablas, not nombra)
        for pregunta, titulo in ("¿Cuánto vendió en marzo?", "MAR"), ("los exámenes", "Examen final"), ("¿Subió de 2024 a 2025?", "2024"), ("su nota", "Notas"):
            self.assertTrue(tablas._nombra(pregunta, ["Otra", titulo]), titulo)
        self.assertFalse(tablas._nombra("¿Qué mes le fue peor a Marta?", ["Quesos", "N.º", "Mesas", "MAR", "Parcial 1"]))

    def test_dice_que_hay_sin_consultar_nada(self):
        """Con una consulta contestaba «¿qué datos hay?» con las cédulas de todo el curso."""
        for pregunta in (
            "¿Qué datos hay?", "¿De qué trata este Excel?", "que columnas tiene", "Dime qué trae el archivo", "¿Qué es esto?",
            "¿Qué hay en ventas 2026.xlsx?", "¿De qué va ventas.xlsx?",
        ):
            with self.subTest(pregunta):
                resultado = self.consultar(pregunta=pregunta)
                self.assertIn("ventas(vendedor, ciudad, enero, febrero, marzo), 3 filas como estas:\n  'Ana Núñez'", resultado)
                self.assertEqual(self.pedidos, [])
        for pregunta in (
            "¿Qué hay más, camisetas o gorras?", "¿Qué datos hay de Marta Ruiz?", "¿Qué tiene Marta en marzo?", "¿En qué tiene mejor nota Ana?",
            "¿De qué es el gasto más caro?", "¿Cuáles son los gastos de marzo?", "¿Qué hay que pagar?",
        ):
            with self.subTest(pregunta):
                self.assertEqual(self.consultar("NO", pregunta=pregunta), "")
                self.assertEqual(len(self.pedidos), 1)

    def test_las_ideas_salen_de_sus_columnas(self):
        for hojas, ideas in (
            ([VENTAS], ["¿Qué datos hay?", "¿Cuál es el más alto en Marzo?", "¿Cuál es el promedio de Marzo?"]),
            ([("Turnos", ["Quién", "Día"], [["Ana", "lunes"]], True)], ["¿Qué datos hay?"]), ([], ["¿Qué datos hay?"]),
            ([("Lista", ["N.º", "Teléfono", "Edad", "Código"], [[1, 99, 20, 7]], True)], [
                "¿Qué datos hay?", "¿Cuál es el más alto en Edad?", "¿Cuál es el promedio de Edad?",
            ]),
        ):
            with patch.object(tablas, "_hojas", return_value=hojas):
                self.assertEqual(tablas.ideas(Path("ventas.xlsx")), ideas)

    def test_ve_los_valores_que_se_repiten(self):
        """Si no, busca «aprobada» donde dice «Sí»."""
        filas = [[f"Alumno {i}", ("Sí", "No")[i % 2]] for i in range(20)]
        self.consultar("NO", hojas=[("Notas", ["Alumno", "Pasó"], filas, True)])
        self.assertIn("  paso es 'No', 'Sí'", self.tablas)
        self.assertNotIn("Alumno 9", self.tablas)

    def test_si_la_consulta_falla_la_corrige_una_vez(self):
        self.assertIn("enero: 95", self.consultar("SELECT enro FROM ventas", "SELECT enero FROM ventas WHERE vendedor LIKE 'luis%'"))
        self.assertIn("no such column: enro", self.pedidos[0][-1]["content"])
        self.assertEqual(self.consultar("SELECT enro FROM ventas", "SELECT otra FROM ventas"), "")
        with patch.object(tablas, "MAX_SEGUNDOS", 0):
            sin_fin = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT MAX(i) FROM n"
            self.assertEqual(self.consultar(sin_fin, "NO"), "")
        self.assertIn("interrupted", self.pedidos[0][-1]["content"])

    def test_no_mezcla_un_nombre_con_la_suma_de_todos(self):
        """SQLite lo acepta y contesta «Ana, 215», que es lo de Ana y lo de Luis."""
        entre_dos = "SELECT vendedor, SUM(enero) FROM ventas WHERE ciudad = 'Quito'"
        resultado = self.consultar(entre_dos, f"{entre_dos} GROUP BY vendedor ORDER BY 2 DESC")
        self.assertIn("falta GROUP BY vendedor", self.pedidos[0][-1]["content"])
        self.assertIn(":\nvendedor: Ana Núñez | SUM(enero): 120\nvendedor: Luis Vera | SUM(enero): 95\n", resultado)
        for consulta in (
            "SELECT DISTINCT v.ciudad AS c, COUNT (*) FROM v", "SELECT nombre, ROUND((AVG(a) + 1) / 2, 1)\nFROM v",
            "WITH t AS (SELECT a, SUM(b) AS s FROM v GROUP BY a) SELECT a, SUM(s) FROM t",
        ):
            self.assertTrue(tablas._sin_agrupar(consulta), consulta)
        for consulta in (
            "SELECT nombre, MAX(a) FROM v", "SELECT SUM(COALESCE(a, b, c)), 'todos' FROM v", "SELECT nombre, a FROM v WHERE a > (SELECT AVG(a) FROM v)",
            "SELECT nombre, ROUND(a - AVG(a) OVER (), 1) FROM v", "SELECT nombre, a / (SELECT SUM(a) FROM v) FROM v",
            "WITH t AS (SELECT a, SUM(b) AS s FROM v GROUP BY a) SELECT a, s FROM t",
        ):
            self.assertFalse(tablas._sin_agrupar(consulta), consulta)

    def test_si_no_esta_en_la_tabla(self):
        self.assertEqual(self.consultar("NO"), "")
        self.assertEqual(self.consultar("DROP TABLE ventas"), "")
        self.assertEqual(self.consultar(hojas=[]), "")  # sin tablas no le pregunta a nadie
        self.assertEqual(self.pedidos, [])
        self.assertEqual(
            self.consultar("SELECT SUM(enero) FROM ventas WHERE vendedor = 'Eva'"),
            f"{tablas.NINGUNA} de la tabla cumple con esta consulta: SELECT SUM(enero) FROM ventas WHERE vendedor = 'Eva'",
        )
        with patch.object(ollama, "chat") as chat:
            self.assertEqual(tablas.consultar("¿Quién vendió más?", Path("ya no existe.xlsx")), "")
        chat.assert_not_called()

    def test_si_no_estan_todas_las_filas_lo_dice(self):
        notas = ["Alumno", "Nota"], [[f"A{i}", i] for i in range(40)]
        resultado = self.consultar("SELECT alumno FROM notas", hojas=[("Notas", *notas, True)])
        self.assertEqual(resultado.splitlines()[tablas.MAX_RESULTADO:-1], ["alumno: A29", "[hay más]"])
        resultado = self.consultar("SELECT COUNT(*) FROM notas", hojas=[("Notas", *notas, False)])
        self.assertTrue(resultado.startswith("Ya se calculó, con solo las primeras 20000 filas de la tabla, la respuesta"), resultado)

    def test_no_lee_dos_veces_el_mismo_archivo(self):
        self.consultar("NO")
        with patch.object(lector, "tablas") as leer:
            self.assertEqual(tablas._hojas(Path(__file__)), [VENTAS])
            leer.assert_not_called()
            tablas._leer(Path(__file__), 0)  # cambió
            leer.assert_called_once()

    def test_los_titulos_pueden_llamarse_como_sea(self):
        self.assertEqual(
            tablas._nombres(["N.º", "Nota final (/10)", "Order", "2026", "¿?", "Nota final /10", "Año"]),
            ["n", "nota_final_10", "c_order", "c_2026", "columna_5", "nota_final_10_6", "ano"],
        )
        resultado = self.consultar("SELECT c_group, ano FROM hoja_1", hojas=[("Hoja 1", ["Group", "Año"], [["a", 1]], True)])
        self.assertIn("\nc_group: a | ano: 1\n", resultado)


if __name__ == "__main__":
    unittest.main()
