"""Plugin Muse: manifesto, login pelo site e sem login não digita nada."""
from tests._plugin_d import ligar, manifesto
from plugins import configuracoes as cfg


class NavFalso:
    class ErroNavegador(Exception):
        pass

    def __init__(self, url):
        self.url, self.digitado = url, []

    def garantir(self):
        pass

    def api(self, metodo, caminho, corpo=None):
        return {"tabs": []}

    def ir(self, url):
        pass

    def url_atual(self):
        return self.url

    def snapshot(self):
        return {"snapshot": ""}

    def avaliar(self, js):
        return "Entrar com o Facebook"

    def agir(self, acao):
        self.digitado.append(acao)


def test_manifesto_e_login_pelo_site(tmp_path, monkeypatch):
    info = manifesto("muse")
    campo = info.configuracoes[0]
    assert campo["tipo"] == "login" and campo["site"] == "https://muse.ai"
    assert not campo["token"]
    amb = ligar("muse", tmp_path, monkeypatch)
    assert set(amb.ferramentas) == {"falar_com_muse"}
    nv = NavFalso("https://www.facebook.com/login")
    monkeypatch.setattr(amb.m.d, "_nav", lambda: nv)
    r = amb.rodar("falar_com_muse", mensagem="oi")
    assert not r.ok and "nunca vejo a senha" in r.mensagem
    assert nv.digitado == []
    amb.desligar()


def test_site_precisa_ser_https():
    import pytest
    with pytest.raises(cfg.ErroConfig):
        cfg.ler_schema([{"chave": "conta", "tipo": "login", "site": "http://x"}])
