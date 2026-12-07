"""Testes do plugin oficial "esportes" (placar ESPN gravado em tests/fixtures/diversao, sem rede)."""
import copy
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambiente_plugins_diversao import Ambiente, FIX, conferir_manifesto  # noqa: E402


def fixture(nome):
    return json.loads((FIX / nome).read_text(encoding="utf-8"))


def _mod():
    return sys.modules["atlas_plugins_esportes.principal"]


class Rede:
    """Troca o baixar() do plugin: responde com as fixtures (ou com o que o teste mandar)."""

    def __init__(self, hoje=None, rodada=None):
        self.hoje = hoje if hoje is not None else {"events": []}
        self.rodada = rodada if rodada is not None else fixture("espn_bra1_scoreboard.json")
        self.urls = []
        self.fora_do_ar = False

    def __call__(self, url, tempo=10.0):
        self.urls.append(url)
        if self.fora_do_ar:
            raise OSError("sem internet")
        if "scoreboard?dates=" in url:
            return self.hoje
        if url.endswith("soccer/bra.1/scoreboard"):
            return self.rodada
        if url.endswith("/teams"):
            return fixture("espn_bra1_teams.json")
        if url.endswith("/teams/6273/schedule"):
            return fixture("espn_gremio_schedule.json")
        if "racing/f1" in url:
            return fixture("espn_f1_scoreboard.json")
        raise AssertionError(url)


def _ambiente(rede, **config):
    amb = Ambiente("esportes")
    mod = _mod()
    mod.baixar = rede
    mod._cache.clear()
    mod._parar.set()                                   # sem a thread de gols nos testes
    if config:
        assert amb.car.salvar_config("esportes", config).ok
    return amb


def _evento_do_gremio(estado, quando, placar=("1", "0"), periodo=2, relogio="30'"):
    base = next(e for e in fixture("espn_bra1_scoreboard.json")["events"]
                if "Grêmio" in json.dumps(e, ensure_ascii=False))
    e = copy.deepcopy(base)
    e["id"] = "teste-gremio"
    e["date"] = quando.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    c = e["competitions"][0]
    c["status"] = {"type": {"state": estado, "shortDetail": ""}, "displayClock": relogio,
                   "period": periodo}
    for comp, p in zip(sorted(c["competitors"], key=lambda x: x["homeAway"] != "home"), placar):
        comp["score"] = p
    return e


def test_manifesto():
    with _ambiente(Rede()) as amb:
        conferir_manifesto(amb.car, "esportes", {"placar_do_time", "jogos_de_hoje", "formula_1"},
                           permissoes=["internet"])
        assert amb.car.config_de("esportes") == {"time": "", "liga": "bra.1", "avisar_gols": False}


def test_sem_time_pergunta():
    with _ambiente(Rede()) as amb:
        r = amb.usar("placar_do_time")
        assert not r.ok and "Configurar" in r.mensagem


def test_ultimo_jogo_e_sem_proximo():
    rede = Rede()
    with _ambiente(rede, time="Grêmio") as amb:
        r = amb.usar("placar_do_time")
        assert r.ok, r.mensagem
        assert r.mensagem.startswith("Último jogo: Grêmio 1 x 0 Mirassol")
        assert "Não tem próximo jogo marcado no Brasileirão" in r.mensagem
        assert amb.na_ilha[-1] == "⚽ Grêmio 1x0 Mirassol"
        # apelido e outro time pela voz
        r = amb.usar("placar_do_time", time="inter")
        assert "Cruzeiro 3 x 2 Internacional" in r.mensagem


def test_ao_vivo_e_proximo():
    agora = dt.datetime.now().astimezone()
    vivo = _evento_do_gremio("in", agora - dt.timedelta(minutes=75))
    with _ambiente(Rede(hoje={"events": [vivo]}), time="gremio") as amb:
        r = amb.usar("placar_do_time")
        assert r.mensagem == "Agora: Grêmio 1 x 0 Mirassol, no segundo tempo, 30 minutos.", r.mensagem
    amanha = (agora + dt.timedelta(days=1)).replace(hour=16, minute=0)
    futuro = _evento_do_gremio("pre", amanha, placar=("0", "0"))
    rodada = fixture("espn_bra1_scoreboard.json")
    rodada["events"].append(futuro)
    with _ambiente(Rede(rodada=rodada), time="Grêmio") as amb:
        r = amb.usar("placar_do_time")
        assert "Próximo: Grêmio x Mirassol, amanhã às 16h." in r.mensagem, r.mensagem


