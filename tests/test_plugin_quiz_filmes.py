"""Testes do plugin oficial "quiz_filmes" (filmes, séries, músicas e emojis por voz)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, conferir_manifesto  # noqa: E402


def _mod():
    return sys.modules["atlas_plugins_quiz_filmes.principal"]


def test_manifesto_e_conteudo():
    with Ambiente("quiz_filmes") as amb:
        conferir_manifesto(amb.car, "quiz_filmes", {"comecar_quiz_filmes", "responder_quiz_filmes",
                                                    "pedir_dica_quiz", "parar_quiz_filmes"})
        mod = _mod()
        assert len(mod._banco("filme")) >= 20 and len(mod._banco("musica")) >= 15
        assert len(mod._banco("serie")) >= 10 and len(mod._banco("emoji")) >= 20
        for tipo, titulo, dicas in mod._banco("misturado"):
            assert dicas and all(d.strip() for d in dicas), titulo
            assert mod.acertou(titulo, titulo), titulo                  # o próprio nome vale


def test_como_confere_a_resposta():
    with Ambiente("quiz_filmes"):
        acertou = _mod().acertou
        assert acertou("é o rei leão", "O Rei Leão")
        assert acertou("acho que é Rei Leao", "O Rei Leão")
        assert acertou("ET", "E.T. – O Extraterrestre")
        assert acertou("procurando nemu", "Procurando Nemo")            # erro pequeno de fala
        assert acertou("Avatar", "Avatar: A Lenda de Aang")
        assert not acertou("Toy Story", "Titanic")
        assert not acertou("", "Titanic")
        assert not acertou("rei", "O Rei Leão")


def test_quiz_inteiro_com_pontos():
    with Ambiente("quiz_filmes") as amb:
        mod = _mod()
        mod._sorte.seed(3)
        r = amb.usar("comecar_quiz_filmes", modo="filme", rodadas=3)
        assert r.ok and "Rodada 1" in r.mensagem and "Dica 1" in r.mensagem
        titulo = mod._ler()["item"][1]
        r = amb.usar("responder_quiz_filmes", resposta=titulo)            # 1ª dica: 4 pontos
        assert r.mensagem.startswith(f"Acertou, é {titulo}! Mais 4.") and "Rodada 2" in r.mensagem
        r = amb.usar("responder_quiz_filmes", resposta="banana nanica")
        assert r.mensagem.startswith("Não é.") and "Dica 2" in r.mensagem
        r = amb.usar("pedir_dica_quiz")
        assert "Dica 3" in r.mensagem
        titulo = mod._ler()["item"][1]
        r = amb.usar("responder_quiz_filmes", resposta=titulo)            # 3ª dica: 2 pontos
        assert "Mais 2" in r.mensagem
        r = amb.usar("pedir_dica_quiz", pular=True)                       # última rodada pulada
        assert r.dados["fim"] and "6 pontos de 12" in r.mensagem
        assert not amb.usar("responder_quiz_filmes", resposta="x").ok


def test_emoji_e_series_e_parar():
    with Ambiente("quiz_filmes") as amb:
        r = amb.usar("comecar_quiz_filmes", modo="emoji")
        assert r.mensagem.endswith("Olha a ilha: que filme é esse?")
        assert amb.na_ilha[-1].startswith("🎬 ")
        r = amb.usar("responder_quiz_filmes", resposta="não sei")
        assert "Era" in r.mensagem and "Rodada 2" in r.mensagem           # emoji: uma chance só
        assert amb.car.salvar_config("quiz_filmes", {"rodadas": 3}).ok
        r = amb.usar("comecar_quiz_filmes", modo="serie")
        assert "Que série é?" in r.mensagem
        assert _mod()._ler()["rodadas"] == 3
        r = amb.usar("parar_quiz_filmes")
        assert r.ok and "0 pontos" in r.mensagem


def test_banco_acaba_antes_conta_so_as_rodadas_jogadas(monkeypatch):
    with Ambiente("quiz_filmes") as amb:
        mod = _mod()
        monkeypatch.setattr(mod, "_banco", lambda modo: [("filme", "Titanic", ["navio", "gelo"])])
        assert amb.usar("comecar_quiz_filmes", modo="filme", rodadas=5).ok
        r = amb.usar("responder_quiz_filmes", resposta="Titanic")
        assert r.dados["fim"] and "4 pontos de 4" in r.mensagem, r.mensagem
