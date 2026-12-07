"""Testes do plugin oficial "games" (Steam e Minecraft, respostas gravadas em tests/fixtures/diversao)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, FIX, conferir_manifesto  # noqa: E402

FERRAMENTAS = {"promocoes_steam", "preco_steam", "amigos_steam", "servidor_minecraft",
               "versao_minecraft"}
AMIGO = "76561197960435530"
EU = "76561197960287930"


def fixture(nome):
    return json.loads((FIX / nome).read_text(encoding="utf-8"))


class Rede:
    def __init__(self):
        self.urls = []
        self.fora_do_ar = False

    def __call__(self, url, tempo=10.0):
        self.urls.append(url)
        if self.fora_do_ar:
            raise OSError("sem internet")
        if "featuredcategories" in url:
            return fixture("steam_promocoes.json")
        if "storesearch" in url:
            return fixture("steam_busca_terraria.json") if "terraria" in url.lower() else {"total": 0, "items": []}
        if "mcsrvstat" in url:
            return fixture("mcsrvstat_hypixel.json" if "hypixel" in url else "mcsrvstat_offline.json")
        if "version_manifest" in url:
            return fixture("mojang_versoes.json")
        if "GetFriendList" in url:          # formato da Web API da Steam (documentação pública)
            return {"friendslist": {"friends": [{"steamid": AMIGO, "relationship": "friend"},
                                                {"steamid": "76561197960435531", "relationship": "friend"},
                                                {"steamid": "76561197960435532", "relationship": "friend"}]}}
        if "GetPlayerSummaries" in url:
            return {"response": {"players": [
                {"steamid": AMIGO, "personaname": "Caio", "personastate": 1, "gameextrainfo": "Terraria"},
                {"steamid": "76561197960435531", "personaname": "Bia", "personastate": 3},
                {"steamid": "76561197960435532", "personaname": "Duda", "personastate": 0}]}}
        raise AssertionError(url)


def _ambiente(rede, **config):
    amb = Ambiente("games")
    mod = sys.modules["atlas_plugins_games.principal"]
    mod.baixar = rede
    mod._cache.clear()
    if config:
        assert amb.car.salvar_config("games", config).ok
    return amb


def test_manifesto():
    with _ambiente(Rede()) as amb:
        conferir_manifesto(amb.car, "games", FERRAMENTAS, permissoes=["internet"])
        info = amb.car.plugins["games"]
        login = [c for c in info.configuracoes if c["tipo"] == "login"]
        assert login and login[0]["servico"] == "steam"


def test_promocoes():
    with _ambiente(Rede()) as amb:
        r = amb.usar("promocoes_steam")
        assert r.ok and r.mensagem.startswith("Na Steam: Hogwarts Legacy com 90% de desconto, 24 reais e 99 centavos")
        assert len(r.dados["promocoes"]) == 10
        r = amb.usar("promocoes_steam", preco_maximo=60)
        assert {p["name"] for p in r.dados["promocoes"]} == {"Hogwarts Legacy", "Cyberpunk 2077",
                                                             "Cyberpunk 2077: Phantom Liberty"}
        amb.car.salvar_config("games", {"preco_maximo": 10})
        assert amb.usar("promocoes_steam").mensagem == "Não achei promoção até 10 reais."


def test_preco():
    with _ambiente(Rede()) as amb:
        r = amb.usar("preco_steam", jogo="Terraria")
        assert r.mensagem == "Terraria está 32 reais e 99 centavos."
        assert amb.na_ilha[-1] == "🎮 Terraria: R$ 32,99"
        assert not amb.usar("preco_steam", jogo="jogo que não existe").ok


def test_minecraft():
    with _ambiente(Rede(), servidor_minecraft="mc.hypixel.net") as amb:
        r = amb.usar("servidor_minecraft")
        assert r.ok and r.dados["jogadores"] == 21161
        assert r.mensagem == "O servidor está ligado, com 21161 jogadores de 200000, versão 1.8 / 1.21."
        r = amb.usar("servidor_minecraft", endereco="servidor-que-nao-existe-atlas.com")
        assert r.ok and "desligado" in r.mensagem
        assert not amb.usar("servidor_minecraft", endereco="rm -rf /; x").ok
        r = amb.usar("versao_minecraft")
        assert r.mensagem == ("A versão mais nova do Minecraft Java é a 26.3, saiu em 15/9/2026. "
                              "O snapshot de teste é o 26.4-rc-1.")


def test_amigos_precisa_de_configurar_e_nao_vaza_a_chave():
    rede = Rede()
    with _ambiente(rede) as amb:
        r = amb.usar("amigos_steam")
        assert not r.ok and "Configurar" in r.mensagem
        assert amb.car.salvar_config("games", {"steam_id": EU}).ok
        assert amb.car.guardar_token("games", "steam", "CHAVE-SECRETA-123").ok
        r = amb.usar("amigos_steam")
        assert r.ok and r.mensagem == "2 online: Caio jogando Terraria; Bia online.", r.mensagem
        assert "CHAVE-SECRETA-123" not in json.dumps(r.dados) + r.mensagem
        rede.fora_do_ar = True
        sys.modules["atlas_plugins_games.principal"]._cache.clear()
        r = amb.usar("amigos_steam")
        assert not r.ok and "CHAVE" not in r.mensagem


def test_sem_internet():
    rede = Rede()
    rede.fora_do_ar = True
    with _ambiente(rede) as amb:
        for nome, args in (("promocoes_steam", {}), ("preco_steam", {"jogo": "x"}),
                           ("servidor_minecraft", {"endereco": "a.com"}), ("versao_minecraft", {})):
            r = amb.usar(nome, **args)
            assert not r.ok and "internet" in r.mensagem, nome
