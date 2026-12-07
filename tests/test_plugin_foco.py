"""Plugin Foco: relógio de mentira (passo() à mão), gsettings e janelas falsos."""
import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = {"t": 1000.0, "dnd": "true", "janela": "Documento - LibreOffice", "dia": "2026-12-06"}

    def gs(*args):
        if args[0] == "get":
            return s["dnd"]
        s["dnd"] = args[-1]
        return ""

    def antes(m):
        monkeypatch.setattr(m, "relogio", lambda: s["t"])
        monkeypatch.setattr(m, "gsettings", gs)
        monkeypatch.setattr(m, "janela_em_foco", lambda: s["janela"])
        monkeypatch.setattr(m, "iniciar_relogio", lambda: None)
        monkeypatch.setattr(m, "hoje", lambda: s["dia"])
        m._e.clear()

    a = ligar("foco", tmp_path, monkeypatch, antes=antes)
    a.s = s

    def andar(seg):
        fim = s["t"] + seg
        while s["t"] < fim:
            s["t"] = min(fim, s["t"] + 5)
            a.m.passo(s["t"])
    a.andar = andar
    yield a
    a.desligar()


def test_manifesto(amb):
    info = manifesto("foco")
    assert set(info.permissoes) == {"tela", "controlar_pc"}
    assert set(amb.ferramentas) == {"comecar_foco", "como_esta_o_foco", "parar_foco",
                                    "tempo_focado"}


def test_pomodoro_completo_com_avisos_e_nao_perturbe(amb):
    r = amb.rodar("comecar_foco", ciclos=2, assunto="matemática")
    assert r.mensagem == ("Foco ligado em matemática: 25 minutos, 2 rodadas com 5 de pausa. "
                          "Notificações escondidas.")
    assert amb.s["dnd"] == "false"
    assert not amb.rodar("comecar_foco").ok
    amb.andar(10 * 60)
    assert amb.rodar("como_esta_o_foco").mensagem == "Faltam 15 minutos de foco, rodada 1 de 2."
    amb.andar(15 * 60)
    assert amb.voz[-1].startswith("Pomodoro 1 feito! 5 minutos de pausa")
    assert amb.s["dnd"] == "true"                          # na pausa as notificações voltam
    amb.andar(5 * 60)
    assert amb.voz[-1] == "Pausa acabou. Rodada 2 de 2: bora focar!"
    assert amb.s["dnd"] == "false"
    amb.andar(25 * 60)
    assert amb.voz[-1].startswith("Foco terminado: 50 minutos")
    assert amb.s["dnd"] == "true" and not amb.m._e["ativo"]
    assert amb.rodar("tempo_focado").mensagem == ("Hoje: 50 minutos de foco. Nos últimos 7 "
                                                  "dias: 50 minutos.")


def test_aviso_de_distracao_uma_vez_a_cada_dois_minutos(amb):
    amb.rodar("comecar_foco", minutos=30, ciclos=1)
    amb.s["janela"] = "Vídeo legal - YouTube — Google Chrome"
    amb.andar(60)
    assert amb.voz == ["Ei, foco! YouTube fica para a pausa. Faltam 30 minutos."]
    amb.andar(60)
    assert len(amb.voz) == 1
    amb.andar(70)
    assert len(amb.voz) == 2
    amb.configurar(vigiar_sites=False)
    amb.andar(300)
    assert len(amb.voz) == 2


def test_parar_conta_os_minutos_e_volta_notificacoes(amb):
    amb.s["dnd"] = "false"                                  # já estava escondido antes
    amb.rodar("comecar_foco")
    amb.andar(12 * 60)
    assert amb.rodar("parar_foco").ok
    assert amb.s["dnd"] == "false"                          # volta como ESTAVA
    assert "Hoje: 12 minutos" in amb.rodar("tempo_focado").mensagem
    assert "Não tinha foco" in amb.rodar("parar_foco").mensagem


def test_sem_nao_perturbe_nas_configuracoes(amb):
    amb.configurar(nao_perturbe=False)
    r = amb.rodar("comecar_foco")
    assert amb.s["dnd"] == "true"
    assert "Notificações escondidas" not in r.mensagem     # não promete o que não fez


def test_x_com_nao_casa_com_qualquer_letra_x(amb):
    amb.rodar("comecar_foco", minutos=30, ciclos=1)
    amb.s["janela"] = "Relatório - Mozilla Firefox Linux"
    amb.andar(60)
    assert amb.voz == []
    amb.s["janela"] = "Página inicial / X — Google Chrome"
    amb.andar(30)
    assert amb.voz == ["Ei, foco! X.com fica para a pausa. Faltam 29 minutos."]


def test_desligar_plugin_devolve_notificacoes(amb):
    amb.rodar("comecar_foco")
    amb.desligar()
    assert amb.s["dnd"] == "true"
