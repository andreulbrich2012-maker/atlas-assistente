"""Plugin Sons do Atlas (plugins/exemplos/sons_atlas): troca os sons de voz/sons.py sem tocar nada."""
import types

import numpy as np
import pytest

from _ajuda_plugins_ij import desligar, ligar


@pytest.fixture
def amb(tmp_path, monkeypatch):
    sons = types.SimpleNamespace(ACORDEI=np.ones(10, np.int16), DORMI=np.ones(11, np.int16),
                                 FEITO=np.ones(12, np.int16), tocados=[])
    sons.tocar = sons.tocados.append
    import sys
    falso = types.ModuleType("voz.sons")
    falso.__dict__.update(sons.__dict__)
    monkeypatch.setitem(sys.modules, "voz.sons", falso)
    import voz
    monkeypatch.setattr(voz, "sons", falso, raising=False)
    a = ligar("sons_atlas", tmp_path, monkeypatch)
    a.sons = falso
    a.originais = (sons.ACORDEI, sons.DORMI, sons.FEITO)
    yield a
    desligar(a)


def test_manifesto(amb):
    assert amb.info.permissoes == ["arquivos"]
    assert {"mudar_sons", "tocar_som_atlas"} <= set(amb.ferramentas)


def test_pacotes_sao_curtos_e_diferentes(amb):
    vistos = set()
    for nome in amb.m.NOMES:
        if nome == "padrao":
            continue
        p = amb.m.pacote(nome)
        for q in amb.m.QUAIS:
            s = p[q]
            assert s.dtype == np.int16 and len(s) / amb.m.TAXA < 1.0
        vistos.add(p["acordar"].tobytes())
    assert len(vistos) == len(amb.m.NOMES) - 1


def test_mudar_e_desligar_volta_os_de_fabrica(amb):
    r = amb.rodar("mudar_sons", pacote="bolhas")
    assert r.ok and "bolhas" in r.mensagem
    assert len(amb.sons.ACORDEI) > 100 and amb.sons.tocados == [amb.sons.ACORDEI]
    amb.rodar("mudar_sons", pacote="silencioso")
    assert not amb.sons.ACORDEI.any() and len(amb.sons.tocados) == 1      # silencioso não toca
    desligar(amb)
    assert (amb.sons.ACORDEI, amb.sons.DORMI, amb.sons.FEITO) == amb.originais


def test_padrao_e_os_de_fabrica(amb):
    amb.rodar("mudar_sons", pacote="robo")
    amb.rodar("mudar_sons", pacote="padrao")
    assert amb.sons.ACORDEI is amb.originais[0]


def test_tocar_um_som(amb):
    assert amb.rodar("tocar_som_atlas", qual="dormir").ok
    assert amb.sons.tocados[-1] is amb.sons.DORMI


def test_som_proprio_convertido_uma_vez(amb, tmp_path, monkeypatch):
    arq = tmp_path / "meu.mp3"
    arq.write_bytes(b"mp3")
    convertidos = []

    def converter(origem):
        convertidos.append(origem)
        return np.full(2400, 1000, np.int16)
    monkeypatch.setattr(amb.m, "converter", converter)
    assert amb.car.salvar_config("sons_atlas", {"arquivo_acordar": str(arq)}).ok
    assert len(amb.sons.ACORDEI) == 2400 and amb.sons.ACORDEI[-1] == 0       # fade no fim
    amb.rodar("mudar_sons", pacote="sino")
    assert len(amb.sons.ACORDEI) == 2400 and len(convertidos) == 1          # guardado em .npy
    assert len(amb.sons.DORMI) > 2400                                      # o resto vem do pacote


def test_converter_com_ffmpeg_travado_nao_quebra(amb, tmp_path, monkeypatch):
    import subprocess

    def travou(cmd, **k):
        raise subprocess.TimeoutExpired(cmd, 60)
    monkeypatch.setattr(amb.m.shutil, "which", lambda nome: "/usr/bin/" + nome)
    monkeypatch.setattr(amb.m.subprocess, "run", travou)
    assert amb.m.converter(tmp_path / "som.mp3") is None
