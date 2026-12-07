"""Testes do modo festa: controle, hub, janela, saída, amizade e a velha imbatível.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_festa.py
As regras de cada jogo estão em test_festa_tabuleiro/sorte/cartas/rapidinhos.py.
Nada aqui abre janela de verdade nem chama o Haiku. FESTA_PNG=pasta salva os PNGs.
"""
import os
import random
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

from executor.contrato import Resultado
from hud.miniapps.festa import catalogo, ferramentas as ff
from hud.miniapps.festa.base import HUMANO, ATLAS
from hud.miniapps.festa.ferramentas import ControleFesta, e_saida
from hud.miniapps.festa.hub import Hub
from hud.miniapps.festa.jogos.velha import Velha


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class ModoFalso:
    def __init__(self):
        self.nome = None
        self.toques = 0

    def tocar(self):
        self.toques += 1


class ModosFalso:
    """O ControleModos do mapinha, só o que a festa usa."""

    def __init__(self, lado="esquerdo"):
        self.modo = ModoFalso()
        self.ao_mudar = []
        self.lado = lado

    @property
    def ativo(self):
        return self.modo.nome is not None

    def entrar(self, nome, lado=None):
        self.modo.nome = nome
        self.lado_pedido = lado
        for f in list(self.ao_mudar):
            f(nome)
        return Resultado(True, "ok", dados={"modo": nome, "monitor": self.lado})

    def sair(self, motivo=""):
        self.modo.nome = None
        for f in list(self.ao_mudar):
            f(None)
        return Resultado(True, "saiu")


def controle(app, **k):
    modos = ModosFalso(**k)
    c = ControleFesta(modos=modos, com_janela=False, abrir_xadrez=lambda nivel: Resultado(True, f"xadrez {nivel}"))
    c.dormir = lambda s: None
    c.sincrono = True
    c.coment.rng = random.Random(3)
    return c, modos


# ------------------------------------------------------------------ catálogo e frases
def test_catalogo_todos_os_jogos_carregam():
    faltando = [e.id for e in catalogo.JOGOS if e.modulo and catalogo.classe(e.id) is None]
    assert faltando == []
    assert len(catalogo.disponiveis()) >= 25
    for e in catalogo.JOGOS:
        if e.modulo:
            cls = catalogo.classe(e.id)
            assert cls.id == e.id, e.id
            assert cls.titulo and cls.subtitulo


@pytest.mark.parametrize("fala,jogo", [
    ("vamos de damas", "damas"), ("bora de lig 4", "lig4"), ("joga um jogo da velha comigo", "velha"),
    ("batalha naval", "naval"), ("cobras e escadas", "cobras"), ("bora de gamão", "gamao"),
    ("pedra papel e tesoura", "ppt"), ("quero jogar xadrez", "xadrez"), ("adivinhe o número", "adivinha"),
    ("vamos de memória", "memoria"), ("campo minado", "minado"), ("dominó", "domino"),
])
def test_achar_jogo_pela_fala(fala, jogo):
    assert catalogo.achar(fala) == jogo


@pytest.mark.parametrize("fala,sai", [
    ("acabou a festa", True), ("chega de jogo", True), ("cansei de jogar", True),
    ("sair do modo festa", True), ("acabou a festa?", False), ("vamos de damas", False),
])
def test_saida_da_festa(fala, sai):
    assert e_saida(fala) is sai


# ------------------------------------------------------------------ controle
def test_abrir_liga_conversa_com_posicao_fixa(app):
    """Jogos SEMPRE na direita e mapinha SEMPRE na esquerda, seja qual for a regra do mapinha."""
    for lado_da_regra in ("esquerdo", "direito"):
        c, modos = controle(app, lado=lado_da_regra)
        r = c.abrir()
        assert r.ok and c.ativo and modos.modo.nome == "conversa"
        assert r.dados["monitor_jogos"] == "direito"
        assert modos.lado_pedido == "esquerdo"
    assert "Modo festa" in c.contexto() and "hub" in c.contexto()


