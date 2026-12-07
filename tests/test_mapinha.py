"""Testes do mapinha: modo conversa/estudo, monitor, boneco, flashcards e desenho.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_mapinha.py
Nada aqui abre janela de verdade nem chama o Haiku.
"""
import datetime as dt
import json
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.mapinha import estudo, modo as modo_mod
from hud.miniapps.mapinha.boneco import CHAO, LARGURA, SUPERFICIES, Boneco, pode_pular
from hud.miniapps.mapinha.modo import ModoLivre, e_saida
from hud.miniapps.mapinha.posicao import e_jogo, escolher_lado

MONITORES = [{"indice": 0, "x": 1920, "y": 0}, {"indice": 1, "x": 0, "y": 0}]   # 1 = esquerdo


@pytest.fixture(autouse=True)
def sem_mexer_nas_janelas(monkeypatch):
    """Nenhum teste fala com a extensão do GNOME nem abre o Claude de verdade."""
    from hud.miniapps.mapinha import layout
    monkeypatch.setattr(layout, "organizar_claude", lambda *a, **k: "teste")
    monkeypatch.setattr(layout, "abrir_claude", lambda: None)


@pytest.fixture(autouse=True)
def pasta_temporaria(tmp_path):
    antes = estudo.PASTA_DADOS
    estudo.PASTA_DADOS = tmp_path
    yield tmp_path
    estudo.PASTA_DADOS = antes


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------------ modo
class Relogio:
    def __init__(self):
        self.agora = 1000.0

    def __call__(self):
        return self.agora


def test_modo_entra_sai_e_expira():
    r = Relogio()
    m = ModoLivre(relogio=r)
    assert not m.ativo and not m.expirou() and m.nota() == ""
    assert m.entrar("conversa") is None
    assert m.ativo and "conversa livre" in m.nota()
    r.agora += modo_mod.SILENCIO_MAXIMO - 1
    assert not m.expirou()
    m.tocar()                                   # alguém falou: zera
    r.agora += modo_mod.SILENCIO_MAXIMO - 1
    assert not m.expirou()
    r.agora += 2
    assert m.expirou()
    assert m.entrar("estudo") == "conversa"     # trocar de modo
    assert not m.expirou() and "ULTRON" in m.nota()
    assert m.sair() == "estudo" and not m.ativo
    with pytest.raises(ValueError):
        m.entrar("dança")


@pytest.mark.parametrize("frase", ["chega de conversa", "pode parar", "Chega de papo, Atlas.",
                                   "acabou a conversa", "vamos parar"])
def test_saida_da_conversa(frase):
    assert e_saida("conversa", frase)


@pytest.mark.parametrize("frase", ["sair do modo estudo", "acabou o estudo", "chega de estudar",
                                   "pode parar", "terminou o estudo", "desliga o modo Ultron"])
def test_saida_do_estudo(frase):
    assert e_saida("estudo", frase)


@pytest.mark.parametrize("modo,frase", [
    ("conversa", "pode parar de chover amanhã?"),             # pergunta
    ("conversa", "o que é mitocôndria"),
    ("estudo", "a resposta é a mitocôndria"),
    ("conversa", "acabou o estudo"),                         # frase do outro modo
    ("estudo", "eu acho que a gente podia parar um pouco e depois voltar para estudar mais tarde hoje"),
])
def test_nao_e_saida(modo, frase):
    assert not e_saida(modo, frase)


def test_modo_inativo_nao_sai():
    assert not ModoLivre().e_saida("chega de conversa")


# ------------------------------------------------------------------ monitor
def test_tela_cheia_no_direito_abre_no_esquerdo():
    janelas = [{"monitor": 0, "tela_cheia": True, "app": "Firefox", "em_foco": True}]
    assert escolher_lado(janelas, MONITORES) == "esquerdo"


def test_jogo_no_direito_abre_no_esquerdo_mesmo_sem_tela_cheia():
    janelas = [{"monitor": 0, "app": "Steam", "titulo": "Hollow Knight"},
               {"monitor": 1, "app": "Terminal", "em_foco": True}]
    assert escolher_lado(janelas, MONITORES) == "esquerdo"


def test_vai_para_o_monitor_sem_a_janela_em_foco():
    assert escolher_lado([{"monitor": 1, "app": "Code", "em_foco": True}], MONITORES) == "direito"
    assert escolher_lado([{"monitor": 0, "app": "Code", "em_foco": True}], MONITORES) == "esquerdo"


def test_minimizada_nao_conta_e_sem_dica_e_esquerdo():
    janelas = [{"monitor": 0, "tela_cheia": True, "minimizada": True, "app": "mpv"},
               {"monitor": 1, "app": "Code", "em_foco": True}]
    assert escolher_lado(janelas, MONITORES) == "direito"
    assert escolher_lado([], MONITORES) == "esquerdo"
    assert escolher_lado([{"monitor": 0, "em_foco": True}], [MONITORES[0]]) == "esquerdo"


