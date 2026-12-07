"""'Boa noite' sozinho apaga as telas sem depender do Haiku."""
from nucleo.principal import boa_noite_sozinho as b


def test_boa_noite_sozinho():
    for t in ("Boa noite.", "Boa noite, Atlas!", "Vou dormir, boa noite", "vou dormir agora",
              "Então tá, boa noite, até amanhã", "boa noite, tchau"):
        assert b(t), t
    for t in ("boa noite, tudo bem?", "Boa noite pra você também, como foi o dia?",
              "Tchau, tchau.", "tudo bem", "", "vou dormir na casa do meu amigo amanhã"):
        assert not b(t), t
