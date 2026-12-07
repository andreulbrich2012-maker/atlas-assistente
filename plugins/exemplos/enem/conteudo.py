# SPDX-License-Identifier: GPL-3.0-or-later
"""O que se sabe do ENEM sem internet: formato da prova e os assuntos que mais aparecem
(levantamentos de cursinhos sobre as provas dos últimos anos; a ordem é aproximada)."""

AREAS = {
    "linguagens": "Linguagens, Códigos e suas Tecnologias",
    "humanas": "Ciências Humanas e suas Tecnologias",
    "natureza": "Ciências da Natureza e suas Tecnologias",
    "matematica": "Matemática e suas Tecnologias",
}

FORMATO = (
    "O ENEM tem 180 questões de múltipla escolha (5 alternativas, A a E) e uma redação, em dois "
    "domingos. 1º dia: Linguagens (45, com 5 de inglês ou espanhol à escolha), Ciências Humanas "
    "(45) e a redação, em 5 horas e meia. 2º dia: Ciências da Natureza (45) e Matemática (45), "
    "em 5 horas. A nota das objetivas usa a TRI: acertar as fáceis e errar as difíceis vale mais "
    "que o contrário, e chute em questão difícil quase não ajuda. A redação vai até 1000 "
    "(5 competências de 200).")

MAIS_CAI = {
    "matematica": ["razão, proporção e porcentagem", "estatística (média, mediana, moda e gráficos)",
                   "geometria plana (áreas e perímetros)", "geometria espacial (volumes)",
                   "funções do 1º e 2º grau", "probabilidade e análise combinatória",
                   "escalas e unidades de medida", "leitura de tabelas e gráficos"],
    "natureza": ["ecologia e meio ambiente", "fisiologia humana e saúde", "genética",
                 "eletricidade e circuitos", "mecânica (movimento, energia)", "ondas e óptica",
                 "química orgânica", "estequiometria e soluções", "reações e equilíbrio químico"],
    "humanas": ["cidadania, direitos e movimentos sociais", "Brasil colônia e escravidão",
                "Era Vargas e ditadura militar", "geografia ambiental e urbanização",
                "globalização e geopolítica", "filosofia (ética e política) e sociologia",
                "Grécia, Idade Média e revoluções", "cartografia e clima"],
    "linguagens": ["interpretação de texto", "gêneros textuais e funções da linguagem",
                   "variação linguística", "literatura (modernismo e romantismo)",
                   "artes e vanguardas", "texto publicitário e charges",
                   "inglês ou espanhol (interpretação)", "educação física e corpo"],
}
