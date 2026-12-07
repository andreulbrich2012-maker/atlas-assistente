"""Forca fofa: o Atlas escolhe a palavra (lista local), o usuário chuta letra (clique ou fala)
ou a palavra inteira. Em vez de boneco enforcado, a gotinha segura balões: cada erro estoura
um. Acabaram os balões, o Atlas ganha. Acento não importa no chute ("A" acende "Ã").

Vidas: fácil 8, médio e difícil 6. Fácil = palavras curtas e comuns; difícil = compridas.
"""
from __future__ import annotations

import math
import string

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPen

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo
from hud.miniapps.festa.ia import sem_acento

PALAVRAS = {
    "facil": {
        "animal": ["gato", "pato", "vaca", "sapo", "leão", "urso", "peixe", "coelho", "cavalo", "rato"],
        "fruta": ["uva", "maçã", "pera", "manga", "caju", "limão", "banana", "melão", "kiwi", "coco"],
        "casa": ["mesa", "sofá", "cama", "porta", "janela", "panela", "copo", "prato", "garfo", "vaso"],
        "cor": ["azul", "verde", "roxo", "rosa", "preto", "branco", "cinza", "laranja"],
    },
    "medio": {
        "animal": ["girafa", "tartaruga", "golfinho", "macaco", "pinguim", "jacaré", "borboleta",
                   "tubarão", "camelo", "coruja"],
        "comida": ["feijoada", "brigadeiro", "pastel", "coxinha", "pipoca", "lasanha", "panqueca",
                   "sorvete", "tapioca", "farofa"],
        "lugar": ["praia", "floresta", "deserto", "montanha", "cachoeira", "biblioteca", "padaria",
                  "hospital", "aeroporto", "mercado"],
        "profissão": ["médico", "bombeiro", "padeiro", "pintor", "dentista", "piloto", "cozinheiro",
                      "professor", "carteiro", "advogado"],
    },
    "dificil": {
        "ciência": ["fotossíntese", "microscópio", "termômetro", "astronauta", "eletricidade",
                    "magnetismo", "dinossauro", "telescópio", "laboratório", "cromossomo"],
        "objeto": ["guarda-chuva", "liquidificador", "despertador", "ventilador", "computador",
                   "escorregador", "apontador", "travesseiro", "calculadora", "geladeira"],
        "natureza": ["arco-íris", "tempestade", "redemoinho", "terremoto", "maremoto", "vulcão",
                     "relâmpago", "orvalho", "primavera", "cordilheira"],
        "música": ["violoncelo", "saxofone", "pandeiro", "harmônica", "acordeão", "berimbau",
                   "xilofone", "metrônomo", "partitura", "orquestra"],
    },
}
VIDAS = {"facil": 8, "medio": 6, "dificil": 6}
LETRAS = string.ascii_uppercase
TECLAS = [LETRAS[:13], LETRAS[13:]]
CORES_BALAO = ["humano", "atlas", "amarelo", "lilas", "ceu", "pessego", "verde", "vermelho"]


