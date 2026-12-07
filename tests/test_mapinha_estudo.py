"""Testes do modo estudo com jogo: telas (Ultron na direita, Claude na esquerda), questões de
múltipla escolha (distratores, entender a resposta falada), fluxo questão -> acerto/erro ->
checkpoint, teclado/clique e as ferramentas do Haiku.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_mapinha_estudo.py
Nada aqui fala com a extensão do GNOME, abre o Claude de verdade ou chama o Haiku.
"""
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.mapinha import estudo, layout
from hud.miniapps.mapinha.estudo import Baralho, Sessao, distratores, montar_questao
from hud.miniapps.mapinha.jogo import DT, T_ERROU, Jogo
from hud.miniapps.mapinha.quiz import Quiz, interpretar

organizar_claude = layout.organizar_claude       # a de verdade (o fixture troca a do módulo)

CARDS = [
    {"frente": "Organela que produz ATP?", "verso": "Mitocôndria",
     "alternativas": ["Ribossomo", "Complexo de Golgi", "Lisossomo"]},
    {"frente": "Onde fica o DNA nos eucariontes?", "verso": "No núcleo",
     "alternativas": ["No citoplasma", "Na membrana", "No ribossomo"]},
    {"frente": "Organela da fotossíntese?", "verso": "Cloroplasto",
     "alternativas": ["Vacúolo", "Centríolo", "Peroxissomo"]},
    {"frente": "O que a membrana plasmática controla?", "verso": "O que entra e sai da célula",
     "alternativas": ["A divisão do núcleo", "A produção de proteínas", "A respiração"]},
]
ANTIGOS = [{"frente": f["frente"], "verso": f["verso"]} for f in CARDS]   # sem alternativas


@pytest.fixture(autouse=True)
def pasta_temporaria(tmp_path, monkeypatch):
    antes = estudo.PASTA_DADOS
    estudo.PASTA_DADOS = tmp_path
    monkeypatch.setattr(layout, "organizar_claude", lambda *a, **k: "teste")
    monkeypatch.setattr(layout, "abrir_claude", lambda: None)
    yield tmp_path
    estudo.PASTA_DADOS = antes


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _baralho(cards=CARDS) -> Baralho:
    b = Baralho.abrir_ou_criar("Biologia celular")
    b.adicionar(cards)
    b.salvar()
    return b


# ------------------------------------------------------------------ distratores
def test_alternativas_do_haiku_viram_distratores_e_sao_guardadas():
    b = _baralho()
    assert b.cards[0].alternativas == ["Ribossomo", "Complexo de Golgi", "Lisossomo"]
    de_novo = Baralho.carregar("Biologia celular")
    assert de_novo.cards[0].alternativas == b.cards[0].alternativas      # vai para o json
    q = montar_questao(de_novo, 0, random.Random(1))
    assert sorted(q.opcoes) == sorted(["Mitocôndria", "Ribossomo", "Complexo de Golgi", "Lisossomo"])
    assert q.opcoes[q.certa] == "Mitocôndria" and q.letra_certa in "ABCD"


def test_alternativa_igual_a_certa_e_repetida_some():
    b = Baralho("x")
    b.adicionar([{"frente": "2+2?", "verso": "4", "alternativas": ["4", " 5", "5", "", "6", "7", "8"]}])
    assert b.cards[0].alternativas == ["5", "6", "7"]


def test_baralho_antigo_usa_versos_dos_outros_cards():
    b = _baralho(ANTIGOS)
    assert all(not c.alternativas for c in b.cards)
    for i in range(len(b.cards)):
        d = distratores(b, i, random.Random(i))
        assert len(d) == 3 and b.cards[i].verso not in d
        assert set(d) <= {c.verso for c in b.cards}
        q = montar_questao(b, i, random.Random(i))
        assert len(set(q.opcoes)) == 4 and q.opcoes[q.certa] == b.cards[i].verso


