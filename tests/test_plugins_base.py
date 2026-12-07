"""Testes da base do sistema de plugins: configurações, obrigatório, para, login e MCP.

Roda com python puro (sem pytest):  PYTHONPATH=. python tests/test_plugins_base.py
Também funciona com pytest. Tudo em pastas temporárias (não mexe no ~/.atlas de verdade).
"""
import http.server
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                          # noqa: E402
from executor.contrato import Nivel                                 # noqa: E402
from executor.registro import Registro                              # noqa: E402
from plugins import carregador as mod, configuracoes as cfg, segredos   # noqa: E402
from plugins.carregador import Carregador                           # noqa: E402
from plugins.mcp_cliente import cliente                             # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"
SERVIDOR = EXEMPLOS / "mcp_exemplo" / "servidor.py"
_temporarias = []


def pasta_temp() -> Path:
    p = Path(tempfile.mkdtemp(prefix="atlas_base_"))
    _temporarias.append(p)
    return p


def escrever(raiz: Path, nome: str, toml: str, codigo: str = None):
    pasta = raiz / nome
    pasta.mkdir(parents=True)
    (pasta / "plugin.toml").write_text(textwrap.dedent(toml), encoding="utf-8")
    if codigo is not None:
        (pasta / "principal.py").write_text(textwrap.dedent(codigo), encoding="utf-8")
    return pasta


class Ambiente:
    def __init__(self):
        self.base = pasta_temp()
        self._antes = ajustes.DADOS
        ajustes.DADOS = self.base
        self.terceiros = self.base / "plugins"
        self.oficiais = self.base / "oficiais"
        self.terceiros.mkdir()
        self.oficiais.mkdir()
        self.registro = Registro(pasta_dados=self.base, modulos=[])
        self.car = self.novo()

    def novo(self) -> Carregador:
        return Carregador(self.registro, pasta_plugins=self.terceiros,
                          pasta_dados=self.base / "plugins_dados", mostrar=lambda t: True,
                          pastas_oficiais=[self.oficiais])

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)
        ajustes.DADOS = self._antes


def com_ambiente(f):
    def rodar():
        amb = Ambiente()
        try:
            f(amb)
        finally:
            amb.fechar()
    rodar.__name__ = f.__name__
    return rodar


TOML_CONFIG = '''
    nome = "clima"
    versao = "1"
    entrada = "principal:plugin"

    [[configuracoes]]
    chave = "unidade"
    tipo = "escolha"
    titulo = "Unidade"
    opcoes = [{valor = "c", titulo = "Celsius"}, {valor = "f", titulo = "Fahrenheit"}]
    padrao = "c"

    [[configuracoes]]
    chave = "avisar"
    tipo = "liga_desliga"
    padrao = true

    [[configuracoes]]
    chave = "cidade"
    tipo = "texto"
    padrao = "Curitiba"

    [[configuracoes]]
    chave = "dias"
    tipo = "numero"
    minimo = 1
    maximo = 7
    padrao = 3

    [[configuracoes]]
    chave = "hora"
    tipo = "hora"
    padrao = "07:30"

    [[configuracoes]]
    chave = "conta"
    tipo = "login"
    servico = "clima_api"
    token = true
'''

CODIGO_CONFIG = '''
    from atlas_sdk import Plugin, Resultado
    plugin = Plugin()
    visto = []

    @plugin.ao_mudar_configuracoes
    def mudou(novas):
        visto.append(novas)

    @plugin.ferramenta(descricao="Qual a cidade configurada.")
    def cidade_clima() -> Resultado:
        return Resultado(True, plugin.configuracao("cidade") + "|" + str(plugin.token("clima_api")))
'''


# ------------------------------------------------------------------ 1. configurações

def test_schema_normaliza_e_valida():
    import tomllib
    schema = cfg.ler_schema(tomllib.loads(textwrap.dedent(TOML_CONFIG))["configuracoes"])
    tipos = [c["tipo"] for c in schema]
    assert tipos == ["escolha", "liga_desliga", "texto", "numero", "hora", "login"], tipos
    assert schema[3]["inteiro"] is True
    assert cfg.valores(schema, {}) == {"unidade": "c", "avisar": True, "cidade": "Curitiba",
                                      "dias": 3, "hora": "07:30"}
    # salvo inválido volta ao padrão; login nunca entra nos valores
    v = cfg.valores(schema, {"dias": 99, "hora": "25:00", "unidade": "f", "conta": "x"})
    assert v["dias"] == 3 and v["hora"] == "07:30" and v["unidade"] == "f" and "conta" not in v
    certos, erros = cfg.conferir(schema, {"dias": "5", "hora": "6:00", "avisar": False})
    assert certos == {"dias": 5, "avisar": False} and "hora" in erros


