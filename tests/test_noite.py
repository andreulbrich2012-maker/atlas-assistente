"""Testes da rotina da noite (tempo/noite.py, tempo/email_noite.py, escola/media.py).

Sem Chrome, sem rede, sem Claude: juntar, registro, Haiku e SMTP são falsos; pasta temporária.
Rodar:  QT_QPA_PLATFORM=offscreen nice -n 19 .venv/bin/python -m pytest tests/test_noite.py -q
"""
import datetime as dt
import json

import pytest

from config import ajustes
from escola import media, portal, proativo
from executor.contrato import Nivel, Resultado
from tempo import email_noite, horas, manha, noite

FUSO = horas.FUSO
MADRUGADA = dt.datetime(2026, 12, 8, 3, 0, tzinfo=FUSO)

NOTAS = {"media_aprovacao": 6, "trimestres": [{"n": "1"}, {"n": "2"}, {"n": "3"}],
         "materias": [
             {"materia": "Matemática", "trimestres": {"1": "4,0", "2": "5,5"}},
             {"materia": "Português", "trimestres": {"1": "8,0", "2": "9,0"}},
             {"materia": "História", "trimestres": {"1": "2,0", "2": "3,0"}},
             {"materia": "Artes", "trimestres": {"1": "9,0", "2": "8,8", "3": "9,1"},
              "media_anual": "9,0"}]}


@pytest.fixture(autouse=True)
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(ajustes, "EMAIL_USUARIO", "", raising=False)
    monkeypatch.setattr(ajustes, "EMAIL_SENHA_APP", "", raising=False)
    portal.definir_pasta(tmp_path)
    monkeypatch.setattr(manha, "_pasta", None)
    manha.definir_pasta(tmp_path / "manha")
    noite.definir_pasta(tmp_path)
    (tmp_path / "escola").mkdir(exist_ok=True)
    yield tmp_path
    portal.definir_pasta(None)
    noite.definir_pasta(None)


# ---------------- média ----------------
def test_quanto_precisa_para_seis():
    r = {i["materia"]: i for i in media.precisa(NOTAS)}
    assert r["Matemática"]["precisa"] == 8.5 and r["Matemática"]["situacao"] == "perigo"
    assert r["Português"]["precisa"] == 1.0 and r["Português"]["situacao"] == "folga"
    assert r["História"]["situacao"] == "impossivel"
    assert r["Artes"]["situacao"] == "fechado" and not r["Artes"]["abaixo"]


def test_frase_so_fala_o_que_pede_atencao():
    f = media.frase(media.precisa(NOTAS))
    assert "Matemática precisa de 8,5" in f and "História" in f and "Português" not in f


def test_sem_notas_nao_quebra():
    assert media.precisa(None) == [] and media.frase([]) == ""


# ---------------- rotina ----------------
def _dia(escola=()):
    return {"data": "2026-12-08", "preparado_em": MADRUGADA.isoformat(), "alarme": None,
            "agenda": [], "whatsapp": {"estado": "ok", "conversas": [
                {"nome": "Mãe", "quantas": 2, "previa": "compra pão"}]},
            "emails": [], "escola": list(escola), "avisos": []}


class RegistroFalso:
    def __init__(self):
        self.chamadas = []
        self.ferramentas = {"pedir_ao_claude": type("F", (), {"parametros": {
            "type": "object", "properties": {"tarefa": {"type": "string"}}, "required": ["tarefa"]}})()}

    def executar(self, nome, args, confirmado=False):
        self.chamadas.append((nome, args, confirmado))
        return Resultado(True, "comecei")


TRAB = {"id": "t1", "materia": "História", "titulo": "Linha do tempo", "data": "2026-12-12",
        "categoria": "trabalho", "novo": True, "tarefa": "trabalho", "prazo": "sexta"}


def test_rodar_junta_conta_notas_e_comeca_trabalho_novo(pasta):
    (pasta / "escola" / "notas.json").write_text(json.dumps(NOTAS), encoding="utf-8")
    proativo._gravar("estado.json", {"notas_em": "2026-12-08"})   # hoje foi o dia das notas
    reg = RegistroFalso()
    rel = noite.rodar(MADRUGADA, registro=reg, juntar=lambda *a, **k: _dia([TRAB]))
    assert rel and rel["trabalhos"][0]["ok"]
    assert reg.chamadas[0][0] == "pedir_ao_claude" and reg.chamadas[0][2] is True
    assert "Linha do tempo" in reg.chamadas[0][1]["tarefa"]
    assert any(i["materia"] == "Matemática" for i in rel["notas"])
    assert manha.carregar(MADRUGADA) is not None          # o bom dia reaproveita