def test_baralho_pequeno_tem_menos_alternativas_e_completa_com_outros():
    b = Baralho("y")
    b.adicionar([{"frente": "a?", "verso": "A"}, {"frente": "b?", "verso": "B"}])
    q = montar_questao(b, 0, random.Random(3))
    assert sorted(q.opcoes) == ["A", "B"]
    b2 = Baralho("z")
    b2.adicionar([{"frente": "1?", "verso": "um", "alternativas": ["dois"]},
                  {"frente": "2?", "verso": "dois"}, {"frente": "3?", "verso": "três"},
                  {"frente": "4?", "verso": "quatro"}])
    d = distratores(b2, 0, random.Random(0))
    assert d[0] == "dois" and len(d) == 3 and len(set(d)) == 3            # as dele primeiro


# ------------------------------------------------------------------ resposta falada
@pytest.mark.parametrize("fala,esperado", [
    ("B", 1), ("b", 1), ("é a B", 1), ("É a c.", 2), ("letra d", 3), ("a segunda", 1),
    ("acho que é a A", 0), ("3", 2), ("mitocôndria", None), ("é a mitocôndria", None),
    ("não sei", -1), ("pula essa", -1), ("banana", None), ("", None),
])
def test_entende_a_resposta_falada(fala, esperado):
    q = estudo.Questao("Organela que produz ATP?", ["Ribossomo", "Lisossomo", "Golgi", "Mitocôndria"],
                       3, 0)
    if esperado is None and "mitoc" in fala:
        esperado = 3                                                       # pelo texto
    assert interpretar(fala, q) == esperado


def test_texto_comprido_nao_vira_letra():
    q = estudo.Questao("?", ["Respiração celular", "Fotossíntese", "Osmose", "Fermentação"], 1, 0)
    assert interpretar("é a fotossíntese", q) == 1
    assert interpretar("a respiração celular", q) == 0
    assert interpretar("é a de luz eu acho", q) is None                   # não pega o "a"


# ------------------------------------------------------------------ quiz + repetição espaçada
def test_quiz_marca_repeticao_espacada_e_placar():
    b = _baralho()
    s = Sessao(b, todos=True)
    quiz = Quiz(lambda: s, rng=random.Random(2))
    perguntas = []
    quiz.ao_perguntar.append(perguntas.append)
    assert quiz.responder("A")["erro"] == "sem_questao"
    q = quiz.pedir()
    assert q is quiz.pedir() and perguntas == [q]              # não troca a questão na tela
    assert q.numero == "1/4"
    errada = (q.certa + 1) % len(q.opcoes)
    r = quiz.responder(errada)
    assert r["ok"] and not r["certo"] and r["letra_certa"] == q.letra_certa
    assert b.cards[q.card].erros == 1 and b.cards[q.card].caixa == 0
    assert s.fila[-1] == q.card                                # a errada volta mais tarde
    assert quiz.resultado()["certo"] is False and quiz.resultado() is None
    q2 = quiz.pedir()
    assert q2.card != q.card
    r = quiz.responder(q2.opcoes[q2.certa])                    # pelo texto
    assert r["certo"] and b.cards[q2.card].caixa == 1
    assert quiz.placar() == {"acertos": 1, "erros": 1, "sequencia": 1, "melhor": 1, "feitas": 2}
    assert (estudo.pasta_estudos() / "historico.jsonl").read_text().count("\n") == 2


def test_quiz_sem_baralho_ou_rodada_acabou():
    assert Quiz(lambda: None).pedir() is None
    b = _baralho(CARDS[:1])
    s = Sessao(b, todos=True)
    quiz = Quiz(lambda: s)
    q = quiz.pedir()
    quiz.responder(q.certa)
    assert s.terminou and quiz.pedir() is None


# ------------------------------------------------------------------ o jogo com questões
def _ate(j, cond, segundos=120):
    for _ in range(int(segundos / DT)):
        j._passo_fixo()
        if cond():
            return True
    return False