class _Tela:
    def __init__(self, x, w=1920, h=1080, barra=32):
        from PySide6.QtCore import QRect
        self._g = QRect(x, 0, w, h)
        self._a = QRect(x, barra, w, h - barra)

    def geometry(self):
        return self._g

    def availableGeometry(self):
        return self._a


def test_posicoes_pelo_x_real_das_telas(app, monkeypatch):
    """A ordem vem do x real (a lista do Qt pode vir fora de ordem) e cada janela pega o
    monitor inteiro menos a barra do GNOME."""
    from PySide6.QtGui import QGuiApplication
    from hud.miniapps.festa.janela import JanelaFesta
    from hud.miniapps.mapinha.janela import JanelaMapinha
    telas = [_Tela(1920, 2560, 1440), _Tela(0)]          # direita primeiro na lista
    monkeypatch.setattr(QGuiApplication, "screens", staticmethod(lambda: telas))
    c, _ = controle(app)
    jf = JanelaFesta(c)
    jf.posicionar("direito")
    assert (jf.x(), jf.y(), jf.width(), jf.height()) == (1920, 32, 2560, 1408)
    jm = JanelaMapinha("conversa")
    jm.posicionar("esquerdo")
    assert (jm.x(), jm.y(), jm.width(), jm.height()) == (0, 32, 1920, 1048)
    jm.deleteLater()
    jf.deleteLater()


def test_escolher_jogar_e_atlas_responde(app):
    c, modos = controle(app)
    c.abrir()
    r = c.escolher("vamos de velha", "dificil")
    assert r.ok and c.tela == "jogo" and c.jogo.id == "velha" and c.jogo.nivel == "dificil"
    j = c.jogo
    if j.vez == ATLAS:                       # o laço síncrono já jogou
        pass
    assert j.vez == HUMANO
    livre = j.t.index("")
    antes = sum(1 for x in j.t if x)
    assert c.acao_humano(livre).ok
    assert sum(1 for x in j.t if x) == antes + 2       # o dele e o meu
    assert j.ultimo.quem == ATLAS and modos.modo.toques >= 1
    assert "Jogo da velha" in c.contexto() and "último lance" in c.contexto()
    # lance inválido não quebra e avisa
    ocupada = next(i for i, x in enumerate(j.t) if x)
    assert not c.acao_humano(ocupada).ok


def test_placar_da_noite_amizade_e_revanche_troca_quem_comeca(app, monkeypatch):
    avisos = []
    from amizade import amizade
    monkeypatch.setattr(amizade, "avisar", lambda tipo, quantidade=1, detalhe="": avisos.append((tipo, detalhe)))
    c, _ = controle(app)
    c.abrir()
    c.escolher("velha", "facil")
    primeiro = c.jogo.vez
    for _ in range(20):
        j = c.jogo
        if j.terminou:
            break
        c.acao_humano(j.t.index(""))
    assert c.jogo.terminou
    v = c.placar["velha"]
    assert sum(v.values()) == 1
    assert avisos and avisos[0][0] == "junto" and avisos[0][1].startswith("festa:velha")
    c.revanche()
    assert c.jogo.n_lances <= 1 and not c.jogo.terminou
    # quem começa alterna (se o Atlas começou, ele já jogou um lance)
    comecou_atlas = c.jogo.n_lances == 1
    assert comecou_atlas == (primeiro == HUMANO)


def test_fala_vai_pelo_jogo_aberto(app):
    c, _ = controle(app)
    c.escolher("forca")
    r = c.falado("letra a")
    assert r.ok or "letra" in r.mensagem.lower() or r.mensagem
    c.escolher("ppt")
    assert c.falado("pedra").ok


def test_corrida_resposta_velha_do_atlas_e_descartada(app):
    c, _ = controle(app)
    c.sincrono = False
    esperas = []
    c.dormir = lambda s: esperas.append(s)
    c.escolher("tabuada", "facil")
    j = c.jogo
    rodada = j.rodada
    geracao = c._geracao
    # o usuário responde antes: a geração muda e o laço velho não aplica nada
    with c.trava:
        c._geracao += 1
    c._laco(geracao)
    assert j.rodada == rodada


