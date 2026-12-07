"""Testes do joguinho de plataforma do "vamos conversar": fases procedurais sempre jogáveis,
a IA termina as fases sozinha (simulação sem tela), a física não atravessa o chão, o progresso
fica salvo e o desenho é leve.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_mapinha_jogo.py
"""
import json
import os
import random
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.mapinha import estudo, fase as fase_mod, jogo
from hud.miniapps.mapinha.fase import SOLIDO, TILE, buracos, gerar
from hud.miniapps.mapinha.jogo import ALT, DT, Corpo, Jogo, passo_fisico, pular

FASES = range(1, 17)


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


# ------------------------------------------------------------------ geração
def test_mesma_fase_sai_igual_e_dificuldade_sobe():
    a, b = gerar(5), gerar(5)
    assert a.chao == b.chao and a.moedas == b.moedas and a.tema == b.tema
    assert gerar(1).largura < gerar(8).largura
    assert {gerar(n).tema for n in range(1, 5)} == set(fase_mod.TEMAS)
    tipos = [t for n in range(6, 12) for t, *_ in gerar(n).trechos]
    for tipo in ("buraco", "espinhos", "ilhas", "movel", "plano", "checkpoint"):
        assert tipo in tipos
    assert sum(len(gerar(n).inimigos) for n in range(6, 12)) > 5
    assert not gerar(1).moveis                      # a fase 1 é tranquila


def test_limites_do_gerador_cabem_na_fisica():
    assert fase_mod.VAO_MAX * TILE <= jogo.alcance(0) - 8
    assert fase_mod.VAO_MAX * TILE <= jogo.alcance(-TILE) - 8
    assert fase_mod.VAO_MAX_SUBINDO * TILE <= jogo.alcance(TILE) - 8
    assert fase_mod.SUBIDA_MAX * TILE <= jogo.altura_max() - 16


def _suportes_no_buraco(f, c0, c1):
    """Os blocos flutuantes em cima de um buraco: [(x0, x1, y)] em ordem."""
    segs = []
    for col in range(c0, c1):
        for lin in range(fase_mod.LINHAS):
            if f.tiles[col][lin] == SOLIDO and (lin == 0 or f.tiles[col][lin - 1] != SOLIDO):
                if segs and segs[-1][2] == lin * TILE and segs[-1][1] == col * TILE:
                    segs[-1] = (segs[-1][0], (col + 1) * TILE, lin * TILE)
                else:
                    segs.append((col * TILE, (col + 1) * TILE, lin * TILE))
    return segs


@pytest.mark.parametrize("numero", FASES)
def test_todo_buraco_e_pulavel(numero):
    f = gerar(numero)
    for c0, c1, antes, depois, movel in buracos(f):
        assert antes is not None and depois is not None      # nunca começa/termina em buraco
        if movel:                                            # a plataforma móvel cobre o vão
            m = next(m for m in f.moveis if c0 * TILE <= m.xa <= c0 * TILE + 4)
            assert m.xa - c0 * TILE <= 4 and c1 * TILE - (m.xb + m.larg) <= 4
            assert m.y == antes * TILE == depois * TILE
            continue
        # caminho: beirada -> blocos flutuantes -> outra beirada; cada pulo cabe na física
        pontos = [(c0 * TILE, c0 * TILE, antes * TILE)] + _suportes_no_buraco(f, c0, c1) + \
                 [(c1 * TILE, c1 * TILE, depois * TILE)]
        for (a0, a1, ay), (b0, b1, by) in zip(pontos, pontos[1:]):
            vao = b0 - a1
            subida = ay - by
            assert subida <= 2 * TILE, (numero, c0, subida)
            assert vao <= jogo.alcance(subida) - 8, (numero, c0, vao, subida)
    # degraus sem buraco
    for col in range(1, f.colunas):
        a, b = f.chao[col - 1], f.chao[col]
        if a is not None and b is not None:
            assert (a - b) * TILE <= fase_mod.SUBIDA_MAX * TILE