def test_fluxo_questao_erro_volta_ao_checkpoint_e_acerto_acende():
    b = _baralho()
    s = Sessao(b, todos=True)
    quiz = Quiz(lambda: s, rng=random.Random(5))
    j = Jogo(random.Random(1), progresso={"fase": 1, "moedas": 0, "mortes": 0}, salvar=False,
             estudo=True, quiz=quiz)
    f = j.fase
    assert f.tema == "ultron" and len(f.checkpoints) == 4             # começo + 3
    assert set(f.checkpoints[1:]) <= set(j.pontos_q)                   # questão em todo checkpoint
    # 1ª questão: errou -> morre e volta ao checkpoint (o começo)
    assert _ate(j, lambda: j.estado == "questao")
    ponto, q1 = j.ponto_atual, j.questao
    x_parada = j.corpo.x
    for _ in range(30):
        j._passo_fixo()
    assert j.estado == "questao" and j.corpo.x == x_parada             # pausado esperando
    quiz.responder((q1.certa + 1) % len(q1.opcoes))
    j._passo_fixo()
    assert j.estado == "errou" and j.resposta["certo"] is False
    for _ in range(int(T_ERROU / DT) + 1):
        j._passo_fixo()
    assert j.estado == "morrendo" and j.motivo == "questao" and j.vidas == 3
    assert _ate(j, lambda: j.estado == "jogando", 5)
    assert j.vidas == 2 and j.corpo.x == f.checkpoints[0] and ponto not in j.feitos
    # o mesmo ponto pede OUTRA questão (a errada foi para o fim da fila)
    assert _ate(j, lambda: j.estado == "questao")
    assert j.ponto_atual == ponto and j.questao.card != q1.card
    quiz.responder(j.questao.certa)
    j._passo_fixo()
    assert j.estado == "acertou"
    assert _ate(j, lambda: j.estado == "jogando", 5) and ponto in j.feitos
    # chega no checkpoint: ele só acende depois de acertar
    k = f.checkpoints.index(next(x for x in j.pontos_q if x in f.checkpoints))
    assert _ate(j, lambda: j.estado == "questao" and j.pontos_q[j.ponto_atual] == f.checkpoints[k])
    for _ in range(10):
        j._passo_fixo()
    assert j.checkpoint == k - 1                                        # apagado ainda
    quiz.responder(j.questao.certa)
    assert _ate(j, lambda: j.checkpoint == k, 5)
    assert quiz.placar()["acertos"] == 2 and quiz.placar()["erros"] == 1


def test_sem_cards_o_jogo_passa_direto_e_termina():
    j = Jogo(random.Random(2), progresso={"fase": 2, "moedas": 0, "mortes": 0}, salvar=False,
             estudo=True, quiz=Quiz(lambda: None))
    estados = set()
    assert _ate(j, lambda: estados.add(j.estado) or j.fases_completas == 1, 200)
    assert "questao" not in estados and j.mortes == 0


def test_progresso_do_estudo_em_arquivo_separado(pasta_temporaria):
    j = Jogo(random.Random(3), estudo=True)
    j.numero = 4
    j.salvar()
    assert (pasta_temporaria / "mapinha-estudo.json").exists()
    assert not (pasta_temporaria / "mapinha.json").exists()
    assert Jogo(random.Random(3), estudo=True).numero == 4
    assert Jogo(random.Random(3)).numero == 1                           # a conversa não mexe


