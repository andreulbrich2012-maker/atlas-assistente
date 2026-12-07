"""Testes do plugin oficial "rotinas" (bom dia, vou sair, cheguei, boa noite, madrugada).

Roda com python puro (sem pytest):
    PYTHONPATH=. nice -n 19 .venv/bin/python tests/test_plugin_rotinas.py
Também funciona com pytest. Tudo em pasta temporária, sem rede, sem tela e sem som.
"""
import ast
import contextlib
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
from executor import registro as registro_mod       # noqa: E402
from executor.registro import Registro              # noqa: E402
from hud.chegada import controle as controle_mod    # noqa: E402
from hud.chegada import ferramentas as chegada      # noqa: E402
from hud.chegada import som as som_chegada          # noqa: E402
from plugins import carregador as mod               # noqa: E402
from plugins.carregador import Carregador           # noqa: E402
from tempo import banco, horas, manha, noite        # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"
DO_PLUGIN = {"resumo_do_dia", "vou_sair", "cheguei_em_casa", "vou_dormir",
             "configurar_rotina_noite", "ver_rotina_noite"}


@contextlib.contextmanager
def trocar(obj, nome, valor):
    antes = getattr(obj, nome)
    setattr(obj, nome, valor)
    try:
        yield
    finally:
        setattr(obj, nome, antes)


class Ambiente:
    def __init__(self, modulos=()):
        self.base = Path(tempfile.mkdtemp(prefix="atlas_rotinas_"))
        self._antes = ajustes.DADOS
        ajustes.DADOS = self.base
        banco.definir_pasta(self.base)
        manha.definir_pasta(self.base)
        shutil.copytree(OFICIAIS / "rotinas", self.base / "oficiais" / "rotinas",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.registro = Registro(pasta_dados=self.base, modulos=list(modulos))
        self.car = Carregador(self.registro, pasta_plugins=self.base / "plugins",
                              pasta_dados=self.base / "plugins_dados", mostrar=lambda t: True,
                              pastas_oficiais=[self.base / "oficiais"])
        self.ligados = self.car.ligar_salvos()

    def usar(self, _ferramenta, **args):
        return self.registro.executar(_ferramenta, args)

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)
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


class ControleFalso:
    """O ControleChegada de mentira: só guarda o que pediram."""

    def __init__(self):
        self.fora_de_casa = False
        self.animando = False
        self.de_noite = False
        self.pedidos = []

    def sair(self):
        self.pedidos.append("sair")
        self.fora_de_casa = True          # só agora as 3 palmas valem
        return True

    def dormir_tela(self):
        self.pedidos.append("dormir")
        self.fora_de_casa = self.de_noite = True
        return True

    def chegar_agora(self):
        self.pedidos.append("chegar")
        return True

    def acordar_da_noite(self):
        self.pedidos.append("acordar")
        return True


# ---------------------------------------------------------------- manifesto e ligar

@com_ambiente
def test_obrigatorio_oficial_e_liga_sozinho(amb):
    assert amb.ligados == ["rotinas"]
    info = amb.car.plugins["rotinas"]
    assert info.estado == mod.LIGADO, info.erro
    assert info.obrigatorio and info.oficial and info.para == ["todos"]
    assert 3 <= len(info.exemplos) <= 5
    assert {c["chave"] for c in info.configuracoes} == {
        "resumo_whatsapp", "resumo_email", "resumo_escola", "manha_de", "manha_ate",
        "musica_chegada", "arquivo_musica", "minimizar_ao_sair", "pausar_tv_ao_dormir"}
    assert info.permissoes == []
    assert not amb.car.desligar("rotinas").ok


@com_ambiente
def test_ferramentas_so_do_plugin_sem_dobro(amb):
    assert set(amb.car.plugins["rotinas"].ferramentas) == DO_PLUGIN
    for m in ("tempo.manha", "hud.chegada.ferramentas"):
        assert m not in registro_mod.MODULOS, m
    # tempo.noite continua no núcleo só com marcar_ferias (é da escola)
    assert "tempo.noite" in registro_mod.MODULOS
    assert {f.nome for f in noite.FERRAMENTAS} == {"marcar_ferias"}
    # mesmos parâmetros, descrição e nível de antes (o Haiku não percebe a mudança)
    antes = {f.nome: f for f in [*manha.FERRAMENTAS, *chegada.FERRAMENTAS, *noite._ferramentas()]}
    for nome in DO_PLUGIN:
        agora = amb.registro.ferramentas[nome]
        assert agora.parametros == {"required": [], **antes[nome].parametros}, nome
        assert agora.descricao == antes[nome].descricao, nome
        assert agora.nivel == antes[nome].nivel, nome