def test_schema_errado_quebra_o_plugin():
    for ruim in ('[[configuracoes]]\nchave = "x"\ntipo = "cor"\n',
                 '[[configuracoes]]\nchave = "x"\ntipo = "escolha"\n',
                 '[[configuracoes]]\nchave = "x"\ntipo = "numero"\nminimo = 5\nmaximo = 1\n',
                 '[[configuracoes]]\nchave = "x"\ntipo = "hora"\npadrao = "8h"\n',
                 '[[configuracoes]]\nchave = "Maiuscula"\ntipo = "texto"\n'):
        base = pasta_temp()
        escrever(base, "ruim", 'nome = "ruim"\n' + ruim, "")
        info = mod.ler_manifesto(base / "ruim")
        assert info.estado == mod.QUEBRADO and "Configurações" in info.erro, (ruim, info.erro)


@com_ambiente
def test_config_salva_no_preferencias_e_avisa_o_plugin(amb):
    escrever(amb.terceiros, "clima", TOML_CONFIG, CODIGO_CONFIG)
    assert amb.car.ligar("clima").ok
    assert amb.registro.executar("cidade_clima").mensagem == "Curitiba|None"
    r = amb.car.salvar_config("clima", {"dias": 10})
    assert not r.ok and "máximo" in r.mensagem
    assert amb.car.salvar_config("clima", {"cidade": "Recife", "dias": 5}).ok
    prefs = json.loads((amb.base / "preferencias.json").read_text())
    assert prefs["plugins"]["clima"]["config"]["cidade"] == "Recife"
    assert prefs["plugins"]["clima"]["config"]["dias"] == 5
    visto = sys.modules["atlas_plugins_clima.principal"].visto
    assert visto and visto[-1]["cidade"] == "Recife"
    assert amb.registro.executar("cidade_clima").mensagem.startswith("Recife|")
    # o app grava direto no preferencias.json; o núcleo percebe no sincronizar
    tudo = mod._prefs()
    tudo["clima"]["config"]["cidade"] = "Natal"
    tudo["clima"]["ligado"] = True
    from config import preferencias
    preferencias.salvar_extra("plugins", tudo)
    assert "clima" in amb.car.sincronizar()
    assert visto[-1]["cidade"] == "Natal"
    resumo = next(p for p in amb.car.lista() if p["nome"] == "clima")
    assert [c["chave"] for c in resumo["configuracoes"]][-1] == "conta"


# ------------------------------------------------------------------ 2. obrigatório

TOML_OBRIG = 'nome = "{n}"\nversao = "1"\nobrigatorio = true\nentrada = "principal:plugin"\n'
CODIGO_VAZIO = "from atlas_sdk import Plugin\nplugin = Plugin()\n"


@com_ambiente
def test_obrigatorio_so_para_oficiais(amb):
    escrever(amb.oficiais, "base_oficial", TOML_OBRIG.format(n="base_oficial"), CODIGO_VAZIO)
    escrever(amb.terceiros, "de_fora", TOML_OBRIG.format(n="de_fora"), CODIGO_VAZIO)
    amb.car.descobrir()
    oficial, fora = amb.car.plugins["base_oficial"], amb.car.plugins["de_fora"]
    assert oficial.oficial and oficial.obrigatorio
    assert not fora.oficial and not fora.obrigatorio and fora.avisos
    # liga sozinho na partida, mesmo sem nada no preferencias.json
    assert "base_oficial" in amb.car.ligar_salvos()
    assert "de_fora" not in amb.car.ligar_salvos()
    r = amb.car.desligar("base_oficial")
    assert not r.ok and "obrigatório" in r.mensagem
    assert amb.car.plugins["base_oficial"].estado == mod.LIGADO
    # o app marcou desligado no arquivo: continua ligado
    mod._gravar("base_oficial", ligado=False)
    amb.car.sincronizar()
    assert amb.car.plugins["base_oficial"].estado == mod.LIGADO


