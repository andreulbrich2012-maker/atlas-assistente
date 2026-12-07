"""Versão nova do Atlas: procurar no GitHub, conferir o .deb, instalar e reiniciar."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from config import ajustes, atualizacao as at

RAIZ = Path(__file__).resolve().parent.parent
DEB = f"https://github.com/{at.REPO}/releases/download/v0.2.0/atlas-assistente_0.2.0_all.deb"


@pytest.fixture
def instalado(tmp_path, monkeypatch):
    """Um Atlas instalado pelo .deb na versão 0.1.1, com dados numa pasta de teste."""
    raiz = tmp_path / "app"
    raiz.mkdir()
    (raiz / "VERSAO").write_text("0.1.1\n")
    monkeypatch.setattr(ajustes, "RAIZ", raiz)
    monkeypatch.setattr(ajustes, "DADOS", tmp_path / "dados")
    monkeypatch.setattr(at, "_cache", lambda: tmp_path / "cache")
    monkeypatch.setattr(at.shutil, "which", lambda nome: f"/usr/bin/{nome}")
    return tmp_path


def _github(tag="v0.2.0"):
    return lambda url: tag


def test_acha_versao_nova_e_guarda(instalado):
    nova = at.checar(buscar=_github())
    assert nova == {"versao": "0.2.0", "deb": DEB}
    assert at.nova_disponivel()["versao"] == "0.2.0"
    assert at.pode_atualizar()


def test_mesma_versao_ou_mais_velha_nao_e_nova(instalado):
    assert at.checar(buscar=_github("v0.1.1")) is None
    assert at.checar(buscar=_github("v0.1.0")) is None
    assert at.nova_disponivel() is None
    assert at.tupla("0.1.10") > at.tupla("0.1.9")          # compara número, não texto


def test_sem_internet_nao_quebra(instalado):
    def falha(url):
        raise OSError("sem rede")
    assert at.checar(buscar=falha) is None


def test_codigo_do_git_nao_se_atualiza(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "RAIZ", tmp_path)          # sem VERSAO = desenvolvimento
    assert at.versao_atual() is None and not at.pode_atualizar()
    assert at.checar(buscar=_github()) is None


class _Rodar:
    def __init__(self, pacote="atlas-assistente", saida_apt=0):
        self.pacote, self.saida_apt, self.comandos = pacote, saida_apt, []

    def __call__(self, cmd, **kw):
        self.comandos.append(cmd)
        if cmd[0] == "dpkg-deb":
            return subprocess.CompletedProcess(cmd, 0, self.pacote + "\n", "")
        return subprocess.CompletedProcess(cmd, self.saida_apt, "", "")


def _baixa_deb(url, destino):
    destino.write_bytes(b"!<arch>\nresto")


def test_instala_com_a_senha_do_ubuntu(instalado):
    rodar = _Rodar()
    ok, msg = at.instalar({"versao": "0.2.0", "deb": DEB}, rodar=rodar, baixar=_baixa_deb)
    assert ok and "0.2.0" in msg
    assert rodar.comandos[-1][:4] == ["pkexec", "apt-get", "install", "-y"]


def test_nao_instala_de_outro_endereco_nem_outro_pacote(instalado):
    rodar = _Rodar()
    ok, _ = at.instalar({"deb": "https://exemplo.com/virus.deb"}, rodar=rodar, baixar=_baixa_deb)
    assert not ok and rodar.comandos == []
    ok, _ = at.instalar({"deb": DEB}, rodar=_Rodar(pacote="outra-coisa"), baixar=_baixa_deb)
    assert not ok
    ok, _ = at.instalar({"deb": DEB}, rodar=rodar,
                        baixar=lambda u, d: d.write_bytes(b"<html>erro</html>"))
    assert not ok


def test_senha_cancelada(instalado):
    ok, msg = at.instalar({"deb": DEB}, rodar=_Rodar(saida_apt=126), baixar=_baixa_deb)
    assert not ok and "cancelada" in msg


def test_reinicia_por_um_processo_solto(instalado):
    abertos = []
    assert at.reiniciar_atualizado(abrir=lambda cmd, **kw: abertos.append((cmd, kw)))
    assert abertos[0][0] == ["/usr/bin/atlas-assistente", "--atualizar"]
    assert abertos[0][1]["start_new_session"]


def _plugin():
    caminho = RAIZ / "plugins" / "exemplos" / "atualizacoes" / "principal.py"
    spec = importlib.util.spec_from_file_location("atualizacoes_teste", caminho)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["atualizacoes_teste"] = mod
    spec.loader.exec_module(mod)
    return mod


class _AtFalso:
    INTERVALO = 3600

    def __init__(self, nova):
        self.nova = nova

    def checar(self):
        return self.nova


def test_plugin_mostra_na_ilha_uma_vez_por_versao(monkeypatch, tmp_path):
    p = _plugin()
    mostrados, guardado = [], {}
    monkeypatch.setattr(p.plugin, "mostrar", mostrados.append)
    monkeypatch.setattr(p.plugin.config, "ler", lambda *a, **k: dict(guardado))
    monkeypatch.setattr(p.plugin.config, "salvar", lambda **m: guardado.update(m))
    at_falso = _AtFalso({"versao": "0.2.0", "deb": DEB})
    p.procurar_e_mostrar(at_falso)
    p.procurar_e_mostrar(at_falso)
    assert len(mostrados) == 1 and "0.2.0" in mostrados[0]
    p.procurar_e_mostrar(_AtFalso(None))
    assert len(mostrados) == 1