def test_memoria_desvira_e_passa_a_vez(app):
    c, _ = controle(app)
    c.escolher("memoria", "dificil")
    j = c.jogo
    if j.vez != HUMANO:
        c.voltar_hub()
        c.escolher("memoria", "dificil")
        j = c.jogo
    a = 0
    b = next(i for i in range(1, len(j.cartas)) if j.cartas[i] != j.cartas[a])
    c.acao_humano(a)
    c.acao_humano(b)
    # síncrono: desvirou, o Atlas jogou e a vez voltou (ou o jogo acabou)
    assert not j.precisa_limpar
    assert j.vez == HUMANO or j.terminou


def test_xadrez_chama_o_miniapp(app):
    c, _ = controle(app)
    r = c.escolher("xadrez", "facil")
    assert r.ok and r.mensagem == "xadrez facil"


def test_sair_fecha_mapinha_e_mapinha_fechando_fecha_festa(app):
    c, modos = controle(app)
    c.abrir()
    c.escolher("lig 4")
    r = c.sair("pediu")
    assert r.ok and not c.ativo and modos.modo.nome is None and c.jogo is None
    assert c.contexto() == ""
    # o mapinha sai sozinho (tchau, silêncio): a festa vai junto
    c.abrir()
    import time
    modos.sair("dormiu")
    for _ in range(50):
        if not c.ativo:
            break
        time.sleep(0.02)
    assert not c.ativo


def test_ferramentas_registradas():
    nomes = {f.nome for f in ff.FERRAMENTAS}
    assert {"abrir_modo_festa", "escolher_jogo", "sair_modo_festa", "jogar_na_festa",
            "revanche_festa", "voltar_ao_hub", "mudar_nivel_festa", "conferir_stop"} <= nomes
    from executor.registro import MODULOS                # agora é o plugin oficial "festa"
    assert "hud.miniapps.festa.ferramentas" not in MODULOS
    from pathlib import Path
    assert (Path(__file__).resolve().parent.parent / "plugins" / "exemplos" / "festa").is_dir()


# ------------------------------------------------------------------ velha (IA)
def _explorar(j, derrotas):
    if j.terminou:
        if j.vencedor == HUMANO:
            derrotas.append(1)
        return
    if j.vez == ATLAS:
        j.aplicar_atlas(j.lance_atlas())
        _explorar(j, derrotas)
        return
    for i in range(9):
        if not j.t[i]:
            c = j.copia()
            c.jogar_humano(i)
            _explorar(c, derrotas)


@pytest.mark.parametrize("comeca", [True, False])
def test_velha_imbativel_no_dificil(comeca):
    derrotas = []
    _explorar(Velha("dificil", random.Random(1), humano_comeca=comeca), derrotas)
    assert derrotas == []


def test_velha_facil_perde_as_vezes():
    perdeu = 0
    for s in range(40):
        rng = random.Random(s)
        j = Velha("facil", random.Random(s))
        while not j.terminou:
            if j.vez == HUMANO:
                # usuário esperto: ganha se dá, bloqueia se precisa, senão aleatório
                from hud.miniapps.festa.jogos.velha import ganha_em
                op = ganha_em(j.t, HUMANO) or ganha_em(j.t, ATLAS) or [i for i in range(9) if not j.t[i]]
                j.jogar_humano(rng.choice(op))
            else:
                lance = j.lance_atlas()
                assert not j.t[lance]
                j.aplicar_atlas(lance)
        perdeu += j.vencedor == HUMANO
    assert perdeu >= 3


