"""Plugin Acessibilidade: gsettings de mentira; desligar volta tudo como era."""
import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    chaves = {
        ("org.gnome.desktop.interface", "text-scaling-factor"): "1.0",
        ("org.gnome.desktop.interface", "cursor-size"): "24",
        ("org.gnome.desktop.a11y.interface", "high-contrast"): "false",
        ("org.gnome.desktop.a11y.applications", "screen-magnifier-enabled"): "false",
        ("org.gnome.desktop.a11y.magnifier", "mag-factor"): "2.0",
        ("org.gnome.desktop.a11y.applications", "screen-reader-enabled"): "false",
        ("org.gnome.desktop.a11y.keyboard", "stickykeys-enable"): "false",
    }
    original = dict(chaves)
    comandos = []

    def gsettings(*args):
        comandos.append(args)
        acao, schema, chave = args[0], args[1], args[2]
        if (schema, chave) not in chaves:
            return False, "No such key"
        if acao == "get":
            return True, chaves[(schema, chave)]
        chaves[(schema, chave)] = args[3]
        return True, ""

    a = ligar("acessibilidade", tmp_path, monkeypatch,
              antes=lambda m: monkeypatch.setattr(m, "gsettings", gsettings))
    a.chaves, a.original, a.comandos = chaves, original, comandos
    yield a
    a.desligar()


def k(amb, schema, chave):
    return amb.chaves[("org.gnome.desktop." + schema, chave)]


def test_manifesto(amb):
    manifesto("acessibilidade")
    assert set(amb.ferramentas) == {"tamanho_na_tela", "acessibilidade", "acessibilidade_normal",
                                    "modo_so_voz"}


def test_letras_e_cursor(amb):
    assert amb.rodar("tamanho_na_tela", o_que="letras", acao="maior").mensagem == "Pronto, letras em 125%."
    amb.rodar("tamanho_na_tela", o_que="letras", acao="maior")
    assert k(amb, "interface", "text-scaling-factor") == "1.5"
    assert "normal" in amb.rodar("tamanho_na_tela", o_que="letras", acao="normal").mensagem
    assert "já estão" in amb.rodar("tamanho_na_tela", o_que="letras", acao="menor").mensagem
    amb.rodar("tamanho_na_tela", o_que="cursor", acao="maior")
    assert k(amb, "interface", "cursor-size") == "32"


def test_lupa_contraste_e_voltar_ao_normal(amb):
    r = amb.rodar("acessibilidade", recurso="lupa", ligar=True, zoom=3)
    assert r.ok and r.mensagem.startswith("Liguei a lupa.")
    assert k(amb, "a11y.applications", "screen-magnifier-enabled") == "true"
    assert k(amb, "a11y.magnifier", "mag-factor") == "3.0"
    amb.rodar("acessibilidade", recurso="contraste", ligar=True)
    amb.rodar("tamanho_na_tela", o_que="letras", acao="maior")
    assert amb.rodar("acessibilidade_normal").mensagem == "Pronto, voltei tudo como era."
    assert amb.chaves == amb.original
    assert amb.rodar("acessibilidade_normal").mensagem == "Já está tudo como era."


def test_desligar_o_plugin_volta_tudo(amb):
    amb.rodar("acessibilidade", recurso="leitor", ligar=True)
    amb.rodar("acessibilidade", recurso="aderencia", ligar=True)
    assert k(amb, "a11y.applications", "screen-reader-enabled") == "true"
    amb.desligar()
    assert amb.chaves == amb.original


def test_sem_gnome(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "gsettings", lambda *a: (False, ""))
    r = amb.rodar("tamanho_na_tela", o_que="letras", acao="maior")
    assert not r.ok and "GNOME" in r.mensagem


def test_modo_so_voz(amb):
    assert amb.car.filtrar("prompt", "base") == "base"
    amb.rodar("modo_so_voz", ligar=True)
    assert "modo só voz" in amb.car.filtrar("prompt", "base")
    amb.rodar("modo_so_voz", ligar=False)
    assert amb.car.filtrar("prompt", "base") == "base"
    amb.configurar(so_voz=True)
    assert "modo só voz" in amb.car.filtrar("prompt", "base")
