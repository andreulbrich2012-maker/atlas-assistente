"""Plugin oficial Rotina das crianças (plugins/exemplos/rotina_criancas), sem rede."""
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
NOME = "rotina_criancas"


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
    a.agora = datetime(2026, 12, 7, 7, 20)
    monkeypatch.setattr(m, "_agora", lambda: a.agora)
    a.car, a.m, a.ilha, a.voz = car, m, ilha, voz
    a.rodar = lambda _f, **kw: car.registro.ferramentas[_f].funcao(**kw)
    a.config = lambda **kw: m.plugin._mudar_configuracoes({**m.plugin.configuracoes, **kw})
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def test_manifesto():
    info = mod.ler_manifesto(EXEMPLOS / NOME, oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio and "criancas" in info.para and info.permissoes == []


def test_rotina_estrelas_e_bonus(amb):
    r = amb.rodar("rotina_de_hoje")
    assert "escovar os dentes de manhã" in r.mensagem
    r = amb.rodar("marcar_tarefa_feita", tarefa="já escovei os dentes")
    assert r.ok and "Lia" in r.mensagem and r.dados["estrelas"] == 1
    assert "já estava" in amb.rodar("marcar_tarefa_feita", tarefa="escovar os dentes de manhã").mensagem
    assert not amb.rodar("marcar_tarefa_feita", tarefa="lavar o carro").ok
    for t in ["arrumar a cama", "tarefa de casa", "mochila", "banho",
              "escovar os dentes antes de dormir"]:
        r = amb.rodar("marcar_tarefa_feita", tarefa=t)
        assert r.ok, t
    assert "completa" in r.mensagem and r.dados["estrelas"] == 6 + 2
    assert "Tudo feito" in amb.rodar("rotina_de_hoje").mensagem


def test_premio_pede_meta(amb):
    amb.config(meta_estrelas=3, premio="um sorvete")
    assert not amb.rodar("trocar_estrelas_pelo_premio").ok
    for t in ["cama", "mochila", "banho"]:
        amb.rodar("marcar_tarefa_feita", tarefa=t)
    assert "sorvete" in amb.rodar("estrelinhas_da_rotina").mensagem
    assert amb.rodar("trocar_estrelas_pelo_premio").ok
    assert amb.m.saldo() == 0
    assert amb.car.registro.ferramentas["trocar_estrelas_pelo_premio"].nivel.value == "confirma"


def test_adicionar_e_tirar(amb):
    r = amb.rodar("adicionar_tarefa_na_rotina", tarefa="ler um livro", hora="17:00")
    assert "tarde, às 17:00" in r.mensagem
    assert any(t["nome"] == "ler um livro" for t in amb.m.tarefas())
    assert amb.rodar("tirar_tarefa_da_rotina", tarefa="ler livro").ok
    assert not any(t["nome"] == "ler um livro" for t in amb.m.tarefas())


def test_lembretes_na_hora_e_dormir(amb):
    amb.config(nome_crianca="Pedro", hora_de_dormir="21:00")
    amb.m.checar_lembretes()                                 # 07:20: escovar (07:15)
    amb.m.checar_lembretes()
    assert amb.voz == ["Pedro, hora de escovar os dentes de manhã!"]
    amb.agora = datetime(2026, 12, 7, 20, 50)
    amb.m.checar_lembretes()
    assert "15 minutos" in amb.voz[-1] and "tomar banho" in amb.voz[-1]
    amb.agora = datetime(2026, 12, 7, 21, 1)
    amb.m.checar_lembretes()
    assert amb.voz[-1] == "Pedro, hora de dormir. Boa noite!"


def test_nao_lembra_tarefa_velha_nem_feita(amb):
    amb.agora = datetime(2026, 12, 7, 9, 0)                  # passou a janela das 07:15
    amb.m.checar_lembretes()
    assert amb.voz == []
    amb.config(lembrar=False)
    amb.agora = datetime(2026, 12, 7, 16, 5)
    amb.m.checar_lembretes()
    assert amb.voz == []
