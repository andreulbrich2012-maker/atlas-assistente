"""Falhas simples do caminho principal que atrapalhavam muito (revisão para o código aberto).

Nada aqui toca o ~/.atlas de verdade, o microfone, a voz ou a rede: tudo é trocado por falsos.
Rodar (leve):  QT_QPA_PLATFORM=offscreen nice -n 19 .venv/bin/python -m pytest tests/test_falhas_simples.py -q -x
"""
import json
import subprocess
import threading
import time

import pytest

from config import ajustes


@pytest.fixture
def dados(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    return tmp_path


def _perfil(pasta, nome):
    (pasta / "preferencias.json").write_text(json.dumps({"perfil": {"nome": nome}}), encoding="utf-8")


# ---------- o nome vem do perfil, não fica um nome fixo ----------
def test_nome_do_perfil(dados):
    assert ajustes.nome_usuario() == "" and ajustes.vocativo() == ""      # sem perfil
    _perfil(dados, "Maria")
    assert ajustes.nome_usuario() == "Maria"
    assert "Bom dia" + ajustes.vocativo() + "!" == "Bom dia, Maria!"
    (dados / "preferencias.json").write_text("{quebrado", encoding="utf-8")
    assert ajustes.vocativo() == ""                                       # arquivo ruim: sem nome


def test_prompt_usa_o_nome_da_pessoa(dados):
    from cerebro.ferramentas_haiku import com_nome_do_usuario
    assert com_nome_do_usuario("o PC do usuário.") == "o PC do usuário."      # sem perfil
    _perfil(dados, "Maria")
    novo = com_nome_do_usuario("o PC do usuário.")
    assert novo.startswith("o PC do usuário.") and "se chama Maria" in novo


def test_protocolo_do_celular_sem_nome_fixo(dados):
    from celular import protocolos
    _perfil(dados, "Bia")
    assert protocolos._vocativo() == ", Bia"
    (dados / "preferencias.json").unlink()
    assert "Boa noite{nome}. Dorme bem.".format(nome=protocolos._vocativo()) == "Boa noite. Dorme bem."


def test_vou_dormir_fala_o_nome_do_perfil(dados, monkeypatch):
    from hud.chegada import ferramentas as f
    _perfil(dados, "Bia")

    class C:
        fora_de_casa = False

        def dormir_tela(self):
            self.fora_de_casa = True
    monkeypatch.setattr("hud.chegada.controle.controle", lambda: C())
    monkeypatch.setattr(f, "pausar_midia", lambda: None)
    monkeypatch.setitem(f.AJUSTES, "pausar_tv_ao_dormir", False)
    res = f.vou_dormir()
    assert "Boa noite, Bia." in res.mensagem


# ---------- núcleo: sem notify-send e sem voz, o Atlas não fica preso ----------
def _sem_notify(monkeypatch):
    from nucleo import principal

    def falta(*a, **k):
        raise FileNotFoundError("notify-send")
    monkeypatch.setattr(principal.plat_sistema, "notificar", falta)
    return principal


class _VozQuebrada:
    def falar(self, *a, **k):
        raise ConnectionError("sem internet")


def test_notificar_sem_notify_send_nao_levanta(monkeypatch):
    principal = _sem_notify(monkeypatch)
    principal._notificar("oi")                         # não levanta


def test_erro_na_conversa_sem_voz_e_sem_notify_send(monkeypatch):
    """Antes: o FileNotFoundError do notify-send saía do tratamento de erro e o Atlas ficava
    no estado "erro" para sempre ("Ei, Atlas" não acordava mais)."""
    principal = _sem_notify(monkeypatch)
    a = object.__new__(principal.Atlas)
    a.voz = _VozQuebrada()
    a._avisar_erro(RuntimeError("x"))                  # não levanta


def test_bom_dia_sem_voz_volta_a_dormir(monkeypatch):
    """Antes: sem internet, o bom dia simples também falhava e o Atlas ficava em "pensando"."""
    principal = _sem_notify(monkeypatch)
    a = object.__new__(principal.Atlas)
    a.trava_aviso, a.trava_conversa = threading.Lock(), threading.Lock()
    a.voz = _VozQuebrada()
    estados = []
    a.mudar = estados.append
    a.dormir = lambda: estados.append("dormindo")
    a.ouvir = lambda **k: estados.append("ouvindo")

    def sem_dados():
        raise ConnectionError("sem internet")
    monkeypatch.setattr(principal.manha, "dados_do_dia", sem_dados)
    a.bom_dia()
    assert estados == ["pensando", "dormindo"]


# ---------- tecla Home: fora do GNOME e com erro num comando ----------
def test_atalho_fora_do_gnome_nao_derruba(monkeypatch):
    from ouvido import atalho
    from plataforma.linux import atalhos as gnome
    monkeypatch.setattr(gnome, "_gs", lambda *a: "")       # sem o esquema: saída vazia
    atalho.instalar_atalhos()                               # antes: SyntaxError e o Atlas não ligava

    def travou(*a):
        raise subprocess.TimeoutExpired("gsettings", 5)
    monkeypatch.setattr(gnome, "_gs", travou)
    atalho.instalar_atalhos()


def test_servidor_do_atalho_sobrevive_a_um_erro(tmp_path, monkeypatch):
    from ouvido import atalho
    monkeypatch.setattr(ajustes, "SOQUETE", tmp_path / "a.sock")
    recebidos = []

    def ao_receber(cmd):
        if cmd == "quebra":
            raise RuntimeError("bug num comando")
        recebidos.append(cmd)
    srv = atalho.ServidorAtalho(ao_receber)
    try:
        assert atalho.enviar("quebra") and atalho.enviar("acordar")
        for _ in range(50):
            if recebidos:
                break
            time.sleep(0.05)
        assert recebidos == ["acordar"]                     # a tecla Home continua valendo
    finally:
        srv.sock.close()


# ---------- autodiagnóstico em outro PC (sem a cadeia opcional do PipeWire) ----------
def test_cadeia_configurada(tmp_path):
    from nucleo import diagnostico as d
    assert not d.cadeia_configurada(tmp_path)
    (tmp_path / "filter-chain.conf.d").mkdir()
    (tmp_path / "filter-chain.conf.d" / "50-x.conf").write_text("node.name = \"mic_limpo\"")
    assert d.cadeia_configurada(tmp_path)


def test_outro_pc_nao_mexe_no_som_nem_avisa(monkeypatch):
    from nucleo import diagnostico as d
    cmds = []

    def rodar(cmd, tempo=5.0):
        cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "[]" if cmd[0] == "pw-dump" else "", "")
    from plataforma.linux import diagnostico as dl
    monkeypatch.setattr(dl, "rodar", rodar)
    religou = []
    x = d.Diagnostico(pid=1, religar_microfone=lambda: religou.append(1),
                      segundos_sem_som=lambda: 1.0)
    x.esperar = lambda s: None
    x.tem_cadeia = lambda: False
    it = x.microfone()
    assert it.ok and not religou
    assert [c for c in cmds if c[0] != "pw-dump"] == []    # nada de systemctl, wpctl, pw-link
    x.segundos_sem_som = lambda: 20 * 60                    # mudo de verdade: aí reabre
    x.microfone()
    assert religou == [1]