class Forca(Jogo):
    id = "forca"
    titulo = "Forca"
    subtitulo = "Adivinha a minha palavra"
    voz = "uma letra ('letra A', 'é') ou a palavra inteira ('é girafa')"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO                         # só o usuário chuta
        temas = PALAVRAS[self.nivel]
        self.categoria = self.rng.choice(sorted(temas))
        self.palavra = self.rng.choice(temas[self.categoria])
        self.base = sem_acento(self.palavra).upper()
        self.vidas = VIDAS[self.nivel]
        self.vidas_max = self.vidas
        self.chutes: set[str] = set()
        self.erradas: list[str] = []

    # ------------------------------------------------------------ regras
    def faltam(self) -> int:
        return len({c for c in self.base if c.isalpha() and c not in self.chutes})

    def mascara(self) -> str:
        return " ".join(ch if (not b.isalpha() or b in self.chutes or self.terminou) else "_"
                        for ch, b in zip(self.palavra.upper(), self.base))

    def _fim(self):
        if self.faltam() == 0:
            self.vencedor = HUMANO
        elif self.vidas <= 0:
            self.vencedor = ATLAS

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        tipo, valor = acao if isinstance(acao, tuple) else ("letra", acao)
        if tipo == "palavra":
            chute = sem_acento(valor).upper().strip()
            if chute.replace(" ", "") == self.base.replace(" ", ""):
                self.chutes |= {c for c in self.base if c.isalpha()}
                self._fim()
                return self._registrar(Evento(HUMANO, "acertou a palavra inteira", "boa", ["palavra"]))
            self.vidas -= 1
            self._fim()
            return self._registrar(Evento(HUMANO, "chutou uma palavra errada", "ruim", ["balao"]))
        letra = sem_acento(str(valor)).upper().strip()
        if len(letra) != 1 or letra not in LETRAS:
            raise Invalido("Fala uma letra só.")
        if letra in self.chutes or letra in self.erradas:
            raise Invalido(f"O {letra} já foi.")
        if letra in self.base:
            self.chutes.add(letra)
            n = self.base.count(letra)
            self._fim()
            return self._registrar(Evento(HUMANO, f"acertou a letra {letra} ({n} vez{'es' if n > 1 else ''})",
                                          "boa" if n >= 2 else "", ["palavra"]))
        self.erradas.append(letra)
        self.vidas -= 1
        self._fim()
        return self._registrar(Evento(HUMANO, f"errou a letra {letra}", "", ["balao"]))

    def acao_falada(self, texto: str):
        t = sem_acento(texto).replace(",", " ").replace(".", " ").strip()
        palavras = t.split()
        if not palavras:
            raise Invalido("Fala uma letra ou a palavra.")
        nomes = {"a": "A", "be": "B", "ce": "C", "de": "D", "e": "E", "efe": "F", "ge": "G",
                 "ga": "G", "aga": "H", "i": "I", "jota": "J", "ca": "K", "ka": "K", "ele": "L",
                 "eme": "M", "ene": "N", "o": "O", "pe": "P", "que": "Q", "quê": "Q", "erre": "R",
                 "esse": "S", "te": "T", "u": "U", "ve": "V", "dabliu": "W", "xis": "X",
                 "ipsilon": "Y", "ze": "Z"}
        if palavras[0] == "letra" and len(palavras) >= 2:
            p = palavras[1]
            return ("letra", nomes.get(p, p[:1].upper()))
        if len(palavras) == 1 and (len(palavras[0]) == 1 or palavras[0] in nomes):
            return ("letra", nomes.get(palavras[0], palavras[0].upper()))
        resto = [w for w in palavras if w not in ("e", "eh", "a", "palavra", "chuto", "acho", "que")]
        alvo = len(self.base.replace("-", "").replace(" ", ""))
        junta = "".join(resto).replace("-", "")
        if resto and abs(len(junta) - alvo) <= 2:
            return ("palavra", "".join(resto))
        if len(resto) == 1 and len(resto[0]) == 1:
            return ("letra", resto[0].upper())
        raise Invalido("Não entendi: fala 'letra A' ou a palavra inteira.")

    def placar_jogo(self) -> str:
        return f"balões: {self.vidas} de {self.vidas_max}"

    def estado_texto(self) -> str:
        if self.terminou:
            return f"a palavra era {self.palavra}"
        return (f"categoria {self.categoria}, {len(self.base)} letras, faltam {self.faltam()} "
                f"letras diferentes, letras erradas: {', '.join(self.erradas) or 'nenhuma'} "
                "(não sopre a palavra)")

    def status(self) -> str:
        if self.terminou:
            return super().status()
        return "Chuta uma letra!"

    # ------------------------------------------------------------ tela
    def _teclas(self, ret):
        out = {}
        larg = min(66, (ret.width() - 40) / 13)
        for l, linha in enumerate(TECLAS):
            x0 = ret.center().x() - larg * 13 / 2
            for k, ch in enumerate(linha):
                out[ch] = QRectF(x0 + k * larg + 4, ret.bottom() - 2 * (larg + 4) + l * (larg + 4) - 10,
                                 larg - 8, larg - 2)
        return out

    def _gotinha_pos(self, ret):
        return QPointF(ret.left() + ret.width() * 0.22, ret.top() + ret.height() * 0.5)

    def centro_alvo(self, alvo, ret):
        return None                                # o Atlas não joga aqui

    def desenhar(self, p, ret, anim=None):
        # a gotinha com os balões
        g = self._gotinha_pos(ret)
        expr = ("triste" if self.vencedor == HUMANO else "muito_feliz" if self.vencedor == ATLAS
                else "surpreso" if self.ultimo and "balao" in self.ultimo.alvos and anim is not None
                and anim < 1 else "feliz")
        pt.gotinha(p, g, 120, expr, olhar=(0, -0.6))
        mao = g + QPointF(40, -30)
        for k in range(self.vidas_max):
            ang = -60 + k * (120 / max(1, self.vidas_max - 1))
            c = QPointF(mao.x() + 150 * math.sin(math.radians(ang)) * 0.8,
                        mao.y() - 170 - 50 * math.cos(math.radians(ang)))
            viva = k < self.vidas
            estourando = (not viva and k == self.vidas and self.ultimo and "balao" in self.ultimo.alvos
                          and anim is not None and anim < 1)
            if viva or estourando:
                p.save()
                p.setPen(QPen(pt.cor("texto2", 150), 2))
                p.drawLine(mao, c + QPointF(0, 34))
                p.restore()
                esc = 1.0 + 0.6 * anim if estourando else 1.0
                op = (1 - anim) if estourando else 1.0
                p.save()
                p.setOpacity(op)
                p.setPen(Qt.NoPen)
                p.setBrush(pt.cor(CORES_BALAO[k % len(CORES_BALAO)]))
                p.drawEllipse(c, 28 * esc, 34 * esc)
                p.setBrush(pt.cor("branco", 120))
                p.drawEllipse(c + QPointF(-9, -12) * esc, 6 * esc, 9 * esc)
                p.restore()
        # a palavra
        area = QRectF(ret.left() + ret.width() * 0.42, ret.top() + 40, ret.width() * 0.56, 320)
        pt.texto(p, QRectF(area.left(), area.top(), area.width(), 40),
                 f"Categoria: {self.categoria}", 24, "texto2")
        letras = list(zip(self.palavra.upper(), self.base))
        n = len(letras)
        larg = min(62, area.width() / max(1, n))
        x0 = area.center().x() - larg * n / 2
        esc_nova = pt.pop(anim) if self.ultimo and "palavra" in self.ultimo.alvos else 1.0
        for k, (ch, b) in enumerate(letras):
            r = QRectF(x0 + k * larg, area.top() + 110, larg - 8, 80)
            if not b.isalpha():
                pt.texto(p, r, ch, 44, "texto2", peso=700)
                continue
            p.save()
            p.setPen(QPen(pt.cor("linha"), 5, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(r.left() + 4, r.bottom()), QPointF(r.right() - 4, r.bottom()))
            p.restore()
            if b in self.chutes or self.terminou:
                cor = "texto" if b in self.chutes else "vermelho"
                tam = 48 * (max(0.05, esc_nova) if b in self.chutes else 1.0)
                pt.texto(p, r, ch, tam, cor, peso=800)
        if self.erradas:
            pt.texto(p, QRectF(area.left(), area.top() + 220, area.width(), 40),
                     "Erradas: " + "  ".join(self.erradas), 24, "vermelho")
        for ch, r in self._teclas(ret).items():
            usada = ch in self.chutes or ch in self.erradas
            cor = "atlas" if ch in self.chutes else "vermelho" if ch in self.erradas else "lilas"
            pt.caixa(p, r, pt.cor(cor, 40 if usada else 70), raio=14,
                     borda=pt.cor(cor, 90 if usada else 200))
            pt.texto(p, r, ch, 26, "apagado" if usada else "texto", peso=700)

    def clique(self, x, y, ret):
        if self.terminou:
            return None
        for ch, r in self._teclas(ret).items():
            if r.contains(QPointF(x, y)):
                if ch in self.chutes or ch in self.erradas:
                    return None
                return ("letra", ch)
        return None
