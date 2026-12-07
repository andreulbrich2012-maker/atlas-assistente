"""Testes dos olhos do Atlas (tela.py + _atspi_ajudante.py) com dados falsos.

Nada aqui usa o AT-SPI de verdade nem clica em nada: o ajudante (subprocesso) e a extensão
do GNOME são trocados por funções falsas.

    PYTHONPATH=. python -m pytest tests/test_tela.py -q
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.ferramentas import _atspi_ajudante as aj  # noqa: E402
from executor.ferramentas import tela  # noqa: E402

JANELA = {"app_i": 3, "frame_i": 0, "app": "gnome-text-editor", "pid": 42, "toolkit": "GTK",
          "titulo": "Notas", "ativa": True, "filhos": 1}


def item(c, p, n, a=False, e=False, f=False, k=False, x=10, y=20, w=30, h=10):
    return {"c": c, "p": p, "n": n, "x": x, "y": y, "w": w, "h": h, "a": a, "e": e, "f": f, "k": k}


ITENS = [
    item([0], "push button", "Fechar", a=True),
    item([1], "push button", "Salvar como", a=True),
    item([2], "push button", "Salvar", a=True, x=100, y=50, w=40, h=20),
    item([3], "label", "Configurações"),
    item([4], "entry", "Buscar", e=True, f=True),
    item([5], "push button", "Excluir arquivo", a=True),
    item([6], "toggle button", "Remote Control", a=True, k=True),
]


class Falso:
    """Ajudante AT-SPI falso: guarda os pedidos e responde o combinado."""

    def __init__(self, itens=ITENS, janela=JANELA, acionar=None):
        self.itens, self.janela = itens, janela
        self.pedidos = []
        self.resp_acionar = acionar or {"ok": True, "acao": "click"}

    def __call__(self, pedido, tempo=None):
        self.pedidos.append(pedido)
        if pedido["cmd"] == "ler":
            return {"ok": True, "janela": dict(self.janela), "itens": [dict(i) for i in self.itens],
                    "cortado": False}
        if pedido["cmd"] in ("acionar", "digitar"):
            return dict(self.resp_acionar)
        return {"ok": False, "erro": "pedido"}


@pytest.fixture
def falso(monkeypatch):
    f = Falso()
    monkeypatch.setattr(tela, "ajudante", f)
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    monkeypatch.setattr(tela, "animar_cursor", lambda x, y, clicar=True: 0.0)
    return f


# ------------------------------------------------------------------ funções puras do ajudante
def test_normalizar_igual_ao_comum():
    from executor.ferramentas._comum import normalizar
    for t in ("Configurações!", "  Remote   Control · Conectado ", "ÓRION (ponte + relíquias)"):
        assert aj.normalizar(t) == normalizar(t)


def test_acao_clique_prefere_click_e_ignora_resto():
    assert aj.acao_clique(["showContextMenu", "click"]) == 1
    assert aj.acao_clique(["press", "jump"]) == 0
    assert aj.acao_clique(["default.activate", "window.close"]) == 0
    assert aj.acao_clique(["clipboard.copy", "menu.popup"]) == -1


def test_eh_clicavel():
    assert aj.eh_clicavel("push button", [])
    assert aj.eh_clicavel("toggle button", ["click"])
    # o GTK4 pendura as actions da janela no frame/painel: não é clicável
    assert not aj.eh_clicavel("frame", ["window.close", "default.activate"])
    assert not aj.eh_clicavel("panel", ["overview.open"])
    assert not aj.eh_clicavel("label", ["clipboard.copy", "link.open"])
    # papel desconhecido com click conta
    assert aj.eh_clicavel("custom widget", ["click"])


def test_senha_nunca_entra():
    assert aj.eh_senha("password text")
    assert not aj.eh_clicavel("password text", ["activate"])
    assert not aj.vale_listar("password text", "Senha", False, True, "", set())


def test_vale_listar_sem_duplicados_e_sem_rotulo_do_botao():
    vistos = set()
    assert aj.vale_listar("push button", "Criar", True, False, "", vistos)
    vistos |= {("push button", "Criar"), ("", "criar")}
    assert not aj.vale_listar("push button", "Criar", True, False, "", vistos)   # repetido
    assert not aj.vale_listar("label", "Criar", False, False, "", vistos)        # mesmo texto
    # rótulo dentro do link "Atlas ... Em execução"
    assert not aj.vale_listar("static", "Em execução", False, False, "atlas em execucao", set())
    assert not aj.vale_listar("panel", "Barra lateral", False, False, "", set())  # estrutura
    assert aj.vale_listar("heading", "Navegação", False, False, "", set())
    assert not aj.vale_listar("label", "   ", False, False, "", set())


def test_nota_janela():
    assert aj.nota_janela("ptyxis", "ptyxis", "") == 1.0
    assert aj.nota_janela("claude", "claude-desktop", "Claude") == 1.0
    assert aj.nota_janela("chrome", "Google Chrome", "x") >= 0.8
    assert aj.nota_janela("youtube", "Google Chrome", "Vídeo - YouTube") > 0
    assert aj.nota_janela("discord", "ptyxis", "Terminal") == 0.0


def test_ajudante_sem_gi_responde_json(tmp_path):
    """O ajudante rodado com um python sem gi (o do .venv) devolve erro sem_atspi em JSON."""
    import importlib.util
    if importlib.util.find_spec("gi") is not None:
        pytest.skip("este python tem gi")
    proc = subprocess.run([sys.executable, "-I", str(tela.AJUDANTE)], input='{"cmd": "ler"}',
                          capture_output=True, text=True, timeout=20)
    resp = json.loads(proc.stdout.strip().splitlines()[-1])
    assert resp["ok"] is False and resp["erro"] == "sem_atspi"


# ------------------------------------------------------------------ ler
def test_ler_janela_texto_curto(falso):
    r = tela.ler_janela()
    assert r.ok
    linhas = r.mensagem.splitlines()
    assert linhas[0].startswith("Janela Notas (gnome-text-editor). 7 itens")
    assert "e1 botão Fechar" in linhas
    assert "e5 campo Buscar*" in linhas
    assert "e7 botão-liga Remote Control (ligado)" in linhas
    assert falso.pedidos[0]["cmd"] == "ler" and falso.pedidos[0]["limite"] == tela.LIMITE


def test_ler_corta_nome_comprido(monkeypatch):
    longo = "Jogos para Steam com Blender Em execução Remote Control · Conectado e mais um monte"
    monkeypatch.setattr(tela, "ajudante", Falso(itens=[item([0], "link", longo, a=True)]))
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    r = tela.ler_janela("claude")
    linha = r.mensagem.splitlines()[1]
    assert len(linha) < 90 and linha.endswith("...")


def test_arvore_vazia_do_claude_avisa_como_ativar(monkeypatch):
    jan = dict(JANELA, app="claude-desktop", toolkit="Chromium", titulo="Claude")
    monkeypatch.setattr(tela, "ajudante", Falso(itens=[], janela=jan))
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    r = tela.ler_janela("claude")
    assert not r.ok and r.mensagem == tela.SEM_ARVORE_CLAUDE


def test_arvore_vazia_de_outro_chromium(monkeypatch):
    jan = dict(JANELA, app="Discord", toolkit="Chromium", titulo="Discord")
    monkeypatch.setattr(tela, "ajudante", Falso(itens=[], janela=jan))
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    r = tela.ler_janela("discord")
    assert not r.ok and "acessibilidade" in r.mensagem and "Discord" in r.mensagem


def test_sem_atspi(monkeypatch):
    monkeypatch.setattr(tela, "ajudante", lambda p, tempo=None: {"ok": False, "erro": "sem_atspi"})
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    assert tela.ler_janela().mensagem == tela.SEM_ATSPI


def test_ler_usa_o_titulo_da_extensao(monkeypatch):
    f = Falso()
    monkeypatch.setattr(tela, "ajudante", f)
    ext = [{"id": "1", "titulo": "Notas", "app": "Editor de Texto", "em_foco": True},
           {"id": "2", "titulo": "Terminal", "app": "Ptyxis", "em_foco": False}]
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: ext)
    tela.ler_janela()
    assert f.pedidos[0]["titulo"] == "Notas"
    tela.ler_janela("terminal")
    assert f.pedidos[1]["titulo"] == "Terminal" and f.pedidos[1]["app"] == "terminal"


# ------------------------------------------------------------------ achar
def test_achar_exato_antes_de_parcial():
    assert tela.achar("salvar", ITENS)["n"] == "Salvar"
    assert tela.achar("SALVAR COMO", ITENS)["n"] == "Salvar como"
    assert tela.achar("configuracoes", ITENS)["n"] == "Configurações"
    assert tela.achar("excluir", ITENS)["n"] == "Excluir arquivo"
    assert tela.achar("remote", ITENS)["n"] == "Remote Control"
    assert tela.achar("nada disso", ITENS) is None
    assert tela.achar("", ITENS) is None
    # filtro: só clicáveis
    assert tela.achar("configuracoes", ITENS, so=lambda it: it["a"]) is None


def test_posicao_janela_e_centro():
    assert tela.posicao_janela(None) is None
    assert tela.posicao_janela({"titulo": "x"}) is None
    assert tela.posicao_janela({"x": 100, "y": 200}) == (100, 200)
    assert tela.posicao_janela({"retangulo": {"x": 5, "y": 6, "largura": 1, "altura": 1}}) == (5, 6)
    it = item([0], "push button", "Ok", x=10, y=20, w=30, h=10)
    assert tela.centro_na_tela(it, (100, 200)) == (125, 225)
    assert tela.centro_na_tela(it, None) is None
    assert tela.centro_na_tela(dict(it, w=0), (1, 1)) is None


def test_arriscado():
    assert tela.arriscado("Excluir arquivo")
    assert tela.arriscado("Enviar")
    assert tela.arriscado("Finalizar compra")
    assert not tela.arriscado("Salvar")
    assert not tela.arriscado("Reenviado")      # palavra inteira só


# ------------------------------------------------------------------ clicar
def test_clicar_aciona_pela_acessibilidade(falso):
    r = tela.clicar_na_tela("salvar")
    assert r.ok and r.mensagem == "Cliquei em Salvar."
    acionar = falso.pedidos[-1]
    assert acionar["cmd"] == "acionar" and acionar["c"] == [2] and acionar["n"] == "Salvar"
    assert acionar["alvo"]["pid"] == 42


def test_clicar_pelo_id_da_leitura(falso):
    tela.ler_janela()
    r = tela.clicar_na_tela("e2")
    assert r.ok and falso.pedidos[-1]["n"] == "Salvar como"


def test_clicar_recusa_botao_arriscado(falso):
    r = tela.clicar_na_tela("excluir arquivo")
    assert not r.ok and "você clique" in r.mensagem
    assert all(p["cmd"] != "acionar" for p in falso.pedidos)


def test_clicar_nao_achou(falso):
    r = tela.clicar_na_tela("botão que não existe")
    assert not r.ok and "Não achei" in r.mensagem


def test_clicar_erro_do_app(monkeypatch):
    monkeypatch.setattr(tela, "ajudante", Falso(acionar={"ok": False, "erro": "mudou",
                                                          "mensagem": "A tela mudou antes do clique."}))
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    monkeypatch.setattr(tela, "animar_cursor", lambda *a, **k: 0.0)
    r = tela.clicar_na_tela("salvar")
    assert not r.ok and "mudou" in r.mensagem


def test_cursor_do_atlas_antes_do_clique(monkeypatch):
    """Com a posição da janela, o cursor voa até o centro do botão, espera, e só então clica."""
    ordem = []
    f = Falso()

    def ajudante(pedido, tempo=None):
        ordem.append(pedido["cmd"])
        return f(pedido)

    chamadas = []

    def chamar(metodo, *args):
        chamadas.append((metodo, args))
        ordem.append(metodo)
        return 250

    dormiu = []
    monkeypatch.setattr(tela, "ajudante", ajudante)
    monkeypatch.setattr(tela, "_janelas_extensao",
                        lambda: [{"id": "1", "titulo": "Notas", "app": "Editor", "em_foco": True,
                                  "x": 1000, "y": 300}])
    monkeypatch.setattr(tela._janelas, "chamar", chamar)
    monkeypatch.setattr(tela.time, "sleep", lambda s: dormiu.append(s))
    r = tela.clicar_na_tela("salvar")
    assert r.ok
    assert chamadas == [("CursorIr", (1000 + 100 + 20, 300 + 50 + 10, True))]
    assert dormiu == [0.25]
    assert ordem == ["ler", "CursorIr", "acionar"]


def test_sem_cursor_clica_igual(monkeypatch):
    def chamar(metodo, *args):
        raise tela._janelas.ExtensaoAusente("org.freedesktop.DBus.Error.UnknownMethod")

    f = Falso()
    monkeypatch.setattr(tela, "ajudante", f)
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [{"titulo": "Notas", "em_foco": True,
                                                             "x": 0, "y": 0}])
    monkeypatch.setattr(tela._janelas, "chamar", chamar)
    assert tela.animar_cursor(1, 2) == 0.0
    r = tela.clicar_na_tela("salvar")
    assert r.ok and f.pedidos[-1]["cmd"] == "acionar"


def test_cursor_espera_tem_teto(monkeypatch):
    monkeypatch.setattr(tela._janelas, "chamar", lambda *a: 60000)
    assert tela.animar_cursor(1, 2) == tela.ESPERA_CURSOR_MAX


# ------------------------------------------------------------------ digitar
def test_digitar_no_campo(falso):
    r = tela.digitar_na_tela("buscar", "receita de bolo")
    assert r.ok and r.mensagem == "Escrevi no campo Buscar."
    p = falso.pedidos[-1]
    assert p["cmd"] == "digitar" and p["texto"] == "receita de bolo" and p["c"] == [4]


def test_digitar_sem_nome_usa_o_campo_em_foco(falso):
    assert tela.digitar_na_tela("", "oi").ok
    assert falso.pedidos[-1]["n"] == "Buscar"


def test_digitar_nunca_em_senha(monkeypatch):
    itens = [item([0], "password text", "Senha", e=True, f=True)]
    f = Falso(itens=itens)
    monkeypatch.setattr(tela, "ajudante", f)
    monkeypatch.setattr(tela, "_janelas_extensao", lambda: [])
    r = tela.digitar_na_tela("senha", "123")
    assert not r.ok
    assert all(p["cmd"] != "digitar" for p in f.pedidos)


def test_digitar_em_botao_nao(falso):
    r = tela.digitar_na_tela("salvar", "x")
    assert not r.ok


# ------------------------------------------------------------------ registro
def test_ferramentas_registradas(tmp_path):
    from executor.registro import Registro
    reg = Registro(pasta_dados=tmp_path, modulos=["executor.ferramentas.tela"])
    assert {"ler_janela", "clicar_na_tela", "digitar_na_tela"} <= set(reg.ferramentas)
    nomes = [t["name"] for t in reg.para_api()]
    assert "clicar_na_tela" in nomes


def test_ponto_pela_tela_so_quando_confiavel(monkeypatch):
    it = item([2], "push button", "Salvar", x=100, y=50, w=40, h=20)
    chromium = {"janela": dict(JANELA, toolkit="Chromium"), "itens": [it], "pos": None}
    gtk = {"janela": dict(JANELA, toolkit="GTK"), "itens": [it], "pos": None}

    def resp(r):
        monkeypatch.setattr(tela, "ajudante", lambda p, tempo=None: dict(r, ok=True))

    resp({"x": 600, "y": 450, "w": 40, "h": 20})            # XWayland: coordenada de verdade
    assert tela.ponto_pela_tela(it, chromium) == (620, 460)
    resp({"x": 0, "y": 0, "w": 40, "h": 20})                # GTK4 no Wayland: 0,0 não serve
    assert tela.ponto_pela_tela(it, gtk) is None
    resp({"x": 100, "y": 50, "w": 40, "h": 20})             # igual à da janela: só confia no Chromium
    assert tela.ponto_pela_tela(it, gtk) is None
    assert tela.ponto_pela_tela(it, chromium) == (120, 60)
    monkeypatch.setattr(tela, "ajudante", lambda p, tempo=None: {"ok": False})
    assert tela.ponto_pela_tela(it, chromium) is None