@pytest.mark.parametrize("numero", FASES)
def test_bandeira_alcancavel_e_espinhos_pulaveis(numero):
    f = gerar(numero)
    assert f.topo_chao(f.bandeira) is not None
    assert f.checkpoints[0] < f.checkpoints[-1] < f.bandeira < f.largura - 32
    # no máximo 3 espinhos seguidos, sempre no chão
    for col in range(f.colunas):
        seguidos = 0
        while col + seguidos < f.colunas and fase_mod.ESPINHO in f.tiles[col + seguidos]:
            seguidos += 1
        assert seguidos <= 3
    # blocos da escada deixam ele passar por baixo
    for col, topo in enumerate(f.chao):
        if topo is None:
            continue
        acima = [lin for lin in range(topo) if f.tiles[col][lin] == SOLIDO]
        for lin in acima:
            assert (topo - lin - 1) * TILE >= ALT + 4


# ------------------------------------------------------------------ física
def test_queda_nunca_atravessa_o_chao_nem_blocos():
    f = gerar(7)
    r = random.Random(3)
    for _ in range(300):
        col = r.randrange(2, f.colunas - 2)
        c = Corpo(col * TILE + 4, r.uniform(0, 40), chao=False, vy=r.uniform(0, 420))
        for k in range(200):
            passo_fisico(c, f, k * DT, 0.0, False, set())
            if c.chao:
                break
        if c.chao and c.plat is None:
            lin = round(c.y / TILE)
            assert abs(c.y - lin * TILE) < 1e-6                 # pousou exatamente no topo
            assert any(f.solido(cc, lin) for cc in jogo._colunas(c.x))
            assert not any(f.solido(cc, lin - 1) for cc in jogo._colunas(c.x))   # não entrou
        elif not c.chao:
            assert f.topo_chao(c.x) is None                    # só cai sem chão: buraco


def test_cabecada_no_bloco_e_parede():
    f = gerar(1)
    # monta um teto de bloco por cima do começo
    lin_teto = f.chao[4] - 4
    for col in range(3, 7):
        f.tiles[col][lin_teto] = SOLIDO
    c = Corpo(5 * TILE, f.chao[4] * TILE)
    pular(c)
    for k in range(40):
        passo_fisico(c, f, k * DT, 0.0, True, set())
        assert c.y - ALT >= (lin_teto + 1) * TILE - 1e-6       # a cabeça não passa do bloco
    assert c.chao
    # parede: anda contra um degrau sem pular e para
    f.tiles[12] = bytearray(f.tiles[12])
    for lin in range(f.chao[12] - 3, f.chao[12]):
        f.tiles[12][lin] = SOLIDO
    c = Corpo(9 * TILE, f.chao[9] * TILE)
    for k in range(60):
        passo_fisico(c, f, k * DT, jogo.VEL, False, set())
    assert c.x <= 12 * TILE - jogo.MEIA + 1e-6


def test_pisar_no_bicho_mata_o_bicho_e_de_lado_morre():
    f = gerar(9)
    i, b = next((i, b) for i, b in enumerate(f.inimigos))
    t = 0.0
    bx = b.x(t + DT)
    c = Corpo(bx, b.y - b.ALT - 2, chao=False, vy=200)
    ev = passo_fisico(c, f, t, 0.0, False, {i})
    assert ("pisou", i) in ev and c.vy < 0
    c = Corpo(bx - 6, b.y)
    ev = passo_fisico(c, f, t, 0.0, False, {i})
    assert ("morreu", "bicho") in ev


# ------------------------------------------------------------------ IA jogando sozinha
def _jogar_ate_terminar(j: Jogo, limite_s: float = 400) -> float:
    passos = 0
    while j.fases_completas == 0:
        j._passo_fixo()
        passos += 1
        assert passos < limite_s / DT, f"fase {j.numero} travou em x={j.corpo.x:.0f}"
    return passos * DT