def test_reserva_do_nucleo_cobre_o_plugin():
    """Se o plugin não ligar, nucleo/principal.py registra as antigas (RESERVAS)."""
    arvore = ast.parse((RAIZ / "nucleo" / "principal.py").read_text(encoding="utf-8"))
    reservas = next(ast.literal_eval(n.value) for n in ast.walk(arvore)
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "RESERVAS")
    import importlib
    nomes = set()
    for item in reservas["rotinas"]:
        modulo, _, funcao = item.partition(":")
        m = importlib.import_module(modulo)
        nomes |= {f.nome for f in (getattr(m, funcao)() if funcao else m.FERRAMENTAS)}
    assert DO_PLUGIN <= nomes


def test_ferramenta_ja_no_nucleo_impede_o_dobro():
    amb = Ambiente(modulos=["hud.chegada.ferramentas"])
    try:
        assert amb.car.plugins["rotinas"].estado == mod.QUEBRADO
        assert "plugin" not in (amb.registro.ferramentas["vou_sair"].tags or [])
    finally:
        amb.fechar()


# ---------------------------------------------------------------- sair, chegar, dormir

@com_ambiente
def test_palmas_so_depois_do_vou_sair(amb):
    c = ControleFalso()
    feito = []
    with trocar(controle_mod, "controle", lambda: c), \
            trocar(chegada, "pausar_midia", lambda: feito.append("pausa")), \
            trocar(chegada, "minimizar_janelas", lambda: feito.append("minimiza") or 2):
        assert not c.fora_de_casa                      # antes: palmas não valem
        r = amb.usar("vou_sair")
        assert r.ok and r.verificado and "Bate três palmas" in r.mensagem
        assert c.pedidos == ["sair"] and c.fora_de_casa
        assert feito == ["pausa", "minimiza"]
        r = amb.usar("vou_sair")                       # de novo: não apaga duas vezes
        assert r.ok and c.pedidos == ["sair"]
        c.fora_de_casa = False
        assert amb.car.salvar_config("rotinas", {"minimizar_ao_sair": False}).ok
        amb.usar("vou_sair")
        assert feito == ["pausa", "minimiza", "pausa"]  # não minimizou


@com_ambiente
def test_boa_noite_tela_preta_e_tv_configuravel(amb):
    c = ControleFalso()
    tv = []
    with trocar(controle_mod, "controle", lambda: c), trocar(chegada, "pausar_midia", lambda: None), \
            trocar(chegada, "_pausar_tv_quieto", lambda: tv.append(1)):
        r = amb.usar("vou_dormir")
        assert r.ok and c.pedidos == ["dormir"] and "Boa noite" in r.mensagem
        time.sleep(0.2)
        assert tv == [1]
        c.fora_de_casa = False
        assert amb.car.salvar_config("rotinas", {"pausar_tv_ao_dormir": False}).ok
        amb.usar("vou_dormir")
        time.sleep(0.2)
        assert tv == [1]
        # "bom dia" com a tela preta da noite: acorda (sem precisar de palmas)
        r = amb.usar("cheguei_em_casa")
        assert r.ok and c.pedidos[-1] == "acordar"


@com_ambiente
def test_sem_controle_responde_curto_sem_erro(amb):
    with trocar(controle_mod, "controle", lambda: None):
        r = amb.usar("vou_sair")
        assert not r.ok and "não está ligada" in r.mensagem
    assert amb.car.plugins["rotinas"].erros_seguidos == 0


@com_ambiente
def test_erro_no_nucleo_nao_derruba_o_plugin(amb):
    def explode():
        raise RuntimeError("quebrou")
    with trocar(controle_mod, "controle", explode):
        for _ in range(4):
            r = amb.usar("cheguei_em_casa")
            assert not r.ok and r.mensagem == "Deu um erro e não consegui fazer isso."
    assert amb.car.plugins["rotinas"].estado == mod.LIGADO


