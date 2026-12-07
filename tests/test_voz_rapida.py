"""Voz rápida: pipeline frase a frase, "hmm" só quando demora, cache em disco, reforço na nuvem
e o corte da primeira frase longa. Sem rede e sem som (nuvem e placa de som falsas).

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_voz_rapida.py
"""
import asyncio
import subprocess
import threading
import time

import numpy as np
import pytest

from cerebro import ferramentas_haiku as fh
from voz import nuvem_edge, thalita


def _mp3(segundos=0.6):
    """Um MP3 de verdade (tom com 0,2 s de silêncio antes), feito pelo ffmpeg."""
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
         f"aevalsrc='if(gt(t,0.2),0.3*sin(2*PI*440*t),0)':s=24000:d={segundos + 0.2}",
         "-ac", "1", "-f", "mp3", "pipe:1"], capture_output=True, check=True).stdout


MP3 = None


class NuvemFalsa:
    def __init__(self, atraso=0.05):
        self.atraso = atraso
        self.pedidos = []
        self.aquecida = 0

    def aquecer(self):
        self.aquecida += 1

    def pedir(self, texto):
        self.pedidos.append(texto)
        time.sleep(self.atraso)
        for i in range(0, len(MP3), 2000):
            yield MP3[i:i + 2000]


class SaidaFalsa:
    """Placa de som falsa: write() demora o tempo do áudio (como a de verdade)."""
    tocado = []

    def __init__(self, *a, **k):
        self.t = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def write(self, dados):
        SaidaFalsa.tocado.append(len(dados))
        agora = time.time()
        self.t = max(self.t or agora, agora) + len(dados) / thalita.TAXA_SAIDA
        if self.t - time.time() > 0.03:
            time.sleep(self.t - time.time() - 0.03)


@pytest.fixture
def voz(monkeypatch, tmp_path):
    global MP3
    if MP3 is None:
        MP3 = _mp3()
    monkeypatch.setattr(thalita.sd, "OutputStream", SaidaFalsa)
    monkeypatch.setattr(thalita, "PASTA_CACHE", tmp_path / "cache")
    monkeypatch.setattr(thalita, "PASTA_ENCHIMENTOS", tmp_path / "hmm")
    monkeypatch.setattr(thalita, "ENCHIMENTOS", [])
    monkeypatch.setattr(thalita, "FRASES_COMUNS", [])
    SaidaFalsa.tocado = []
    nuvem = NuvemFalsa()
    v = thalita.Thalita(nuvem=nuvem)
    v.enchimentos = {"Hmm...": np.full(2400, 3000, dtype=np.int16)}
    return v, nuvem


def _chegando(frases):
    for espera, f in frases:
        time.sleep(espera)
        yield f


def test_primeiro_som_logo_depois_da_primeira_frase(voz):
    v, nuvem = voz
    comecos = []
    v.ao_comecar = lambda f: comecos.append((time.time(), f))
    desde = time.time()
    v.falar(_chegando([(0.3, "Primeira frase bem comprida para testar."),
                       (0.1, "Segunda frase também comprida aqui."),
                       (0.1, "Terceira e última frase da resposta.")]),
            enchimento=True, desde=desde)
    m = v.ultima_medida
    assert m["primeiro_som"] < 0.3 + 0.4          # chegou + ~síntese, sem esperar o resto
    assert m["pausas"] == []                       # a 2ª e a 3ª ficaram prontas enquanto a 1ª tocava
    assert not m["hmm"]
    assert [f for _, f in comecos] == ["Primeira frase bem comprida para testar.",
                                       "Segunda frase também comprida aqui.",
                                       "Terceira e última frase da resposta."]


def test_silencio_da_nuvem_e_aparado(voz):
    v, _ = voz
    desde = time.time()
    v.falar(iter(["Uma frase qualquer para tocar."]), desde=desde)
    tocado = sum(SaidaFalsa.tocado) / thalita.TAXA_SAIDA
    assert tocado < 0.6 + 0.25                     # tom de 0,6 s + folgas, sem os 0,2 s do começo


def test_hmm_so_quando_demora(voz, monkeypatch):
    v, nuvem = voz
    monkeypatch.setattr(thalita, "ESPERA_ENCHIMENTO", 0.3)
    v.falar(_chegando([(0.05, "Resposta rápida o bastante aqui.")]), enchimento=True)
    assert not v.ultima_medida["hmm"]
    v.falar(_chegando([(0.8, "Resposta que demorou bastante aqui.")]), enchimento=True)
    assert v.ultima_medida["hmm"]