def test_jogos_de_hoje():
    agora = dt.datetime.now().astimezone()
    vivo = _evento_do_gremio("in", agora - dt.timedelta(minutes=30), placar=("0", "2"))
    depois = _evento_do_gremio("pre", agora.replace(hour=23, minute=30), placar=("", ""))
    with _ambiente(Rede(hoje={"events": [depois, vivo]})) as amb:
        r = amb.usar("jogos_de_hoje")
        assert r.mensagem.startswith("Brasileirão hoje: Grêmio 0 x 2 Mirassol (ao vivo); "), r.mensagem
        assert "Grêmio x Mirassol às 23h30" in r.mensagem
    with _ambiente(Rede()) as amb:
        assert amb.usar("jogos_de_hoje").mensagem == "Hoje não tem jogo do Brasileirão."


def test_formula_1_podio():
    with _ambiente(Rede()) as amb:
        r = amb.usar("formula_1")
        assert r.ok and r.dados["podio"] == ["Max Verstappen", "Oscar Piastri", "Kimi Antonelli"]
        assert "ganhou Max Verstappen, depois Oscar Piastri e Kimi Antonelli" in r.mensagem


def test_formula_1_acabou_sem_resultado():
    dados = fixture("espn_f1_scoreboard.json")
    for c in dados["events"][0]["competitions"]:
        c["competitors"] = []
    rede = Rede()
    rede_f1 = lambda url, tempo=10.0: dados if "racing/f1" in url else rede(url, tempo)  # noqa: E731
    with _ambiente(rede_f1) as amb:
        r = amb.usar("formula_1")
        assert r.ok and "resultado ainda não saiu" in r.mensagem


def test_sem_internet_e_cache():
    rede = Rede()
    with _ambiente(rede, time="Grêmio") as amb:
        assert amb.usar("formula_1").ok
        rede.fora_do_ar = True
        assert amb.usar("formula_1").ok                        # usa o guardado
        _mod()._cache.clear()
        r = amb.usar("formula_1")
        assert not r.ok and "internet" in r.mensagem
        assert not amb.usar("placar_do_time").ok


def test_aviso_de_gol_e_fim():
    agora = dt.datetime.now().astimezone()
    rede = Rede(hoje={"events": [_evento_do_gremio("in", agora, placar=("0", "0"))]})
    with _ambiente(rede, time="Grêmio", avisar_gols=True) as amb:
        mod, falas = _mod(), []
        amb.plugin("esportes").avisar = falas.append
        mod._noite = lambda: False
        estado = {}
        assert mod.vigiar_uma_vez(estado) == 60
        assert falas == []
        rede.hoje = {"events": [_evento_do_gremio("in", agora, placar=("1", "0"))]}
        mod.vigiar_uma_vez(estado)
        assert falas == ["Gol! Grêmio 1 x 0 Mirassol."]
        rede.hoje = {"events": [_evento_do_gremio("post", agora, placar=("1", "0"))]}
        assert mod.vigiar_uma_vez(estado) == 1800
        assert falas[-1] == "Acabou: Grêmio 1 x 0 Mirassol."
        amb.car.salvar_config("esportes", {"time": "Grêmio", "avisar_gols": False})
        assert mod.vigiar_uma_vez({}) == 1800


def test_baixar_aceita_gzip(monkeypatch):
    import urllib.request

    class Resposta:
        def __init__(self, corpo):
            self.corpo = corpo

        def read(self):
            return self.corpo

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    with Ambiente("esportes"):
        mod = _mod()
        for corpo in (gzip.compress(b'{"a": 1}'), b'{"a": 1}'):
            monkeypatch.setattr(urllib.request, "urlopen", lambda *a, c=corpo, **k: Resposta(c))
            assert mod.baixar("https://x") == {"a": 1}