def test_monitor_direito_marcado_em_tela_cheia():
    mons = [dict(MONITORES[0], tela_cheia=True), MONITORES[1]]
    janelas = [{"monitor": 1, "app": "Code", "em_foco": True}]
    assert escolher_lado(janelas, mons) == "esquerdo"


MONITORES_GEO = [{"indice": 0, "x": 1920, "y": 0, "largura": 1920, "altura": 1080},
                 {"indice": 1, "x": 0, "y": 0, "largura": 1920, "altura": 1080}]


def test_jogo_sem_borda_no_direito_pelo_retangulo():
    # jogo desconhecido, sem tela_cheia, mas cobrindo o monitor direito inteiro
    jogo = {"monitor": 0, "app": "Hades II", "x": 1910, "y": -10,
            "visivel": {"x": 1920, "y": 0, "largura": 1920, "altura": 1080}}
    foco = {"monitor": 1, "app": "Code", "em_foco": True,
            "visivel": {"x": 100, "y": 50, "largura": 1200, "altura": 900}}
    assert escolher_lado([jogo, foco], MONITORES_GEO) == "esquerdo"
    # maximizada (navegador) não conta como jogo
    navegador = dict(jogo, app="Chrome", maximizada=True)
    assert escolher_lado([navegador, foco], MONITORES_GEO) == "direito"


def test_monitor_pelo_centro_da_janela():
    from hud.miniapps.mapinha.posicao import monitor_da_janela
    # a extensão disse monitor 1, mas a janela foi arrastada para a direita
    j = {"monitor": 1, "visivel": {"x": 2500, "y": 200, "largura": 800, "altura": 600}}
    assert monitor_da_janela(j, MONITORES_GEO) == 0
    assert monitor_da_janela({"monitor": 1}, MONITORES_GEO) == 1     # sem retângulo
    assert escolher_lado([dict(j, em_foco=True)], MONITORES_GEO) == "esquerdo"


def test_e_jogo():
    assert e_jogo({"app": "Minecraft* 1.21"})
    assert e_jogo({"app_id": "steam_app_570", "titulo": "Dota 2"})
    assert not e_jogo({"app": "Twitch", "titulo": "switch de rede"})


# ------------------------------------------------------------------ boneco
def _no_chao_ou_plataforma(b: Boneco) -> bool:
    return any(abs(b.y - s.y) < 1e-6 and s.x0 - 1e-6 <= b.x <= s.x1 + 1e-6 for s in SUPERFICIES)


def test_boneco_passeia_por_todos_os_estados_sem_sair_do_mapa():
    b = Boneco(random.Random(7))
    superficies = set()
    for _ in range(15 * 240):                     # 4 min a 15 fps
        b.passo(1 / 15)
        assert 0 <= b.x <= LARGURA
        assert b.y <= CHAO + 1e-6                 # nunca atravessa o chão
        if b.sup is not None:
            assert _no_chao_ou_plataforma(b)
            superficies.add(b.sup)
        p = b.pose()
        assert set(p) >= {"x", "y", "dir", "pernas", "olhar", "piscando", "estado", "sentado"}
    assert {"parado", "andando", "pulando", "sentado", "olhando"} <= b.visitados
    assert len(superficies) >= 3                  # fez parkour por plataformas


def test_boneco_para_e_olha_para_frente_quando_o_atlas_fala():
    b = Boneco(random.Random(1))
    for _ in range(60):
        b.passo(1 / 15)
    for _ in range(40):                           # se estava no ar, termina o pulo antes
        b.passo(1 / 15, falando=True)
    assert b.estado == "conversando" and b.dir == 0 and b.sup is not None
    x = b.x
    for _ in range(30):
        b.passo(1 / 15, falando=True)
    assert b.x == x                               # parado enquanto fala
    for _ in range(60):
        b.passo(1 / 15)
    assert b.estado != "conversando"              # voltou a passear


def test_boneco_serio_no_estudo_nao_pula():
    b = Boneco(random.Random(3), modo="estudo")
    for _ in range(15 * 120):
        b.passo(1 / 15)
    assert "pulando" not in b.visitados and "pulinho" not in b.visitados
    assert "sentado" in b.visitados


def test_saltos_possiveis():
    chao = SUPERFICIES[0]
    assert pode_pular(chao, SUPERFICIES[1])
    assert not pode_pular(chao, SUPERFICIES[3])   # a mais alta não dá do chão
    assert pode_pular(SUPERFICIES[3], chao)       # descer sempre dá
    # toda plataforma é alcançável de algum lugar
    for alvo in SUPERFICIES[1:]:
        assert any(pode_pular(de, alvo) for de in SUPERFICIES if de != alvo)


