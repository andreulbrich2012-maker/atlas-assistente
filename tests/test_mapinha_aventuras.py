"""Testes da aventura do mapinha: mundos por bioma, pulo bem animado (agachar, esticar, poeira,
coyote time e jump buffer), espadinha (golpe, hit-stop, empurrão, progressão salva), bichos
novos (slime, slime grande que divide, lobo que investe, morcego, mini-chefe com portão), molas,
a IA passando sozinha e o desenho dos biomas novos leve e com paleta fechada.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_mapinha_aventuras.py
"""
import json
import os
import random
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.mapinha import estudo, fase as fase_mod, jogo
from hud.miniapps.mapinha.fase import BIOMAS, MUNDOS, TILE, Inimigo, buracos, gerar, onde
from hud.miniapps.mapinha.jogo import (AGACHA, DT, ESPADAS, Corpo, Jogo, carregar_progresso,
                                       passo_fisico)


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


def _jogo(n, espada=0, salvar=False):
    return Jogo(random.Random(n), progresso={"fase": n, "moedas": 0, "mortes": 0, "espada": espada},
                salvar=salvar, erro=0.0)


def _ate(j, cond, segundos=60):
    for _ in range(int(segundos / DT)):
        j._passo_fixo()
        if cond():
            return True
    return False


def _primeira(tema):
    return next(n for n in range(1, 40) if onde(n)[3] == tema)


def _chefe(k):
    """Número da fase com o chefe do mundo k (0 = Vale)."""
    return sum(len(m[1]) for m in MUNDOS[:k + 1])


# ------------------------------------------------------------------ mundos e fases
def test_mundos_em_sequencia_de_biomas_com_chefe_no_fim():
    temas = [onde(n)[3] for n in range(1, 26)]
    assert temas[:4] == list(fase_mod.TEMAS)                     # o Vale: os temas de antes
    assert set(BIOMAS) <= set(temas)
    for k, (_nome, ts, chefe) in enumerate(MUNDOS):
        n = _chefe(k)
        f = gerar(n)
        assert f.chefe is not None and f.inimigos[f.chefe].tipo == chefe
        assert f.portao is not None and f.inimigos[f.chefe].xb < f.portao < f.bandeira
        assert f.rotulo == f"{k + 1}-{len(ts)}"
        assert gerar(n - 1).chefe is None                         # só a última tem chefe
    assert onde(26)[:2] == (0, 1)                                 # depois do castelo, a volta
    assert gerar(14).rotulo == "5-1" and fase_mod.nome_mundo(14) == "VULCAO"


def test_bichos_de_cada_bioma():
    tipos = {}
    for n in range(1, 26):
        for b in gerar(n).inimigos:
            tipos.setdefault(b.tipo, set()).add(gerar(n).tema)
    assert {"slime", "slime_grande", "lobo", "morcego", "rei_slime", "lobo_alfa"} <= set(tipos)
    assert tipos["lobo"] <= {"cogumelos", "vulcao", "pantano", "castelo"}   # mais à frente
    assert tipos["morcego"] <= {"caverna", "castelo"}
    assert "bicho" not in tipos                                   # o bicho antigo é do estudo


@pytest.mark.parametrize("numero", range(17, 27))
def test_fases_novas_sempre_pulaveis(numero):
    f = gerar(numero)
    for c0, c1, antes, depois, movel in buracos(f):
        assert antes is not None and depois is not None
        if movel:
            continue
        assert (c1 - c0) * TILE <= jogo.alcance((antes - depois) * TILE) - 8 or \
            any(f.tiles[c][lin] for c in range(c0, c1) for lin in range(fase_mod.LINHAS))
    for col in range(1, f.colunas):
        a, b = f.chao[col - 1], f.chao[col]
        if a is not None and b is not None:
            assert (a - b) <= fase_mod.SUBIDA_MAX
    for m in f.molas:                                             # mola sempre no chão firme
        assert f.topo_chao(m.x) == m.y and f.topo_chao(m.x - 8) == m.y


def test_estudo_continua_com_o_jogo_classico():
    f = gerar(5, tema="ultron", n_checkpoints=3)
    assert f.tema == "ultron" and not f.molas and f.chefe is None
    assert all(b.tipo == "bicho" for b in f.inimigos)


