import unittest

from vision.formulas import EnVivo, en_simbolos


class EnSimbolos(unittest.TestCase):
    def revisar(self, casos):
        for escrita, leida in casos.items():
            with self.subTest(escrita):
                self.assertEqual(en_simbolos(escrita), leida)

    def test_las_de_siempre(self):
        self.revisar({
            r"$x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}$": "x = (−b ± √(b² − 4ac)) / (2a)",
            r"\(v = \frac{d}{t}\)": "v = d / t",
            r"$E_c = \frac{1}{2} m v^2$": "Ec = ½ m v²",
            r"$P(A|B) = \frac{P(B|A) P(A)}{P(B)}$": "P(A|B) = P(B|A) P(A) / P(B)",
            r"$\sin^2\theta + \cos^2\theta = 1$": "sen²θ + cos²θ = 1",
            r"$\lim_{x \to 0} \frac{\sin x}{x} = 1$": "lím(x → 0) sen x / x = 1",
            r"$\int_0^1 x^2 \, dx = \frac{1}{3}$": "∫₀¹ x² dx = ⅓",
            r"$2H_2 + O_2 \rightarrow 2H_2O$": "2H₂ + O₂ → 2H₂O",
            r"Cae a $9.8 \, \text{m/s}^2$ y a $25^\circ C$.": "Cae a 9.8 m/s² y a 25°C.",
            r"El $n$-ésimo es $x^{n+1}$, no $x^{2,5}$.": "El n-ésimo es xⁿ⁺¹, no x^2,5.",
        })

    def test_una_sola_en_su_renglon_va_en_negrita(self):
        self.revisar({
            r"$$F = G \frac{m_1 m_2}{r^2}$$": "**F = G m₁ m₂ / r²**",
            "\\[\n\\text{masa} = \\text{densidad} \\times \\text{volumen}\n\\]": "**masa = densidad × volumen**",
            r"$$\begin{aligned} x + 1 &= 3 \\ x &= 2 \end{aligned}$$": "**x + 1 = 3**\n**x = 2**",
            "**$$a^2$$**": "**a²**",
        })

    def test_matrices_y_casos(self):
        self.revisar({
            r"$\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}$": "[1, 2; 3, 4]",
            r"$|x| = \begin{cases} x & \text{si } x \geq 0 \\ -x & \text{si } x < 0 \end{cases}$": "|x| = [x si x ≥ 0; −x si x < 0]",
        })

    def test_no_toca_lo_que_no_es_una_formula(self):
        for texto in (
            "Cuesta $25 de los $300 que tengo.", "De 5$ a 6$ por mes.", "Está en $HOME/$USER.", r"C:\Users\ana\notas.txt",
            "`$x^2$` y\n```bash\necho $a_1$ \\(b\\)\n```", "Sin cerrar: $$x^2",
        ):
            with self.subTest(texto):
                self.assertEqual(en_simbolos(texto), texto)
        self.revisar({
            r"Son \$25 y \$30.": "Son $25 y $30.",
            r"Lo guardé en mi\_lista\_nueva.txt.": "Lo guardé en mi_lista_nueva.txt.",
            r"Está en C:\Users\_copias y en D:\_viejo.": r"Está en C:\Users\_copias y en D:\_viejo.",
        })


class Vivo(unittest.TestCase):
    TEXTO = (
        "Cuesta $25 y sale así:\n\n$$x = \\frac{1}{2}$$\n\nCon $a_1$ y **$b^2$**:\n```py\nx = '$y^2$'\n\n```\n"
        "- \\(c\\)\n- \\[\nd^3\n\\]\nEn mi\\_lista.txt. Fin: $e^{-1}$"
    )

    def partir(self, texto, tamano):
        pedazos = []
        vivo = EnVivo(pedazos.append)
        for i in range(0, len(texto), tamano):
            vivo(texto[i : i + tamano])
        vivo.terminar()
        return pedazos

    def test_da_igual_en_cuantos_pedazos_llegue(self):
        for tamano in 1, 2, 3, 7, len(self.TEXTO):
            with self.subTest(tamano):
                self.assertEqual("".join(self.partir(self.TEXTO, tamano)), en_simbolos(self.TEXTO))

    def test_espera_a_que_la_formula_este_completa(self):
        self.assertEqual(self.partir("Es $x^2$ y ya.", 3), ["Es ", "", "x² ", "y y", "a."])

    def test_si_nunca_se_cierra_no_se_calla(self):
        pedazos = self.partir("Mira: $$" + "sigue y sigue " * 200, 50)
        self.assertGreater(sum(map(bool, pedazos)), 10)
        self.assertEqual("".join(pedazos), "Mira: $$" + "sigue y sigue " * 200)