def test_roda_uma_vez_por_noite_e_nao_repete_trabalho(pasta):
    reg = RegistroFalso()
    noite.rodar(MADRUGADA, registro=reg, juntar=lambda *a, **k: _dia([TRAB]))
    assert noite.rodar(MADRUGADA.replace(hour=4), registro=reg,
                       juntar=lambda *a, **k: _dia([TRAB])) is None
    amanha = MADRUGADA + dt.timedelta(days=1)
    rel = noite.rodar(amanha, registro=reg, juntar=lambda *a, **k: _dia([TRAB]))
    assert rel["trabalhos"] == [] and len(reg.chamadas) == 1


def test_trabalho_comecado_sai_da_oferta(pasta):
    proativo._gravar("oferta.json", [{"id": "t1", "materia": "História", "titulo": "x",
                                      "categoria": "trabalho", "data": "2026-12-12",
                                      "oferecida_em": "2026-12-08"}])
    noite.rodar(MADRUGADA, registro=RegistroFalso(), juntar=lambda *a, **k: _dia([TRAB]))
    assert proativo._ler("oferta.json", []) == []


def test_maximo_de_trabalhos_por_noite(pasta):
    itens = [dict(TRAB, id=f"t{n}", titulo=f"T{n}") for n in range(5)]
    reg = RegistroFalso()
    rel = noite.rodar(MADRUGADA, registro=reg, juntar=lambda *a, **k: _dia(itens))
    assert len(rel["trabalhos"]) == noite.MAX_TRABALHOS == len(reg.chamadas)


def test_depois_das_seis_nao_roda(pasta):
    assert noite.rodar(MADRUGADA.replace(hour=7), juntar=lambda *a, **k: _dia()) is None


def test_contexto_conta_uma_vez_so(pasta):
    (pasta / "escola" / "notas.json").write_text(json.dumps(NOTAS), encoding="utf-8")
    proativo._gravar("estado.json", {"notas_em": "2026-12-08"})   # hoje foi o dia das notas
    noite.rodar(MADRUGADA, registro=RegistroFalso(), juntar=lambda *a, **k: _dia([TRAB]))
    manha_cedo = MADRUGADA.replace(hour=7)
    c = noite.contexto(manha_cedo)
    assert "Relatório da noite" in c and "Mãe" in c and "8,5" in c and "Linha do tempo" in c
    assert noite.contexto(manha_cedo) == ""


def test_relatorio_velho_nao_e_contado(pasta):
    noite.rodar(MADRUGADA, registro=RegistroFalso(), juntar=lambda *a, **k: _dia())
    assert noite.contexto(MADRUGADA + dt.timedelta(days=3)) == ""


# ---------------- email ----------------
def _emails():
    return [{"uid": "1", "de": "Prof. Ana", "endereco": "ana@escola.br", "assunto": "Trabalho",
             "texto": "Oi Bia, você vem na aula de reforço?", "message_id": "<a@x>"},
            {"uid": "2", "de": "Loja", "endereco": "loja@x.com", "assunto": "Promo",
             "texto": "50% off", "message_id": "<b@x>"}]


def test_rascunho_so_para_quem_precisa_de_resposta(pasta):
    vistos = []

    def escrever(conteudo):
        vistos.append(conteudo)
        return "NADA" if "Promo" in conteudo else "Oi professora, vou sim. Bia"
    novos = email_noite.rascunhar(_emails(), escrever=escrever, agora=MADRUGADA)
    assert len(novos) == 1 and novos[0]["para"] == "ana@escola.br"
    assert "<email>" in vistos[0]                           # o email vai marcado como dado
    assert email_noite.rascunhar(_emails(), escrever=escrever, agora=MADRUGADA) == []


def test_enviar_so_com_confirmacao_e_marca_enviado(pasta, monkeypatch):
    monkeypatch.setattr(ajustes, "EMAIL_USUARIO", "humano@x.com", raising=False)
    monkeypatch.setattr(ajustes, "EMAIL_SENHA_APP", "abc", raising=False)
    email_noite.rascunhar(_emails()[:1], escrever=lambda c: "Vou sim. Bia",
                          agora=horas.agora())
    f = next(f for f in email_noite.FERRAMENTAS if f.nome == "enviar_rascunho_email")
    assert f.nivel == Nivel.CONFIRMA
    enviados = []
    r = email_noite.enviar_rascunho_email(1, enviar=enviados.append)
    assert r.ok and enviados[0]["To"] == "ana@escola.br"
    assert enviados[0]["Subject"] == "Re: Trabalho" and enviados[0]["In-Reply-To"] == "<a@x>"
    assert email_noite.pendentes() == []