# ------------------------------------------------------------------ bichos
def test_slime_pula_devagar_lobo_investe_morcego_voa():
    s = Inimigo(0, 200, 100, 12, 0, "slime")
    xs = [s.x(k * 0.05) for k in range(60)]
    parado = sum(1 for a, b in zip(xs, xs[1:]) if abs(b - a) < 1e-6)
    assert parado > 15 and max(xs) > 20                            # anda em pulinhos
    assert max(s.pulinho(k * 0.05) for k in range(30)) > 3
    lobo = Inimigo(0, 400, 100, 20, 0, "lobo")
    vels = [abs(lobo.x(t + 0.05) - lobo.x(t)) / 0.05 for t in [k * 0.05 for k in range(60)]]
    assert max(vels) > 3 * 20 * 0.9 and min(vels) < 1                # anda, para e investe
    posturas = {lobo.postura(k * 0.05) for k in range(60)}
    assert {"andar", "agachar", "investir"} <= posturas
    m = Inimigo(0, 100, 100, 18, 0, "morcego")
    ys = [m.pe(k * 0.1) for k in range(20)]
    assert max(ys) - min(ys) > 6


def test_pisar_no_slime_grande_tira_vida_e_quica_sem_morrer():
    f = gerar(9)
    i, b = next((i, b) for i, b in enumerate(f.inimigos) if b.tipo == "slime_grande")
    c = Corpo(b.x(DT), b.y - b.ALT - 2, chao=False, vy=200)
    ev = passo_fisico(c, f, 0.0, 0.0, False, {i})
    assert ("pisou", i) in ev and c.vy < 0
    for k in range(3):                                            # subindo do quique: seguro
        ev = passo_fisico(c, f, (k + 1) * DT, 0.0, False, {i})
        assert ("morreu", "bicho") not in ev


# ------------------------------------------------------------------ espada
def _slime_na_frente(j, tipo="slime", dist=16):
    f = j.fase
    c = j.corpo
    j._entrar("jogando")
    b = Inimigo(c.x + dist, c.x + dist, c.y, 0.0, 0.0, tipo)
    f.inimigos.append(b)
    j.vivos = {len(f.inimigos) - 1}
    return len(f.inimigos) - 1, b


def test_golpe_acerta_com_hitstop_empurrao_e_particulas():
    j = _jogo(5)
    i, b = _slime_na_frente(j, "slime_grande", 20)
    j.humano = True
    j.apertar("ataque")
    acertou_em = None
    for k in range(10):
        j._passo_fixo()
        if b.hp < b.hp_max and acertou_em is None:
            acertou_em = k
            assert j.hitstop > 0 and b.kb_v > 0 and b.tonto > 0
            assert any(p[6] == "faisca" for p in j.particulas)
            x_antes = j.corpo.x
            rel = j.relogio
            j._passo_fixo()
            assert j.relogio == rel and j.corpo.x == x_antes      # congelou (hit-stop)
    assert acertou_em is not None and 1 <= acertou_em <= 5
    assert b.hp == b.hp_max - ESPADAS[0][1]
    assert j.pose()["espada"]["material"] == "madeira"


def test_slime_grande_divide_em_dois_pequenos():
    j = _jogo(5, espada=2)
    i, b = _slime_na_frente(j, "slime_grande", 18)
    b.hp = 2
    j.humano = True
    j.apertar("ataque")
    assert _ate(j, lambda: i not in j.vivos, 2)
    novos = [k for k in j.vivos if j.fase.inimigos[k].tipo == "slime"]
    assert len(novos) == 2 and j.abatidos == 1


def test_coreografia_do_golpe_e_rastro():
    from hud.miniapps.mapinha import itens
    assert len(itens.ANGULOS_GOLPE) == jogo.GOLPE
    com_rastro = [k for k, s in enumerate(itens.SMEAR_GOLPE) if s]
    assert 2 <= len(com_rastro) <= 3                               # smear de 2-3 quadros
    assert com_rastro[0] == jogo.GOLPE_ATIVO[0]


def test_chefe_vencido_melhora_a_espada_e_salva(pasta_temporaria):
    j = _jogo(4, salvar=True)
    f = j.fase
    assert j.espada == 0
    j._entrar("jogando")
    j._matar(f.chefe, 1)
    assert j.espada == 1 and "FERRO" in j.aviso
    assert json.loads((pasta_temporaria / "mapinha.json").read_text())["espada"] == 1
    assert carregar_progresso()["espada"] == 1
    assert Jogo(random.Random(1)).nome_espada == "ferro"