# ------------------------------------------------------------------ flashcards
CARDS = [{"frente": "Organela que produz ATP?", "verso": "Mitocôndria"},
         {"frente": "Onde fica o DNA nos eucariontes?", "verso": "No núcleo"},
         {"frente": "Organela da fotossíntese?", "verso": "Cloroplasto"}]


def test_baralho_guarda_e_ignora_repetidos(pasta_temporaria):
    b = estudo.Baralho.abrir_ou_criar("Biologia celular")
    assert b.adicionar(CARDS) == 3
    assert b.adicionar([{"frente": "organela que produz ATP", "verso": "x"},
                        {"frente": "", "verso": "y"}, "lixo"]) == 0
    b.salvar()
    arquivo = pasta_temporaria / "estudos" / "biologia-celular.json"
    assert arquivo.exists()
    de_novo = estudo.Baralho.carregar("biologia celular")
    assert [c.frente for c in de_novo.cards] == [c["frente"] for c in CARDS]
    assert estudo.listar_baralhos() == [{"assunto": "Biologia celular", "cards": 3, "para_hoje": 3}]
    assert estudo.achar_baralho("o de biologia").assunto == "Biologia celular"


def test_repeticao_espacada():
    hoje = dt.date(2026, 12, 6)
    c = estudo.Card("a", "b")
    assert c.vence(hoje)
    c.responder(True, hoje)
    assert c.caixa == 1 and c.proxima == "2026-12-07" and not c.vence(hoje)
    c.responder(True, dt.date(2026, 12, 7))
    assert c.caixa == 2 and c.proxima == "2026-12-09"
    c.responder(False, dt.date(2026, 12, 9))
    assert c.caixa == 0 and c.vence(dt.date(2026, 12, 9)) and (c.acertos, c.erros) == (2, 1)
    for _ in range(20):
        c.responder(True, hoje)
    assert c.caixa == len(estudo.INTERVALOS) - 1


def test_sessao_repete_o_que_errou_e_guarda(pasta_temporaria):
    hoje = dt.date(2026, 12, 6)
    b = estudo.Baralho("Bio")
    b.adicionar(CARDS)
    s = estudo.Sessao(b, hoje=hoje)
    assert s.placar()["total"] == 3 and not s.virado
    assert s.virar().frente == CARDS[0]["frente"] and s.virado
    s.marcar(True)
    assert s.card.frente == CARDS[1]["frente"] and not s.virado
    s.marcar(False)                               # errou: volta no fim
    s.marcar(True)
    assert s.card.frente == CARDS[1]["frente"]
    s.marcar(True)
    assert s.terminou and s.placar()["acertos"] == 3 and s.placar()["erros"] == 1
    linhas = (pasta_temporaria / "estudos" / "historico.jsonl").read_text().splitlines()
    assert len(linhas) == 4 and json.loads(linhas[1])["acertou"] is False
    # amanhã só voltam os que vencem; o errado (caixa 0 -> acertou hoje = caixa 1) volta amanhã
    salvo = estudo.Baralho.carregar("Bio")
    assert salvo.para_revisar(hoje) == []
    assert len(salvo.para_revisar(hoje + dt.timedelta(days=1))) == 3


def test_revisar_poe_os_dificeis_primeiro():
    hoje = dt.date(2026, 12, 6)
    b = estudo.Baralho("x")
    b.adicionar(CARDS)
    b.cards[0].caixa, b.cards[0].proxima = 3, "2026-12-01"
    b.cards[1].caixa, b.cards[1].proxima = 0, "2026-12-05"
    b.cards[2].caixa, b.cards[2].proxima = 2, "2026-12-30"      # ainda não vence
    assert b.para_revisar(hoje) == [1, 0]


