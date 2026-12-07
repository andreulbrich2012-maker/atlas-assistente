"""Logins que faltam: bolinha no app e botão de entrar com um clique."""
from tests._plugin_d import EXEMPLOS, ajustes, mod
from plugins import logins


def _car(tmp_path, monkeypatch, ligados):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_prefs", lambda: {n: {"ligado": True} for n in ligados})
    return mod.Carregador(registro=None, pasta_plugins=tmp_path / "plugins",
                          pasta_dados=tmp_path / "dados", pastas_oficiais=[EXEMPLOS])


def test_github_e_canva_aparecem_e_somem_depois_do_login(tmp_path, monkeypatch):
    car = _car(tmp_path, monkeypatch, ["github_gitlab", "canva", "notas"])
    lista = [x for x in car.lista() if x["nome"] in ("github_gitlab", "canva", "notas")]
    p = {x["nome"]: x for x in logins.pendentes(car, lista)}
    assert set(p) == {"github_gitlab", "canva"}
    assert p["canva"]["como"] == "oauth_ponte"
    assert p["github_gitlab"]["como"] == "token_ponte"
    monkeypatch.setattr(logins, "_gh_token", lambda: "gho_teste")
    gravados = {}
    monkeypatch.setattr(car, "guardar_token",
                        lambda n, s, t: gravados.update({(n, s): t}) or logins.Resultado(True, "ok"))
    assert logins.jeito_facil(p["github_gitlab"]) == "Usar a conta do GitHub deste PC"
    assert logins.entrar(car, p["github_gitlab"]).ok
    assert gravados == {("github_gitlab", "github"): "gho_teste"}


def test_sem_gh_o_github_pede_para_configurar(tmp_path, monkeypatch):
    car = _car(tmp_path, monkeypatch, ["github_gitlab"])
    monkeypatch.setattr(logins, "_gh_token", lambda: "")
    p = logins.pendentes(car, [x for x in car.lista() if x["nome"] == "github_gitlab"])
    assert logins.jeito_facil(p[0]) == ""
    assert not logins.entrar(car, p[0]).ok


def test_desligado_nao_conta(tmp_path, monkeypatch):
    car = _car(tmp_path, monkeypatch, [])
    assert logins.pendentes(car, [x for x in car.lista() if x["nome"] == "canva"]) == []


def test_entrar_em_todas_um_depois_do_outro(tmp_path, monkeypatch):
    car = _car(tmp_path, monkeypatch, ["github_gitlab", "canva"])
    pend = logins.pendentes(car, [x for x in car.lista() if x["nome"] in ("github_gitlab", "canva")])
    monkeypatch.setattr(logins, "_gh_token", lambda: "gho_teste")
    ordem = []
    monkeypatch.setattr(logins, "_entrar", lambda c, p, a: ordem.append(p["nome"]) or
                        logins.Resultado(p["nome"] != "canva", "x"))
    monkeypatch.setattr(logins, "_fechar_janelas", lambda: None)
    fases = []
    feitos = logins.entrar_em_todas(car, pend, ao_mudar=lambda i, t, p, f: fases.append((i, t, f)))
    assert ordem == [p["nome"] for p in pend]
    assert feitos == ["github_gitlab"]
    assert fases[0] == (0, 2, "entrando") and ("erro" in [f for _, _, f in fases])


def test_whatsapp_entra_na_lista_ate_conectar(tmp_path, monkeypatch):
    from executor.ferramentas import navegador
    monkeypatch.setattr(navegador, "PASTA", tmp_path)
    monkeypatch.setattr(navegador, "MARCA_WHATSAPP", tmp_path / "whatsapp_conectado")
    p = logins._whatsapp_pendente({"navegador": {"ligado": True}})
    assert p and logins.jeito_facil(p[0]) == "Mostrar o QR do WhatsApp"
    assert logins._whatsapp_pendente({}) == []
    navegador._marcar_whatsapp("pronto")              # o Atlas viu as conversas
    assert logins.whatsapp_conectado()
    assert logins._whatsapp_pendente({"navegador": {"ligado": True}}) == []
    navegador._marcar_whatsapp("qr")                  # a pessoa saiu: volta a pedir login
    assert not logins.whatsapp_conectado()


def test_entrar_whatsapp_espera_ver_as_conversas(monkeypatch):
    abertos, vezes = [], iter([False, False, True])
    monkeypatch.setattr(logins.time if hasattr(logins, "time") else __import__("time"), "sleep",
                        lambda s: None)
    monkeypatch.setattr(logins, "_pronto_agora", lambda: next(vezes))
    monkeypatch.setattr(logins, "_fechar_janelas", lambda c="": None)
    r = logins._entrar_whatsapp(abertos.append, tempo=60)
    assert r.ok and abertos == ["https://web.whatsapp.com"]


def test_recarregar_religa_sem_desligar_no_app(tmp_path, monkeypatch):
    from plugins import carregador as m
    prefs = {"notas": {"ligado": True}}
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(m, "_prefs", lambda: prefs)
    car = m.Carregador(registro=None, pasta_plugins=tmp_path / "plugins",
                       pasta_dados=tmp_path / "dados", pastas_oficiais=[EXEMPLOS])
    ligou = []
    monkeypatch.setattr(car, "ligar", lambda n, **k: ligou.append(n) or logins.Resultado(True, "ok"))
    car.descobrir()
    car.plugins["notas"].estado = m.LIGADO
    monkeypatch.setattr(car, "_desligar", lambda info: setattr(info, "estado", m.DESLIGADO))
    prefs["notas"]["recarregar"] = 1.0
    car.sincronizar()                       # primeira vez: só lembra (já é o login de agora)
    assert "notas" not in ligou
    ligou.clear()
    prefs["notas"]["recarregar"] = 2.0
    assert "notas" in car.sincronizar() and "notas" in ligou
    assert prefs["notas"]["ligado"] is True
