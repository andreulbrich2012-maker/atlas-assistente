"""Plugin Widgets da ilha (plugins/exemplos/widgets_ilha): ilha e Open-Meteo de mentira."""
from datetime import datetime

import pytest

from _ajuda_plugins_ij import desligar, ligar

AGORA = datetime(2026, 12, 6, 14, 32, 10)


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("widgets_ilha", tmp_path, monkeypatch)
    a.m._parar.set()                                           # o teste chama linha() na mão
    a.m._acordar.set()
    a.m._thread.join(5)
    a.na_ilha, a.urls = [], []
    a.mostrar_original = a.m.mostrar_na_ilha
    monkeypatch.setattr(a.m, "mostrar_na_ilha", lambda p, s="": a.na_ilha.append((p, s)))
    monkeypatch.setattr(a.m, "agora", lambda: AGORA)

    def baixar(url, tempo=8.0):
        a.urls.append(url)
        if "geocoding" in url:
            return {"results": [{"latitude": -23.55, "longitude": -46.63}]}
        return {"current": {"temperature_2m": 27.6, "weather_code": 1}}
    monkeypatch.setattr(a.m, "baixar", baixar)
    a.m._clima.update(quando=0.0, texto="", cidade="")
    yield a
    desligar(a)


def test_manifesto(amb):
    assert amb.info.permissoes == ["internet"]
    assert {"mostrar_widget", "criar_contagem", "quanto_falta_contagem", "parar_contagem"} <= set(amb.ferramentas)


def test_linha_padrao_relogio_e_clima(amb):
    assert amb.m.linha() == ("14:32  ·  28° ⛅", "")
    amb.m.linha()
    assert len(amb.urls) == 2                                  # cache de 30 min


def test_sem_internet_so_some_a_temperatura(amb, monkeypatch):
    def caiu(*a, **k):
        raise amb.m.SemInternet("x")
    monkeypatch.setattr(amb.m, "baixar", caiu)
    assert amb.m.linha() == ("14:32", "")


def test_contagem(amb):
    r = amb.rodar("criar_contagem", nome="férias", data="2026-12-20")
    assert r.ok and r.mensagem.startswith("Faltam 14 dias para férias")
    assert amb.m.linha()[1] == "faltam 14 dias: férias"
    assert amb.rodar("quanto_falta_contagem").mensagem == "Faltam 14 dias: férias."
    assert not amb.rodar("criar_contagem", nome="x", data="2026-01-01").ok
    assert not amb.rodar("criar_contagem", nome="x", data="amanhã").ok
    assert amb.rodar("parar_contagem").ok and amb.m.linha()[1] == ""
    assert not amb.rodar("quanto_falta_contagem").ok


def test_hoje_e_amanha(amb):
    amb.rodar("criar_contagem", nome="aniversário", data="2026-12-07")
    assert amb.m.linha()[1] == "amanhã: aniversário"
    amb.rodar("criar_contagem", nome="festa", data="2026-12-06")
    assert "é hoje" in amb.m.linha()[1]


def test_ligar_e_desligar_widgets(amb):
    amb.rodar("mostrar_widget", widget="clima", ligar=False)
    amb.rodar("mostrar_widget", widget="data", ligar=True)
    assert amb.m.linha() == ("14:32  ·  dom, 6 dez", "")
    amb.rodar("mostrar_widget", widget="relogio", ligar=False)
    amb.rodar("mostrar_widget", widget="data", ligar=False)
    amb.rodar("criar_contagem", nome="prova", data="2026-12-10")
    assert amb.m.linha() == ("faltam 4 dias: prova", "")       # só a contagem: sobe para cima


def test_desligar_limpa_a_ilha(amb):
    desligar(amb)
    assert amb.na_ilha[-1] == ("", "")


def test_ilha_de_verdade_recebe_a_linha(amb, monkeypatch):
    import hud.ilha.janela as janela
    recebidos = []

    class IlhaFalsa:
        def widget(self, p, s=""):
            recebidos.append((p, s))
    monkeypatch.setattr(janela, "_ilha", IlhaFalsa())
    amb.mostrar_original("12:00", "x")
    assert recebidos == [("12:00", "x")]
    monkeypatch.setattr(janela, "_ilha", None)
    amb.mostrar_original("12:01")                              # sem ilha: não quebra


def test_prioridade_da_linha_na_ilha(tmp_path, monkeypatch):
    """A linha do widget só aparece quando a ilha está quieta e não ganha da música/ação/conversa."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    from config import ajustes
    from tempo import banco
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    banco.definir_pasta(tmp_path)
    from hud.ilha.janela import Ilha
    ilha = Ilha(musica=False, tela_cheia=False, ler_temperatura=lambda: 30.0)
    try:
        laco = QEventLoop()
        ilha.widget("14:32  ·  28° ⛅", "faltam 14 dias: férias")
        QTimer.singleShot(50, laco.quit)
        laco.exec()
        assert ilha.conteudo()[:2] == ("14:32  ·  28° ⛅", "faltam 14 dias: férias")
        ilha._ao_acao("Pausei")                                # ação recente vence
        assert ilha.conteudo()[0] == "Pausei"
        ilha._acao = ("Pausei", 0.0)                           # ficou velha: o widget volta
        assert ilha.conteudo()[0].startswith("14:32")
        ilha._ao_musica({"status": "Playing", "player": "x", "artista": "Banda", "titulo": "Som"})
        assert ilha.conteudo()[0] == "♪  Som"
        ilha._ao_musica(None)
        ilha._ao_widget("", "")
        assert ilha.conteudo()[0] == "Pausei"                  # sem widget: como era antes
    finally:
        ilha.fechar()
        banco.definir_pasta(tmp_path)