# ------------------------------------------------------------------ hub e janela
def test_hub_clique_rolagem_e_categorias():
    h = Hub()
    assert h.clique(1480, 78) == ("sair",)
    assert h.rolagem_maxima() > 0                     # 26 jogos não cabem: rola
    assert h.rolar(10_000) and h.rolagem_alvo == h.rolagem_maxima()
    for _ in range(120):                              # rolagem macia chega no alvo e para
        h.passo(1 / 60)
    assert h.rolagem == h.rolagem_maxima() and not h.animando()
    h.rolagem = h.rolagem_alvo = 0
    alvo = h._rets_cards()[0]
    assert h.clique(alvo[1].center().x(), alvo[1].center().y()) == ("jogo", alvo[0].id)
    h.mudar_categoria("palavras")
    assert {e.categoria for e in h.entradas()} == {"palavras"}
    _, nome, r = h._rets_abas()[1]
    assert h.clique(r.center().x(), r.center().y()) == ("categoria", "tabuleiro")


def test_hub_hover_anima_e_para_sozinho():
    h = Hub()
    h.passo(1 / 60)
    assert not h.animando()                           # parado: nada mexe
    e, r = h._rets_cards()[2]
    assert h.mover(r.center().x(), r.center().y()) and h.sobre == e.id
    assert not h.mover(r.center().x() + 1, r.center().y())   # mesmo card: não redesenha
    assert h.animando()
    for _ in range(90):
        h.passo(1 / 60)
    assert h.hv[e.id] == 1.0 and not h.animando()     # levantou, ilustração tocou e parou
    h.mover(-50, -50)
    for _ in range(90):
        h.passo(1 / 60)
    assert e.id not in h.hv and not h.animando()
    # trocar de aba: a pílula desliza e os cards entram em cascata, depois para
    h.mudar_categoria("cartas")
    assert h.animando()
    for _ in range(90):
        h.passo(1 / 60)
    assert not h.animando()
    assert h.clique(*_centro(h._rets_abas()[2][2])) == ("categoria", "cartas")
    assert h.clique(*_centro(h._rets_niveis()[2][1])) == ("nivel", "dificil")


def _centro(r):
    return r.center().x(), r.center().y()


def test_icones_de_todos_os_jogos(app):
    from hud.miniapps.festa import icones
    img = QImage(300, 200, QImage.Format_ARGB32)
    faltando = []
    for e in catalogo.JOGOS:
        for h, f in ((0.0, 1.0), (1.0, 0.0), (1.0, 0.5), (1.0, 1.0)):
            img.fill(0)
            p = QPainter(img)
            ok = icones.desenhar(p, e.id, QRectF(20, 20, 260, 146), h, f)
            p.end()
            if not ok:
                faltando.append(e.id)
    assert not faltando


def _png(janela, nome, pasta):
    img = janela.grab().toImage()
    assert not img.isNull()
    if pasta:
        img.save(str(Path(pasta) / nome))
    return img


def test_janela_abre_fecha_e_so_anima_quando_precisa(app, tmp_path):
    c, _ = controle(app)
    c.com_janela = True
    c.abrir()
    c._abrir_tela("direito")
    j = c.janela
    assert j is not None and j.isVisible()
    j.resize(1600, 900)
    assert not j.timer.isActive()                     # parada: zero timer
    pasta = os.environ.get("FESTA_PNG") or tmp_path
    _png(j, "festa_hub.png", pasta)
    c.escolher("lig4", "medio")
    j.animar()
    assert j.timer.isActive()                          # animação curta do lance
    _png(j, "festa_lig4.png", pasta)
    j._anim_t0 = None
    # troca hub -> jogo: fade/deslize curto, depois o timer para
    assert j._troca_t0 is not None or j._velho is None
    j._troca_t0 = None
    j._velho = None
    j.hv.so(None)
    j.timer.stop()
    j._talvez_ligar()
    assert not j.timer.isActive()                      # jogo parado: zero timer
    # hover numa coluna livre destaca e liga o timer só pelo fade-in do destaque
    pto = c.jogo.ponto_demo(QRectF(40, 110, 1100, 760))
    assert c.jogo.chave_hover(pto.x(), pto.y(), QRectF(40, 110, 1100, 760)) is not None
    # clique virtual no jogo vira lance
    jogo = c.jogo
    antes = jogo.n_lances
    g, casa = jogo._grade(QRectF(40, 110, 1100, 760))
    c.clicar(g.left() + 3.5 * casa, g.center().y(), QRectF(40, 110, 1100, 760))
    assert jogo.n_lances > antes
    c._fechar_tela()
    assert c.janela is None


