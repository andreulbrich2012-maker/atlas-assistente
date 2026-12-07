"""Testes do plugin oficial "lembretes" (alarmes, timers, lembretes, soneca, som).

Roda com python puro (sem pytest):
    PYTHONPATH=. nice -n 19 .venv/bin/python tests/test_plugin_lembretes.py
Também funciona com pytest. Tudo em pasta temporária: não mexe no ~/.atlas de verdade e não
toca som.
"""
import datetime as dt
import shutil
import sqlite3
import sys
import tempfile
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                          # noqa: E402
from executor import registro as registro_mod       # noqa: E402
from executor.registro import Registro              # noqa: E402
from plugins import carregador as mod               # noqa: E402
from plugins.carregador import Carregador           # noqa: E402
from tempo import banco, horas, som                 # noqa: E402
from tempo import ferramentas as tempo_ferramentas  # noqa: E402
from tempo.agendador import Agendador               # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"
DO_PLUGIN = {"criar_timer", "criar_alarme", "criar_lembrete", "listar_eventos",
             "cancelar_evento", "adiar", "quanto_falta", "apagar_todos_eventos"}


class Ambiente:
    """Atlas de mentira: pasta temporária, banco temporário e só o plugin lembretes."""

    def __init__(self, base=None):
        self.base = base or Path(tempfile.mkdtemp(prefix="atlas_lembretes_"))
        self._antes = ajustes.DADOS
        ajustes.DADOS = self.base
        banco.definir_pasta(self.base)
        oficiais = self.base / "oficiais"
        if not (oficiais / "lembretes").exists():
            shutil.copytree(OFICIAIS / "lembretes", oficiais / "lembretes",
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.registro = Registro(pasta_dados=self.base, modulos=[])
        self.car = Carregador(self.registro, pasta_plugins=self.base / "plugins",
                              pasta_dados=self.base / "plugins_dados", mostrar=lambda t: True,
                              pastas_oficiais=[oficiais])
        self.ligados = self.car.ligar_salvos()

    def usar(self, _ferramenta, **args):
        return self.registro.executar(_ferramenta, args)

    def fechar(self, apagar=True):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)
        ajustes.DADOS = self._antes
        if apagar:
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


# ---------------------------------------------------------------- manifesto e ligar

@com_ambiente
def test_obrigatorio_oficial_e_liga_sozinho(amb):
    assert amb.ligados == ["lembretes"]
    info = amb.car.plugins["lembretes"]
    assert info.estado == mod.LIGADO, info.erro
    assert info.obrigatorio and info.oficial
    assert info.para == ["todos"]
    assert len(info.exemplos) >= 3
    assert {c["chave"] for c in info.configuracoes} == {"som", "soneca_min", "ate_ouvir"}
    assert not amb.car.desligar("lembretes").ok          # obrigatório não desliga


@com_ambiente
def test_ferramentas_so_do_plugin_sem_dobro(amb):
    assert set(amb.car.plugins["lembretes"].ferramentas) == DO_PLUGIN
    assert DO_PLUGIN <= set(amb.registro.ferramentas)
    # o núcleo não registra mais as de tempo (senão o plugin não ligaria: nome repetido)
    assert "tempo.ferramentas" not in registro_mod.MODULOS
    # a reserva do núcleo cobre tudo o que o plugin oferece
    assert DO_PLUGIN <= {f.nome for f in tempo_ferramentas.FERRAMENTAS}
    # compromisso agora é do plugin agenda
    assert "criar_compromisso" not in amb.registro.ferramentas
    # mesmos parâmetros e nível de antes (o Haiku não percebe a mudança)
    antes = {f.nome: f for f in tempo_ferramentas.FERRAMENTAS}
    for nome in DO_PLUGIN - {"adiar"}:
        agora = amb.registro.ferramentas[nome]
        assert agora.parametros == antes[nome].parametros, nome
        assert agora.nivel == antes[nome].nivel, nome
    assert amb.registro.ferramentas["apagar_todos_eventos"].nivel.value == "confirma"


def test_ferramenta_ja_existente_no_nucleo_impede_o_dobro():
    """Se o núcleo já tivesse as ferramentas de tempo, o plugin não ligaria em dobro."""
    base = Path(tempfile.mkdtemp(prefix="atlas_lembretes_"))
    antes = ajustes.DADOS
    try:
        ajustes.DADOS = base
        banco.definir_pasta(base)
        shutil.copytree(OFICIAIS / "lembretes", base / "oficiais" / "lembretes",
                        ignore=shutil.ignore_patterns("__pycache__"))
        reg = Registro(pasta_dados=base, modulos=["tempo.ferramentas"])
        car = Carregador(reg, pasta_plugins=base / "plugins", pasta_dados=base / "dados",
                         mostrar=lambda t: True, pastas_oficiais=[base / "oficiais"])
        car.ligar_salvos()
        assert car.plugins["lembretes"].estado == mod.QUEBRADO
        assert reg.ferramentas["criar_alarme"].tags == ["tempo"]      # ficou só a do núcleo
    finally:
        ajustes.DADOS = antes
        shutil.rmtree(base, ignore_errors=True)


# ---------------------------------------------------------------- alarmes salvos

