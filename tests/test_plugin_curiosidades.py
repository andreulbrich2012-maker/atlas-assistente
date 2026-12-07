"""Testes do plugin oficial "curiosidades" (curiosidades, piadas e "neste dia" gravado)."""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, FIX, conferir_manifesto  # noqa: E402

WIKI = json.loads((FIX / "wikipedia_neste_dia_12_06.json").read_text(encoding="utf-8"))


def _mod():
    return sys.modules["atlas_plugins_curiosidades.principal"]


def _ambiente(fora_do_ar=False):
    amb = Ambiente("curiosidades")
    mod = _mod()
    mod._cache.clear()
    urls = []

    def rede(url, tempo=8.0):
        urls.append(url)
        if fora_do_ar:
            raise OSError("sem internet")
        assert url.endswith("/pt/onthisday/selected/12/06"), url
        return WIKI
    mod.baixar = rede
    amb.urls = urls
    return amb


def test_manifesto_e_conteudo():
    with _ambiente() as amb:
        conferir_manifesto(amb.car, "curiosidades",
                           {"curiosidade", "contar_piada", "aconteceu_neste_dia"},
                           permissoes=["internet"])
        conteudo = sys.modules["atlas_plugins_curiosidades.conteudo"]
        assert sum(map(len, conteudo.CURIOSIDADES.values())) >= 50
        assert len(conteudo.PIADAS) >= 25
        todas = [c for lista in conteudo.CURIOSIDADES.values() for c in lista] + conteudo.PIADAS
        assert len(todas) == len(set(todas))                         # nada repetido
        assert all(len(t) < 160 for t in todas)                       # curtas para falar


def test_nao_repete_ate_acabar():
    with _ambiente() as amb:
        conteudo = sys.modules["atlas_plugins_curiosidades.conteudo"]
        n = len(conteudo.PIADAS)
        ditas = [amb.usar("contar_piada").mensagem for _ in range(n)]
        assert sorted(ditas) == sorted(conteudo.PIADAS)
        proxima = amb.usar("contar_piada").mensagem                   # recomeça sem repetir a última
        assert proxima != ditas[-1]


def test_curiosidade_por_assunto():
    with _ambiente() as amb:
        conteudo = sys.modules["atlas_plugins_curiosidades.conteudo"]
        r = amb.usar("curiosidade", assunto="espaco")
        assert r.ok and r.mensagem in conteudo.CURIOSIDADES["espaco"]
        assert amb.na_ilha[-1] == f"💡 {r.mensagem}"
        assert amb.usar("curiosidade").dados["assunto"] in conteudo.CURIOSIDADES
        assert _mod()._assunto("bichos") == "animais"
        assert _mod()._assunto("corpo humano") == "corpo"


def test_neste_dia_pela_wikipedia():
    with _ambiente() as amb:
        r = amb.usar("aconteceu_neste_dia", dia=6, mes=12)
        hoje = dt.date.today()
        inicio = "Hoje, em " if (hoje.month, hoje.day) == (12, 6) else "Em 6 de dezembro, em "
        assert r.ok and r.mensagem.startswith(inicio), r.mensagem
        assert len(r.dados["eventos"]) == 3
        assert all("(imagem)" not in t for _a, t in r.dados["eventos"])
        textos = {t for _a, t in r.dados["eventos"]}
        assert "É publicada a primeira edição da Encyclopædia Britannica." in textos
        amb.usar("aconteceu_neste_dia", dia=6, mes=12)
        assert len(amb.urls) == 1                                     # guardou
        assert not amb.usar("aconteceu_neste_dia", dia=31, mes=2).ok


def test_neste_dia_sem_internet_ou_desligado():
    with _ambiente(fora_do_ar=True) as amb:
        r = amb.usar("aconteceu_neste_dia", dia=6, mes=12)
        assert r.ok and r.dados["offline"] and "curiosidade" in r.mensagem
    with _ambiente() as amb:
        amb.car.salvar_config("curiosidades", {"neste_dia_internet": False})
        assert amb.usar("aconteceu_neste_dia", dia=6, mes=12).dados["offline"]
        assert amb.urls == []


def test_curiosidade_do_dia_na_ilha_so_se_ligar():
    with _ambiente() as amb:
        amb.car.emitir("acordou")
        assert amb.na_ilha == []                                       # padrão: não força
        amb.car.salvar_config("curiosidades", {"fato_ao_acordar": True})
        amb.car.emitir("acordou")
        amb.car.emitir("acordou")
        assert len(amb.na_ilha) == 1 and amb.na_ilha[0].startswith("💡 Você sabia? ")
