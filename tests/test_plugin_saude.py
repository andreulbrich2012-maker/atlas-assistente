"""Plugin Saúde e rotina: relógio de mentira (passo() à mão)."""
from datetime import datetime, timedelta

import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = {"agora": datetime(2026, 12, 6, 7, 30), "pc": True}

    def antes(m):
        monkeypatch.setattr(m, "agora", lambda: s["agora"])
        monkeypatch.setattr(m, "usando_pc", lambda: s["pc"])
        m._parar.set()
        m._ultimos.clear()

    a = ligar("saude", tmp_path, monkeypatch, antes=antes)
    a.s = s

    def ir(**kw):
        s["agora"] += timedelta(**kw)
        return a.m.passo(s["agora"])
    a.ir = ir
    yield a
    a.desligar()


def test_manifesto(amb):
    info = manifesto("saude")
    assert info.permissoes == []
    assert set(amb.ferramentas) == {"bebi_agua", "remedios", "tomei_remedio", "anotar_sono",
                                    "como_esta_minha_rotina", "alongamento"}


def test_agua(amb):
    assert amb.rodar("bebi_agua").mensagem == "1 de 8 copos hoje."
    amb.configurar(meta_agua=3)
    assert amb.rodar("bebi_agua", copos=2).mensagem == "3 copos hoje: meta batida!"


def test_remedio_avisa_na_hora_e_cobra_uma_vez(amb):
    amb.configurar(lembrar_agua=0, lembrar_postura=0)
    r = amb.rodar("remedios", acao="adicionar", nome="antialérgico", horarios=["8:00", "20h"])
    assert r.mensagem == "Vou lembrar do antialérgico às 08:00, 20:00."
    assert amb.ir(minutes=29) == []                              # 07:59
    assert amb.ir(minutes=1) == ["Hora do remédio: antialérgico."]
    assert amb.voz[-1] == "Hora do remédio: antialérgico."
    assert amb.ir(minutes=10) == []
    cobranca = amb.ir(minutes=20)                                # 08:30
    assert cobranca and "tomou o antialérgico das 08:00" in cobranca[0]
    assert amb.ir(minutes=30) == []
    amb.s["agora"] = datetime(2026, 12, 6, 19, 59)
    assert amb.rodar("tomei_remedio").mensagem == "Anotado: antialérgico das 20:00."
    assert amb.ir(minutes=5) == []                               # já tomou: não avisa
    assert "Lembro de: antialérgico às 08:00, 20:00." == amb.rodar("remedios", acao="ver").mensagem
    assert amb.rodar("remedios", acao="tirar", nome="alérgico").ok


def test_lembretes_de_agua_e_postura_so_no_horario_e_no_pc(amb):
    amb.s["agora"] = datetime(2026, 12, 6, 9, 0)
    amb.m.passo(amb.s["agora"])                                  # começa a contar
    feitos = amb.ir(minutes=50)
    assert any(f.startswith(("Postura", "Hora de levantar", "Descansa")) for f in feitos)
    feitos = amb.ir(minutes=10)
    assert "Bebe uma água? 0 de 8 copos hoje." in feitos
    assert amb.ilha[-1] == "Bebe uma água? 0 de 8 copos hoje." and not amb.voz   # só na ilha
    amb.s["pc"] = False
    assert amb.ir(minutes=120) == []
    amb.s["pc"], amb.s["agora"] = True, datetime(2026, 12, 6, 23, 0)
    assert amb.ir(minutes=120) == []                             # fora do horário


def test_sono(amb):
    amb.s["agora"] = datetime(2026, 12, 6, 7, 10)
    r = amb.rodar("anotar_sono", acao="noite", dormiu="23:00", acordou="07:00")
    assert r.mensagem == "Você dormiu 8 horas."
    amb.s["agora"] = datetime(2026, 12, 6, 23, 40)
    amb.rodar("anotar_sono", acao="dormi")
    amb.s["agora"] = datetime(2026, 12, 7, 6, 10)
    r = amb.rodar("anotar_sono", acao="acordei")
    assert r.mensagem == "Você dormiu 6 horas e 30 minutos. Pouco: tenta deitar mais cedo hoje."
    assert not amb.rodar("anotar_sono", acao="acordei").ok
    r = amb.rodar("como_esta_minha_rotina")
    assert "sono: média de 7 horas e 15 minutos nas últimas 2 noites" in r.mensagem


def test_alongamento(amb):
    assert amb.rodar("alongamento").mensagem.startswith("Alongamento de 1 minuto:")


def test_hora_so_com_o_numero(amb):
    assert [amb.m._hora(t) for t in ("20", "8h", "7:30", "25", "", None, "abc")] == \
        ["20:00", "08:00", "07:30", None, None, None, None]