@com_ambiente
def test_terceiro_nao_toma_o_lugar_de_obrigatorio(amb):
    escrever(amb.oficiais, "nucleo_x", TOML_OBRIG.format(n="nucleo_x"), CODIGO_VAZIO)
    escrever(amb.terceiros, "nucleo_x", 'nome = "nucleo_x"\nversao = "9"\n', CODIGO_VAZIO)
    amb.car.descobrir()
    assert amb.car.plugins["nucleo_x"].oficial and amb.car.plugins["nucleo_x"].versao == "1"


# ------------------------------------------------------------------ 3. para

@com_ambiente
def test_para_e_sugeridos(amb):
    escrever(amb.terceiros, "flashcards", 'nome = "flashcards"\npara = ["Estudante", "professor"]\n',
             CODIGO_VAZIO)
    escrever(amb.terceiros, "processos", 'nome = "processos"\npara = ["advogado"]\n', CODIGO_VAZIO)
    escrever(amb.terceiros, "geral", 'nome = "geral"\n', CODIGO_VAZIO)
    resumo = {p["nome"]: p for p in amb.car.lista()}
    assert resumo["flashcards"]["para"] == ["estudante", "professor"]
    assert amb.car.sugeridos_para("estudante") == ["flashcards"]
    assert sorted(amb.car.sugeridos_para(["advogado", "professor"])) == ["flashcards", "processos"]
    assert amb.car.sugeridos_para("médico") == []


def test_exemplos_reais_leem_sem_erro():
    for pasta in sorted(EXEMPLOS.iterdir()):
        if (pasta / "plugin.toml").exists():
            info = mod.ler_manifesto(pasta, oficial=True)
            assert info.estado != mod.QUEBRADO, (pasta.name, info.erro)


# ------------------------------------------------------------------ 4. login

@com_ambiente
def test_token_com_permissao_600(amb):
    escrever(amb.terceiros, "clima", TOML_CONFIG, CODIGO_CONFIG)
    assert not amb.car.guardar_token("clima", "outro", "abc").ok        # serviço não declarado
    assert amb.car.guardar_token("clima", "clima_api", "segredo-123").ok
    arq = amb.base / "plugins_tokens.json"
    assert stat.S_IMODE(os.stat(arq).st_mode) == 0o600
    assert "segredo-123" not in (amb.base / "preferencias.json").read_text() \
        if (amb.base / "preferencias.json").exists() else True
    assert amb.car.ligar("clima").ok
    assert amb.registro.executar("cidade_clima").mensagem == "Curitiba|segredo-123"
    assert amb.car.sair("clima", "clima_api").ok
    assert amb.car.token("clima", "clima_api") is None
    assert stat.S_IMODE(os.stat(arq).st_mode) == 0o600


