"""Notícia em tela cheia: "fala mais da segunda", "e a outra?", "de todas", fechar."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEventLoop, QPointF, QRect, Qt, QTimer, QEvent
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication

from config import ajustes

app = QApplication.instance() or QApplication([])


def esperar(ms: int):
    laco = QEventLoop()
    QTimer.singleShot(ms, laco.quit)
    laco.exec()


@pytest.fixture(autouse=True)
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(ajustes, "NOTICIAS_LOCAL", "Santos")
    return tmp_path


def noticias(n=3):
    from hud.noticias.busca import Noticia
    return [Noticia(f"Notícia {i}", f"Fonte{i}", manchete=f"Manchete {i}",
                    curto=f"Resumo curto {i}.",
                    longo=f"Primeira frase da {i}. Segunda frase da {i}.",
                    quando=time.time() - 3600) for i in range(n)]


class Voz:
    def __init__(self):
        self.falas, self.fins, self.cortes = [], [], 0

    def falar(self, frases, fim):
        self.falas.append(list(frases))
        self.fins.append(fim)

    def interromper(self):
        self.cortes += 1


_vivos = []


@pytest.fixture(autouse=True)
def fechar():
    yield
    while _vivos:
        c = _vivos.pop()
        c._espera.stop()
        c._fechar_janela()
        c._fechar_tela()
    esperar(5)


def controle_com_cartoes(voz):
    from hud.noticias.controle import ControleNoticias
    c = ControleNoticias(preparar=noticias, falar=voz.falar, interromper=voz.interromper,
                         popup=False)
    c.animar = False
    _vivos.append(c)
    c.mostrar(noticias())
    esperar(5)
    c.janela.t0 -= 10
    c.janela._tique()
    esperar(5)
    assert c.estado == "lendo"
    return c


def test_fala_mais_da_segunda_abre_em_tela_cheia():
    voz = Voz()
    c = controle_com_cartoes(voz)
    assert c.ler([2])
    esperar(5)
    assert c.estado == "tela_cheia" and c.janela is None          # o cartão virou a página
    assert c.tela is not None and c.tela.isVisible() and c.tela.atual == 1
    assert voz.cortes == 1                                       # cortou os resumos curtos
    assert voz.falas[-1] == ["Primeira frase da 1.", "Segunda frase da 1."]
    assert "Em tela cheia agora: a 2." in c.contexto()
    c.noticias[2].tipo = "local"
    assert "3. Manchete 2 (Fonte2) [notícia local: de Santos" in c.contexto()
    c.frase_comecou("Segunda frase da 1.")
    esperar(5)
    assert c.tela.frase == "Segunda frase da 1."                  # a frase lida fica escura
    voz.fins[-1]()                                               # acabou de ler
    esperar(5)
    assert c.estado == "tela_cheia" and c._espera.isActive()      # espera e depois encolhe


def test_e_a_outra_troca_a_pagina():
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.ler([1])
    esperar(5)
    t = c.tela
    c.ler([2])                                                   # "e a outra?"
    esperar(5)
    assert c.tela is t and t.atual == 1                          # a mesma página, desliza
    assert voz.falas[-1][0] == "Primeira frase da 1."
    voz.fins[-2]()                                               # o fim da fala cortada não vale
    esperar(5)
    assert not c._espera.isActive()


def test_de_todas_le_uma_depois_da_outra_e_encolhe_no_fim():
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.espera_s = 0.05
    c.ler([1, 2, 3])
    esperar(5)
    assert c.tela.atual == 0 and "Depois vêm: 2, 3." in c.contexto()
    voz.fins[-1]()
    esperar(5)
    assert c.tela.atual == 1 and voz.falas[-1][0] == "Primeira frase da 1."
    voz.fins[-1]()
    esperar(5)
    assert c.tela.atual == 2
    voz.fins[-1]()
    esperar(120)                                                 # passou a espera
    assert c.estado == "fechado" and c.tela is None


def test_esc_e_setas_e_clique_fora():
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.ler([1])
    esperar(5)
    t = c.tela
    t.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
    esperar(5)
    assert t.atual == 1
    t.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Left, Qt.NoModifier))
    esperar(5)
    assert t.atual == 0
    ev = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(3, 3), QPointF(3, 3), Qt.LeftButton,
                     Qt.LeftButton, Qt.NoModifier)
    t.mousePressEvent(ev)                                        # fora da página
    esperar(5)
    assert c.estado == "fechado" and c.tela is None


def test_ferramentas_ler_e_fechar():
    from hud.noticias import ferramentas
    voz = Voz()
    c = controle_com_cartoes(voz)
    assert not ferramentas.ler_noticia([7]).ok                   # só tem 3
    res = ferramentas.ler_noticia([3])
    assert res.ok and "Não diga" in res.mensagem
    esperar(5)
    assert c.tela.atual == 2
    assert ferramentas.fechar_noticias().ok
    esperar(5)
    assert c.estado == "fechado"
    # já fora da tela, "e a segunda?" ainda funciona (mostradas há pouco)
    assert "mostrou há pouco" in c.contexto()
    assert ferramentas.ler_noticia([2]).ok
    esperar(5)
    assert c.estado == "tela_cheia" and c.tela.atual == 1


def test_registro_conhece_as_ferramentas(tmp_path):
    from cerebro import ferramentas_haiku
    from executor.registro import Registro
    r = Registro(pasta_dados=tmp_path, modulos=["hud.noticias.ferramentas"])
    assert {"ler_noticia", "fechar_noticias", "noticia_detalhe", "noticias_todas",
            "noticia_so_essa"} <= set(r.ferramentas)
    assert "ler_noticia" in ferramentas_haiku.INSTRUCOES


def test_pinta_a_pagina_com_foto(tmp_path):
    from hud.noticias.tela_cheia import TelaNoticia
    lista = noticias(3)
    foto = tmp_path / "f.png"
    img = QImage(320, 200, QImage.Format_RGB32)
    img.fill(QColor(40, 120, 200))
    img.save(str(foto))
    lista[1].imagem = str(foto)
    lista[1].tipo = "local"
    t = TelaNoticia(lista, tela=QRect(0, 0, 1600, 900), animar=False)
    t.atual, t.abre, t.frase = 1, 1.0, "Segunda frase da 1."
    out = QImage(1600, 900, QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    t.pintar(p)
    p.end()
    from PySide6.QtCore import QRectF
    cont = QRectF(0, 0, t.pagina.width(), t.pagina.height())
    meio = t.ret_foto(cont).translated(t.pagina.topLeft()).center()
    c = QColor(out.pixel(int(meio.x()), int(meio.y())))
    assert abs(c.red() - 40) < 14 and abs(c.blue() - 200) < 14
    pasta_prints = os.environ.get("ATLAS_PRINTS")
    if pasta_prints:
        out.save(os.path.join(pasta_prints, "noticia_tela_cheia.png"))
    t.deleteLater()


# ---------------------------------------------------------------- os quatro pedidos (ferramentas)
def test_pedido_me_fala_mais_dessa_abre_so_ela():
    """ "Me fala mais dessa" enquanto o Atlas lê o cartão 3: o contexto diz qual é "essa"."""
    from hud.noticias import ferramentas
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.janela.destacar(2)                                         # a voz está no cartão 3
    assert "lendo agora o cartão 3" in c.contexto()
    res = ferramentas.noticia_detalhe(3)
    assert res.ok and "Não diga NADA" in res.mensagem
    esperar(5)
    assert c.estado == "tela_cheia" and c.tela.atual == 2 and c.modo == "uma"
    assert c._fila == [] and c.tela.fila is None                 # só ela, sem etiqueta "Todas"
    assert voz.falas[-1] == ["Primeira frase da 2.", "Segunda frase da 2."]   # o resumo longo
    assert "É a última." in c.contexto()
    assert not ferramentas.noticia_detalhe(9).ok


def test_pedido_e_a_outra_desliza_na_mesma_tela():
    from hud.noticias import ferramentas
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.animar = True
    ferramentas.noticia_detalhe(1)
    esperar(5)
    t = c.tela
    t.animar = True
    assert '"a próxima" = a 2.' in c.contexto()                  # o Haiku sabe qual é "a outra"
    ferramentas.noticia_detalhe(2)                               # "e a outra?"
    esperar(60)
    assert c.tela is t and t.atual == 1 and t.anterior == 0      # no meio da transição
    assert 0.0 < t.troca < 1.0
    esperar(600)
    assert t.anterior is None and t.troca == 1.0                 # a transição terminou
    assert voz.falas[-1][0] == "Primeira frase da 1."


def test_pedido_fala_de_todas_passa_sozinho():
    from hud.noticias import ferramentas
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.espera_s = 0.05
    assert ferramentas.noticias_todas().ok
    esperar(5)
    assert c.modo == "todas" and c.tela.atual == 0 and c.tela.fila == (1, 3)
    for k in (1, 2):
        voz.fins[-1]()                                           # acabou de ler: passa sozinho
        esperar(5)
        assert c.tela.atual == k and c.tela.fila == (k + 1, 3)
        assert voz.falas[-1][0] == f"Primeira frase da {k}."
    voz.fins[-1]()
    esperar(150)
    assert c.estado == "fechado"
    # "a partir da segunda"
    assert ferramentas.noticias_todas(2).ok
    esperar(5)
    assert c.tela.atual == 1 and c._fila == [2]


def test_pedido_so_essa_para_a_fila_e_fecha_depois():
    from hud.noticias import ferramentas
    voz = Voz()
    c = controle_com_cartoes(voz)
    c.espera_s = 5.0
    c.espera_so_essa_s = 0.05
    assert not ferramentas.noticia_so_essa().ok                  # sem tela cheia ainda
    ferramentas.noticias_todas()
    esperar(5)
    falas = len(voz.falas)
    assert ferramentas.noticia_so_essa().ok
    esperar(5)
    assert c.modo == "so_essa" and c._fila == [] and c.tela.fila is None
    assert len(voz.falas) == falas and voz.cortes == 1           # não corta nem recomeça a atual
    voz.fins[-1]()                                               # acabou a atual
    esperar(150)
    assert c.estado == "fechado"                                 # não passou para a 2


def test_para_e_esc_fecham_e_voltam_ao_normal():
    from hud.noticias import ferramentas
    voz = Voz()
    c = controle_com_cartoes(voz)
    ferramentas.noticias_todas()
    esperar(5)
    assert ferramentas.fechar_noticias().ok                      # "para"
    esperar(5)
    assert c.estado == "fechado" and c.tela is None and c.modo == "" and c._fila == []
    cortes = voz.cortes
    ferramentas.noticia_detalhe(2)
    esperar(5)
    c.tela.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    esperar(5)
    assert c.estado == "fechado" and voz.cortes == cortes + 1    # Esc corta a leitura


def test_prints_da_tela_cheia(tmp_path):
    """Prints para o usuário: abrindo, aberta, trocando ("e a outra?") e "todas"."""
    import tempfile
    from pathlib import Path
    from PySide6.QtCore import QRectF
    from hud.noticias.tela_cheia import TelaNoticia
    pasta = Path(os.environ.get("ATLAS_IMAGENS", Path(tempfile.gettempdir()) / "atlas-ilha"))
    pasta.mkdir(parents=True, exist_ok=True)
    lista = noticias(3)
    cores = [(214, 92, 60), (40, 120, 200), (46, 160, 110)]
    for i, n in enumerate(lista):
        foto = tmp_path / f"f{i}.png"
        img = QImage(640, 400, QImage.Format_RGB32)
        img.fill(QColor(*cores[i]))
        img.save(str(foto))
        n.imagem = str(foto)
        n.manchete = ["OpenAI lança modelo que roda no celular",
                      "Chip brasileiro entra em produção em Campinas",
                      "Mojang anuncia atualização de cavernas"][i]
        n.longo = ("A empresa mostrou hoje um modelo pequeno que funciona sem internet. "
                   "Ele responde em menos de um segundo num celular comum. "
                   "A versão de testes sai no mês que vem.")
    lista[1].tipo = "local"
    t = TelaNoticia(lista, tela=QRect(0, 0, 1920, 1080), animar=False)
    t.origem = QRectF(1500, 40, 360, 220)                        # o cartão de onde cresce

    def foto(nome, **estado):
        for k, v in estado.items():
            setattr(t, k, v)
        out = QImage(1920, 1080, QImage.Format_ARGB32_Premultiplied)
        out.fill(QColor(70, 80, 96))                             # a área de trabalho atrás
        p = QPainter(out)
        t.pintar(p)
        p.end()
        out.save(str(pasta / nome))
        return out

    foto("noticia_tc_1_abrindo.png", atual=0, abre=0.45)
    foto("noticia_tc_2_aberta.png", atual=0, abre=1.0,
         frase="Ele responde em menos de um segundo num celular comum.")
    foto("noticia_tc_3_trocando.png", atual=1, anterior=0, troca=0.45, sentido=1, frase=None)
    t.mostrar_fila(2, 3)
    out = foto("noticia_tc_4_todas.png", atual=1, anterior=None, troca=1.0)
    assert t.fila == (2, 3)
    canto = QColor(out.pixel(int(t.pagina.right() - 25), int(t.pagina.top() + 36)))
    assert canto.red() < 60                                      # a etiqueta escura "Todas"
    for nome in ("noticia_tc_1_abrindo.png", "noticia_tc_2_aberta.png",
                 "noticia_tc_3_trocando.png", "noticia_tc_4_todas.png"):
        assert (pasta / nome).stat().st_size > 10_000
    t.deleteLater()