# ------------------------------------------------------------------ controle + janela (offscreen)
def test_controle_abre_mapinha_estuda_e_fecha(app, pasta_temporaria):
    from hud.miniapps.mapinha import ferramentas as f

    mudancas = []
    c = f.ControleModos(lado=lambda: "esquerdo")
    c.ao_mudar.append(mudancas.append)
    r = f.vamos_conversar()
    app.processEvents()
    assert r.ok and c.ativo and c.janela is not None and c.janela.isVisible()
    assert c.janela.timer.isActive()              # anima só aberta
    assert "conversa livre" in c.contexto()
    c.janela.hide()
    assert not c.janela.timer.isActive()          # escondida: zero quadros
    c.janela.show()
    assert c.janela.timer.isActive()

    # boca mexe com a voz quando o Atlas fala
    c.estado_atlas, c.nivel_voz = "falando", 0.8
    for _ in range(5):
        c.janela.passo(1 / 15)
    assert c.janela.boca > 0.1

    r = f.vamos_estudar("biologia")
    app.processEvents()
    assert r.ok and c.modo.nome == "estudo" and c.janela.modo == "estudo"
    assert c.janela.lado == "direito"             # o Ultron sempre no monitor da direita
    r = f.criar_flashcards("Biologia celular", CARDS)
    assert r.ok and "jogo" in r.mensagem and CARDS[0]["frente"] not in r.mensagem
    assert "ULTRON" in c.contexto() and "próxima do jogo" in c.contexto()
    r = f.mostrar_cards(True)                     # "mostra os cards": o card simples de antes
    assert r.ok and CARDS[0]["frente"] in r.mensagem
    assert "FRENTE: Organela que produz ATP?" in c.contexto()
    assert c.card_na_tela()["virado"] is False
    assert f.virar_card().ok and c.card_na_tela()["virado"] is True
    r = f.marcar_card(True)
    assert r.ok and "amanhã" in r.mensagem and CARDS[1]["frente"] in r.mensagem
    assert f.proximo_card().ok and c.sessao.card.frente == CARDS[2]["frente"]
    assert f.listar_flashcards().dados[0]["cards"] == 3
    assert f.mostrar_cards(False).ok and not c.cards_visiveis
    # desenha um quadro do modo vermelho com o card
    from PySide6.QtGui import QImage, QPainter
    img = QImage(c.janela.size(), QImage.Format_RGB32)
    p = QPainter(img)
    c.janela.desenhar_em(p)
    p.end()
    assert not img.isNull()

    r = f.sair_modo_estudo()
    app.processEvents()
    assert r.ok and not c.ativo and c.janela is None and c.sessao is None
    assert mudancas == ["conversa", "estudo", None]
    assert f.sair_modo_estudo().mensagem.startswith("Nenhum modo")


def test_quadros_dos_dois_temas(app, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from hud.miniapps.mapinha import cena

    b = Boneco(random.Random(2))
    for _ in range(30):
        b.passo(1 / 15)
    info = {"nivel": "Amigo", "pontos": 42, "humor": "feliz"}
    img = cena.novo_quadro()
    cena.desenhar_quadro(img, b.pose(), "conversa", 1.0, info=info, estado="ouvindo")
    assert (img.width(), img.height()) == (640, 360)
    cores = {img.pixel(x, y) for x in range(0, 640) for y in range(0, 360)}
    assert len(cores) <= 80                        # paleta fechada
    x, y = int(b.x) * 2, int(b.y) * 2 - 20
    perto = {img.pixelColor(x + dx, y + dy).name() for dx in range(-10, 11) for dy in range(-14, 10)}
    assert "#f4f4f4" in perto                      # o Atlas branco
    img.scaled(1920, 1080, Qt.IgnoreAspectRatio, Qt.FastTransformation).save(str(tmp_path / "conversa.png"))

    e = Boneco(random.Random(2), modo="estudo")
    img2 = cena.novo_quadro()
    cena.desenhar_quadro(img2, e.pose(), "estudo", 1.0, boca=0.9, info=info, estado="falando")
    x, y = int(e.x) * 2, int(e.y) * 2 - 20
    perto = {img2.pixelColor(x + dx, y + dy).name() for dx in range(-10, 11) for dy in range(-14, 10)}
    assert QColor("#e8283c").name() in perto       # o Atlas vermelho no Ultron
    cores = {img2.pixel(x, y) for x in range(0, 640) for y in range(0, 360)}
    assert len(cores) <= 64                        # preto e vermelho, sério


def test_registro_conhece_as_ferramentas(tmp_path):
    from executor.registro import Registro
    reg = Registro(pasta_dados=tmp_path, modulos=["hud.miniapps.mapinha.ferramentas"])
    nomes = {t["name"] for t in reg.para_api()}
    assert {"vamos_conversar", "parar_conversa"} <= nomes
    assert "vamos_estudar" not in nomes            # o modo estudo é do plugin modo_estudo
    from hud.miniapps.mapinha.ferramentas import FERRAMENTAS_ESTUDO
    nomes = {f.nome for f in FERRAMENTAS_ESTUDO}
    assert {"vamos_estudar", "sair_modo_estudo",
            "criar_flashcards", "revisar_flashcards", "marcar_card", "virar_card",
            "proximo_card", "listar_flashcards", "responder_questao", "modo_jogo_estudo",
            "mostrar_cards"} <= nomes


def test_gotinha_da_ilha_fica_vermelha(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from hud.ilha import rosto

    img = QImage(120, 120, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    rosto.desenhar(p, QRectF(0, 0, 120, 120), rosto.parametros("serio"), tinta=QColor(240, 52, 70))
    p.end()
    c = img.pixelColor(60, 75)
    assert c.red() > 150 and c.green() < 90
