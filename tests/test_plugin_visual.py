"""Testes do plugin oficial "visual" (acessórios do bonequinho e nome do assistente)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, OFICIAIS, conferir_manifesto  # noqa: E402

from config import preferencias  # noqa: E402


def test_manifesto_e_nome_assistente_juntado():
    assert not (OFICIAIS / "nome_assistente").exists()
    with Ambiente("visual") as amb:
        conferir_manifesto(amb.car, "visual",
                           {"mudar_nome_assistente", "ver_acessorios", "escolher_acessorio"})


def test_sem_nome_nada_muda():
    with Ambiente("visual") as amb:
        assert amb.car.filtrar("prompt", "Você é o Atlas.") == "Você é o Atlas."


def test_nome_por_voz_vai_para_a_configuracao():
    with Ambiente("visual") as amb:
        r = amb.usar("mudar_nome_assistente", nome="sexta  feira")
        assert r.ok and "Sexta feira" in r.mensagem and amb.na_ilha[-1] == "Agora eu sou Sexta feira"
        assert amb.car.filtrar("texto", "Oi, eu sou o Atlas.") == "Oi, eu sou o Sexta feira."
        assert amb.car.filtrar("texto", "Atlasinho") == "Atlasinho"
        assert preferencias.extra("plugins")["visual"]["config"]["nome"] == "Sexta feira"
        assert amb.car.config_de("visual")["nome"] == "Sexta feira"     # o app mostra
        assert not amb.usar("mudar_nome_assistente", nome="<script>").ok
        assert not amb.usar("mudar_nome_assistente", nome="R2D2").ok
        amb.car.desligar("visual")
        assert amb.car.filtrar("prompt", "Atlas") == "Atlas"
        assert amb.car.ligar("visual").ok                                # fica guardado
        assert amb.car.filtrar("texto", "Atlas") == "Sexta feira"
        amb.usar("mudar_nome_assistente", nome="atlas")                  # volta ao normal
        assert amb.car.filtrar("texto", "Atlas") == "Atlas"
        assert amb.car.config_de("visual")["nome"] == ""


def test_nome_pelo_app():
    with Ambiente("visual") as amb:
        assert amb.car.salvar_config("visual", {"nome": "Jarvis"}).ok
        assert amb.car.filtrar("prompt", "Sou o Atlas") == "Sou o Jarvis"


def test_acessorios_seguem_a_amizade():
    from amizade import amizade
    with Ambiente("visual") as amb:
        r = amb.usar("ver_acessorios")
        assert r.ok and "nenhum" in r.mensagem and "lacinho" in r.mensagem
        r = amb.usar("escolher_acessorio", acessorio="bone")
        assert not r.ok and "Colega" in r.mensagem
        a = amizade.Amizade()
        a.registrar("conversa")                          # a primeira conversa libera o lacinho
        r = amb.usar("escolher_acessorio", acessorio="lacinho")
        assert r.ok, r.mensagem
        assert preferencias.extra("acessorio") == "lacinho"
        from hud.miniapps.mapinha import acessorios
        assert acessorios.preferencia() == "lacinho"                    # a tela usa o mesmo
        r = amb.usar("ver_acessorios")
        assert "usando lacinho" in r.mensagem
        assert amb.usar("escolher_acessorio", acessorio="auto").ok
        assert preferencias.extra("acessorio") == "auto"
