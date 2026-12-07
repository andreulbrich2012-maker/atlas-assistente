"""Plugin oficial Pets (plugins/exemplos/pets), sem rede."""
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
NOME = "pets"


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
    assert not info.obrigatorio and "pets" in info.para and info.permissoes == []


def test_cadastro_cuidados_e_resumo(amb):
    assert "Nenhum" in amb.rodar("como_estao_os_pets").mensagem
    assert amb.rodar("cadastrar_pet", nome="thor", especie="Cachorro").ok
    assert "já está" in amb.rodar("cadastrar_pet", nome="Thor").mensagem
    assert amb.rodar("registrar_cuidado_pet", cuidado="racao").ok     # só um pet: é ele
    amb.rodar("cadastrar_pet", nome="Mel", especie="gato")
    assert not amb.rodar("registrar_cuidado_pet", cuidado="racao", pet="Rex").ok
    r = amb.rodar("registrar_cuidado_pet", cuidado="agua", pet="todos")
    assert "Thor e Mel" in r.mensagem
    amb.agora = datetime(2026, 12, 7, 10, 0)
    r = amb.rodar("como_estao_os_pets")
    assert "Thor: ração há 3 h, ainda não passeou hoje" in r.mensagem
    assert "Mel: ração nunca registrado" in r.mensagem
    assert amb.rodar("remover_pet", pet="Mel").ok
    assert amb.car.registro.ferramentas["remover_pet"].nivel.value == "confirma"


def test_vacina_avisa_antes_uma_vez(amb):
    amb.rodar("cadastrar_pet", nome="Thor", especie="cachorro")
    assert not amb.rodar("marcar_vacina_pet", vacina="V10", data="ontem?").ok
    assert amb.rodar("marcar_vacina_pet", vacina="V10", data="10/12").ok
    amb.rodar("marcar_vacina_pet", vacina="Raiva", data="2026-11-01", ja_tomou=True)
    assert "V10 em 3 dias" in amb.rodar("como_estao_os_pets").mensagem
    amb.agora = datetime(2026, 12, 7, 9, 5)
    amb.m.checar_lembretes()
    amb.m.checar_lembretes()
    assert amb.voz == ["A vacina V10 de Thor é em 3 dias."]


def test_racao_e_passeio(amb):
    amb.rodar("cadastrar_pet", nome="Thor", especie="cachorro")
    amb.rodar("cadastrar_pet", nome="Mel", especie="gato")
    amb.agora = datetime(2026, 12, 7, 6, 0)
    amb.rodar("registrar_cuidado_pet", cuidado="racao", pet="Mel")
    amb.agora = datetime(2026, 12, 7, 7, 31)
    amb.m.checar_lembretes()
    assert amb.voz == ["Hora da ração: Thor."]
    amb.agora = datetime(2026, 12, 7, 17, 35)
    amb.m.checar_lembretes()
    assert amb.voz[-1] == "Thor ainda não passeou hoje."
    amb.m._avisados.clear()
    amb.rodar("registrar_cuidado_pet", cuidado="passeio", pet="Thor")
    n = len(amb.voz)
    amb.m.checar_lembretes()
    assert not any("passeou" in v for v in amb.voz[n:])


def test_vacina_em_1_dia_no_singular(amb):
    amb.rodar("cadastrar_pet", nome="Thor", especie="cachorro")
    amb.rodar("marcar_vacina_pet", vacina="V10", data="2026-12-08")
    assert "V10 em 1 dia" in amb.rodar("como_estao_os_pets").mensagem
    amb.agora = datetime(2026, 12, 9, 10, 0)
    msg = amb.rodar("como_estao_os_pets").mensagem
    assert "V10 atrasada 1 dia" in msg and "1 dias" not in msg