def test_portao_fecha_ate_o_chefe_cair():
    j = _jogo(4)
    f = j.fase
    c = Corpo(f.portao - 20, f.topo_chao(f.portao - 20))
    for k in range(30):
        passo_fisico(c, f, k * DT, jogo.VEL, False, {f.chefe})
    assert c.x <= f.portao - jogo.MEIA + 1e-6
    for k in range(30):
        passo_fisico(c, f, k * DT, jogo.VEL, False, set())
    assert c.x > f.portao


# ------------------------------------------------------------------ pulo
def test_ia_agacha_antes_de_pular_estica_e_levanta_poeira():
    j = _jogo(5)
    assert _ate(j, lambda: j.estado == "jogando" and j.piloto.plano.tipo == "pulo"
                and j.piloto.plano.passos < 0, 60)
    poses = []
    chao_ate = None
    for k in range(40):
        p = j.pose()
        poses.append((p["esticar"], j.corpo.chao, j.corpo.vy, p["pernas"]))
        if chao_ate is None and not j.corpo.chao:
            chao_ate = k
        j._passo_fixo()
    assert 1 <= chao_ate <= AGACHA + 1                             # agachou antes de sair do chão
    assert all(e == -2 for e, *_ in poses[:chao_ate])              # amassada pegando impulso
    assert poses[chao_ate][0] == 2                                 # decola esticada
    assert any(e == 1 for e, ch, vy, _ in poses if not ch and vy < -60)   # subindo
    assert any(p == "encolhidas" for e, ch, vy, p in poses if not ch and abs(vy) < 60)  # topo
    assert any(p == "abertas" for e, ch, vy, p in poses if not ch and vy > 70)       # caindo
    assert any(e < 0 for e, ch, *_ in poses[chao_ate + 3:] if ch)    # pousa amassada


def test_poeira_ao_pular_e_ao_pousar():
    j = _jogo(1)
    j._entrar("jogando")
    j.humano = True
    j.apertar("pulo")
    j._passo_fixo()
    assert sum(1 for p in j.particulas if p[6] == "poeira") >= 2
    j.apertar("pulo", False)
    assert _ate(j, lambda: j.corpo.chao, 3)
    assert j.amasso > 0
    assert any(p[6] == "poeira" and p[4] >= j.relogio - DT for p in j.particulas)


def test_coyote_time_e_jump_buffer_no_modo_eu_jogo():
    j = _jogo(1)
    f = j.fase
    j._entrar("jogando")
    j.humano = True
    # coyote: anda para fora da beirada e aperta pulo logo depois de começar a cair
    beira = next(c for c in range(10, f.colunas) if f.chao[c] is None) * TILE
    j.corpo = Corpo(beira - 6, f.topo_chao(beira - 6))
    j.apertar("dir")
    assert _ate(j, lambda: not j.corpo.chao, 1)
    j._passo_fixo()
    assert not j.corpo.chao and j.corpo.vy > 0
    j.apertar("pulo")
    j._passo_fixo()
    assert j.corpo.vy < 0                                          # ainda deu para pular
    # buffer: aperta pulo um pouquinho antes de pousar e ele pula ao tocar o chão
    j.apertar("pulo", False)
    j.apertar("dir", False)
    j.corpo = Corpo(5 * TILE, f.chao[5] * TILE - 10, chao=False, vy=150)
    j.apertar("pulo")
    j._passo_fixo()
    assert not j.corpo.chao or j.corpo.vy < 0
    assert _ate(j, lambda: j.corpo.vy < 0, 0.3)


def test_mola_joga_para_cima_quem_passa_andando():
    f = next(gerar(n) for n in range(2, 30) if gerar(n).molas)
    m = f.molas[0]
    c = Corpo(m.x - 12, m.y)
    subiu = False
    for k in range(40):
        ev = passo_fisico(c, f, k * DT, jogo.VEL, False, set())
        if any(e[0] == "mola" for e in ev):
            subiu = True
            break
    assert subiu and c.vy < -300
    parado = Corpo(m.x, m.y)
    for k in range(10):
        assert not any(e[0] == "mola" for e in passo_fisico(parado, f, k * DT, 0.0, False, set()))


