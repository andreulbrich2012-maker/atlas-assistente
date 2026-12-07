"""Pacote Músico (plugins/exemplos/musico): cifras, harmonia, metrônomo, nota, afinador, repertório."""
import time

import numpy as np
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("musico", tmp_path, monkeypatch)


class SaidaFalsa:
    def __init__(self):
        self.blocos, self.fechada = [], False

    def write(self, dados):
        self.blocos.append(dados)
        time.sleep(0.002)

    def close(self):
        self.fechada = True


@pytest.fixture
def som(amb, monkeypatch):
    s = {"saidas": [], "tocados": []}

    def abrir(taxa):
        saida = SaidaFalsa()
        s["saidas"].append(saida)
        return saida
    monkeypatch.setattr(amb.m, "_abrir_saida", abrir)
    monkeypatch.setattr(amb.m, "_tocar", lambda audio, taxa: s["tocados"].append((audio, taxa)))
    yield s
    amb.m.metronomo.desligar()


def senoide(f, seg=2.5, taxa=44100, harmonicos=True):
    t = np.arange(int(seg * taxa)) / taxa
    x = np.sin(2 * np.pi * f * t)
    if harmonicos:
        x = x + 0.5 * np.sin(4 * np.pi * f * t) + 0.25 * np.sin(6 * np.pi * f * t)
    return (0.3 * x).astype(np.float32)