def test_email_desligado_sem_env(pasta):
    assert not email_noite.ligado() and email_noite.ler_para_responder() is None
    assert noite._emails(MADRUGADA) == {"ligado": False, "rascunhos": 0}


# ---------------- férias, notas semanais e configuração por voz ----------------
from escola import ferias  # noqa: E402

TRI = [{"n": "1", "inicio": "2026-02-18", "fim": "2026-05-24"},
       {"n": "2", "inicio": "2026-05-25", "fim": "2026-09-20"},
       {"n": "3", "inicio": "2026-09-21", "fim": "2026-12-17"}]


def _notas_com_datas(pasta):
    (pasta / "escola" / "notas.json").write_text(json.dumps(dict(NOTAS, trimestres=TRI)), encoding="utf-8")


def test_ferias_automaticas_pelos_trimestres(pasta):
    _notas_com_datas(pasta)
    assert not ferias.em_ferias(dt.date(2026, 12, 8))
    assert ferias.em_ferias(dt.date(2026, 12, 20)) and ferias.em_ferias(dt.date(2027, 1, 10))


def test_ferias_por_voz_e_volta_sozinha(pasta):
    _notas_com_datas(pasta)
    assert noite.marcar_ferias("ferias", "2026-12-10").ok
    assert ferias.em_ferias(dt.date(2026, 12, 9))
    assert not ferias.em_ferias(dt.date(2026, 12, 11))      # passou o "até": automático
    noite.marcar_ferias("aulas")
    assert not ferias.em_ferias(dt.date(2027, 1, 10))
    assert not noite.marcar_ferias("talvez").ok


def test_em_ferias_a_noite_nao_olha_a_escola(pasta):
    noite.marcar_ferias("ferias")
    pedidos = []

    def juntar(*a, **k):
        pedidos.append(k)
        return _dia([TRAB])
    reg = RegistroFalso()
    rel = noite.rodar(MADRUGADA, registro=reg, juntar=juntar)
    assert pedidos[0]["escola"] is False and rel["ferias"] and reg.chamadas == []
    assert "férias" in noite.texto(rel)


def test_notas_uma_vez_por_semana_em_dia_de_aula(pasta):
    _notas_com_datas(pasta)
    seg = dt.date(2026, 12, 7)
    assert ferias.vez_das_notas(seg)
    proativo._gravar("estado.json", {"notas_em": str(seg)})
    assert not ferias.vez_das_notas(seg + dt.timedelta(days=1))          # mesma semana
    assert not ferias.vez_das_notas(dt.date(2026, 12, 13))               # domingo
    (pasta / "escola" / "agenda.json").write_text(json.dumps(
        {"itens": [{"data": "2026-12-14", "codigo": "F"}]}), encoding="utf-8")
    assert not ferias.vez_das_notas(dt.date(2026, 12, 14))               # feriado
    assert ferias.vez_das_notas(dt.date(2026, 12, 15))                   # próximo dia de aula


def test_verificacao_le_notas_so_na_vez_delas(pasta):
    _notas_com_datas(pasta)
    pedidos = []

    def ler(**k):
        pedidos.append(k["notas"])
        return {"agenda": {"itens": []}}
    seg = dt.datetime(2026, 12, 7, 7, tzinfo=FUSO)
    proativo.verificacao_diaria(agora=seg, ler=ler)
    proativo.verificacao_diaria(agora=seg + dt.timedelta(days=1), ler=ler)
    assert pedidos == [True, False]
    r = proativo.verificacao_diaria(agora=dt.datetime(2026, 12, 21, 7, tzinfo=FUSO), ler=ler)
    assert r.get("ferias") and len(pedidos) == 2                         # férias: nem abre


def test_configurar_por_voz(pasta):
    r = noite.configurar_rotina_noite(hora="4h30", dia_notas="quarta-feira", whatsapp=False)
    assert r.ok and r.verificado
    c = noite.config()
    assert c["hora"] == "04:30" and c["dia_notas"] == 2 and not c["whatsapp"] and c["email"]
    assert not noite.configurar_rotina_noite(hora="22:00").ok
    assert not noite.configurar_rotina_noite(dia_notas="domingo").ok
    assert noite.rodar(MADRUGADA, juntar=lambda *a, **k: _dia()) is None     # 3h: fora da hora
    pedidos = []
    noite.rodar(MADRUGADA.replace(hour=4, minute=40), registro=RegistroFalso(),
                juntar=lambda *a, **k: pedidos.append(k) or _dia())
    assert pedidos[0]["whatsapp"] is False


def test_desligada_nao_roda(pasta):
    noite.configurar_rotina_noite(ligada=False)
    assert noite.rodar(MADRUGADA, juntar=lambda *a, **k: _dia()) is None
    assert "desligada" in noite.ver_rotina_noite().mensagem