def test_frase_curta_vai_para_o_cache(voz):
    v, nuvem = voz
    v.falar(iter(["Pronto."]))
    v.falar(iter(["Pronto."]))
    assert nuvem.pedidos == ["Pronto."]           # a segunda veio do disco
    assert list(thalita.PASTA_CACHE.glob("*.npy"))


def test_frase_longa_nao_vai_para_o_cache(voz):
    v, nuvem = voz
    longa = "Esta é uma frase bem longa, que passa de sessenta letras e não deve ir para o disco."
    v.falar(iter([longa]))
    v.falar(iter([longa]))
    assert nuvem.pedidos == [longa, longa]


def test_interromper_para_de_tocar(voz):
    v, _ = voz
    threading.Timer(0.3, v.interromper).start()
    t0 = time.time()
    v.falar(_chegando([(0.0, f"Frase número {i} da resposta comprida.") for i in range(8)]))
    assert time.time() - t0 < 2.0


def test_erro_sem_som_nenhum_sobe(voz):
    v, nuvem = voz

    def quebrada(texto):
        raise nuvem_edge.ErroVoz("sem rede")
        yield b""
    nuvem.pedir = quebrada
    with pytest.raises(nuvem_edge.ErroVoz):
        v.falar(iter(["Isso não vai sair."]))


# ---------- nuvem: reforço quando a 1ª conexão engasga ----------
class NuvemTeste(nuvem_edge.NuvemEdge):
    def __init__(self, atrasos):
        super().__init__("voz")
        self.atrasos = atrasos
        self.tentativas = []

    async def _garantir_quente(self):
        pass

    async def _tentar(self, texto, estado, n, fila):
        self.tentativas.append(n)
        await asyncio.sleep(self.atrasos[n])
        if estado["dono"] is None:
            estado["dono"] = n
            estado["primeiro"].set()
        if estado["dono"] != n:
            raise asyncio.CancelledError
        fila.put(f"tentativa{n}".encode())


def test_reforco_quando_a_nuvem_engasga(monkeypatch):
    monkeypatch.setattr(nuvem_edge, "ESPERA_REFORCO", 0.2)
    n = NuvemTeste([5.0, 0.05, 5.0])
    t0 = time.time()
    pedacos = list(n.pedir("oi"))
    assert pedacos == [b"tentativa1"]
    assert time.time() - t0 < 1.0
    assert n.tentativas == [0, 1]


def test_sem_reforco_quando_responde_rapido(monkeypatch):
    n = NuvemTeste([0.05, 0.05, 0.05])
    assert list(n.pedir("oi")) == [b"tentativa0"]
    assert n.tentativas == [0]


# ---------- a 1ª frase longa sai até a vírgula ----------
def _cortar(texto, passo=4):
    c = fh._Cortador()
    saida = []
    for i in range(0, len(texto), passo):
        saida += list(c.colocar(texto[i:i + passo]))
    return saida + list(c.esvaziar())


def test_primeira_frase_longa_corta_na_virgula():
    frases = _cortar("Kkkk, a aura tá forte mesmo, mas ainda não começou a partida nova, "
                     "então nada de vitória ainda. Sua vez, de novo, com as brancas no tabuleiro.")
    assert frases[0] == "Kkkk, a aura tá forte mesmo,"
    # só a primeira é cortada: as outras seguem inteiras
    assert frases[-1] == "Sua vez, de novo, com as brancas no tabuleiro."


def test_frase_curta_nao_corta():
    assert _cortar("Pronto, abri o YouTube.") == ["Pronto, abri o YouTube."]
    assert _cortar("Feito.") == ["Feito."]


def test_uma_voz_por_vez_a_mais_nova_cala_a_anterior(voz):
    """Um aviso (pergunta do quiz) ainda falando e chega a resposta da conversa: antes as duas
    tocavam juntas ("dois Atlas"). Agora o aviso é calado e a resposta toca sozinha."""
    v, _ = voz
    ativos = []
    juntas = []
    original = SaidaFalsa.write

    def write(self, dados):                           # duas falas escrevendo ao mesmo tempo?
        ativos.append(1)
        if len(ativos) > 1:
            juntas.append(1)
        try:
            return original(self, dados)
        finally:
            ativos.pop()
    SaidaFalsa.write = write
    try:
        comecos = []
        v.ao_comecar = lambda f: comecos.append(f)
        resultado = {}
        aviso = threading.Thread(target=lambda *a: resultado.update(aviso=v.falar(*a)), args=(_chegando(
            [(0.0, "Em que ano começou a Revolução Francesa? Opção A, opção B."),
             (0.0, "Opção C e opção D, escolha uma delas agora mesmo."),
             (0.0, "Mais uma frase comprida para o aviso não acabar logo.")]),))
        aviso.start()
        time.sleep(0.5)                                # o aviso já está saindo
        t0 = time.time()
        assert v.falar(iter(["Beleza, a primeira questão aparece no jogo."])) is True
        aviso.join(3)
        assert resultado["aviso"] is False             # o aviso sabe que foi calado
        assert not aviso.is_alive()
        assert time.time() - t0 < 2.5                  # a resposta não esperou o aviso inteiro
        assert comecos[-1] == "Beleza, a primeira questão aparece no jogo."
        assert "Mais uma frase comprida para o aviso não acabar logo." not in comecos
        assert not juntas                              # nunca duas no alto-falante
    finally:
        SaidaFalsa.write = original