# ------------------------------------------------------------------ a IA joga sozinha
@pytest.mark.parametrize("k", [1, 3, 4, 7])
def test_ia_luta_e_vence_o_chefe_do_mundo(k):
    n = _chefe(k)
    j = _jogo(n, espada=min(2, k // 3))
    passos = 0
    while j.fases_completas == 0:
        j._passo_fixo()
        passos += 1
        assert passos < 400 / DT, f"fase {n} travou em x={j.corpo.x:.0f}"
    assert j.chefes_vencidos == 1 and j.mortes <= 3
    assert j.espadadas >= 3 and j.abatidos >= 1


@pytest.mark.parametrize("tema", BIOMAS)
def test_ia_passa_a_primeira_fase_de_cada_bioma(tema):
    n = _primeira(tema)
    j = _jogo(n, espada=1)
    f = j.fase
    passos = 0
    while j.fases_completas == 0:
        j._passo_fixo()
        passos += 1
        assert passos < (4 * f.largura / jogo.VEL + 20) / DT, f"{tema} travou em x={j.corpo.x:.0f}"
    assert j.mortes <= 3
    if any(b.tipo != "morcego" for b in f.inimigos):
        assert j.abatidos >= 1                                     # brigou de verdade


def test_ia_continua_barata_com_bichos_novos():
    j = _jogo(20)
    t0 = time.process_time()
    for _ in range(30 * 40):
        j._passo_fixo()
    ms = (time.process_time() - t0) * 1000 / (30 * 40)
    assert ms < 2.0, f"{ms:.2f} ms por passo"


def test_acessorio_escolhido_vale_na_aventura():
    j = _jogo(9)
    j.roupa.escolhido = "lacinho"
    j.atualizar_amizade({"pontos": 40, "conquistas": ("primeira_conversa",)})
    assert j.pose()["acessorio"] == "lacinho"
    j.roupa.escolhido = None                                       # "auto"
    assert j.pose()["acessorio"] in j.roupa.liberados


# ------------------------------------------------------------------ desenho
@pytest.mark.parametrize("tema", BIOMAS)
def test_quadro_dos_biomas_leve_e_com_paleta_fechada(app, tema):
    from hud.miniapps.mapinha import cena, cena_jogo
    j = _jogo(_primeira(tema), espada=2)
    for _ in range(int(6 / DT)):
        j._passo_fixo()
    pint = cena_jogo.Pintor()
    img = cena.novo_quadro()
    info = {"nivel": "Amigo", "pontos": 42, "humor": "feliz"}
    pint.desenhar(img, j, info=info, estado="ouvindo")
    t0 = time.perf_counter()
    for _ in range(30):
        j.passo(1 / 18)
        pint.desenhar(img, j, boca=0.4, info=info, estado="falando")
    ms = (time.perf_counter() - t0) * 1000 / 30
    assert ms < 5, f"{ms:.1f} ms por quadro"                        # só cópias de cache
    cores = {img.pixel(x, y) for x in range(640) for y in range(360)}
    assert len(cores) <= 96, len(cores)
    E = 2
    x, y = int(j.corpo.x - j.camera()) * E, int(j.corpo.y - 10) * E
    perto = {img.pixelColor(x + dx, y + dy).name() for dx in range(-10, 11) for dy in range(-14, 10)
             if 0 <= x + dx < 640 and 0 <= y + dy < 360}
    assert "#f4f4f4" in perto                                       # a gotinha está lá


def test_sprites_novos_tem_contorno_e_poucos_tons(app):
    from hud.miniapps.mapinha import criaturas, itens
    for img in (criaturas.slime("praia", "slime", "normal", 1), criaturas.lobo("lobo", "andar", 1, -1),
                criaturas.slime("deserto", "rei_slime", "pulo", 1), criaturas.morcego("castelo", 0, 1),
                itens.espada("ouro", 30, 1)[0], itens.mola("praia", False)):
        cores = {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height())
                 if img.pixelColor(x, y).alpha() == 255}
        assert "#1a1c2c" in cores and 4 <= len(cores) <= 14, cores
    branco = criaturas.slime("praia", "slime", "normal", 1, flash=True)
    cores = {branco.pixelColor(x, y).name() for x in range(branco.width())
             for y in range(branco.height()) if branco.pixelColor(x, y).alpha() == 255}
    assert cores <= {"#f4f4f4", "#1a1c2c"}                          # piscou branco no golpe


def test_janela_tem_tecla_de_espada():
    from PySide6.QtCore import Qt
    from hud.miniapps.mapinha.janela import JanelaMapinha
    assert JanelaMapinha._MOVER[Qt.Key_X] == "ataque"