def test_teclado_anda_pula_e_responde(app):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent, QPainter
    from hud.miniapps.mapinha.janela import JanelaMapinha

    b = _baralho()
    s = Sessao(b, todos=True)
    quiz = Quiz(lambda: s, rng=random.Random(7))
    escolhas, trocas = [], []
    w = JanelaMapinha("estudo", quiz=quiz, responder=lambda i: escolhas.append(quiz.responder(i)),
                      trocar_quem=lambda q: (trocas.append(q), w.definir_quem(q)))
    w.setFixedSize(960, 540)
    j = w.jogo_estudo
    j._carregar(1)
    j._entrar("jogando")
    tecla = lambda k, solta=False: (w.keyReleaseEvent if solta else w.keyPressEvent)(   # noqa: E731
        QKeyEvent(QEvent.KeyRelease if solta else QEvent.KeyPress, k, Qt.NoModifier))
    # com o Atlas jogando, apertar uma seta passa o controle para o usuário
    assert w.quem == "atlas" and not j.humano
    tecla(Qt.Key_Right)
    assert trocas == ["eu"] and w.quem == "eu" and j.humano
    x0 = j.corpo.x
    for _ in range(15):
        j._passo_fixo()
    assert j.corpo.x > x0 + 20
    tecla(Qt.Key_Right, solta=True)
    x1 = j.corpo.x
    for _ in range(5):
        j._passo_fixo()
    assert j.corpo.x == pytest.approx(x1)                               # soltou: para
    tecla(Qt.Key_Space)
    j._passo_fixo()
    assert j.corpo.vy < 0 and not j.corpo.chao                          # pulou
    tecla(Qt.Key_Space, solta=True)
    _ate(j, lambda: j.corpo.chao, 3)
    # questão na tela: tecla 2 escolhe a B
    j.questao = quiz.pedir()
    j._entrar("questao")
    tecla(Qt.Key_2)
    assert escolhas[-1]["escolhida"] == 1
    j._passo_fixo()
    assert j.estado in ("acertou", "errou")
    # outra questão: clique na alternativa C
    _ate(j, lambda: j.estado == "jogando", 8)
    j.questao = quiz.pedir()
    j._entrar("questao")
    img = QImage(w.size(), QImage.Format_RGB32)
    p = QPainter(img)
    w.desenhar_em(p)
    p.end()
    assert len(w.rets_opcoes) == len(j.questao.opcoes)
    c = w.rets_opcoes[2].center()
    w.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(c), QPointF(c), Qt.LeftButton,
                                  Qt.LeftButton, Qt.NoModifier))
    assert escolhas[-1]["escolhida"] == 2
    # Tab devolve para o Atlas; letras A-D fora da questão andam (não respondem)
    j._passo_fixo()
    tecla(Qt.Key_Tab)
    assert trocas[-1] == "atlas" and not j.humano
    n = len(escolhas)
    _ate(j, lambda: j.estado == "jogando", 8)
    tecla(Qt.Key_A)
    assert len(escolhas) == n and j.teclas["esq"]


# ------------------------------------------------------------------ telas e janelas
class _Tela:
    def __init__(self, x, y, w, h, barra=32):
        from PySide6.QtCore import QRect
        self._g, self._a = QRect(x, y, w, h), QRect(x, y + barra, w, h - barra)

    def geometry(self):
        return self._g

    def availableGeometry(self):
        return self._a


def test_ultron_no_monitor_da_direita_menos_a_barra(app):
    from hud.miniapps.mapinha.janela import JanelaMapinha
    w = JanelaMapinha("estudo")
    telas = [_Tela(2560, 0, 1920, 1080), _Tela(0, 0, 2560, 1440)]       # direita vem primeiro
    w.posicionar("direito", telas=telas)
    assert (w.x(), w.y(), w.width(), w.height()) == (2560, 32, 1920, 1048)
    w.posicionar("esquerdo", telas=telas)
    assert (w.x(), w.y(), w.width(), w.height()) == (0, 32, 2560, 1408)


def test_controle_abre_o_estudo_sempre_na_direita(app):
    from hud.miniapps.mapinha import ferramentas as f
    arrumou = []
    c = f.ControleModos(lado=lambda: "esquerdo", organizar=lambda ainda: arrumou.append(ainda()))
    c.entrar("conversa")
    app.processEvents()
    assert c.janela.lado == "esquerdo"
    c.entrar("estudo")
    app.processEvents()
    assert c.janela.lado == "direito" and c.janela.modo == "estudo"
    import time
    for _ in range(50):
        if arrumou:
            break
        time.sleep(0.01)
    assert arrumou == [True]                                           # o Claude foi arrumado
    c.sair("teste")
    app.processEvents()