@pytest.mark.parametrize("numero", range(1, 13))
def test_ia_termina_a_fase_sem_errar_de_proposito(numero):
    j = Jogo(random.Random(numero), progresso={"fase": numero, "moedas": 0, "mortes": 0},
             salvar=False, erro=0.0)
    total = _jogar_ate_terminar(j, 300)
    f = gerar(numero)
    assert j.numero == numero + 1 and j.mortes <= 3
    assert j.moedas_total >= len(f.moedas) * 0.6                # vai atrás das moedas
    assert total < 4 * f.largura / jogo.VEL + 20


def test_ia_com_erros_humanos_morre_volta_do_checkpoint_e_termina():
    j = Jogo(random.Random(11), progresso={"fase": 6, "moedas": 0, "mortes": 0}, salvar=False,
             erro=0.5)
    estados = set()
    passos = 0
    while j.fases_completas < 2:
        j._passo_fixo()
        passos += 1
        estados.add(j.estado)
        if j.estado == "renascendo" and j.checkpoint > 0:
            assert abs(j.corpo.x - j.fase.checkpoints[j.checkpoint]) < 1e-6
        assert passos < 900 / DT
    assert j.mortes >= 1 and {"morrendo", "renascendo", "vitoria", "transicao"} <= estados
    assert j.numero == 8


def test_falando_o_jogo_anda_mais_devagar_mas_nao_para():
    a = Jogo(random.Random(1), progresso={"fase": 1, "moedas": 0, "mortes": 0}, salvar=False)
    b = Jogo(random.Random(1), progresso={"fase": 1, "moedas": 0, "mortes": 0}, salvar=False)
    for _ in range(18 * 6):
        a.passo(1 / 18)
        b.passo(1 / 18, falando=True)
    assert 0 < b.corpo.x - b.fase.checkpoints[0] < a.corpo.x - a.fase.checkpoints[0]


def test_ia_e_barata():
    j = Jogo(random.Random(2), progresso={"fase": 9, "moedas": 0, "mortes": 0}, salvar=False)
    t0 = time.process_time()
    for _ in range(30 * 40):
        j._passo_fixo()
    ms = (time.process_time() - t0) * 1000 / (30 * 40)
    assert ms < 2.0, f"{ms:.2f} ms por passo"


# ------------------------------------------------------------------ progresso
def test_progresso_salvo_e_continua_de_onde_parou(pasta_temporaria):
    j = Jogo(random.Random(1), erro=0.0)
    assert j.numero == 1 and j.moedas_total == 0
    _jogar_ate_terminar(j)
    arquivo = pasta_temporaria / "mapinha.json"
    d = json.loads(arquivo.read_text())
    assert d["fase"] == 2 and d["moedas"] == j.moedas_total > 0
    de_novo = Jogo(random.Random(5))
    assert de_novo.numero == 2 and de_novo.moedas_total == d["moedas"]
    assert de_novo.fase.chao == gerar(2).chao
    arquivo.write_text("lixo{")
    assert Jogo(random.Random(5)).numero == 1                    # arquivo estragado: recomeça


# ------------------------------------------------------------------ desenho e janela
@pytest.mark.parametrize("numero", [1, 2, 3, 4])
def test_quadro_do_jogo_leve_e_com_paleta_fechada(app, tmp_path, numero):
    from PySide6.QtCore import Qt
    from hud.miniapps.mapinha import cena, cena_jogo
    j = Jogo(random.Random(numero), progresso={"fase": numero, "moedas": 7, "mortes": 0},
             salvar=False, erro=0.0)
    for _ in range(int(3.5 / DT)):
        j._passo_fixo()
    pint = cena_jogo.Pintor()
    img = cena.novo_quadro()
    info = {"nivel": "Amigo", "pontos": 42, "humor": "feliz"}
    pint.desenhar(img, j, info=info, estado="ouvindo")          # 1º quadro pinta a faixa
    t0 = time.perf_counter()
    for _ in range(30):
        j.passo(1 / 18)
        pint.desenhar(img, j, boca=0.6, info=info, estado="falando")
    ms = (time.perf_counter() - t0) * 1000 / 30
    assert ms < 4, f"{ms:.1f} ms por quadro"                    # tudo em cache: só cópias
    assert (img.width(), img.height()) == (640, 360)
    cores = {img.pixel(x, y) for x in range(0, 640) for y in range(0, 360)}
    assert len(cores) <= 80                                     # paleta fechada por tema
    E = 2
    x, y = int(j.corpo.x - j.camera()) * E, int(j.corpo.y - 10) * E
    perto = {img.pixelColor(x + dx, y + dy).name() for dx in range(-10, 11) for dy in range(-14, 10)
             if 0 <= x + dx < 640 and 0 <= y + dy < 360}
    assert "#f4f4f4" in perto and "#1a1c2c" in perto            # a gotinha branca e preta
    assert {"#c8cedb", "#8a92a8"} & perto                       # com sombreado em cinza
    img.scaled(1920, 1080, Qt.IgnoreAspectRatio, Qt.FastTransformation).save(
        str(tmp_path / f"fase{numero}.png"))


