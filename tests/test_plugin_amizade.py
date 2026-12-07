"""Plugins oficiais que já existiam no núcleo: amizade, xadrez e festa.

O plugin é o dono das mesmas ferramentas de antes (mesmo nome, descrição, parâmetros e nível),
e o núcleo não as registra mais (sem ferramenta em dobro)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, conferir_manifesto  # noqa: E402

from executor import registro as registro_mod  # noqa: E402

CASOS = {
    "amizade": "amizade.ferramentas",
    "xadrez": "hud.miniapps.xadrez.ferramentas",
    "festa": "hud.miniapps.festa.ferramentas",
}


def _iguais(amb, nome, modulo):
    import importlib
    antes = {f.nome: f for f in importlib.import_module(modulo).FERRAMENTAS}
    conferir_manifesto(amb.car, nome, set(antes))
    for n, f in antes.items():
        agora = amb.registro.ferramentas[n]
        assert agora.descricao == f.descricao, n
        assert agora.parametros == f.parametros, n
        assert agora.nivel == f.nivel, n
        assert agora.tempo_maximo == f.tempo_maximo, n


def test_mesmas_ferramentas_e_sem_dobro():
    for nome, modulo in CASOS.items():
        assert modulo not in registro_mod.MODULOS, modulo
        with Ambiente(nome) as amb:
            _iguais(amb, nome, modulo)


def test_nucleo_com_as_antigas_impede_o_dobro():
    with Ambiente("amizade", modulos=["amizade.ferramentas"], ligar=False) as amb:
        res = amb.car.ligar("amizade", aceitar_permissoes=True)
        assert not res.ok
        assert amb.registro.ferramentas["como_esta_nossa_amizade"].tags == ["amizade"]


def test_amizade_responde_pelo_plugin():
    with Ambiente("amizade") as amb:
        r = amb.usar("como_esta_nossa_amizade")
        assert r.ok and r.dados["nivel"] == "Conhecido" and r.dados["pontos"] == 0
        assert amb.registro.ferramentas["como_esta_nossa_amizade"].tags == ["plugin", "amizade"]


def test_xadrez_e_festa_sem_tela_respondem_com_calma():
    from unittest import mock
    from hud.miniapps.festa import ferramentas as festa
    # outro teste pode ter deixado o controle da festa ligado: aqui é "sem tela" de verdade
    with Ambiente("xadrez", "festa") as amb, mock.patch.object(festa, "_controle", None):
        r = amb.usar("abrir_xadrez")
        assert not r.ok and r.mensagem
        assert not amb.usar("abrir_modo_festa").ok


def test_desligar_tira_as_ferramentas():
    with Ambiente("festa") as amb:
        assert "abrir_modo_festa" in amb.registro.ferramentas
        assert amb.car.desligar("festa").ok
        assert "abrir_modo_festa" not in amb.registro.ferramentas
