"""A questão de múltipla escolha do modo estudo, desenhada por cima do jogo já escalado.

Em alta resolução (texto com acento e antialias, legível de longe), mas com moldura de
pixel art no estilo do HUD do mapinha: contorno escuro, borda vermelha chanfrada, fundo em
dois tons. Layout: cabeçalho (QUESTÃO, assunto, card n/total), a pergunta grande e as
alternativas A–D em grade 2x2, cada uma com a letra num selo. Embaixo, como responder.

Depois da resposta: a certa fica verde com ✓; a escolhida errada fica vermelha com ✗; as
outras apagam. Um letreiro em pixel ("ACERTOU!" / "ERROU! ERA A B") sobe na faixa de baixo.

desenhar_questao devolve os retângulos das alternativas (a janela usa para o clique).
"""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter

from hud.miniapps.mapinha import cena
from hud.miniapps.mapinha.estudo import LETRAS

C = cena.PALETAS["ultron"]
VERDE = QColor("#62d36a")
VERDE_FUNDO = QColor("#0f2a17")
VERDE_FUNDO2 = QColor("#17401f")
ERRO = QColor("#ff4a5c")
ERRO_FUNDO = QColor("#4a0a12")
APAGADO = QColor("#6b4a50")
VEU = QColor(6, 0, 2, 165)
T_ENTRAR = 0.28                    # s da animação de entrada


def _fonte(px: float, negrito: bool = True) -> QFont:
    f = QFont("DejaVu Sans")
    f.setBold(negrito)
    f.setPixelSize(max(6, int(px)))
    return f


def _caber(texto: str, ret: QRectF, maximo: float, minimo: float, flags) -> QFont:
    """A maior fonte (até `maximo` px) em que o texto cabe no retângulo."""
    px = maximo
    while px > minimo:
        f = _fonte(px)
        r = QFontMetrics(f).boundingRect(ret.toRect(), flags, texto)
        if r.height() <= ret.height() and r.width() <= ret.width():
            return f
        px -= max(1.0, px * 0.06)
    return _fonte(minimo)


def moldura(p: QPainter, ret: QRectF, u: float, borda: QColor, fundo: QColor, fundo2: QColor,
            borda2: Optional[QColor] = None):
    """Caixa em pixel art no tamanho da tela: cantos mordidos, borda chanfrada, 2 tons."""
    tinta = C["tinta"]
    b = max(1.0, round(u))
    p.fillRect(ret.adjusted(b, 0, -b, 0), tinta)
    p.fillRect(ret.adjusted(0, b, 0, -b), tinta)
    dentro = ret.adjusted(b, b, -b, -b)
    p.fillRect(dentro.adjusted(b, 0, -b, 0), borda)
    p.fillRect(dentro.adjusted(0, b, 0, -b), borda)
    p.fillRect(QRectF(dentro.left() + b, dentro.top(), dentro.width() - 2 * b, b),
               QColor(255, 255, 255, 70))                     # luz em cima
    miolo = dentro.adjusted(2 * b, 2 * b, -2 * b, -2 * b)
    p.fillRect(miolo, tinta)
    m2 = miolo.adjusted(b, b, -b, -b)
    p.fillRect(m2, fundo2)
    p.fillRect(QRectF(m2.left(), m2.center().y(), m2.width(), m2.height() / 2), fundo)
    if borda2 is not None:
        p.fillRect(QRectF(m2.left(), m2.top(), m2.width(), b), borda2)


def _selo(p: QPainter, ret: QRectF, letra: str, u: float, cor: QColor, fundo: QColor,
          texto: QColor):
    moldura(p, ret, u * 0.7, cor, fundo, fundo)
    p.setFont(_fonte(ret.height() * 0.55))
    p.setPen(texto)
    p.drawText(ret, Qt.AlignCenter, letra)