def test_janela_joga_na_conversa_e_nao_no_estudo(app, pasta_temporaria):
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.mapinha.janela import JanelaMapinha
    falando = {"v": "ouvindo"}
    w = JanelaMapinha("conversa", estado=lambda: falando["v"], voz=lambda: 0.8)
    assert w.jogo is not None
    for _ in range(40):
        w.passo(1 / 18)
    falando["v"] = "falando"
    for _ in range(6):
        w.passo(1 / 18)
    assert w.boca > 0.1                                         # boca mexe jogando
    img = QImage(960, 540, QImage.Format_RGB32)
    p = QPainter(img)
    w.desenhar_em(p)
    p.end()
    w.show()
    w.hide()                                                    # esconder salva o progresso
    assert (pasta_temporaria / "mapinha.json").exists()
    e = JanelaMapinha("estudo")                                 # estudo: a fase Ultron
    assert e.jogo is None and e.jogo_estudo is not None
    assert e.jogo_estudo.fase.tema == "ultron" and e.jogo_estudo.estudo
    x0 = e.jogo_estudo.corpo.x
    for _ in range(15 * 6):
        e.passo(1 / 15)
    assert e.jogo_estudo.corpo.x > x0 + 30                      # a IA joga sozinha
    img2 = QImage(960, 540, QImage.Format_RGB32)
    p = QPainter(img2)
    e.desenhar_em(p)
    p.end()


# ------------------------------------------------------------------ acessórios da amizade
def test_acessorios_desbloqueiam_pelo_nivel_e_conquistas():
    from hud.miniapps.mapinha.acessorios import ACESSORIOS, desbloqueados
    assert desbloqueados(None) == [] and desbloqueados({"pontos": 0}) == []
    assert desbloqueados({"pontos": 0, "conquistas": ("primeira_conversa",)}) == ["lacinho"]
    assert desbloqueados({"pontos": 15}) == ["bone"]                       # Colega
    assert desbloqueados({"pontos": 40, "conquistas": ("tres_dias",)}) == ["bone", "cachecol", "oculos"]
    tudo = desbloqueados({"pontos": 100, "conquistas": ("primeira_conversa", "tres_dias",
                                                        "primeira_vitoria")})
    assert tudo == [a[0] for a in ACESSORIOS]
    # as conquistas usadas existem de verdade na amizade
    from amizade.amizade import CONQUISTAS
    chaves = {c[0] for c in CONQUISTAS}
    assert all(r[1] in chaves for _k, _n, r in ACESSORIOS if r[0] == "conquista")


