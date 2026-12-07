"""Testes do plugin oficial "controle_pc" (apps, sites, janelas, volume, print, ditar, copiar).

Roda com python puro (sem pytest):
    PYTHONPATH=. nice -n 19 .venv/bin/python tests/test_plugin_controle_pc.py
Também funciona com pytest. Sem rede, sem mexer no volume, nas janelas nem na área de
transferência de verdade: tudo trocado por respostas gravadas.
"""
import ast
import contextlib
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import types
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                          # noqa: E402
from executor import registro as registro_mod       # noqa: E402
from executor.ferramentas import apps, audio, janelas, tela, web   # noqa: E402
from executor.registro import Registro              # noqa: E402
from plugins import carregador as mod               # noqa: E402
from plugins.carregador import Carregador           # noqa: E402

from PySide6.QtGui import QGuiApplication           # noqa: E402

# no Atlas sempre há um app Qt (o print é reduzido com QImage); aqui, um "offscreen"
_APP = QGuiApplication.instance() or QGuiApplication([])

OFICIAIS = RAIZ / "plugins" / "exemplos"
MODULOS = (audio, apps, janelas, web, tela)
DO_NUCLEO = {f.nome for m in MODULOS for f in m.FERRAMENTAS}
NOVAS = {"explicar_tela", "ditar_texto", "copiar_texto", "ler_area_transferencia"}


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
        self.base = Path(tempfile.mkdtemp(prefix="atlas_controle_pc_"))
        self._antes = ajustes.DADOS
        ajustes.DADOS = self.base
        shutil.copytree(OFICIAIS / "controle_pc", self.base / "oficiais" / "controle_pc",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.registro = Registro(pasta_dados=self.base, modulos=list(modulos))
        self.car = Carregador(self.registro, pasta_plugins=self.base / "plugins",
                              pasta_dados=self.base / "plugins_dados", mostrar=lambda t: True,
                              pastas_oficiais=[self.base / "oficiais"])
        self.ligados = self.car.ligar_salvos()

    def usar(self, _ferramenta, **args):
        return self.registro.executar(_ferramenta, args)

    def modulo(self, nome):
        """Um módulo do próprio plugin (print_tela, area), como o carregador importou."""
        return next(m for n, m in sys.modules.items()
                    if n.endswith("." + nome) and "controle_pc" in n)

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


# ---------------------------------------------------------------- manifesto e ligar

@com_ambiente
def test_obrigatorio_oficial_e_liga_sozinho(amb):
    assert amb.ligados == ["controle_pc"]
    info = amb.car.plugins["controle_pc"]
    assert info.estado == mod.LIGADO, info.erro
    assert info.obrigatorio and info.oficial and info.para == ["todos"]
    assert 3 <= len(info.exemplos) <= 5
    assert set(info.permissoes) == {"controlar_pc", "tela", "internet"}
    assert {c["chave"] for c in info.configuracoes} == {
        "apps_favoritos", "sites_favoritos", "passo_volume", "volume_maximo"}
    assert not amb.car.desligar("controle_pc").ok


@com_ambiente
def test_ferramentas_so_do_plugin_sem_dobro(amb):
    assert set(amb.car.plugins["controle_pc"].ferramentas) == DO_NUCLEO | NOVAS
    for m in MODULOS:
        assert m.__name__ not in registro_mod.MODULOS, m.__name__
    # não pegou o que é de outro plugin (música, navegador do Atlas, arquivos, energia)
    for nome in ("controlar_midia", "abrir_navegador", "abrir_pasta", "desligar_pc"):
        assert nome not in amb.registro.ferramentas, nome
    antes = {f.nome: f for m in MODULOS for f in m.FERRAMENTAS}
    for nome in DO_NUCLEO:
        agora = amb.registro.ferramentas[nome]
        assert agora.parametros == {"required": [], **antes[nome].parametros}, nome
        assert agora.descricao == antes[nome].descricao, nome
        assert agora.nivel == antes[nome].nivel, nome
    assert amb.registro.ferramentas["fechar_app"].nivel.value == "avisa"
    assert amb.registro.ferramentas["ditar_texto"].nivel.value == "avisa"


def test_reserva_do_nucleo_cobre_o_plugin():
    arvore = ast.parse((RAIZ / "nucleo" / "principal.py").read_text(encoding="utf-8"))
    reservas = next(ast.literal_eval(n.value) for n in ast.walk(arvore)
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "RESERVAS")
    nomes = {f.nome for m in reservas["controle_pc"] for f in importlib.import_module(m).FERRAMENTAS}
    assert nomes == DO_NUCLEO


def test_ferramenta_ja_no_nucleo_impede_o_dobro():
    amb = Ambiente(modulos=["executor.ferramentas.audio"])
    try:
        assert amb.car.plugins["controle_pc"].estado == mod.QUEBRADO
        assert "plugin" not in (amb.registro.ferramentas["mudar_volume"].tags or [])
    finally:
        amb.fechar()


# ---------------------------------------------------------------- volume

class SomFalso:
    def __init__(self, volume=50):
        self.volume, self.mudo = volume, False

    def ler(self):
        return self.volume, self.mudo

    def definir(self, p):
        self.volume = max(0, min(100, int(p)))


@contextlib.contextmanager
def som_falso(volume=50):
    s = SomFalso(volume)
    with trocar(audio, "tem", lambda _p: True), trocar(audio, "ler_volume", s.ler), \
            trocar(audio, "_definir", s.definir), trocar(audio, "_mudo", lambda v: None):
        yield s


@com_ambiente
def test_volume_verifica_e_desfaz_como_antes(amb):
    with som_falso(50) as s:
        r = amb.usar("mudar_volume", acao="subir")
        assert r.ok and s.volume == 60 and r.verificado      # a verificação do núcleo rodou
        r = amb.usar("desfazer_ultima")
        assert r.ok and s.volume == 50


@com_ambiente
def test_passo_e_teto_do_volume(amb):
    assert amb.car.salvar_config("controle_pc", {"passo_volume": 5, "volume_maximo": 70}).ok
    with som_falso(50) as s:
        amb.usar("mudar_volume", acao="subir")
        assert s.volume == 55
        r = amb.usar("mudar_volume", acao="definir", valor=95)
        assert s.volume == 70 and "70" in r.mensagem
    assert not amb.car.salvar_config("controle_pc", {"volume_maximo": 150}).ok
    amb.car._desligar(amb.car.plugins["controle_pc"])
    assert audio.PASSO == 10 and audio.MAXIMO == 100


# ---------------------------------------------------------------- favoritos

APPS = [{"id": "steam", "nome": "Steam", "nomes": ["steam"], "chaves": [],
         "arquivo": "steam.desktop"},
        {"id": "org.gnome.Calculator", "nome": "Calculadora", "nomes": ["calculator"],
         "chaves": [], "arquivo": "calc.desktop"}]


@com_ambiente
def test_apps_e_sites_favoritos(amb):
    assert apps.achar_app("jogo", apps=APPS)[0] is None
    assert web.montar_endereco("escola") is None
    assert amb.car.salvar_config("controle_pc", {
        "apps_favoritos": "Jogo = steam; calc=calculator; sem igual",
        "sites_favoritos": "Escola = portal.minhaescola.com.br; ruim = não é site"}).ok
    assert apps.achar_app("jogo", apps=APPS)[0]["id"] == "steam"
    assert apps.achar_app("o jogo", apps=APPS)[0]["id"] == "steam"
    assert apps.achar_app("calc", apps=APPS)[0]["nome"] == "Calculadora"
    assert web.montar_endereco("escola") == "https://portal.minhaescola.com.br"
    assert "ruim" not in web.FAVORITOS
    abertos = []
    with trocar(web, "_abrir", abertos.append):
        r = amb.usar("abrir_site", endereco="Escola")
        assert r.ok and abertos == ["https://portal.minhaescola.com.br"]
    amb.car._desligar(amb.car.plugins["controle_pc"])
    assert apps.FAVORITOS == {} and web.FAVORITOS == {}


@com_ambiente
def test_erro_no_nucleo_nao_derruba_o_plugin(amb):
    def explode(*a, **k):
        raise FileNotFoundError("gtk-launch")
    with trocar(apps, "achar_app", explode):
        for _ in range(4):
            r = amb.usar("abrir_app", nome="steam")
            assert not r.ok and "Não achei o programa" in r.mensagem
    assert amb.car.plugins["controle_pc"].estado == mod.LIGADO


# ---------------------------------------------------------------- print explicado

def _png(caminho):
    from PySide6.QtGui import QColor, QImage
    img = QImage(3000, 1500, QImage.Format_RGB32)
    img.fill(QColor("navy"))
    assert img.save(str(caminho), "PNG")


class ClienteFalso:
    def __init__(self, resposta="Tem um erro de Python na tela: falta um parêntese."):
        self.pedidos = []
        self.messages = self
        self.resposta = resposta

    def create(self, **pedido):
        self.pedidos.append(pedido)
        bloco = types.SimpleNamespace(type="text", text=self.resposta)
        return types.SimpleNamespace(content=[bloco], usage=None)


@com_ambiente
def test_print_explicado(amb):
    cliente = ClienteFalso()
    feitos = []

    def chamar(metodo, *args):
        assert metodo == "Print"
        feitos.append(Path(args[0]))
        _png(args[0])
        return True
    falso = types.ModuleType("anthropic")
    falso.Anthropic = lambda **k: cliente
    with trocar(janelas, "chamar", chamar), mock.patch.dict(sys.modules, {"anthropic": falso}):
        r = amb.usar("explicar_tela", pergunta="que erro é esse?")
    assert r.ok and "parêntese" in r.mensagem, r.mensagem
    conteudo = cliente.pedidos[0]["messages"][0]["content"]
    assert conteudo[0]["source"]["media_type"] == "image/jpeg"
    assert "que erro é esse?" in conteudo[1]["text"]
    assert cliente.pedidos[0]["model"] == ajustes.MODELO_CONVERSA
    assert feitos and not feitos[0].exists()                 # o print foi apagado
    # reduzido para o lado máximo
    from PySide6.QtGui import QImage
    import base64
    img = QImage.fromData(base64.b64decode(conteudo[0]["source"]["data"]))
    assert max(img.width(), img.height()) == amb.modulo("print_tela").LADO_MAXIMO


@com_ambiente
def test_print_sem_extensao_ou_sem_internet(amb):
    def sem(*a):
        raise janelas.ExtensaoAusente("UnknownMethod")
    with trocar(janelas, "chamar", sem):
        r = amb.usar("explicar_tela")
    assert not r.ok and "extensão do Atlas" in r.mensagem

    class SemRede(ClienteFalso):
        def create(self, **pedido):
            raise ConnectionError("sem internet")
    falso = types.ModuleType("anthropic")
    falso.Anthropic = lambda **k: SemRede()
    with trocar(janelas, "chamar", lambda m, p: _png(p) or True), \
            mock.patch.dict(sys.modules, {"anthropic": falso}):
        r = amb.usar("explicar_tela")
    assert not r.ok and "não consegui entender" in r.mensagem
    assert amb.car.plugins["controle_pc"].erros_seguidos == 0
    assert not list((amb.base / "plugins_dados").rglob("print.png"))


# ---------------------------------------------------------------- área de transferência

@com_ambiente
def test_copiar_e_ler_pela_extensao(amb):
    guardado = {}

    def chamar(metodo, *args):
        if metodo == "CopiarArea":
            guardado["t"] = args[0]
            return True
        assert metodo == "LerArea"
        return guardado.get("t", "")
    with trocar(janelas, "chamar", chamar):
        assert amb.usar("ler_area_transferencia").mensagem == "Não tem texto copiado agora."
        r = amb.usar("copiar_texto", texto="https://g1.globo.com")
        assert r.ok and guardado["t"] == "https://g1.globo.com"
        r = amb.usar("ler_area_transferencia")
        assert r.ok and r.mensagem.endswith("https://g1.globo.com")
        guardado["t"] = "a" * 5000
        r = amb.usar("ler_area_transferencia")
        assert r.mensagem.endswith("(...)") and r.dados["tamanho"] == 5000


@com_ambiente
def test_area_sem_extensao_usa_o_x11(amb):
    def sem(*a):
        raise janelas.ExtensaoAusente("UnknownMethod")
    rodados = []

    def run(cmd, **k):
        rodados.append(k["env"]["QT_QPA_PLATFORM"])
        return subprocess.CompletedProcess(cmd, 0, stdout="copiado no X11", stderr="")
    with trocar(janelas, "chamar", sem), trocar(subprocess, "run", run):
        r = amb.usar("ler_area_transferencia")
    assert r.ok and "copiado no X11" in r.mensagem and rodados == ["xcb"]


# ---------------------------------------------------------------- ditar

@com_ambiente
def test_ditar_escreve_sem_apagar(amb):
    pedidos = []
    leitura = {"janela": {"app": "gedit"}, "itens": [
        {"n": "Documento", "p": "text", "e": True, "f": True, "c": [0, 1]}]}
    with trocar(tela, "ler", lambda app=None: leitura), trocar(tela, "_voar_ate", lambda *a, **k: None), \
            trocar(tela, "ajudante", lambda p: pedidos.append(p) or {"ok": True, "conferido": True}):
        r = amb.usar("ditar_texto", texto="Querido diário, hoje foi legal.")
        assert r.ok and r.verificado
        assert pedidos[-1]["acrescentar"] is True and pedidos[-1]["texto"].startswith("Querido")
        amb.usar("digitar_na_tela", texto="troca tudo")           # o de sempre continua trocando
        assert pedidos[-1]["acrescentar"] is False
    assert not amb.usar("ditar_texto", texto="").ok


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
