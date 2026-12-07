"""Testes do plugin oficial "jogos_voz" (forca, adivinha, charada, pergunta, sorteios, dados)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, OFICIAIS, conferir_manifesto  # noqa: E402

FERRAMENTAS = {"rolar_dado", "ultima_rolagem", "cara_ou_coroa", "sortear", "par_ou_impar",
               "comecar_jogo_de_voz", "responder_jogo_de_voz", "parar_jogo_de_voz"}


def _sem_sorte(amb, semente=1):
    amb.plugin("jogos_voz").__dict__  # noqa: B018 (o objeto existe)
    import sys as _s
    mod = _s.modules["atlas_plugins_jogos_voz.principal"]
    mod._sorte.seed(semente)
    return mod


def test_manifesto_e_dado_virou_parte_dele():
    assert not (OFICIAIS / "dado").exists()          # o exemplo "dado" foi juntado aqui
    with Ambiente("jogos_voz") as amb:
        conferir_manifesto(amb.car, "jogos_voz", FERRAMENTAS)
        info = amb.car.plugins["jogos_voz"]
        assert {c["chave"] for c in info.configuracoes} == {"nivel"}


def test_dados_iguais_ao_antigo_plugin():
    with Ambiente("jogos_voz") as amb:
        assert not amb.usar("ultima_rolagem").ok
        r = amb.usar("rolar_dado", quantidade=2, lados=20)
        assert r.ok and r.mensagem.startswith("Deu ") and "Total" in r.mensagem
        assert all(1 <= v <= 20 for v in r.dados["valores"])
        assert amb.na_ilha[-1].startswith("🎲 ")
        u = amb.usar("ultima_rolagem")
        assert u.ok and "num dado de 20" in u.mensagem
        assert amb.usar("rolar_dado").mensagem.startswith("Deu ")


def test_sorteios():
    with Ambiente("jogos_voz") as amb:
        r = amb.usar("sortear", opcoes=["Ana", "Bia", "Caio"])
        assert r.ok and r.dados["sorteados"][0] in {"Ana", "Bia", "Caio"}
        r = amb.usar("sortear", de=1, ate=3, quantos=3)
        assert r.dados["sorteados"] == ["1", "2", "3"] and r.mensagem == "Saiu 1, 2 e 3."
        r = amb.usar("sortear", opcoes=["a", "b", "c"], ordem=True)
        assert sorted(r.dados["ordem"]) == ["a", "b", "c"]
        assert not amb.usar("sortear", opcoes=["sozinho"]).ok
        assert amb.usar("cara_ou_coroa").dados["lado"] in {"cara", "coroa"}
        r = amb.usar("par_ou_impar", escolha="par", numero=3)
        assert r.ok and r.dados["soma"] == 3 + r.dados["atlas"]
        assert r.dados["ganhou"] == (r.dados["soma"] % 2 == 0)


def test_forca_inteira():
    with Ambiente("jogos_voz") as amb:
        mod = _sem_sorte(amb)
        r = amb.usar("comecar_jogo_de_voz", jogo="forca", nivel="facil")
        assert r.ok and "letras" in r.mensagem
        e = mod._ler()
        palavra = mod.sem_acento(e["palavra"])
        errada = next(c for c in "wxyzkqjh" if c not in palavra)
        r = amb.usar("responder_jogo_de_voz", resposta=f"letra {errada}")
        assert r.mensagem.startswith("Não tem") and mod._ler()["vidas"] == 7
        assert "já foi" in amb.usar("responder_jogo_de_voz", resposta=errada).mensagem
        for letra in sorted(set(c for c in palavra if c.isalpha())):
            r = amb.usar("responder_jogo_de_voz", resposta=letra.upper())
        assert r.dados["fim"] and r.dados["ganhou"] and e["palavra"] in r.mensagem
        assert mod._ler() == {}


def test_forca_perde_e_chute_da_palavra():
    with Ambiente("jogos_voz") as amb:
        mod = _sem_sorte(amb, 7)
        amb.usar("comecar_jogo_de_voz", jogo="forca", nivel="dificil")
        palavra = mod._ler()["palavra"]
        r = amb.usar("responder_jogo_de_voz", resposta=f"é {palavra}")
        assert r.dados["ganhou"]
        amb.usar("comecar_jogo_de_voz", jogo="forca", nivel="dificil")
        for _ in range(3):                           # difícil: palavra errada custa 2 vidas
            r = amb.usar("responder_jogo_de_voz", resposta="palavraerrada")
        assert r.dados["fim"] and not r.dados["ganhou"]


def test_adivinha_maior_menor():
    with Ambiente("jogos_voz") as amb:
        mod = _sem_sorte(amb)
        amb.usar("comecar_jogo_de_voz", jogo="adivinha")        # nível das configurações: médio
        e = mod._ler()
        assert e["ate"] == 100
        baixo, alto = 1, 100
        for _ in range(10):
            chute = (baixo + alto) // 2
            r = amb.usar("responder_jogo_de_voz", resposta=f"acho que é {chute}")
            if r.dados.get("fim"):
                break
            baixo, alto = (chute + 1, alto) if r.dados["dica"] == "maior" else (baixo, chute - 1)
        assert r.dados["ganhou"] and "tentativas" in r.mensagem


def test_charada_e_pergunta():
    with Ambiente("jogos_voz") as amb:
        mod = _sem_sorte(amb)
        amb.usar("comecar_jogo_de_voz", jogo="charada")
        certa = mod.CHARADAS[mod._ler()["indice"]][1]
        assert "Começa com" in amb.usar("responder_jogo_de_voz", resposta="dica").mensagem
        assert "Não é" in amb.usar("responder_jogo_de_voz", resposta="elefante").mensagem
        r = amb.usar("responder_jogo_de_voz", resposta=f"é um {certa.upper()}!")
        assert r.dados["ganhou"]

        r = amb.usar("comecar_jogo_de_voz", jogo="pergunta", nivel="medio")
        assert r.mensagem.endswith("?")
        for _ in range(5):
            e = mod._ler()
            r = amb.usar("responder_jogo_de_voz", resposta=e["certa"])
            assert r.mensagem.startswith("Certo!")
        assert r.dados["fim"] and "5 de 5" in r.mensagem


def test_sem_jogo_e_parar():
    with Ambiente("jogos_voz") as amb:
        assert not amb.usar("responder_jogo_de_voz", resposta="a").ok
        assert not amb.usar("parar_jogo_de_voz").ok
        assert not amb.usar("comecar_jogo_de_voz", jogo="truco").ok
        amb.usar("comecar_jogo_de_voz", jogo="adivinha", nivel="facil")
        r = amb.usar("parar_jogo_de_voz")
        assert r.ok and "resposta era" in r.mensagem