def test_interromper_cala_a_fala_atual(voz):
    v, _ = voz
    t = threading.Thread(target=v.falar, args=(_chegando(
        [(0.0, "Uma frase longa qualquer para tocar um pouco."),
         (0.0, "Outra frase longa que não deve sair depois.")]),))
    t.start()
    time.sleep(0.3)
    v.interromper()
    t.join(2)
    assert not t.is_alive()


# ---------- pedir a próxima sem esperar e segurar a 1ª quando faz sentido ----------
class NuvemPorFrase(NuvemFalsa):
    """Cada frase demora o que o teste mandar (a nuvem engasgando só numa)."""

    def __init__(self, atrasos):
        super().__init__()
        self.atrasos = atrasos
        self.inicio = {}

    def pedir(self, texto):
        self.pedidos.append(texto)
        self.inicio[texto] = time.time()
        time.sleep(self.atrasos.get(texto, 0.05))
        for i in range(0, len(MP3), 2000):
            yield MP3[i:i + 2000]


def _voz_com(voz, nuvem):
    v, _ = voz
    v._nuvem = nuvem
    return v


def test_proxima_frase_e_pedida_sem_esperar_a_anterior(voz):
    nuvem = NuvemPorFrase({"Um.": 0.6, "Dois.": 0.6, "Três.": 0.6})
    v = _voz_com(voz, nuvem)
    v.falar(["Um.", "Dois.", "Três."])
    # a 2ª foi pedida junto com a 1ª (antes, só depois da 1ª chegar inteira: +0,6 s)
    assert nuvem.inicio["Dois."] - nuvem.inicio["Um."] < 0.3
    assert v.ultima_medida["pausas"] == []


def test_segura_a_primeira_quando_a_segunda_vai_atrasar(voz, monkeypatch):
    frases = ["Oi.", "Essa segunda frase demora na nuvem."]

    def medir(alvo):
        monkeypatch.setattr(thalita, "ALVO_PRIMEIRO", alvo)
        monkeypatch.setattr(thalita, "PASTA_CACHE", thalita.PASTA_CACHE / str(alvo))  # sem cache
        v = _voz_com(voz, NuvemPorFrase({"Oi.": 0.05, frases[1]: 1.6}))
        v.latencia = 1.6                        # a nuvem anda lenta (média medida)
        v.falar(list(frases), desde=time.time())
        return v.ultima_medida

    sem = medir(0.0)                            # como era: começa na hora
    com = medir(2.4)
    assert sem["segurou"] < 0.1 and com["segurou"] > 0.25
    assert com["primeiro_som"] <= 2.4 + 0.3     # nunca passa do limite
    pausa = lambda m: max(m["pausas"] or [0.0])
    assert pausa(com) < pausa(sem) - 0.2        # a pausa no meio diminuiu


def test_nao_segura_quando_a_nuvem_esta_rapida(voz):
    nuvem = NuvemPorFrase({})
    v = _voz_com(voz, nuvem)
    v.latencia = 0.1
    v.falar(["Oi, tudo certo por aqui.", "Já vou fazer isso."], desde=time.time())
    assert v.ultima_medida["segurou"] < 0.15


def test_nunca_segura_alem_do_limite(voz, monkeypatch):
    monkeypatch.setattr(thalita, "ALVO_PRIMEIRO", 0.5)
    nuvem = NuvemPorFrase({"Oi.": 0.05, "Lenta demais.": 3.0})
    v = _voz_com(voz, nuvem)
    v.latencia = 3.0
    v.falar(["Oi.", "Lenta demais."], desde=time.time())
    assert v.ultima_medida["primeiro_som"] < 0.9
