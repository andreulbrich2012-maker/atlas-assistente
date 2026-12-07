"""Plugin Tema do PC (plugins/exemplos/tema_pc): gsettings de mentira (nunca muda o PC de verdade)."""
import pytest

from _ajuda_plugins_ij import GSettingsFalso, desligar, ligar

I = "org.gnome.desktop.interface"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("tema_pc", tmp_path, monkeypatch)
    a.gs = GSettingsFalso({(I, "color-scheme"): "default", (I, "accent-color"): "blue",
                           (I, "gtk-theme"): "Yaru"})
    monkeypatch.setattr(a.m, "gsettings", a.gs)
    monkeypatch.setattr(a.m.sys, "platform", "linux")
    yield a
    desligar(a)


def test_manifesto(amb):
    assert amb.info.permissoes == ["controlar_pc"]
    assert {"mudar_tema_pc", "voltar_tema_pc"} <= set(amb.ferramentas)


def test_gotinha_e_voltar_ao_de_antes(amb):
    r = amb.rodar("mudar_tema_pc", paleta="gotinha")
    assert r.ok and "gotinha" in r.mensagem
    assert amb.gs.v[(I, "color-scheme")] == "prefer-dark" and amb.gs.v[(I, "accent-color")] == "pink"
    assert amb.gs.v[(I, "gtk-theme")] == "Adwaita-dark"
    amb.rodar("mudar_tema_pc", paleta="ceu")                   # trocar de novo não perde o de antes
    assert amb.gs.v[(I, "color-scheme")] == "default" and amb.gs.v[(I, "accent-color")] == "blue"
    r = amb.rodar("voltar_tema_pc")
    assert r.ok and amb.gs.v == {(I, "color-scheme"): "default", (I, "accent-color"): "blue",
                                 (I, "gtk-theme"): "Yaru"}
    assert not amb.rodar("voltar_tema_pc").ok                  # nada mais para voltar


def test_paleta_preferida(amb):
    amb.car.salvar_config("tema_pc", {"paleta": "estudo"})
    amb.rodar("mudar_tema_pc")
    assert amb.gs.v[(I, "accent-color")] == "red"


def test_gnome_antigo_sem_cor_de_destaque(amb):
    del amb.gs.v[(I, "accent-color")]
    r = amb.rodar("mudar_tema_pc", paleta="noite")
    assert r.ok and "GNOME 47" in r.mensagem and (I, "accent-color") not in amb.gs.v


def test_fora_do_gnome(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "gsettings", lambda *a: (False, ""))
    r = amb.rodar("mudar_tema_pc", paleta="gotinha")
    assert not r.ok and "GNOME" in r.mensagem
    monkeypatch.setattr(amb.m.sys, "platform", "freebsd")         # Windows e Mac valem; outros não
    assert "Linux" in amb.rodar("mudar_tema_pc").mensagem


def test_desligar_volta_o_tema(amb):
    amb.rodar("mudar_tema_pc", paleta="sol")
    desligar(amb)
    assert amb.gs.v[(I, "accent-color")] == "blue" and amb.gs.v[(I, "gtk-theme")] == "Yaru"
