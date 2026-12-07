"""Plugin Qualquer MCP e a ponte MCP (plugins/exemplos/qualquer_mcp/ponte.py), sem rede:
servidor MCP de teste por comando (mcp_exemplo) e servidor HTTP + OAuth falso em 127.0.0.1."""
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

from config import ajustes                                   # noqa: E402
from executor.contrato import Nivel                          # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402
from plugins.mcp_cliente import cliente                      # noqa: E402
from mcp_falso import ServidorFalso, abrir_navegador_falso, EXEMPLOS   # noqa: E402

PONTE = EXEMPLOS / "qualquer_mcp" / "ponte.py"
EXEMPLO = f"{sys.executable} {EXEMPLOS / 'mcp_exemplo' / 'servidor.py'}"


def carregar_ponte():
    spec = importlib.util.spec_from_file_location("ponte_teste", PONTE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ponte = carregar_ponte()


@pytest.fixture
def falso():
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    yield s
    s.fechar()


def rodar(*args, env=None):
    """A ponte como processo (como o Atlas sobe), já com initialize feito."""
    antigo = dict(os.environ)
    os.environ.update(env or {})
    try:
        c = cliente(comando=sys.executable, args=[str(PONTE), *args], tempo=15)
    finally:
        os.environ.clear()
        os.environ.update(antigo)
    c.iniciar()
    return c


# ------------------------------------------------------------------ ponte por comando

def test_repassa_um_servidor_por_comando(tmp_path):
    c = rodar("--dados", str(tmp_path), "--servidor", EXEMPLO)
    try:
        assert [t["name"] for t in c.listar()] == ["somar", "repetir", "enviar_recado"]
        assert c.chamar("somar", {"a": 2, "b": 5}) == (True, "2 + 5 = 7")
    finally:
        c.fechar()
    guardado = json.loads((tmp_path / "ferramentas_mcp.json").read_text())
    assert guardado["servidor"] == EXEMPLO and len(guardado["ferramentas"]) == 3


def test_varias_conexoes_se_e_so_ler(tmp_path):
    c = rodar("--dados", str(tmp_path), "--so-ler", "true",
              "--servidor", EXEMPLO, "--id", "a", "--nome", "A",
              "--servidor", EXEMPLO, "--id", "b", "--nome", "B", "--se", "local=local",
              "--servidor", EXEMPLO, "--id", "c", "--nome", "C", "--se", "false")
    try:
        nomes = [t["name"] for t in c.listar()]
        assert nomes == ["a_repetir", "b_repetir", "ver_conexoes"], nomes
        assert c.chamar("b_repetir", {"texto": "oi"}) == (True, "oi")
        ok, texto = c.chamar("a_somar", {"a": 1, "b": 1})        # fora no modo só ler
        assert not ok and "só ler" in texto
        assert "A: conectado" in c.chamar("ver_conexoes")[1]
    finally:
        c.fechar()


def test_erros_claros(tmp_path):
    c = rodar("--dados", str(tmp_path), "--servidor", "programa-que-nao-existe-zz --x")
    try:
        with pytest.raises(Exception, match="Não achei o programa programa-que-nao-existe-zz"):
            c.listar()
    finally:
        c.fechar()
    c = rodar("--dados", str(tmp_path), "--servidor", "npx -y nada", "--id", "n")
    try:                                     # sem Node: dica de instalar (se não tiver npx)
        if not __import__("shutil").which("npx"):
            with pytest.raises(Exception, match="Node.js"):
                c.listar()
    finally:
        c.fechar()
    c = rodar("--dados", str(tmp_path), "--servidor", "", "--oauth")
    try:
        with pytest.raises(Exception, match="Configurar"):
            c.listar()
    finally:
        c.fechar()


def test_opcional_sem_nada_ligado():
    c = rodar("--opcional", "--servidor", EXEMPLO, "--se", "false")
    try:
        assert c.listar() == []
    finally:
        c.fechar()


def test_token_nao_vai_para_o_servidor_comando(tmp_path):
    ponte.montar(["--dados", str(tmp_path), "--servidor", EXEMPLO, "--token-env", "MEU_TOKEN"])
    assert "ATLAS_PONTE_TOKEN" not in os.environ



def test_frases_sem_nome_do_servico(tmp_path, monkeypatch):
    """Sem --nome: 'do servidor MCP', nunca 'de o servidor MCP' nem 'servidor servidor'."""
    c = ponte.Conexao({"servidor": "http://127.0.0.1:9/mcp", "oauth": True}, tmp_path, 5)
    assert "conta do servidor MCP" in str(c.traduzir(Exception("HTTP 401")))
    c = ponte.Conexao({"servidor": "http://127.0.0.1:9/mcp"}, tmp_path, 5)
    assert str(c.traduzir(Exception("HTTP 401"))).startswith("Falta o token do servidor MCP.")
    assert str(c.traduzir(Exception("x"))).startswith("O servidor MCP deu erro")

    def falha(**_):
        raise ponte.mcp_cliente.ErroMCP("saiu")
    monkeypatch.setattr(ponte.mcp_cliente, "cliente", falha)
    for nome, frase in (("", "O servidor MCP não abriu"), ("Notion", "O servidor de Notion não abriu")):
        c = ponte.Conexao({"servidor": f"{sys.executable} -c pass", "nome": nome}, tmp_path, 5)
        with pytest.raises(ponte.Falha, match=frase):
            c.conectar()


# ------------------------------------------------------------------ ponte por URL

def test_token_bearer_e_basic(tmp_path, falso):
    c = rodar("--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--id", "x",
              env={"ATLAS_PONTE_TOKEN_X": "tok-ok"})
    try:
        nomes = [t["name"] for t in c.listar()]
        assert nomes == ["search_items", "create_item", "delete_item"]
        assert c.chamar("search_items", {"q": "a"}) == (True, '/mcp:search_items:{"q": "a"}')
    finally:
        c.fechar()
    assert all(a == "Bearer tok-ok" for _, a, _ in falso.chamadas)

    falso.tokens = {"Basic " + __import__("base64").b64encode(b"eu@x.com:segredo").decode()}
    c = rodar("--servidor", falso.url("/mcp"), "--id", "jira", "--basico", "eu@x.com",
              env={"ATLAS_PONTE_TOKEN_JIRA": "segredo"})
    try:
        assert len(c.listar()) == 3
    finally:
        c.fechar()


def test_token_errado_e_sem_token(tmp_path, falso):
    c = rodar("--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--nome", "Linear",
              "--ajuda-token", "Crie em Settings.", env={"ATLAS_PONTE_TOKEN": "errado"})
    try:
        with pytest.raises(Exception, match="Linear não aceitou o token.*Crie em Settings"):
            c.listar()
    finally:
        c.fechar()
    c = rodar("--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--nome", "Linear")
    try:
        with pytest.raises(Exception, match="Falta o token de Linear"):
            c.listar()
    finally:
        c.fechar()
    c = rodar("--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--nome", "Google",
              "--cliente-id", "")
    try:
        with pytest.raises(Exception, match="Falta criar o app de Google"):
            c.listar()
    finally:
        c.fechar()
    assert len(falso.chamadas) == 2              # sem app: nem tenta a rede


def test_app_local_fechado(tmp_path):
    c = rodar("--servidor", "http://127.0.0.1:9/mcp", "--nome", "Figma")
    try:
        with pytest.raises(Exception, match="Figma não está aberto neste PC"):
            c.listar()
    finally:
        c.fechar()


def test_login_oauth_com_registro_automatico(tmp_path, falso):
    falso.tokens = {"Bearer outro"}
    p = ponte.montar(["--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--id", "notion",
                      "--nome", "Notion", "--oauth"], abrir=abrir_navegador_falso)
    lista = p.listar()                                       # sem login: só entrar
    assert [t["name"] for t in lista] == ["entrar_na_conta", "ver_conexoes"]
    r = p.chamar("entrar_na_conta", {})
    assert not r["isError"], r
    assert "Pronto, entrei na sua conta de Notion" in r["content"][0]["text"]
    assert "desliga e liga" in r["content"][0]["text"]       # primeira vez: recarregar
    assert falso.registros[0]["token_endpoint_auth_method"] == "none"
    aut = falso.autorizacoes[0]
    assert aut["client_id"] == "cli-dcr" and aut["code_challenge_method"] == "S256"
    assert aut["resource"] == falso.url("/mcp") and aut["scope"] == "ler escrever"
    arq = tmp_path / "conta_notion.json"
    assert stat.S_IMODE(arq.stat().st_mode) == 0o600
    assert json.loads(arq.read_text())["access_token"] == "tok-oauth-1"
    p.fechar()

    # o Atlas religa o plugin: a ponte nova já usa o token guardado
    c = rodar("--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--id", "notion",
              "--nome", "Notion", "--oauth")
    try:
        nomes = [t["name"] for t in c.listar()]
        assert nomes == ["search_items", "create_item", "delete_item", "entrar_na_conta"]
        assert c.chamar("create_item", {"title": "x"})[0]
    finally:
        c.fechar()
    assert falso.chamadas[-1][1] == "Bearer tok-oauth-1"


def test_renova_o_token_vencido(tmp_path, falso):
    p = ponte.montar(["--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--oauth"],
                     abrir=abrir_navegador_falso)
    p.listar()
    p.chamar("entrar_na_conta", {})
    p.fechar()
    arq = tmp_path / "conta_mcp.json"
    info = json.loads(arq.read_text())
    info["expira_em"] = 1                                    # venceu
    arq.write_text(json.dumps(info))
    falso.tokens = {"Bearer tok-renovado"}
    p = ponte.montar(["--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--oauth"])
    assert len(p.listar()) == 4, p.listar()
    assert falso.trocas[-1]["grant_type"] == "refresh_token"
    p.fechar()


def test_app_proprio_sem_registro(tmp_path, falso):
    falso.dcr = False
    falso.tokens = {"Bearer nada"}
    os.environ["ATLAS_PONTE_SEGREDO_GMAIL"] = "segredo-app"
    p = ponte.montar(["--dados", str(tmp_path),
                      "--servidor", falso.url("/gmail/mcp"), "--id", "gmail", "--nome", "Gmail",
                      "--grupo", "google", "--cliente-id", "meu-app",
                      "--servidor", falso.url("/drive/mcp"), "--id", "drive", "--nome", "Drive",
                      "--grupo", "google", "--cliente-id", "meu-app"],
                     abrir=abrir_navegador_falso)
    assert "ATLAS_PONTE_SEGREDO_GMAIL" not in os.environ
    entrar = [t for t in p.listar() if t["name"] == "entrar_na_conta"]
    assert len(entrar) == 1 and entrar[0]["inputSchema"]["properties"] == {}   # um login só
    r = p.chamar("entrar_na_conta", {})
    assert not r["isError"], r
    assert falso.registros == []                             # não tentou registrar
    assert falso.trocas[-1]["client_id"] == "meu-app"
    assert falso.trocas[-1]["client_secret"] == "segredo-app"
    assert "resource" not in falso.trocas[-1]                # vários servidores: sem resource
    nomes = [t["name"] for t in p.listar()]
    assert "gmail_search_items" in nomes and "drive_delete_item" in nomes
    r = p.chamar("drive_search_items", {"q": "trabalho"})
    assert r["content"][0]["text"] == '/drive/mcp:search_items:{"q": "trabalho"}'
    p.fechar()


def test_servico_que_recusa_o_atlas(tmp_path, falso):
    falso.tokens = {"Bearer x"}
    falso.recusar_registro = True
    p = ponte.montar(["--dados", str(tmp_path), "--servidor", falso.url("/mcp"), "--nome", "Canva",
                      "--oauth"], abrir=abrir_navegador_falso)
    p.listar()
    r = p.chamar("entrar_na_conta", {})
    assert r["isError"] and "só libera apps aprovados" in r["content"][0]["text"]
    p.fechar()


def test_sem_rede_usa_a_lista_guardada(tmp_path, falso):
    c = rodar("--dados", str(tmp_path), "--servidor", falso.url("/mcp"), env={"ATLAS_PONTE_TOKEN": "tok-ok"})
    c.listar()
    c.fechar()
    url = falso.url("/mcp")
    falso.fechar()                                           # caiu a internet
    c = rodar("--dados", str(tmp_path), "--servidor", url, env={"ATLAS_PONTE_TOKEN": "tok-ok"})
    try:
        assert len(c.listar()) == 3                          # o plugin liga mesmo assim
        ok, texto = c.chamar("search_items", {})
        assert not ok and "não está aberto" in texto            # (endereço local, no teste)
    finally:
        c.fechar()
    falso.http = type("Nada", (), {"shutdown": lambda s: None, "server_close": lambda s: None})()


# ------------------------------------------------------------------ o plugin no Atlas

@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: True, pastas_oficiais=[EXEMPLOS])
    car.descobrir()
    yield car
    for info in list(car.plugins.values()):
        car._desligar(info)


