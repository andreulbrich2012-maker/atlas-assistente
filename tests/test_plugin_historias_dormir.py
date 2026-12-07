"""Plugin oficial Histórias para dormir (plugins/exemplos/historias_dormir), sem rede."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"
NOME = "historias_dormir"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "Lia", "cidade": ""})
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    assert car.ligar(NOME, aceitar_permissoes=True).ok, car.plugins[NOME].erro
    m = sys.modules[f"atlas_plugins_{NOME}.principal"]

    class A:
        pass
    a = A()
    a.agora = datetime(2026, 12, 7, 20, 30)
    monkeypatch.setattr(m, "_agora", lambda: a.agora)
    a.car, a.m, a.ilha, a.voz = car, m, ilha, voz
    a.rodar = lambda _f, **kw: car.registro.ferramentas[_f].funcao(**kw)
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def test_manifesto():
    info = mod.ler_manifesto(EXEMPLOS / NOME, oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio and "criancas" in info.para and info.permissoes == []


def test_historia_com_nome_tema_e_regras(amb):
    r = amb.rodar("contar_historia_para_dormir", tema="dinossauros")
    assert r.ok and "dinossauro gentil chamado Bento" in r.mensagem
    assert "Lia" in r.mensagem and "nada de susto" in r.mensagem
    base = r.dados["base_sem_ia"]
    assert base.startswith("Era uma vez um dinossauro") and base.endswith("Boa noite, Lia.")
    assert amb.ilha == ["🌙 Hora da história"]


def test_nao_repete_ingredientes(amb):
    vistos = []
    for _ in range(6):
        amb.rodar("contar_historia_para_dormir")
        vistos.append(amb.m._ler()[-1]["ingredientes"])
    assert len({v["personagem"] for v in vistos}) == 6
    assert len({v["lugar"] for v in vistos}) == 6


def test_continuar(amb):
    assert not amb.rodar("continuar_historia").ok
    amb.rodar("contar_historia_para_dormir", personagem="a gata Mel")
    r = amb.rodar("continuar_historia")
    assert r.ok and "Capítulo 2" in r.mensagem
    assert amb.m._ler()[-1]["ingredientes"]["personagem"] == "a gata Mel"


def test_modo_calmo_no_prompt_por_20_min(amb):
    assert amb.car.filtrar("prompt", "base") == "base"
    amb.rodar("contar_historia_para_dormir", tamanho="curta")
    assert "baixinho" in amb.car.filtrar("prompt", "base")
    amb.agora += timedelta(minutes=21)
    assert amb.car.filtrar("prompt", "base") == "base"


def test_historia_pronta_sem_nome(amb):
    ing = {"personagem": "um coelho chamado Pipoca", "lugar": "a Lua", "objeto": "um balão",
           "missao": "plantar uma semente de sonho", "final": "dormiu"}
    texto = amb.m.historia_pronta(ing)
    assert "Um coelho chamado Pipoca dormiu." in texto and texto.endswith("Boa noite.")


def test_historia_pronta_concorda_com_a_personagem(amb):
    ing = {"personagem": "uma coruja que colecionava estrelas", "lugar": "a Lua",
           "objeto": "um balão", "missao": "plantar uma semente de sonho", "final": "dormiu"}
    assert "O melhor amigo dela era Bia" in amb.m.historia_pronta(ing, "Bia")
    ing["personagem"] = "um coelho chamado Pipoca"
    assert "O melhor amigo dele era Bia" in amb.m.historia_pronta(ing, "Bia")