def test_alarmes_salvos_antes_continuam_valendo():
    """O banco do Atlas já tem alarmes: o plugin lê os mesmos e eles sobrevivem ao reinício."""
    base = Path(tempfile.mkdtemp(prefix="atlas_lembretes_"))
    try:
        banco.definir_pasta(base)
        amanha = (horas.agora() + dt.timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
        velho = banco.criar("alarme", amanha.timestamp(), texto="escola", repetir="0,1,2,3,4")

        amb = Ambiente(base)
        lista = amb.usar("listar_eventos", periodo="todos")
        assert lista.ok and [e["id"] for e in lista.dados] == [velho["id"]]
        assert "escola" in lista.mensagem
        r = amb.usar("criar_alarme", hora="06:30")
        assert r.ok, r.mensagem
        amb.fechar(apagar=False)

        amb = Ambiente(base)                                 # "reiniciou o Atlas"
        assert len(amb.usar("listar_eventos", periodo="todos").dados) == 2
        assert banco.pegar(velho["id"])["repetir"] == "0,1,2,3,4"
        amb.fechar(apagar=False)
    finally:
        shutil.rmtree(base, ignore_errors=True)


@com_ambiente
def test_alarme_toca_pelo_agendador_do_nucleo_com_tolerancia(amb):
    """Quem toca é o agendador do núcleo: 120 s de atraso ainda tocam; mais que isso só avisa."""
    agora = [time.time()]
    tocou = []
    a = Agendador(tocou.append, relogio=lambda: agora[0])
    r = amb.usar("criar_timer", segundos=60, nome="a pizza")
    assert r.ok and r.mensagem == "Timer de um minuto para a pizza, começando agora."
    r2 = amb.usar("criar_lembrete", quando=(horas.agora() + dt.timedelta(minutes=10)).isoformat(),
                  texto="beber água")
    assert r2.ok
    agora[0] += 60 + 100                                  # 100 s atrasado: ainda é "na hora"
    a._disparar_vencidos()
    assert [e["tipo"] for e in tocou] == ["timer"] and tocou[0]["tocar_som"]
    agora[0] += 3600                                      # PC desligado: lembrete perdido
    a._disparar_vencidos()
    assert tocou[1]["perdido"] and not tocou[1]["tocar_som"]
    assert tocou[1]["mensagem"].startswith("Enquanto o PC estava desligado")


@com_ambiente
def test_alarme_repetido_continua_repetindo(amb):
    r = amb.usar("criar_alarme", hora="06:30", repetir="dias úteis", texto="escola")
    assert r.ok and "de segunda a sexta" in r.mensagem
    ev = banco.pegar(r.dados["id"])
    tocou = []
    a = Agendador(tocou.append, relogio=lambda: ev["quando"] + 1)
    a._disparar_vencidos()
    depois = banco.pegar(ev["id"])
    assert tocou and depois["estado"] == "ativo" and depois["quando"] > ev["quando"]
    assert horas.de_epoca(depois["quando"]).weekday() < 5


@com_ambiente
def test_cancelar_e_quanto_falta(amb):
    amb.usar("criar_timer", segundos=125, nome="o miojo")
    r = amb.usar("quanto_falta", nome="miojo")
    assert r.ok and r.mensagem.endswith("para o miojo.")
    assert amb.usar("cancelar_evento", texto="miojo").ok
    assert amb.usar("listar_eventos").mensagem == "Não tem nada marcado."


# ---------------------------------------------------------------- configurações

@com_ambiente
def test_soneca_usa_os_minutos_configurados(amb):
    r = amb.usar("criar_alarme", hora="07:00")
    with sqlite3.connect(banco.caminho()) as con:        # "acabou de tocar"
        con.execute("UPDATE eventos SET estado='disparado', disparado_em=? WHERE id=?",
                    (time.time(), r.dados["id"]))
    assert amb.car.salvar_config("lembretes", {"soneca_min": 10}).ok
    r = amb.usar("adiar")
    assert r.ok and r.mensagem == "Beleza, mais dez minutos.", r.mensagem
    r = amb.usar("adiar", minutos=3)                      # dito na hora vence a configuração
    assert r.mensagem == "Beleza, mais três minutos."
    assert not amb.car.salvar_config("lembretes", {"soneca_min": 0}).ok      # fora do limite


@com_ambiente
def test_som_e_tocar_ate_ouvir_mudam_na_hora(amb):
    assert som.ESTILO == "classico" and som.ATE_OUVIR is True
    assert amb.car.salvar_config("lembretes", {"som": "suave", "ate_ouvir": False}).ok
    assert som.ESTILO == "suave" and som.ATE_OUVIR is False
    assert not amb.car.salvar_config("lembretes", {"som": "sirene"}).ok
    assert som.ESTILO == "suave"
    amb.car._desligar(amb.car.plugins["lembretes"])       # desligado: volta ao padrão
    assert som.ESTILO == "classico" and som.ATE_OUVIR is True


def test_os_tres_sons_sao_gerados_no_pc():
    import numpy as np
    for estilo in som.ESTILOS:
        p = som.gerar_padrao(estilo=estilo)
        assert p.dtype == np.float32 and 0.5 < len(p) / som.TAXA < 3, estilo
        assert float(np.max(np.abs(p))) <= 1.0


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
