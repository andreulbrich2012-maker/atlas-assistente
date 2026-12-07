"""Plugin oficial "navegador": as ferramentas do Chrome do Atlas saem do núcleo e entram pelo
plugin; as configurações vão para o ajustes.json do navegador sem apagar o que já tinha."""
import json

import pytest

from aparelhos_comum import ambiente
from executor.ferramentas import navegador as nav
from executor.registro import MODULOS


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(nav, "AJUSTES", tmp_path / "navegador" / "ajustes.json")
    a = ambiente("navegador", tmp_path, monkeypatch)
    yield a
    a.fechar()


def test_ferramentas_iguais_e_so_no_plugin(amb):
    assert "executor.ferramentas.navegador" not in MODULOS
    assert set(amb.info.ferramentas) == {x.nome for x in nav.FERRAMENTAS}
    assert amb.registro.ferramentas["clicar_confirmando"].nivel.value == "confirma"
    assert amb.registro.ferramentas["enviar_whatsapp"].nivel.value == "avisa"   # o pedido já é o sim
    assert set(amb.info.permissoes) == {"internet", "controlar_pc"}


def test_padrao_nao_mexe_no_ajustes(amb):
    assert not nav.AJUSTES.exists()            # ligar com o padrão não escreve nada


def test_configurar_grava_sem_apagar(amb):
    nav.AJUSTES.parent.mkdir(parents=True, exist_ok=True)
    nav.AJUSTES.write_text(json.dumps({"ordem_servicos": ["youtube"], "perfil_netflix": "Ana"}))
    amb.configurar(desligar_apos_min=12)
    salvo = json.loads(nav.AJUSTES.read_text())
    assert salvo == {"ordem_servicos": ["youtube"], "perfil_netflix": "", "desligar_apos_min": 12}
    assert nav.ajustes()["desligar_apos_min"] == 12
