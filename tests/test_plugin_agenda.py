"""Testes do plugin oficial "agenda" (compromissos, aviso antes, agenda de fora .ics).

Roda com python puro (sem pytest):
    PYTHONPATH=. nice -n 19 .venv/bin/python tests/test_plugin_agenda.py
Também funciona com pytest. Tudo em pasta temporária, sem internet (o .ics é um arquivo).
"""
import datetime as dt
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                          # noqa: E402
from executor.registro import Registro              # noqa: E402
from plugins import carregador as mod               # noqa: E402
from plugins.carregador import Carregador           # noqa: E402
from tempo import aviso_agenda, banco, horas        # noqa: E402
from tempo.agendador import Agendador               # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"
FUSO = horas.FUSO


class Ambiente:
    def __init__(self):
        self.base = Path(tempfile.mkdtemp(prefix="atlas_agenda_"))
        self._antes = ajustes.DADOS
        ajustes.DADOS = self.base
        banco.definir_pasta(self.base)
        shutil.copytree(OFICIAIS / "agenda", self.base / "oficiais" / "agenda",
                        ignore=shutil.ignore_patterns("__pycache__"))
        # o Atlas liga o aviso da agenda antes dos plugins (nucleo/principal.py)
        self.agora = [time.time()]
        self.falados, self.ilha = [], []
        self.agendador = Agendador(lambda ev: None, relogio=lambda: self.agora[0])
        aviso_agenda.ligar(self.agendador, self.falados.append, self.ilha.append, minutos=10)
        self.registro = Registro(pasta_dados=self.base, modulos=[])
        self.car = Carregador(self.registro, pasta_plugins=self.base / "plugins",
                              pasta_dados=self.base / "plugins_dados", mostrar=lambda t: True,
                              pastas_oficiais=[self.base / "oficiais"])
        self.ligados = self.car.ligar_salvos()

    @property
    def principal(self):
        return sys.modules["atlas_plugins_agenda.principal"]

    @property
    def ics(self):
        return sys.modules["atlas_plugins_agenda.ics"]

    def usar(self, _ferramenta, **args):
        return self.registro.executar(_ferramenta, args)

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)
        aviso_agenda._atual = None
        ajustes.DADOS = self._antes
        shutil.rmtree(self.base, ignore_errors=True)


def com_ambiente(f):
    def rodar():
        amb = Ambiente()
        try:
            f(amb)
        finally:
            amb.fechar()
    rodar.__name__ = f.__name__
    return rodar


def dia(dias: int, hora: int, minuto: int = 0) -> dt.datetime:
    return (horas.agora() + dt.timedelta(days=dias)).replace(hour=hora, minute=minuto, second=0,
                                                              microsecond=0)


# ---------------------------------------------------------------- manifesto

@com_ambiente
def test_obrigatorio_oficial_com_ferramentas_e_configuracoes(amb):
    assert amb.ligados == ["agenda"]
    info = amb.car.plugins["agenda"]
    assert info.estado == mod.LIGADO, info.erro
    assert info.obrigatorio and info.oficial and info.para == ["todos"] and info.exemplos
    assert set(info.ferramentas) == {"marcar_compromisso", "ver_agenda", "desmarcar_compromisso",
                                     "mudar_compromisso", "atualizar_agenda_de_fora"}
    cfg = {c["chave"]: c for c in info.configuracoes}
    assert cfg["aviso_min"]["padrao"] == 15
    assert "só lê" in cfg["agenda_de_fora"]["ajuda"].lower() or "só leitura" in cfg["agenda_de_fora"]["titulo"]
    assert not amb.car.desligar("agenda").ok


# ---------------------------------------------------------------- marcar, ver, mudar, desmarcar

@com_ambiente
def test_marcar_e_ver_hoje_amanha_semana(amb):
    q = dia(1, 14)
    r = amb.usar("marcar_compromisso", quando=q.isoformat(), titulo="dentista", lugar="no shopping",
                 duracao_min=45)
    assert r.ok, r.mensagem
    assert r.mensagem == "Anotei: dentista, amanhã às duas da tarde, no shopping."
    assert r.dados["duracao_min"] == 45 and r.dados["lugar"] == "no shopping"
    amb.usar("marcar_compromisso", quando=dia(3, 9).isoformat(), titulo="prova")
    r = amb.usar("ver_agenda", periodo="amanha")
    assert r.mensagem == "Amanhã: dentista às duas da tarde, no shopping.", r.mensagem
    assert len(amb.usar("ver_agenda", periodo="semana").dados) == 2
    assert amb.usar("ver_agenda", periodo="hoje").mensagem == "Nada na agenda hoje."
    # entra no banco de sempre: ilha, resumo da manhã e celular enxergam
    assert [e["tipo"] for e in banco.pendentes()] == ["compromisso", "compromisso"]