@com_ambiente
def test_login_oauth_no_navegador(amb):
    """Simula o serviço: página de autorizar (redireciona com o código) e troca por token."""
    pedidos = {}

    class Servico(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            corpo = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            pedidos["token"] = {k: v[0] for k, v in corpo.items()}
            dados = json.dumps({"access_token": "tok-oauth", "refresh_token": "r1",
                                "expires_in": 3600}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(dados)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Servico)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    porta = srv.server_address[1]
    escrever(amb.terceiros, "musica", f'''
        nome = "musica"
        [[configuracoes]]
        chave = "conta"
        tipo = "login"
        servico = "spotify"
        [configuracoes.oauth]
        autorizar = "http://127.0.0.1:{porta}/autorizar"
        token_url = "http://127.0.0.1:{porta}/token"
        cliente_id = "id-teste"
        escopos = ["ler"]
    ''', CODIGO_VAZIO)

    def navegador(url):            # o "navegador" já volta com o código
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        assert q["redirect_uri"][0].startswith("http://127.0.0.1:") and q["code_challenge"]
        volta = q["redirect_uri"][0] + "?" + urllib.parse.urlencode(
            {"code": "cod-1", "state": q["state"][0]})
        threading.Thread(target=lambda: urllib.request.urlopen(volta).read(), daemon=True).start()

    try:
        r = amb.car.entrar("musica", "spotify", abrir=navegador)
    finally:
        srv.shutdown()
    assert r.ok, r.mensagem
    assert pedidos["token"]["code"] == "cod-1" and pedidos["token"]["code_verifier"]
    assert amb.car.token("musica", "spotify") == "tok-oauth"
    assert stat.S_IMODE(os.stat(amb.base / "plugins_tokens.json").st_mode) == 0o600


def test_tokens_fora_do_git():
    assert segredos.arquivo().parent == Path(ajustes.DADOS)
    assert not str(segredos.arquivo()).startswith(str(RAIZ))


# ------------------------------------------------------------------ 5. MCP

def test_cliente_mcp_stdio():
    c = cliente(comando=sys.executable, args=[str(SERVIDOR)])
    try:
        assert c.iniciar()["serverInfo"]["name"] == "atlas-teste"
        assert [t["name"] for t in c.listar()] == ["somar", "repetir", "enviar_recado"]
        assert c.chamar("somar", {"a": 2, "b": 3}) == (True, "2 + 3 = 5")
        assert c.chamar("nada")[0] is False
    finally:
        c.fechar()
    assert c.proc.poll() is not None


def test_cliente_mcp_http():
    proc = subprocess.Popen([sys.executable, str(SERVIDOR), "--http", "0"], stdout=subprocess.PIPE)
    try:
        porta = int(proc.stdout.readline())
        c = cliente(url=f"http://127.0.0.1:{porta}/mcp")
        c.iniciar()
        assert c.sessao == "sessao-teste"
        assert len(c.listar()) == 3
        assert c.chamar("repetir", {"texto": "oi"}) == (True, "oi")      # resposta em SSE
        c.fechar()
    finally:
        proc.terminate()
        proc.wait(5)


@com_ambiente
def test_plugin_mcp_liga_registra_e_desliga(amb):
    shutil.copytree(EXEMPLOS / "mcp_exemplo", amb.oficiais / "mcp_exemplo")
    assert amb.car.ligar("mcp_exemplo").ok, amb.car.plugins["mcp_exemplo"].erro
    info = amb.car.plugins["mcp_exemplo"]
    proc = info.cliente_mcp.proc
    assert proc.poll() is None
    nomes = sorted(info.ferramentas)
    assert nomes == ["mcp_exemplo_enviar_recado", "mcp_exemplo_repetir", "mcp_exemplo_somar"], nomes
    f = amb.registro.ferramentas
    assert "plugin" in f["mcp_exemplo_somar"].tags
    assert f["mcp_exemplo_enviar_recado"].nivel == Nivel.CONFIRMA
    assert f["mcp_exemplo_repetir"].nivel == Nivel.LIVRE
    r = amb.registro.executar("mcp_exemplo_somar", {"a": 4, "b": 5})
    assert r.ok and r.mensagem == "4 + 5 = 9", r.mensagem
    r = amb.registro.executar("mcp_exemplo_enviar_recado", {"texto": "oi"})
    assert not r.ok and r.dados == {"precisa_confirmar": True}
    r = amb.registro.executar("mcp_exemplo_enviar_recado", {"texto": "oi"}, confirmado=True)
    assert r.ok and "oi" in r.mensagem
    assert amb.car.desligar("mcp_exemplo").ok
    assert proc.poll() is not None, "o servidor MCP devia ter parado"
    assert not any(n.startswith("mcp_exemplo_") for n in amb.registro.ferramentas)


@com_ambiente
def test_qualquer_mcp_pela_configuracao(amb):
    shutil.copytree(EXEMPLOS / "qualquer_mcp", amb.oficiais / "qualquer_mcp")
    r = amb.car.ligar("qualquer_mcp", aceitar_permissoes=True)
    assert not r.ok                                      # ainda sem comando
    assert "Configurar" in amb.car.plugins["qualquer_mcp"].erro
    assert amb.car.salvar_config("qualquer_mcp", {"servidor": f"{sys.executable} {SERVIDOR}"}).ok
    mod._gravar("qualquer_mcp", ligado=True, permissoes=["internet", "arquivos", "controlar_pc"])
    amb.car.sincronizar()
    info = amb.car.plugins["qualquer_mcp"]
    assert info.estado == mod.LIGADO, info.erro
    assert "mcp_somar" in amb.registro.ferramentas
    assert amb.registro.executar("mcp_somar", {"a": 1, "b": 1}).mensagem == "1 + 1 = 2"
    proc = info.cliente_mcp.proc
    amb.car.desligar("qualquer_mcp")
    assert proc.poll() is not None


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
    for p in _temporarias:
        shutil.rmtree(p, ignore_errors=True)
    print(f"\n{len(testes) - falhas} de {len(testes)} passaram.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
