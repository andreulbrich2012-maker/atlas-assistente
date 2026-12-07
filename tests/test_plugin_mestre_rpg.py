"""Testes do plugin oficial "mestre_rpg" (dados de RPG, fichas e aventura guardada)."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, conferir_manifesto  # noqa: E402

FERRAMENTAS = {"rolar_rpg", "criar_ficha", "ver_ficha", "mudar_ficha", "apagar_ficha",
               "comecar_aventura", "anotar_aventura", "continuar_aventura", "encerrar_aventura"}


def _mod():
    return sys.modules["atlas_plugins_mestre_rpg.principal"]


def test_manifesto():
    with Ambiente("mestre_rpg") as amb:
        conferir_manifesto(amb.car, "mestre_rpg", FERRAMENTAS)
        assert amb.registro.ferramentas["apagar_ficha"].nivel.value == "confirma"


def test_expressoes_de_dados():
    with Ambiente("mestre_rpg"):
        rolar = _mod().rolar_expressao
        r = rolar("2d6+3", sorte=random.Random(1))
        assert r["expressao"] == "2d6+3" and r["total"] == sum(r["valores"]) + 3
        assert rolar("d20 menos 1", sorte=random.Random(2))["modificador"] == -1
        r = rolar("d20", "vantagem", sorte=random.Random(3))
        assert r["descartado"] is not None and r["valores"][0] >= r["descartado"]
        r = rolar("d20", "desvantagem", sorte=random.Random(3))
        assert r["valores"][0] <= r["descartado"]
        for ruim in ("abc", "50d6", "d1", "2d1000"):
            try:
                rolar(ruim)
            except ValueError:
                continue
            raise AssertionError(ruim)


def test_fichas_e_rolagem_com_atributo():
    with Ambiente("mestre_rpg") as amb:
        assert not amb.usar("ver_ficha").ok
        r = amb.usar("criar_ficha", nome="Tuca", classe="elfa arqueira", vida=12,
                     destreza=3, itens=["arco", "corda"])
        assert r.ok and "Tuca, elfa arqueira" in r.mensagem and "destreza +3" in r.mensagem
        sorteada = amb.usar("criar_ficha", nome="Bento").dados
        assert all(-2 <= v <= 4 for v in sorteada["atributos"].values())
        assert amb.usar("ver_ficha").mensagem == "Fichas: Tuca, Bento."
        _mod()._sorte.seed(5)
        r = amb.usar("rolar_rpg", expressao="d20", personagem="tuca", atributo="destreza")
        assert r.ok and r.dados["modificador"] == 3 and amb.na_ilha[-1].startswith("🎲 1d20+3")
        assert not amb.usar("rolar_rpg", expressao="d20", personagem="Ninguém", atributo="forca").ok
        assert not amb.usar("rolar_rpg", expressao="banana").ok

        r = amb.usar("mudar_ficha", nome="Tuca", vida=-4, ganhou_item="poção", perdeu_item="Corda")
        assert r.ok and "vida 8 de 12" in r.mensagem and "perdeu corda" in r.mensagem
        r = amb.usar("mudar_ficha", nome="Tuca", vida=50)
        assert "vida 12 de 12" in r.mensagem                     # cura não passa do máximo
        r = amb.usar("mudar_ficha", nome="Tuca", xp=120)
        assert "nível 2" in r.mensagem and r.dados["vida_max"] == 15
        r = amb.usar("mudar_ficha", nome="Tuca", vida=-99)
        assert "Tuca caiu" in r.mensagem
        assert not amb.usar("mudar_ficha", nome="Tuca").ok
        r = amb.registro.executar("apagar_ficha", {"nome": "bento"}, confirmado=True)
        assert r.ok and amb.usar("ver_ficha").mensagem == "Fichas: Tuca."


def test_aventura_guardada_e_filtro_de_prompt():
    with Ambiente("mestre_rpg") as amb:
        prompt = "Você é o Atlas."
        assert amb.car.filtrar("prompt", prompt) == prompt
        assert not amb.usar("continuar_aventura").ok
        r = amb.usar("comecar_aventura", tema="resgatar um dragão bebê")
        assert r.ok and "fantasia" in r.mensagem and "Ninguém tem ficha" in r.mensagem
        com_rpg = amb.car.filtrar("prompt", prompt)
        assert com_rpg.startswith(prompt) and "[RPG]" in com_rpg and "dragão bebê" in com_rpg
        assert "2 ou 3 frases" in com_rpg
        amb.usar("anotar_aventura", resumo="O grupo entrou na caverna.")
        amb.usar("rolar_rpg", expressao="d20", motivo="furtividade")
        r = amb.usar("continuar_aventura")
        assert r.ok and "caverna" in r.mensagem and "furtividade" in r.mensagem
        assert "Última nota: Rolou furtividade" in amb.car.filtrar("prompt", prompt)
        assert amb.usar("encerrar_aventura", final="Salvaram o dragão.").ok
        assert amb.car.filtrar("prompt", prompt) == prompt
        assert not amb.usar("anotar_aventura", resumo="x").ok


def test_estilo_das_configuracoes():
    with Ambiente("mestre_rpg") as amb:
        amb.car.salvar_config("mestre_rpg", {"estilo": "misterio", "tamanho": "media"})
        r = amb.usar("comecar_aventura")
        assert "mistério" in r.mensagem
        assert "até 5 frases" in amb.car.filtrar("prompt", "")