class ApiFalsa:
    """Imita a extensão do GNOME: monitores e janelas, e anota as chamadas."""

    def __init__(self, janelas, aparece_depois=None, polls=2):
        self.janelas = janelas
        self.chamadas = []
        self.aparece_depois = aparece_depois
        self.polls = polls

    def monitores(self):
        return [{"indice": 0, "x": 2560, "y": 0}, {"indice": 1, "x": 0, "y": 0}]   # 1 = esquerdo

    def listar(self):
        if self.aparece_depois is not None:
            self.polls -= 1
            if self.polls < 0:
                self.janelas = self.janelas + [self.aparece_depois]
                self.aparece_depois = None
        return list(self.janelas)

    def chamar(self, metodo, *args):
        self.chamadas.append((metodo,) + args)
        return True


CLAUDE = {"id": "77", "app_id": "com.anthropic.Claude.desktop", "app": "Claude", "classe": "Claude",
          "titulo": "Claude", "monitor": 0, "maximizada": False, "minimizada": False}
FIREFOX = {"id": "5", "app_id": "firefox.desktop", "app": "Firefox", "classe": "firefox",
           "titulo": "Claude - claude.ai", "monitor": 1}


def test_move_o_claude_para_a_esquerda_e_maximiza():
    api = ApiFalsa([FIREFOX, CLAUDE])
    assert organizar_claude(api=api, dormir=lambda s: None) == "pronto"
    assert api.chamadas == [("MoverParaMonitor", "77", 1), ("Maximizar", "77", True)]


def test_claude_minimizado_volta_e_ja_na_esquerda_so_foca():
    api = ApiFalsa([dict(CLAUDE, minimizada=True, monitor=1, maximizada=True)])
    organizar_claude(api=api, dormir=lambda s: None)
    assert api.chamadas == [("Restaurar", "77"), ("Focar", "77")]


def test_aba_do_navegador_nao_e_o_claude():
    assert not layout.e_claude(FIREFOX) and layout.e_claude(CLAUDE)
    assert layout.e_claude({"app_id": "", "classe": "Claude"})
    assert layout.achar_claude([FIREFOX]) is None


def test_claude_fechado_abre_e_move_quando_aparece():
    abriu = []
    api = ApiFalsa([FIREFOX], aparece_depois=CLAUDE, polls=2)
    r = organizar_claude(api=api, abrir=lambda: abriu.append(1), dormir=lambda s: None)
    assert r == "abriu" and abriu == [1]
    assert api.chamadas == [("MoverParaMonitor", "77", 1), ("Maximizar", "77", True)]


def test_saiu_do_modo_nao_mexe_mais_nas_janelas():
    abriu = []
    api = ApiFalsa([], aparece_depois=CLAUDE, polls=1)
    ligado = {"v": True}

    def dormir(_s):
        ligado["v"] = False                                    # saiu do estudo enquanto abria
    r = organizar_claude(ainda=lambda: ligado["v"], api=api, abrir=lambda: abriu.append(1),
                                dormir=dormir)
    assert r == "saiu" and abriu == [1] and api.chamadas == []
    api2 = ApiFalsa([CLAUDE])
    assert organizar_claude(ainda=lambda: False, api=api2) == "saiu" and not api2.chamadas


def test_claude_nunca_aparece_desiste():
    api = ApiFalsa([])
    assert organizar_claude(api=api, abrir=lambda: None, dormir=lambda s: None,
                                   espera=2) == "sem_janela"
    assert api.chamadas == []


def test_sair_do_modo_cancela_a_arrumacao(app):
    from hud.miniapps.mapinha import ferramentas as f
    visto = {}

    def organizar(ainda):
        visto["antes"] = ainda()
        c.sair("teste")
        visto["depois"] = ainda()
    c = f.ControleModos(lado=lambda: "esquerdo", organizar=organizar)
    c._geracao += 1
    c.modo.entrar("estudo")
    c._arrumar_telas(c._geracao)
    app.processEvents()
    assert visto == {"antes": True, "depois": False}


