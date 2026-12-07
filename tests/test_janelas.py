"""Testes das janelas: ferramentas do executor + extensão do GNOME FALSA num D-Bus privado.

Nada aqui toca nas janelas reais do usuário nem em ~/.atlas: o dbus-daemon é só do teste, a
extensão falsa (tests/_extensao_janelas_falsa.py, python3 do sistema com gi) usa a mesma
interface do extension.js e tem janelas inventadas em memória.

    PYTHONPATH=. python -m pytest tests/test_janelas.py -q
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.ferramentas import janelas  # noqa: E402

EXTENSAO = RAIZ / "config/gnome-extensao/atlas-ilha@atlas/extension.js"
FALSA = Path(__file__).resolve().parent / "_extensao_janelas_falsa.py"


def _tem_gi_do_sistema() -> bool:
    try:
        return subprocess.run(["/usr/bin/python3", "-c", "from gi.repository import Gio"],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


precisa_dbus = pytest.mark.skipif(
    shutil.which("dbus-daemon") is None or not _tem_gi_do_sistema(),
    reason="sem dbus-daemon ou sem gi no python3 do sistema")


def janela(id_, app, titulo, monitor=0, minimizada=False, tela_cheia=False, maximizada=False,
           em_foco=False, app_id="", classe=""):
    return {"id": id_, "titulo": titulo, "app": app, "app_id": app_id, "classe": classe,
            "monitor": monitor, "minimizada": minimizada, "tela_cheia": tela_cheia,
            "maximizada": maximizada, "em_foco": em_foco, "area_de_trabalho": 0}


# monitor 0 fica à DIREITA (x=1920) e o 1 à esquerda (x=0), como na extensão falsa
JANELAS = [
    janela("101", "Google Chrome", "Minecraft speedrun - YouTube — Google Chrome", 0,
           em_foco=True, app_id="google-chrome.desktop", classe="Google-chrome"),
    janela("102", "Google Chrome", "Tarefa de matemática - Google Docs — Google Chrome", 1,
           app_id="google-chrome.desktop", classe="Google-chrome"),
    janela("103", "Discord", "#geral | Discord", 1, minimizada=True,
           app_id="discord.desktop", classe="discord"),
    janela("104", "Visual Studio Code", "atlas.py - Atlas - Visual Studio Code", 1,
           maximizada=True, app_id="code.desktop", classe="Code"),
    janela("105", "Firefox", "Wikipédia — Mozilla Firefox", 0,
           app_id="org.mozilla.firefox.desktop", classe="firefox"),
]


@pytest.fixture(autouse=True)
def isolar(tmp_path, monkeypatch):
    monkeypatch.setattr(janelas, "ARQUIVO_ANTES", tmp_path / "janelas_antes.json")
    monkeypatch.setattr(janelas, "ENDERECO", None)


@pytest.fixture
def barramento():
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--print-address", "--nofork"],
                              stdout=subprocess.PIPE, text=True)
    try:
        yield daemon.stdout.readline().strip()
    finally:
        daemon.terminate()
        daemon.wait(5)


def _ligar_falsa(endereco, pasta, lista, antiga=False):
    arq = pasta / "janelas.json"
    arq.write_text(json.dumps(lista, ensure_ascii=False))
    cmd = ["/usr/bin/python3", str(FALSA), endereco, str(arq)] + (["--antiga"] if antiga else [])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "pronto"
    return proc


@pytest.fixture
def extensao(barramento, tmp_path, monkeypatch):
    proc = _ligar_falsa(barramento, tmp_path, JANELAS)
    monkeypatch.setattr(janelas, "ENDERECO", barramento)
    try:
        yield
    finally:
        proc.terminate()
        proc.wait(5)


def estado():
    return {j["id"]: j for j in janelas.listar()}


# ----------------------------------------------------------------- escolher pelo nome (sem D-Bus)
@pytest.mark.parametrize("pedido, esperado", [
    ("o chrome", "101"),                     # o mais recente do Chrome
    ("o vídeo do youtube", "101"),
    ("o vídeo", "101"),                      # apelido: vídeo -> youtube
    ("a tarefa de matemática", "102"),
    ("o google docs", "102"),
    ("discord", "103"),
    ("o vscode", "104"),
    ("o code", "104"),
    ("firefox", "105"),
    ("a wikipedia", "105"),
    ("o navegador", "105"),                  # apelido de apps.py: navegador -> firefox primeiro
])
def test_escolher_por_nome(pedido, esperado):
    assert janelas.escolher(pedido, JANELAS)["id"] == esperado


def test_escolher_nao_inventa():
    assert janelas.escolher("spotify", JANELAS) is None
    assert janelas.escolher("o steam", JANELAS) is None
    assert janelas.escolher("", JANELAS) is None


def test_escolher_prefere_o_estado_certo():
    lista = [janela("1", "Google Chrome", "Notícias — Google Chrome"),
             janela("2", "Google Chrome", "Receita — Google Chrome", minimizada=True)]
    assert janelas.escolher("chrome", lista)["id"] == "1"
    assert janelas.escolher("chrome", lista, preferir=lambda j: j["minimizada"])["id"] == "2"


# ----------------------------------------------------------------- extensão ausente / antiga
@precisa_dbus
def test_sem_extensao_pede_para_sair_e_entrar(barramento, monkeypatch):
    monkeypatch.setattr(janelas, "ENDERECO", barramento)
    for f in (janelas.listar_janelas, janelas.minimizar_tudo, lambda: janelas.focar_janela(nome="x")):
        res = f()
        assert res.ok is False and res.mensagem == janelas.SEM_EXTENSAO


@precisa_dbus
def test_extensao_antiga_sem_janelas(barramento, tmp_path, monkeypatch):
    proc = _ligar_falsa(barramento, tmp_path, JANELAS, antiga=True)
    monkeypatch.setattr(janelas, "ENDERECO", barramento)
    try:
        assert janelas.monitores()                          # Estado ainda funciona (a ilha usa)
        res = janelas.listar_janelas()
        assert res.ok is False and res.mensagem == janelas.SEM_EXTENSAO
    finally:
        proc.terminate()
        proc.wait(5)


# ----------------------------------------------------------------- ferramentas
@precisa_dbus
def test_listar_janelas(extensao):
    res = janelas.listar_janelas()
    assert res.ok
    m = res.mensagem
    assert m.startswith("5 janelas abertas.")
    assert "No monitor direito: Google Chrome (Minecraft speedrun - YouTube), em foco" in m
    assert "No monitor esquerdo:" in m and "Visual Studio Code" in m and "maximizada" in m
    assert "Minimizadas: Discord" in m
    assert {j["id"]: j["lado"] for j in res.dados}["104"] == "esquerdo"


@precisa_dbus
def test_focar_minimizar_restaurar(extensao):
    res = janelas.focar_janela(nome="discord")
    assert res.ok and "Discord" in res.mensagem
    e = estado()
    assert e["103"]["em_foco"] and not e["103"]["minimizada"]

    res = janelas.minimizar_janela(nome="")                  # sem nome: a janela em foco
    assert res.ok and estado()["103"]["minimizada"]
    assert res.desfazer().ok and not estado()["103"]["minimizada"]

    janelas.minimizar_janela(nome="o discord")
    res = janelas.restaurar_janela(nome="discord")
    assert res.ok and not estado()["103"]["minimizada"]

    res = janelas.focar_janela(nome="spotify")
    assert not res.ok and "spotify" in res.mensagem


@precisa_dbus
def test_tela_cheia_e_maximizar(extensao):
    res = janelas.tela_cheia(nome="o vídeo do youtube")      # sem 'liga': alterna
    assert res.ok and estado()["101"]["tela_cheia"]
    res = janelas.tela_cheia(nome="youtube", liga=True)
    assert res.ok and "já está" in res.mensagem
    res = janelas.tela_cheia()                               # sem nome: a em foco (o vídeo)
    assert res.ok and not estado()["101"]["tela_cheia"]

    res = janelas.maximizar_janela(nome="firefox", liga=True)
    assert res.ok and estado()["105"]["maximizada"]
    res = janelas.maximizar_janela(nome="code")              # já maximizado: alterna para desligar
    assert res.ok and not estado()["104"]["maximizada"]


@precisa_dbus
def test_mover_para_monitor(extensao):
    res = janelas.mover_janela_monitor(lado="esquerdo", nome="firefox")
    assert res.ok and "esquerdo" in res.mensagem and estado()["105"]["monitor"] == 1
    res = janelas.mover_janela_monitor(lado="esquerdo", nome="firefox")
    assert res.ok and "já está" in res.mensagem
    res = janelas.mover_janela_monitor(lado="outro", nome="firefox")
    assert res.ok and estado()["105"]["monitor"] == 0


@precisa_dbus
def test_fechar_janela(extensao):
    res = janelas.fechar_janela(nome="a wikipedia")
    assert res.ok and "Firefox" in res.mensagem
    assert "105" not in estado()
    assert janelas._verificar_fechada(res)


@precisa_dbus
def test_minimizar_tudo_e_voltar(extensao):
    res = janelas.minimizar_tudo()
    assert res.ok and "4 janelas" in res.mensagem           # o Discord já estava minimizado
    assert all(j["minimizada"] for j in estado().values())
    guardado = json.loads(janelas.ARQUIVO_ANTES.read_text())
    assert {j["id"] for j in guardado["janelas"]} == {"101", "102", "104", "105"}

    res = janelas.minimizar_tudo()                           # de novo: não apaga a lista
    assert res.ok and "Já estava" in res.mensagem
    assert len(json.loads(janelas.ARQUIVO_ANTES.read_text())["janelas"]) == 4

    res = janelas.restaurar_janelas_de_antes()
    assert res.ok and res.mensagem.startswith("Voltei 4 janelas")
    e = estado()
    assert e["103"]["minimizada"]                            # o que já estava minimizado fica
    assert not any(e[i]["minimizada"] for i in ("101", "102", "104", "105"))


@precisa_dbus
def test_vou_sair_minimiza_menos_o_atlas(extensao, monkeypatch):
    from hud.chegada import ferramentas as chegada
    import hud.chegada.controle as controle_mod

    class ControleFalso:
        fora_de_casa = False

        def sair(self):
            self.fora_de_casa = True

    falso = ControleFalso()
    monkeypatch.setattr(controle_mod, "controle", lambda: falso)
    monkeypatch.setattr(chegada, "pausar_midia", lambda: None)   # não pausa a música de verdade
    duet = next(k for k, j in estado().items() if not j["minimizada"])
    monkeypatch.setattr(chegada, "_do_atlas", lambda j: j["id"] == duet)
    res = chegada.vou_sair()
    assert res.ok and falso.fora_de_casa
    assert all(j["minimizada"] for k, j in estado().items() if k != duet)
    assert not estado()[duet]["minimizada"]


def test_duet_e_do_atlas():
    from hud.chegada.ferramentas import _do_atlas
    assert _do_atlas({"titulo": "Claude Duet - Claude - Google Chrome"})
    assert not _do_atlas({"titulo": "Netflix - Google Chrome"})


def test_registro_tem_as_ferramentas(tmp_path):
    from executor.contrato import Nivel
    from executor.registro import MODULOS, Registro
    # quem registra no Atlas é o plugin obrigatório "controle_pc" (o núcleo só de reserva)
    assert "executor.ferramentas.janelas" not in MODULOS
    r = Registro(pasta_dados=tmp_path, modulos=["executor.ferramentas.janelas"])
    nomes = {"listar_janelas", "focar_janela", "minimizar_janela", "restaurar_janela",
             "tela_cheia", "maximizar_janela", "mover_janela_monitor", "minimizar_tudo",
             "restaurar_janelas_de_antes", "fechar_janela", "listar_apps_instalados"}
    assert nomes <= set(r.ferramentas)
    assert r.ferramentas["fechar_janela"].nivel == Nivel.AVISA
    assert all(r.ferramentas[n].nivel == Nivel.LIVRE for n in nomes - {"fechar_janela"})


# ----------------------------------------------------------------- apps instalados
def test_listar_apps_instalados(tmp_path, monkeypatch):
    from executor.ferramentas import apps
    pasta = tmp_path / "applications"
    pasta.mkdir()

    def desktop(nome, cats):
        (pasta / f"{nome.lower().replace(' ', '-')}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName={nome}\nExec={nome.lower()}\nCategories={cats}\n")

    for i in range(8):
        desktop(f"Jogo {i}", "Game;")
    desktop("Steam", "Game;")
    desktop("Google Chrome", "Network;WebBrowser;")
    desktop("Spotify", "Audio;Music;")
    desktop("Coisa", "")
    original = apps.listar_apps
    monkeypatch.setattr(apps, "listar_apps", lambda pastas=None: original([pasta]))

    res = janelas.listar_apps_instalados()
    assert res.ok and res.mensagem.startswith("Tem 12 apps instalados.")
    assert "Jogos: Jogo 0" in res.mensagem and "e mais 3" in res.mensagem
    assert "Internet: Google Chrome." in res.mensagem
    assert "Música e vídeo: Spotify." in res.mensagem and "Outros: Coisa." in res.mensagem

    res = janelas.listar_apps_instalados(tipo="jogos")
    assert res.ok and "Steam" in res.mensagem and len(res.dados["jogos"]) == 9
    assert not janelas.listar_apps_instalados(tipo="naves").ok


# ----------------------------------------------------------------- o JS da extensão
def test_interface_da_extensao():
    texto = EXTENSAO.read_text()
    xml = re.search(r"const INTERFACE = `(.*?)`;", texto, re.S).group(1)
    for metodo in ("Estado", "ListarJanelas", "Focar", "Minimizar", "Restaurar", "TelaCheia",
                   "Maximizar", "MoverParaMonitor", "Fechar", "MinimizarTudo", "RestaurarTudo"):
        assert f'<method name="{metodo}">' in xml
        assert re.search(rf"^    {metodo}\(", texto, re.M), f"falta {metodo} no ServicoIlha"
    assert '<signal name="Mudou">' in xml and '<signal name="JanelasMudaram">' in xml
    meta = json.loads((EXTENSAO.parent / "metadata.json").read_text())
    assert meta["uuid"] == "atlas-ilha@atlas" and meta["shell-version"] == ["50"]


@pytest.mark.skipif(shutil.which("node") is None, reason="sem node")
def test_js_da_extensao_valido(tmp_path):
    copia = tmp_path / "extension.mjs"          # .mjs: o node lê como ESM, igual ao GNOME 45+
    copia.write_text(EXTENSAO.read_text())
    r = subprocess.run(["node", "--check", str(copia)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr


def test_raciocinio_do_haiku_nao_vira_voz():
    from cerebro.ferramentas_haiku import _narracao
    assert _narracao("Boa noite é despedida, então chamo a rotina.")
    assert _narracao("Chamando a ferramenta de dormir.")
    assert not _narracao("Boa noite, dorme bem.")
    assert not _narracao("Abrindo o Terraria.")