@com_ambiente
def test_repetir_e_bate_com(amb):
    r = amb.usar("marcar_compromisso", quando="17:00", titulo="treino", repetir="terça")
    assert r.ok and r.mensagem == "Anotei: treino, toda terça às cinco da tarde.", r.mensagem
    assert horas.de_epoca(banco.pegar(r.dados["id"])["quando"]).weekday() == 1
    q = horas.de_epoca(banco.pegar(r.dados["id"])["quando"]) + dt.timedelta(minutes=30)
    r2 = amb.usar("marcar_compromisso", quando=q.isoformat(), titulo="inglês")
    assert r2.ok and r2.mensagem.endswith("Bate com treino."), r2.mensagem


@com_ambiente
def test_mudar_e_desmarcar_pelo_nome(amb):
    amb.usar("marcar_compromisso", quando=dia(2, 10).isoformat(), titulo="dentista")
    amb.usar("marcar_compromisso", quando=dia(2, 15).isoformat(), titulo="aula de violão")
    r = amb.usar("mudar_compromisso", texto="dentista", quando=dia(2, 16).isoformat(),
                 lugar="na clínica")
    assert r.ok and "quatro da tarde" in r.mensagem and "na clínica" in r.mensagem, r.mensagem
    assert not amb.usar("mudar_compromisso", texto="dentista").ok          # nada para mudar
    r = amb.usar("desmarcar_compromisso", texto="o violão")
    assert r.ok and r.mensagem == "Desmarquei aula de violão."
    assert [d["titulo"] for d in amb.usar("ver_agenda").dados] == ["dentista"]
    assert not amb.usar("desmarcar_compromisso", texto="futebol").ok


@com_ambiente
def test_alarme_nao_e_compromisso(amb):
    banco.criar("alarme", dia(1, 7).timestamp(), texto="escola")
    assert amb.usar("ver_agenda", periodo="semana").dados == []
    assert not amb.usar("desmarcar_compromisso", texto="escola").ok         # alarme fica


# ---------------------------------------------------------------- aviso antes

@com_ambiente
def test_aviso_usa_a_configuracao_e_o_lugar(amb):
    assert aviso_agenda.minutos_atuais() == 15            # a configuração venceu os 10 do núcleo
    q = float(int(time.time()) + 2 * 3600)          # segundo inteiro: o ISO não perde nada
    amb.usar("marcar_compromisso", quando=horas.de_epoca(q).isoformat(), titulo="dentista",
             lugar="no shopping")
    amb.agora[0] = q - 15 * 60
    amb.agendador.rodar_antecipadas()
    assert amb.falados == ["Daqui a quinze minutos tem dentista, no shopping."], (amb.falados, aviso_agenda.minutos_atuais())
    assert amb.ilha == ["Em 15 min: dentista"]


@com_ambiente
def test_aviso_muda_sem_reiniciar_e_zero_desliga(amb):
    assert amb.car.salvar_config("agenda", {"aviso_min": 30}).ok
    q = float(int(time.time()) + 2 * 3600)          # segundo inteiro: o ISO não perde nada
    amb.usar("marcar_compromisso", quando=horas.de_epoca(q).isoformat(), titulo="reunião")
    amb.agora[0] = q - 30 * 60
    amb.agendador.rodar_antecipadas()
    assert amb.falados == ["Daqui a trinta minutos tem reunião."]
    assert amb.car.salvar_config("agenda", {"aviso_min": 0}).ok
    amb.usar("marcar_compromisso", quando=horas.de_epoca(q + 3600).isoformat(), titulo="treino")
    amb.agora[0] = q + 3600 - 60
    amb.agendador.rodar_antecipadas()
    assert len(amb.falados) == 1


# ---------------------------------------------------------------- agenda de fora (.ics)

def _ics(eventos: str) -> str:
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Teste//PT\r\n" + eventos
            + "END:VCALENDAR\r\n")


def _vevento(uid, inicio, fim=None, titulo="X", extra=""):
    fim_linha = f"DTEND;TZID=America/Sao_Paulo:{fim}\r\n" if fim else ""
    return (f"BEGIN:VEVENT\r\nUID:{uid}\r\nDTSTART;TZID=America/Sao_Paulo:{inicio}\r\n{fim_linha}"
            f"SUMMARY:{titulo}\r\n{extra}END:VEVENT\r\n")


def _fmt(d: dt.datetime) -> str:
    return d.strftime("%Y%m%dT%H%M%S")