# ------------------------------------------------------------------ ferramentas do Haiku
def test_ferramentas_responder_e_quem_joga(app):
    from hud.miniapps.mapinha import ferramentas as f
    falas = []
    c = f.ControleModos(lado=lambda: "esquerdo", organizar=lambda ainda: None)
    c.fala.connect(falas.append)
    assert f.vamos_estudar("biologia").ok
    app.processEvents()
    assert f.criar_flashcards("Biologia celular", CARDS).ok
    assert f.responder_questao("B").ok is False                         # sem questão na tela
    q = c.quiz.pedir()                                                  # o jogo chegou no checkpoint
    app.processEvents()
    assert falas and q.pergunta in falas[-1] and "A: " in falas[-1]     # o Atlas lê em voz
    ctx = c.contexto()
    assert "QUESTÃO NA TELA" in ctx and f"CERTA: {q.letra_certa})" in ctx and "ATLAS joga" in ctx
    r = f.responder_questao("banana com farofa")
    assert not r.ok and "Não entendi" in r.mensagem
    errada = "ABCD"[(q.certa + 1) % len(q.opcoes)]
    r = f.responder_questao(f"é a {errada}")
    assert r.ok and r.mensagem.startswith("ERROU") and "UMA frase" in r.mensagem
    assert "Última questão" in c.contexto() and "ERROU" in c.contexto()
    q2 = c.quiz.pedir()
    r = f.responder_questao(q2.opcoes[q2.certa])
    assert r.ok and r.mensagem.startswith("ACERTOU")
    # "deixa eu jogar": não lê mais em voz; tecla errada fala a certa
    assert f.modo_jogo_estudo("eu").ok and c.quem == "eu"
    app.processEvents()
    assert c.janela.quem == "eu" and c.janela.jogo_estudo.humano
    n = len(falas)
    q3 = c.quiz.pedir()
    assert len(falas) == n
    c.responder_tecla((q3.certa + 1) % len(q3.opcoes))
    assert falas[-1].startswith(f"Era a {q3.letra_certa}")
    assert "USUÁRIO joga" in c.contexto()
    assert f.modo_jogo_estudo("atlas").ok and c.quem == "atlas"
    # "mostra os cards" e voltar
    assert f.mostrar_cards(True).ok and c.cards_visiveis
    assert f.mostrar_cards(False).ok and not c.cards_visiveis
    assert f.sair_modo_estudo().ok and c.quiz.atual is None
    app.processEvents()


def test_quadro_ultron_com_questao_1920(app, tmp_path):
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.mapinha.janela import JanelaMapinha

    b = _baralho()
    s = Sessao(b, todos=True)
    quiz = Quiz(lambda: s, rng=random.Random(4))
    w = JanelaMapinha("estudo", estado=lambda: "ouvindo", quiz=quiz)
    w.setFixedSize(1920, 1080)
    j = w.jogo_estudo
    j._carregar(1)
    assert _ate(j, lambda: j.estado == "questao")
    for _ in range(12):
        j._passo_fixo()

    def foto(nome):
        img = QImage(1920, 1080, QImage.Format_RGB32)
        p = QPainter(img)
        w.desenhar_em(p)
        p.end()
        img.save(str(tmp_path / nome))
        return img
    img = foto("questao.png")
    assert len(w.rets_opcoes) == 4 and all(r.width() > 500 for r in w.rets_opcoes)
    assert img.pixelColor(960, 250).red() > img.pixelColor(960, 250).green()   # painel vermelho
    quiz.responder(j.questao.certa)
    j._passo_fixo()
    img = foto("acerto.png")
    from hud.miniapps.mapinha.cena_questao import VERDE
    assert any(img.pixelColor(x, y) == VERDE for x in range(150, 1800, 3) for y in range(540, 940, 7))
    assert _ate(j, lambda: j.estado == "questao")
    for _ in range(12):
        j._passo_fixo()
    quiz.responder((j.questao.certa + 1) % len(j.questao.opcoes))
    j._passo_fixo()
    foto("erro.png")
    assert j.estado == "errou" and j.resposta["certo"] is False