def test_plugin_vem_desligado_e_liga_pela_configuracao(amb):
    info = amb.plugins["qualquer_mcp"]
    assert info.estado != mod.LIGADO and not info.obrigatorio
    r = amb.ligar("qualquer_mcp", aceitar_permissoes=True)
    assert not r.ok and "Configurar" in amb.plugins["qualquer_mcp"].erro
    assert amb.salvar_config("qualquer_mcp", {"servidor": EXEMPLO, "nome_servico": "Teste"}).ok
    amb.plugins["qualquer_mcp"].estado = mod.DESLIGADO
    r = amb.ligar("qualquer_mcp", aceitar_permissoes=True)
    assert r.ok, amb.plugins["qualquer_mcp"].erro
    f = amb.registro.ferramentas
    assert f["mcp_enviar_recado"].nivel == Nivel.CONFIRMA
    assert f["mcp_repetir"].nivel == Nivel.LIVRE
    assert amb.registro.executar("mcp_somar", {"a": 1, "b": 2}).mensagem == "1 + 2 = 3"
    assert amb.salvar_config("qualquer_mcp", {"so_ler": True}).ok
    amb.desligar("qualquer_mcp")
    assert amb.ligar("qualquer_mcp", aceitar_permissoes=True).ok
    assert "mcp_somar" not in amb.registro.ferramentas and "mcp_repetir" in amb.registro.ferramentas