def test_guarda_roupa_avisa_uma_vez_usa_o_novo_e_depois_alterna(pasta_temporaria):
    j = Jogo(random.Random(1))
    assert j.atualizar_amizade({"pontos": 5, "conquistas": ()}) == []
    assert j.pose()["acessorio"] is None
    assert j.atualizar_amizade({"pontos": 16, "conquistas": ("primeira_conversa",)}) == \
        ["lacinho", "bone"]
    assert j.aviso == "DESBLOQUEOU BONE!" and j.pose()["acessorio"] == "bone"
    assert j.atualizar_amizade({"pontos": 16, "conquistas": ("primeira_conversa",)}) == []
    d = json.loads((pasta_temporaria / "mapinha.json").read_text())
    assert d["acessorios"] == ["lacinho", "bone"]
    # próxima conversa: nada de aviso repetido e ela alterna um por fase
    k = Jogo(random.Random(2))
    assert k.atualizar_amizade({"pontos": 16, "conquistas": ("primeira_conversa",)}) == []
    usados = set()
    for n in range(1, 5):
        k.numero = n
        usados.add(k.pose()["acessorio"])
    assert usados == {"lacinho", "bone"}
    # amizade caiu ou desligou: não perde o que já ganhou
    assert k.atualizar_amizade({"pontos": 0, "conquistas": ()}) == []
    assert k.roupa.liberados == ["lacinho", "bone"]
    assert k.atualizar_amizade(None) == [] and k.roupa.liberados == ["lacinho", "bone"]
    assert k.atualizar_amizade({"pontos": 36, "conquistas": ()}) == ["oculos"]
    assert k.pose()["acessorio"] == "oculos"


@pytest.mark.parametrize("nome", ["lacinho", "bone", "cachecol", "oculos", "cartola",
                                  "capinha", "coroinha"])
def test_acessorio_no_maximo_uma_cor_alem_do_preto_e_branco(app, nome):
    from PySide6.QtGui import QColor, QImage, QPainter
    from hud.miniapps.mapinha import cena, cena_jogo
    from hud.miniapps.mapinha.acessorios import COR
    c = cena_jogo.PALETAS["campo"]
    gota = set(cena._GOTA_BRANCA.values())                         # branco, cinzas e contorno
    for d in (1, -1, 0):
        img = QImage(80, 80, QImage.Format_RGB32)
        img.fill(QColor("#73eff7"))
        p = QPainter(img)
        pose = {"x": 20, "y": 34, "dir": d, "pernas": "paradas", "respira": 0, "esticar": 0,
                "olhar": (0, 0), "piscando": False, "estado": "", "sentado": False, "chao": 34,
                "acessorio": nome}
        cena.desenhar_boneco(p, pose, c)
        p.end()
        cores = {img.pixelColor(x, y).name() for x in range(80) for y in range(80)} - {"#73eff7"}
        assert {"#f4f4f4", "#1a1c2c"} <= cores, (nome, d, cores)
        extras = cores - gota                                      # 1 cor (e o tom escuro dela)
        if COR.get(nome):
            assert extras <= {COR[nome], QColor(COR[nome]).darker(155).name()}, (nome, d, extras)
        else:
            assert not extras, (nome, d, extras)


def test_acessorio_escolhido_na_central(tmp_path, monkeypatch):
    from config import ajustes
    from hud.miniapps.mapinha.acessorios import preferencia
    monkeypatch.setattr(ajustes, "DADOS", tmp_path, raising=False)
    arq = tmp_path / "preferencias.json"
    assert preferencia() is None                                   # sem arquivo: automático
    arq.write_text(json.dumps({"acessorio": "auto"}))
    assert preferencia() is None
    arq.write_text(json.dumps({"acessorio": "chapeu_inexistente"}))
    assert preferencia() is None
    arq.write_text(json.dumps({"acessorio": "lacinho"}))
    assert preferencia() == "lacinho"
    j = Jogo(random.Random(1), salvar=False, progresso={"fase": 1, "moedas": 0, "mortes": 0})
    j.roupa.escolhido = preferencia()
    j.atualizar_amizade({"pontos": 40, "conquistas": ("primeira_conversa",)})
    for n in range(1, 5):                                          # sempre o escolhido
        j.numero = n
        assert j.pose()["acessorio"] == "lacinho"
    j.roupa.escolhido = "coroinha"                                 # ainda bloqueado: automático
    assert j.pose()["acessorio"] != "coroinha"