def test_fim_de_jogo_confete_e_para(app):
    import time
    from hud.miniapps.festa.janela import DURACAO_FIM, JanelaFesta
    c, _ = controle(app)
    j = JanelaFesta(c)
    j.resize(1600, 900)
    j.show()
    c.escolher("velha", "facil")
    jogo = c.jogo
    with c.trava:
        jogo.vencedor = HUMANO
    j.mudou()
    assert j._confete and j.timer.isActive()           # o usuário ganhou: confete
    img = QImage(1600, 900, QImage.Format_ARGB32)
    for t in (0.1, 0.5, 1.2, 2.0):
        j._fim_t0 = time.monotonic() - t
        p = QPainter(img)
        j.desenhar_em(p)
        p.end()
    j._fim_t0 = time.monotonic() - DURACAO_FIM - 0.1
    j._anim_t0 = None
    j._tique()
    assert not j.timer.isActive()                      # acabou: zero timer
    j.hide()
    j.deleteLater()


def test_todos_os_jogos_desenham_na_janela(app):
    from hud.miniapps.festa.janela import JanelaFesta
    c, _ = controle(app)
    j = JanelaFesta(c)
    j.resize(1200, 675)
    img = QImage(1200, 675, QImage.Format_ARGB32)
    for e in catalogo.disponiveis():
        if not e.modulo:
            continue
        c.escolher(e.id, random.choice(["facil", "medio", "dificil"]))
        from PySide6.QtCore import QPointF
        for mouse in (None, QPointF(590, 490), c.jogo.ponto_demo(QRectF(40, 110, 1100, 760))):
            c.jogo.mouse = mouse                       # com e sem hover no tabuleiro
            p = QPainter(img)
            j.desenhar_em(p)
            p.end()
    c.voltar_hub()
    for cat in ("todos", "tabuleiro", "cartas", "palavras", "rapidinhos"):
        j.hub.mudar_categoria(cat)
        p = QPainter(img)
        j.desenhar_em(p)
        p.end()


# ------------------------------------------------------------------ naval: montagem pelo controle
def test_naval_montagem_pelo_controle_voz_tecla_e_nivel(app):
    c, _ = controle(app)
    c.abrir()
    c._humano_comeca["naval"] = False                   # o Atlas começaria: tem que esperar
    assert c.escolher("batalha naval").ok
    j = c.jogo
    assert j.montando and not j.tiros[ATLAS]           # o laço não atirou na montagem
    assert "sorteia" in c.contexto() and "posicionando" in c.contexto()
    # clique no mar dele põe o navio; encostado é recusado com aviso
    ret = QRectF(40, 110, 1100, 760)
    g, casa = j._grades(ret)[HUMANO]
    c.clicar(g.left() + 0.5 * casa, g.top() + 0.5 * casa, ret)
    assert j.montagem[0] is not None
    r = c.acao_humano(("por", 1, 1))
    assert not r.ok and "encostar" in r.mensagem and j.status() == r.mensagem
    # tecla R e botão direito giram; soltar a tecla e outras teclas não fazem nada
    c.tecla("R", True)
    assert j.horizontal is False
    c.tecla("R", False)
    c.tecla("Q", True)
    assert j.horizontal is False
    c.clicar_direito(g.center().x(), g.center().y(), ret)
    assert j.horizontal is True
    # trocar o nível na montagem não joga fora o que ele pôs
    assert c.mudar_nivel("dificil").ok and c.jogo is j and j.nivel == "dificil"
    # pela voz: "sorteia pra mim" e "pronto"
    assert c.falado("sorteia pra mim").ok and all(n is not None for n in j.montagem)
    assert not j.tiros[ATLAS] and c.falado("pronto, pode começar").ok
    assert not j.montando and len(j.tiros[ATLAS]) == 1   # agora o Atlas deu o primeiro tiro
    assert c.falado("B5").ok and (4, 1) in j.tiros[HUMANO]