def test_manifesto():
    info = manifesto("musico")
    assert info.para == ["músico"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == ["microfone"]
    assert {"instrumento", "la_referencia"} <= {c["chave"] for c in info.configuracoes}


def test_transpor_acordes(amb):
    r = amb.rodar("musico_transpor", cifra="G D/F# Em7 C7M Dsus4 Bdim", semitons=2)
    assert r.mensagem == "Transpondo 2 semitons acima: A E/G# F#m7 D7M Esus4 C#dim."
    r = amb.rodar("musico_transpor", cifra="C G/B Am F", para_tom="F")
    assert r.dados["semitons"] == 5 and "F C/E Dm Bb" in r.mensagem
    r = amb.rodar("musico_transpor", cifra="Am F C G", de_tom="Am", para_tom="Dm")
    assert "Dm Bb F C" in r.mensagem
    r = amb.rodar("musico_transpor", cifra="Bb Eb F", semitons=-1, bemois=False)
    assert "A D E" in r.mensagem and "abaixo" in r.mensagem


def test_transpor_mantem_letra(amb):
    cifra = "G        D\nE a vida segue A\n[Em]Canta [C]comigo"
    r = amb.rodar("musico_transpor", cifra=cifra, semitons=2)
    linhas = r.dados["cifra"].split("\n")
    assert linhas[0] == "A        E"
    assert linhas[1] == "E a vida segue A"                 # letra não muda
    assert linhas[2] == "[F#m]Canta [D]comigo"
    assert r.dados["arquivo"].endswith(".txt")
    assert not amb.rodar("musico_transpor", cifra="só letra aqui", semitons=2).ok
    assert not amb.rodar("musico_transpor", cifra="G D").ok


def test_notas_de_acordes(amb):
    m = amb.m
    assert m.notas_do_acorde("Am7") == (["A", "C", "E", "G"], None)
    assert m.notas_do_acorde("G/B") == (["G", "B", "D"], "B")
    assert m.notas_do_acorde("F#m7(b5)")[0] == ["F#", "A", "C", "E"]
    assert m.notas_do_acorde("Csus4")[0] == ["C", "F", "G"]
    assert m.notas_do_acorde("Bdim")[0] == ["B", "D", "F"]
    assert m.notas_do_acorde("Bbdim7")[0] == ["Bb", "Db", "Fb", "G"]
    assert m.notas_do_acorde("C6/9")[0] == ["C", "E", "G", "A", "D"]
    assert m.notas_do_acorde("C7M")[0] == ["C", "E", "G", "B"]
    assert m.notas_do_acorde("C9")[0] == ["C", "E", "G", "D"]          # jeito brasileiro: add9
    assert m.notas_do_acorde("G7(9)")[0] == ["G", "B", "D", "F", "A"]
    assert m.notas_do_acorde("Eb")[0] == ["Eb", "G", "Bb"]
    assert m.notas_do_acorde("Cxyz") is None
    r = amb.rodar("musico_harmonia", acorde="D/F#")
    assert r.ok and r.mensagem == "D/F#: D, F# e A. Com F# no baixo."
    assert not amb.rodar("musico_harmonia", acorde="H7").ok


def test_campo_harmonico(amb):
    r = amb.rodar("musico_harmonia", tom="sol maior")
    assert r.dados["triades"] == ["G", "Am", "Bm", "C", "D", "Em", "F#dim"]
    assert r.dados["tetrades"][4] == "D7"
    r = amb.rodar("musico_harmonia", tom="mi menor")
    assert r.dados["triades"] == ["Em", "F#dim", "G", "Am", "Bm", "C", "D"]
    assert "vira B7" in r.mensagem
    assert amb.rodar("musico_harmonia", tom="F").dados["triades"][3] == "Bb"
    assert amb.rodar("musico_harmonia", tom="Bb", modo="menor").dados["triades"][:3] == ["Bbm", "Cdim", "Db"]
    assert amb.rodar("musico_harmonia", tom="F#").dados["notas"][6] == "E#"
    assert not amb.rodar("musico_harmonia", tom="xis").ok


def test_metronomo_thread(amb, som):
    r = amb.rodar("musico_metronomo", bpm=120, compasso=3)
    assert r.ok and amb.m.metronomo.tocando
    time.sleep(0.05)
    blocos = som["saidas"][0].blocos
    assert len(blocos) >= 3
    assert all(len(x) == 22050 for x in blocos)                     # 120 bpm = meio segundo
    assert abs(blocos[0]).max() > abs(blocos[1]).max()              # acento no 1º tempo
    assert abs(blocos[3]).max() == abs(blocos[0]).max()             # volta o acento no 4º (3/4)
    assert amb.rodar("musico_metronomo", parar=True).mensagem == "Metrônomo parado."
    assert not amb.m.metronomo.tocando and som["saidas"][0].fechada
    assert not amb.rodar("musico_metronomo", bpm=10).ok


def test_metronomo_bpm_do_repertorio(amb, som):
    amb.rodar("musico_repertorio", acao="adicionar", musica="Garota de Ipanema", tom="F", bpm=130)
    r = amb.rodar("musico_metronomo", musica="garota de ipanema")
    assert r.dados["bpm"] == 130
    assert not amb.rodar("musico_metronomo", musica="Outra").ok


def test_nota_referencia(amb, som):
    r = amb.rodar("musico_nota_referencia")
    assert r.dados["frequencia"] == 440.0 and "Lá 4" in r.mensagem and som["tocados"]
    r = amb.rodar("musico_nota_referencia", corda=5)
    assert r.dados["nota"] == "A2" and r.dados["frequencia"] == 110.0
    assert amb.rodar("musico_nota_referencia", corda=6).dados["nota"] == "E2"
    assert amb.rodar("musico_nota_referencia", nota="fá sustenido 3").dados["nota"] == "F#3"
    amb.m.plugin._contexto.configuracoes["la_referencia"] = 442
    assert amb.rodar("musico_nota_referencia", nota="lá").dados["frequencia"] == 442.0
    amb.m.plugin._contexto.configuracoes["instrumento"] = "baixo"
    assert not amb.rodar("musico_nota_referencia", corda=5).ok
    assert not amb.rodar("musico_nota_referencia", nota="blá").ok


@pytest.mark.parametrize("f", [82.41, 110.0, 146.83, 196.0, 246.94, 329.63, 41.2, 880.0])
def test_achar_frequencia(amb, f):
    achada = amb.m.achar_frequencia(senoide(f))
    assert abs(1200 * np.log2(achada / f)) < 2


def test_afinador(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_gravar", lambda seg, taxa: senoide(110 * 2 ** (-20 / 1200), seg, taxa))
    r = amb.rodar("musico_afinador")
    assert r.ok and r.dados["nota"] == "A2" and abs(r.dados["cents"] + 20) < 2
    assert "20 cents abaixo: aperte" in r.mensagem
    monkeypatch.setattr(amb.m, "_gravar", lambda seg, taxa: senoide(329.63, seg, taxa))
    r = amb.rodar("musico_afinador", corda=1)
    assert "Mi 4" in r.mensagem and "Afinado" in r.mensagem
    r = amb.rodar("musico_afinador", corda=6)                      # tocou a 1ª no lugar da 6ª
    assert "longe" in r.mensagem and "afrouxe" in r.mensagem
    monkeypatch.setattr(amb.m, "_gravar", lambda seg, taxa: np.zeros(int(seg * taxa), dtype=np.float32))
    assert not amb.rodar("musico_afinador").ok

    def quebrado(seg, taxa):
        raise OSError("sem microfone")
    monkeypatch.setattr(amb.m, "_gravar", quebrado)
    assert "microfone" in amb.rodar("musico_afinador").mensagem


def test_repertorio(amb):
    r = amb.rodar("musico_repertorio", acao="adicionar", musica="Asa Branca", artista="Luiz Gonzaga",
                  tom="sol maior", bpm=110)
    assert r.ok and "tom G, 110 bpm" in r.mensagem
    amb.rodar("musico_repertorio", acao="adicionar", musica="Wave", tom="D")
    amb.rodar("musico_repertorio", acao="adicionar", musica="asa branca", tom="A")
    r = amb.rodar("musico_repertorio", acao="listar")
    assert len(r.dados) == 2 and "Asa Branca em A a 110" in r.mensagem
    assert [m["nome"] for m in amb.rodar("musico_repertorio", acao="listar", tom="ré").dados] == ["Wave"]
    assert "Luiz Gonzaga" in amb.rodar("musico_repertorio", acao="listar", musica="asa").mensagem
    assert amb.rodar("musico_repertorio", acao="tirar", musica="wave").ok
    assert len(amb.rodar("musico_repertorio", acao="listar").dados) == 1
    assert not amb.rodar("musico_repertorio", acao="adicionar", musica="X", tom="zz").ok


def test_ensaios(amb):
    r = amb.rodar("musico_ensaio", data="sábado", hora="14h", local="estúdio Som Livre",
                  musicas="Wave, Asa Branca")
    assert r.ok and "sábado (12/12) às 14h no estúdio Som Livre" in r.mensagem
    r = amb.rodar("musico_ensaio", data="12/12", hora="15h")
    assert "bate com o ensaio das 14h" in r.mensagem
    r = amb.rodar("musico_ensaio")
    assert len(r.dados) == 2 and "passar Wave e Asa Branca" in r.mensagem
    assert not amb.rodar("musico_ensaio", data="01/12/2026", hora="10h").ok
    assert not amb.rodar("musico_ensaio", data="sábado").ok


def test_cavaquinho_na_oitava_certa(amb, som, monkeypatch):
    """Cavaquinho DGBD soa Ré4 Sol4 Si4 Ré5: uma oitava abaixo mandava apertar 'bastante'."""
    amb.m.plugin._contexto.configuracoes["instrumento"] = "cavaquinho"
    assert [amb.rodar("musico_nota_referencia", corda=c).dados["nota"] for c in (1, 2, 3, 4)] == \
        ["D5", "B4", "G4", "D4"]
    monkeypatch.setattr(amb.m, "_gravar", lambda seg, taxa: senoide(587.33, seg, taxa))
    r = amb.rodar("musico_afinador", corda=1)
    assert "Afinado" in r.mensagem