@com_ambiente
def test_ics_le_fuso_dia_inteiro_repeticao_e_cancelado(amb):
    ics = amb.ics
    agora = dt.datetime(2026, 12, 7, 12, 0, tzinfo=FUSO)
    texto = _ics(
        _vevento("a@x", "20261208T140000", "20261208T153000", "Reunião\\, time",
                 "LOCATION:Sala 2\r\nDESCRIPTION:linha um\r\n  continua\r\n")
        + "BEGIN:VEVENT\r\nUID:b@x\r\nDTSTART:20261208T170000Z\r\nDURATION:PT45M\r\n"
          "SUMMARY:Call\r\nEND:VEVENT\r\n"
        + "BEGIN:VEVENT\r\nUID:c@x\r\nDTSTART;VALUE=DATE:20261210\r\nSUMMARY:Feriado\r\nEND:VEVENT\r\n"
        + _vevento("d@x", "20261101T170000", "20261101T180000", "Treino",
                   "RRULE:FREQ=WEEKLY;BYDAY=TU,TH\r\n")
        + _vevento("e@x", "20261209T080000", titulo="Cancelado", extra="STATUS:CANCELLED\r\n")
        + _vevento("f@x", "20261201T080000", titulo="Passou")
        + _vevento("g@x", "20261101T080000", titulo="Acabou", extra="RRULE:FREQ=DAILY;UNTIL=20261120T000000Z\r\n")
        + "BEGIN:VEVENT\r\nUID:h@x\r\nDTSTART;TZID=E. South America Standard Time:20261211T090000\r\n"
          "SUMMARY:Outlook\r\nEND:VEVENT\r\n")
    itens = {i["uid"]: i for i in ics.ler(texto, agora=agora)}
    assert set(itens) == {"a@x", "b@x", "c@x", "d@x", "h@x"}
    a = itens["a@x"]
    assert a["titulo"] == "Reunião, time" and a["lugar"] == "Sala 2" and a["duracao"] == 5400
    assert a["inicio"] == dt.datetime(2026, 12, 8, 14, 0, tzinfo=FUSO)
    assert itens["b@x"]["inicio"].hour == 14 and itens["b@x"]["duracao"] == 45 * 60   # 17h UTC
    assert itens["c@x"]["inicio"] == dt.datetime(2026, 12, 10, 9, 0, tzinfo=FUSO)
    d = itens["d@x"]
    assert d["repetir"] == "1,3" and d["inicio"] == dt.datetime(2026, 12, 8, 17, 0, tzinfo=FUSO)
    assert itens["h@x"]["inicio"].hour == 9


@com_ambiente
def test_sincronizar_cria_atualiza_tira_e_e_so_leitura(amb):
    p = amb.principal
    q1, q2 = dia(1, 14), dia(2, 10)
    texto = _ics(_vevento("um@x", _fmt(q1), _fmt(q1 + dt.timedelta(hours=1)), "Prova", "LOCATION:na escola\r\n")
                 + _vevento("dois@x", _fmt(q2), titulo="Médico"))
    assert p.sincronizar("", texto=texto) == (2, 0, 0)
    assert p.sincronizar("", texto=texto) == (0, 0, 0)                     # não repete
    r = amb.usar("ver_agenda", periodo="semana")
    assert len(r.dados) == 2 and all(d["de_fora"] for d in r.dados)
    assert "na escola" in r.mensagem
    # mudou o horário da prova e o médico sumiu de lá
    texto2 = _ics(_vevento("um@x", _fmt(q1 + dt.timedelta(hours=2)), titulo="Prova"))
    assert p.sincronizar("", texto=texto2) == (0, 1, 1)
    r = amb.usar("ver_agenda", periodo="semana")
    assert [d["titulo"] for d in r.dados] == ["Prova"] and "quatro da tarde" in r.mensagem
    r = amb.usar("desmarcar_compromisso", texto="prova")
    assert not r.ok and "agenda de fora" in r.mensagem
    assert not amb.usar("mudar_compromisso", texto="prova", lugar="em casa").ok
    assert p.tirar_externos() == 1 and amb.usar("ver_agenda").dados == []


@com_ambiente
def test_arquivo_ics_pela_configuracao(amb):
    q = dia(1, 11)
    arquivo = amb.base / "minha.ics"
    arquivo.write_text(_ics(_vevento("x@y", _fmt(q), titulo="Inglês")), encoding="utf-8")
    assert not amb.usar("atualizar_agenda_de_fora").ok                     # nada configurado
    assert amb.car.salvar_config("agenda", {"agenda_de_fora": str(arquivo)}).ok
    r = amb.usar("atualizar_agenda_de_fora")
    assert r.ok, r.mensagem
    for _ in range(50):                       # a thread também lê; tanto faz quem leu primeiro
        if amb.usar("ver_agenda").dados:
            break
        time.sleep(0.05)
    assert [d["titulo"] for d in amb.usar("ver_agenda").dados] == ["Inglês"]
    arquivo.unlink()
    r = amb.usar("atualizar_agenda_de_fora")                              # sumiu: não quebra
    assert not r.ok and r.mensagem == "Não consegui ler a agenda de fora agora."
    assert [d["titulo"] for d in amb.usar("ver_agenda").dados] == ["Inglês"]      # mantém


# ---------------------------------------------------------------- rodar

def main():
    testes = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, f in testes:
        t0 = time.time()
        try:
            f()
            print(f"ok    {nome} ({time.time() - t0:.2f}s)")
        except Exception:
            falhas += 1
            print(f"FALHA {nome}")
            traceback.print_exc()
    print(f"\n{len(testes) - falhas} de {len(testes)} passaram.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
