"""Plugin oficial Plantas (plugins/exemplos/plantas), sem rede."""
import sys
from datetime import datetime
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"
NOME = "plantas"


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
    a.agora = datetime(2026, 12, 7, 7, 0)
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
    assert not info.obrigatorio and "jardinagem" in info.para and info.permissoes == []


def test_tipos_conhecidos(amb):
    assert amb.m.tipo_de("Orquídea do quarto") == "orquidea"
    assert amb.m.tipo_de("espada-de-são-jorge") == "espada de sao jorge"
    assert amb.m.tipo_de("meus cactos") == "cacto"
    assert amb.m.tipo_de("pé de feijão") == "planta"
    r = amb.rodar("dicas_da_planta", tipo="suculenta")
    assert "a cada 7 dias" in r.mensagem and "sol pleno" in r.mensagem
    assert "Não conheço" in amb.rodar("dicas_da_planta", tipo="xyz").mensagem


def test_regar_e_aviso_do_dia(amb):
    assert "Nenhuma" in amb.rodar("quais_plantas_regar").mensagem
    r = amb.rodar("cadastrar_planta", nome="samambaia da sala")
    assert "a cada 2 dias" in r.mensagem
    amb.rodar("cadastrar_planta", nome="Espinhudo", tipo="cacto")
    assert "samambaia da sala e Espinhudo" in amb.rodar("quais_plantas_regar").mensagem
    assert amb.rodar("reguei_planta").ok                     # todas
    assert "Nenhuma precisa" in amb.rodar("quais_plantas_regar").mensagem
    amb.agora = datetime(2026, 12, 9, 7, 59)
    amb.m.checar_aviso()
    assert amb.voz == []                                     # antes das 8h
    amb.agora = datetime(2026, 12, 9, 8, 1)
    amb.m.checar_aviso()
    amb.m.checar_aviso()
    assert amb.voz == ["Hoje é dia de regar: samambaia da sala."]


def test_adubo_e_remover(amb):
    amb.rodar("cadastrar_planta", nome="Orquídea", rega_dias=5, adubo_dias=15)
    amb.rodar("reguei_planta", planta="orquidea")
    assert amb.rodar("adubei_planta", planta="orquídea").ok
    amb.agora = datetime(2026, 12, 22, 9, 0)
    r = amb.rodar("quais_plantas_regar")
    assert "adubar: Orquídea" in r.mensagem and "regar: Orquídea" in r.mensagem
    assert not amb.rodar("reguei_planta", planta="girassol").ok
    assert amb.rodar("remover_planta", planta="orquídea").ok
    assert amb.car.registro.ferramentas["remover_planta"].nivel.value == "confirma"