def desenhar_questao(p: QPainter, largura: int, altura: int, questao: dict,
                     resposta: Optional[dict] = None, tempo: float = 1.0, quem: str = "atlas",
                     numero: str = "", saida: float = 0.0) -> list:
    """questao = Questao.para_dict(); resposta = {certo, escolhida, certa} depois de responder.
    tempo = s desde que a questão apareceu (animação de entrada); saida = 0..1 (o painel desce
    e some, para ver a gotinha comemorar). Devolve [QRectF] das alternativas."""
    W, H = float(largura), float(altura)
    u = min(W / 640, H / 360)                     # 1 ponto do quadro em px de tela
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    k = min(1.0, max(0.0, tempo / T_ENTRAR)) * (1.0 - min(1.0, max(0.0, saida)))
    veu = QColor(VEU)
    veu.setAlpha(int(VEU.alpha() * k))
    p.fillRect(QRectF(0, 0, W, H), veu)
    pw = min(W * 0.88, 600 * u)
    ph = H * 0.74
    px = (W - pw) / 2
    py = H * 0.2 + (1 - min(1.0, tempo / T_ENTRAR)) ** 2 * 60 * u     # desce um pouco ao aparecer
    py += saida ** 2 * H                                              # e cai para fora ao sair
    painel = QRectF(round(px), round(py), round(pw), round(ph))
    moldura(p, painel, 2 * u, C["borda"], C["painel"], C["painel2"], C["borda2"])
    pad = 12 * u
    dentro = painel.adjusted(pad, pad * 0.8, -pad, -pad * 0.8)

    # cabeçalho: [QUESTÃO] assunto ........ 3/10
    hh = 13 * u
    cab = QRectF(dentro.left(), dentro.top(), dentro.width(), hh)
    rot = "QUESTÃO"
    f = _fonte(hh * 0.62)
    p.setFont(f)
    wr = QFontMetrics(f).horizontalAdvance(rot) + 10 * u
    pisca = resposta is None and int(tempo * 2) % 2 == 0
    selo = QRectF(cab.left(), cab.top(), wr, hh)
    moldura(p, selo, u * 0.7, C["destaque"] if pisca else C["borda"], C["painel2"], C["borda2"])
    p.setPen(C["texto"])
    p.drawText(selo, Qt.AlignCenter, rot)
    p.setFont(_fonte(hh * 0.55))
    p.setPen(C["destaque"])
    assunto = (questao.get("assunto") or "").upper()
    p.drawText(QRectF(selo.right() + 6 * u, cab.top(), cab.width() * 0.6, hh),
               Qt.AlignLeft | Qt.AlignVCenter, assunto)
    if numero:
        p.setPen(C["texto"])
        p.drawText(cab, Qt.AlignRight | Qt.AlignVCenter, numero)

    # a pergunta
    rodape_h = (16 if resposta is None else 22) * u
    corpo = QRectF(dentro.left(), cab.bottom() + 6 * u, dentro.width(),
                   dentro.height() - hh - 6 * u - rodape_h)
    perg_h = corpo.height() * 0.36
    perg = QRectF(corpo.left() + 4 * u, corpo.top(), corpo.width() - 8 * u, perg_h)
    flags = Qt.AlignCenter | Qt.TextWordWrap
    texto = questao.get("pergunta", "")
    p.setFont(_caber(texto, perg, 18 * u, 6 * u, flags))
    p.setPen(QColor("#ffffff"))
    p.drawText(perg, flags, texto)

    # as alternativas (2x2; com 2, uma embaixo da outra)
    opcoes = questao.get("opcoes", [])
    n = len(opcoes)
    grade = corpo.adjusted(0, perg_h + 6 * u, 0, 0)
    cols = 2 if n > 2 else 1
    linhas = math.ceil(n / cols) if n else 1
    gap = 6 * u
    bw = (grade.width() - gap * (cols - 1)) / cols
    bh = (grade.height() - gap * (linhas - 1)) / linhas
    rets = []
    escolhida = resposta.get("escolhida") if resposta else None
    certa = questao.get("certa")
    for i, op in enumerate(opcoes):
        cx, cy = i % cols, i // cols
        r = QRectF(round(grade.left() + cx * (bw + gap)), round(grade.top() + cy * (bh + gap)),
                   round(bw), round(bh))
        rets.append(QRectF(r))
        borda, fundo, fundo2, cor_txt, cor_selo, marca = C["borda2"], C["painel"], C["painel2"], \
            C["texto"], C["borda"], ""
        if resposta is not None:
            if i == certa:
                borda, fundo, fundo2, cor_txt, cor_selo, marca = VERDE, VERDE_FUNDO, VERDE_FUNDO2, \
                    QColor("#e8ffe8"), VERDE, "✓"
            elif i == escolhida:
                borda, fundo, fundo2, cor_txt, cor_selo, marca = ERRO, ERRO_FUNDO, ERRO_FUNDO, \
                    QColor("#ffe0e4"), ERRO, "✗"
            else:
                cor_txt, cor_selo = APAGADO, C["borda2"]
        moldura(p, r, u, borda, fundo, fundo2)
        s = min(r.height() - 10 * u, 26 * u)
        selo = QRectF(r.left() + 6 * u, r.center().y() - s / 2, s, s)
        _selo(p, selo, LETRAS[i], u, cor_selo, C["tinta"], QColor("#ffffff") if resposta is None
              or i in (certa, escolhida) else APAGADO)
        area = QRectF(selo.right() + 6 * u, r.top() + 5 * u,
                      r.right() - selo.right() - (20 if marca else 10) * u, r.height() - 10 * u)
        fl = Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap
        p.setFont(_caber(op, area, 12 * u, 4.5 * u, fl))
        p.setPen(cor_txt)
        p.drawText(area, fl, op)
        if marca:
            p.setFont(_fonte(14 * u))
            p.setPen(borda)
            p.drawText(QRectF(r.right() - 20 * u, r.top(), 16 * u, r.height()), Qt.AlignCenter, marca)

    # rodapé: como responder, ou o letreiro do resultado
    rod = QRectF(dentro.left(), dentro.bottom() - rodape_h + 3 * u, dentro.width(), rodape_h - 3 * u)
    if resposta is None:
        dica = ("Responda falando: \"é a B\" ou a resposta" if quem != "eu"
                else "Teclas 1–4 ou A–D, ou clique na alternativa")
        p.setFont(_fonte(rod.height() * 0.5, negrito=False))
        p.setPen(C["texto"])
        p.drawText(rod, Qt.AlignCenter, dica)
    else:
        if resposta.get("certo"):
            msg, cor = "ACERTOU!", VERDE
        else:
            msg, cor = f"ERROU! ERA A {LETRAS[certa] if certa is not None else '?'}", ERRO
        tam = max(1, int(rod.height() / 6))
        w = cena.largura_texto(msg, tam)
        x = int(rod.center().x() - w / 2)
        y = int(rod.top() + (rod.height() - 5 * tam) / 2)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            cena.texto_pixel(p, x + dx * tam // 2, y + dy * tam // 2, msg, C["tinta"], tam)
        cena.texto_pixel(p, x, y, msg, cor, tam)
    p.restore()
    return rets


def em_qual(rets: list, x: float, y: float) -> Optional[int]:
    for i, r in enumerate(rets):
        if r.contains(x, y):
            return i
    return None