# ---------------------------------------------------------------- resumo e manhã

class NavQueExplode:
    def __getattr__(self, nome):
        raise AssertionError("não era para abrir o WhatsApp")


@com_ambiente
def test_resumo_so_com_o_que_ele_escolheu(amb):
    assert amb.car.salvar_config("rotinas", {"resumo_whatsapp": False, "resumo_email": False,
                                             "resumo_escola": False}).ok
    assert manha.INCLUIR == {"whatsapp": False, "email": False, "escola": False}
    hoje = horas.agora()
    banco.criar("compromisso", hoje.replace(hour=23, minute=59).timestamp(), texto="festa")
    dados = manha.juntar(hoje, whatsapp=True, nav=NavQueExplode())
    assert dados["emails"] is None and dados["escola"] == []
    texto = manha.texto_para_haiku(dados)
    assert "festa" in texto and "WhatsApp" not in texto
    r = amb.usar("resumo_do_dia")
    assert r.ok and "festa" in r.mensagem and "WhatsApp" not in r.mensagem
    amb.car._desligar(amb.car.plugins["rotinas"])         # desligado: volta ao padrão
    assert manha.INCLUIR == {"whatsapp": True, "email": True, "escola": True}


@com_ambiente
def test_janela_da_manha_configuravel(amb):
    def alarme(h):
        quando = horas.agora().replace(hour=h, minute=30, second=0, microsecond=0)
        return {"tipo": "alarme", "texto": "", "quando": quando.timestamp()}
    assert manha.e_alarme_de_acordar(alarme(5)) and not manha.e_alarme_de_acordar(alarme(13))
    assert amb.car.salvar_config("rotinas", {"manha_de": "06:00", "manha_ate": "14:00"}).ok
    assert manha.MANHA == (6, 14)
    assert not manha.e_alarme_de_acordar(alarme(5)) and manha.e_alarme_de_acordar(alarme(13))
    assert manha.e_alarme_de_acordar({**alarme(20), "texto": "acordar do cochilo"})
    amb.car._desligar(amb.car.plugins["rotinas"])
    assert manha.MANHA == (4, 12)


# ---------------------------------------------------------------- música da chegada

@com_ambiente
def test_som_da_chegada(amb):
    sons = amb.base / "sons"
    sons.mkdir()
    (sons / "chegada.mp3").write_bytes(b"x")
    minha = amb.base / "minha.ogg"
    minha.write_bytes(b"x")
    assert som_chegada.musica_escolhida(sons, "chegada") == sons / "chegada.mp3"
    assert amb.car.salvar_config("rotinas", {"arquivo_musica": str(minha)}).ok
    assert som_chegada.musica_escolhida(sons, "chegada") == minha
    assert amb.car.salvar_config("rotinas", {"arquivo_musica": str(amb.base / "nao.mp3")}).ok
    assert som_chegada.musica_escolhida(sons, "chegada") == sons / "chegada.mp3"
    assert amb.car.salvar_config("rotinas", {"musica_chegada": "whoosh"}).ok
    assert som_chegada.musica_escolhida(sons, "chegada") is None and som_chegada.MODO == "whoosh"
    assert amb.car.salvar_config("rotinas", {"musica_chegada": "silencio"}).ok
    assert som_chegada.MODO == "silencio"
    assert not amb.car.salvar_config("rotinas", {"musica_chegada": "rock"}).ok
    amb.car._desligar(amb.car.plugins["rotinas"])
    assert som_chegada.MODO == "musica" and som_chegada.ARQUIVO == ""


# ---------------------------------------------------------------- madrugada

@com_ambiente
def test_rotina_da_madrugada_por_voz(amb):
    from config import preferencias
    salvo = {}
    with trocar(preferencias, "extra", lambda k: salvo.get(k)), \
            trocar(preferencias, "salvar_extra", lambda k, v: salvo.__setitem__(k, v)):
        r = amb.usar("configurar_rotina_noite", hora="4h30")
        assert r.ok and salvo["rotina_noite"]["hora"] == "04:30"
        assert not amb.usar("configurar_rotina_noite", hora="22:00").ok
        r = amb.usar("ver_rotina_noite")
        assert r.ok and "04:30" in r.mensagem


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
