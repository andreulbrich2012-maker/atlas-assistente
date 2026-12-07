"""Configurador do primeiro uso, modo assinatura (Claude Code + MCP) e a ponte de ferramentas.

Rodar:  QT_QPA_PLATFORM=offscreen nice -n 19 .venv/bin/python -m pytest -q tests/test_configurador.py
Nada aqui toca no .env de verdade, em ~/.atlas, na internet nem no Claude Code: chaves e testes
são falsos e tudo fica em pasta temporária. As telas vão para $ATLAS_IMAGENS/config_*.png.
"""
import time
import json
import os
import stat
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from config import primeiro_uso as pu

IMAGENS = Path(os.environ.get("ATLAS_IMAGENS", Path(tempfile.gettempdir()) / "atlas-ilha"))
IMAGENS.mkdir(parents=True, exist_ok=True)
app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def pastas(tmp_path, monkeypatch):
    from config import ajustes
    dados, raiz = tmp_path / "dados", tmp_path / "raiz"
    dados.mkdir()
    raiz.mkdir()
    monkeypatch.setattr(ajustes, "DADOS", dados)
    monkeypatch.setattr(ajustes, "RAIZ", raiz)
    for nome in pu.NOMES_CHAVES:
        monkeypatch.delenv(nome, raising=False)
    yield tmp_path


def esperar(condicao, tempo=3.0):
    laco, passos = QEventLoop(), int(tempo / 0.02)
    for _ in range(passos):
        if condicao():
            return True
        QTimer.singleShot(20, laco.quit)
        laco.exec()
    return condicao()


# ------------------------------------------------------------------ chaves no .env
def test_salvar_chave_cria_env_so_do_dono_e_troca_a_antiga():
    pu.arquivo_env().write_text("OUTRA=1\nGROQ_API_KEY=velha\n", encoding="utf-8")
    pu.salvar_chave(pu.CHAVE_GROQ, "gsk_nova")
    pu.salvar_chave(pu.CHAVE_ANTHROPIC, "sk-ant-x")
    texto = pu.arquivo_env().read_text(encoding="utf-8")
    assert "OUTRA=1" in texto and "velha" not in texto
    assert texto.count("GROQ_API_KEY=") == 1 and "ANTHROPIC_API_KEY=sk-ant-x" in texto
    assert stat.S_IMODE(pu.arquivo_env().stat().st_mode) == 0o600
    assert pu.tem_chave(pu.CHAVE_GROQ) and pu.tem_chave(pu.CHAVE_ANTHROPIC)


@pytest.mark.parametrize("ruim", ["", "  ", "a b", "x\ny", 'tem"aspas'])
def test_chave_invalida_nao_grava(ruim):
    with pytest.raises(ValueError):
        pu.salvar_chave(pu.CHAVE_GROQ, ruim)
    assert not pu.arquivo_env().exists()


def test_so_aceita_as_duas_chaves_conhecidas():
    with pytest.raises(ValueError):
        pu.salvar_chave("PATH", "x")


# ------------------------------------------------------------------ escolhas
def test_padrao_e_chaves_e_plano_ainda_nao_pode():
    assert pu.cerebro() == "chaves"
    with pytest.raises(ValueError):
        pu.definir_cerebro("plano")
    pu.definir_cerebro("assinatura")
    assert pu.cerebro() == "assinatura"


def test_configurado_novo_e_instalacao_antiga():
    assert not pu.configurado()
    pu.arquivo_env().write_text("ANTHROPIC_API_KEY=sk-ant-antiga\n", encoding="utf-8")
    assert pu.configurado()                       # quem já usava não vê o configurador


def test_concluir_grava_tudo(monkeypatch):
    pu.concluir("  Ana ", "São Paulo", "assinatura", "pt-BR-FranciscaNeural")
    from config import preferencias
    assert pu.configurado() and pu.cerebro() == "assinatura"
    assert pu.perfil() == {"nome": "Ana", "cidade": "São Paulo"}
    assert preferencias.extra("voz") == "pt-BR-FranciscaNeural"
    from config import ajustes
    assert ajustes._voz_escolhida() == "pt-BR-FranciscaNeural"


def test_faltando():
    assert pu.faltando("chaves") == ["a chave da Anthropic", "a chave do Groq (para ouvir)"]
    pu.salvar_chave(pu.CHAVE_GROQ, "gsk_x")
    pu.salvar_chave(pu.CHAVE_ANTHROPIC, "sk-ant-x")
    assert pu.faltando("chaves") == []


def test_teste_da_assinatura_sem_claude(monkeypatch):
    monkeypatch.setattr(pu, "claude_instalado", lambda: False)
    ok, msg = pu.testar_assinatura()
    assert not ok and "instalado" in msg


def test_teste_da_assinatura_respostas(monkeypatch):
    import subprocess
    monkeypatch.setattr(pu, "claude_instalado", lambda: True)
    pedidos = []

    def rodar(cmd, **kw):
        pedidos.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, "Ok.", "")
    ok, _ = pu.testar_assinatura(rodar)
    cmd, kw = pedidos[0]
    assert ok and "haiku" in cmd and "ANTHROPIC_API_KEY" not in kw["env"]

    def sem_login(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "Please run /login")
    ok, msg = pu.testar_assinatura(sem_login)
    assert not ok and "conta" in msg


# ------------------------------------------------------------------ ponte MCP
def _registro(tmp_path):
    from executor.contrato import Ferramenta, Nivel, Resultado
    from executor.registro import Registro
    r = Registro(pasta_dados=tmp_path / "reg", modulos=[])
    r.adicionar(Ferramenta("somar", "Soma dois números.",
                           {"type": "object", "properties": {"a": {"type": "number"},
                                                             "b": {"type": "number"}},
                            "required": ["a", "b"]},
                           Nivel.LIVRE, lambda a, b: Resultado(True, f"Deu {a + b}.")))
    r.adicionar(Ferramenta("desligar_pc", "Desliga o PC.", {"type": "object", "properties": {}},
                           Nivel.CONFIRMA, lambda: Resultado(True, "Desligando.")))
    return r


def test_ponte_pelo_socket_e_pelo_mcp(tmp_path):
    from cerebro import mcp_ponte, ponte_ferramentas
    (tmp_path / "reg").mkdir()
    sock = tmp_path / "f.sock"
    srv = ponte_ferramentas.Servidor(_registro(tmp_path), sock).iniciar()
    try:
        assert stat.S_IMODE(sock.stat().st_mode) == 0o600
        ini = mcp_ponte.tratar({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2025-06-18"}}, str(sock))
        assert ini["result"]["capabilities"] == {"tools": {}}
        assert mcp_ponte.tratar({"jsonrpc": "2.0", "method": "notifications/initialized"},
                                str(sock)) is None
        lista = mcp_ponte.tratar({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, str(sock))
        nomes = {t["name"] for t in lista["result"]["tools"]}
        assert {"somar", "desligar_pc"} <= nomes
        r = mcp_ponte.tratar({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                              "params": {"name": "somar", "arguments": {"a": 2, "b": 3}}},
                             str(sock))
        assert r["result"]["content"][0]["text"].startswith("Deu 5") and not r["result"]["isError"]
        # o que precisa de "posso?" continua precisando
        r = mcp_ponte.tratar({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                              "params": {"name": "desligar_pc", "arguments": {}}}, str(sock))
        assert "posso?" in r["result"]["content"][0]["text"]
        desconhecido = mcp_ponte.tratar({"jsonrpc": "2.0", "id": 5, "method": "xyz"}, str(sock))
        assert desconhecido["error"]["code"] == -32601
    finally:
        srv.parar()
    assert not sock.exists()


def test_mcp_sem_atlas_responde_erro(tmp_path):
    from cerebro import mcp_ponte
    r = mcp_ponte.tratar({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "x"}}, str(tmp_path / "nao-existe.sock"))
    assert r["result"]["isError"]


def test_comando_do_claude_code_com_ferramentas():
    from cerebro import claude_code as cc
    sem = cc.montar_comando("s", "p")
    assert "--mcp-config" not in sem
    com = cc.montar_comando("s", "p", "haiku", "/tmp/f.sock")
    cfg = json.loads(com[com.index("--mcp-config") + 1])
    assert cfg["mcpServers"]["atlas"]["args"][-1] == "/tmp/f.sock"
    assert com[com.index("--allowedTools") + 1] == "mcp__atlas"
    assert com[com.index("--model") + 1] == "haiku" and com[-1] == "p"


def test_modo_assinatura_responde_pelo_claude_code(tmp_path, monkeypatch):
    from cerebro import claude_code as cc
    from cerebro import ponte_ferramentas
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    (tmp_path / "reg").mkdir()
    pu.definir_cerebro("assinatura")
    pedidos = []

    def responder(sistema, historico, pergunta, **kw):
        pedidos.append((sistema, pergunta, kw))
        yield "[feliz] Deu cinco."
    monkeypatch.setattr(cc, "responder", responder)
    monkeypatch.setattr(ponte_ferramentas, "garantir", lambda reg: Path("/tmp/x.sock"))

    class SemApi:
        @property
        def messages(self):
            raise AssertionError("no modo assinatura a API não é chamada")
    h = HaikuComFerramentas(registro=_registro(tmp_path), cliente=SemApi(),
                            modelo="claude-haiku-5-5", personalidade="Você é o Atlas.")
    assert list(h.responder("quanto é dois mais três?")) == ["Deu cinco."]
    sistema, pergunta, kw = pedidos[0]
    assert kw == {"modelo": "haiku", "ferramentas": Path("/tmp/x.sock")}
    assert "mcp__atlas" in sistema and "Agora são" in pergunta    # a hora vai junto da fala


# ------------------------------------------------------------------ perfil e memória
def test_concluir_guarda_idade_respostas_e_lembra(tmp_path):
    pu.concluir("Ana", "São Paulo", "chaves", "pt-BR-AntonioNeural", idade=14,
                respostas={"estuda": True, "onde_estuda": "Escola X", "ano": "9º ano",
                           "trabalha": False, "gostos": ["Jogos", "Música"], "quer": ["Estudar"]})
    p = pu.perfil()
    assert p["idade"] == 14 and p["respostas"]["onde_estuda"] == "Escola X"
    assert pu.voz_atual() == "pt-BR-AntonioNeural"
    fatos = pu.fatos_do_perfil()
    assert "Tem 14 anos (contou no configurador)" in fatos
    assert "Estuda em Escola X, 9º ano" in fatos and "Não trabalha" in fatos
    assert "Gosta de jogos, música" in fatos
    assert pu.lembrar_perfil() >= 1
    from memoria import memoria
    texto = memoria.ler("perfil.md")
    assert "Tem 14 anos" in texto and "Escola X" in texto
    assert pu.lembrar_perfil() == 0                 # não repete


# ------------------------------------------------------------------ telas
def _testes_falsos():
    return {"anthropic": lambda v: (v.startswith("sk-ant"), "Anthropic ok." if v.startswith("sk-ant")
                                    else "O Anthropic recusou essa chave."),
            "groq": lambda v: (True, "Groq ok."),
            "openai": lambda v: (v.startswith("sk-"), "OpenAI ok." if v.startswith("sk-")
                                 else "A OpenAI recusou essa chave."),
            "gemini": lambda v: (True, "Google ok."),
            "assinatura": lambda: (True, "Sua assinatura do Claude respondeu."),
            "chatgpt": lambda: (True, "Sua assinatura do ChatGPT respondeu.")}


def _config(**kw):
    from hud.configurador import Configurador
    kw.setdefault("testes", _testes_falsos())
    kw.setdefault("ligar", lambda: None)
    kw.setdefault("tocar", lambda voz, prov="edge": (True, ""))
    c = Configurador(animar=False, **kw)
    c.resize(1280, 720)
    return c


def _foto(c, nome):
    c.show()
    esperar(lambda: False, 0.8)                     # deixa as ondas e as molas assentarem
    c.grab().save(str(IMAGENS / f"config_{nome}.png"))


def test_fluxo_minhas_chaves():
    ligou = []
    c = _config(ligar=lambda: ligou.append(1))
    _foto(c, "1_inicio")
    assert c.pagina_atual() == "inicio" and not c.voltar.isVisible()
    c._enter()                                      # sem aceitar os termos, não começa
    assert c.pagina_atual() == "inicio" and not pu.termos_aceitos()
    c.chip_termos.click()
    c._enter()                                      # Enter = Começar
    assert c.pagina_atual() == "cerebro" and pu.termos_aceitos()
    _foto(c, "2_cerebro")
    c._escolher("plano")                            # em breve: treme e avisa
    assert c.pagina_atual() == "cerebro" and "ainda não abriu" in c.aviso_plano.text()
    c._escolher("chaves")
    assert c.pagina_atual() == "chaves" and c.botao_chaves.text() == "Testar e continuar"
    assert c.chips_ia["anthropic"].isChecked()          # o Claude continua o padrão
    c.campo_anthropic.setText("errada")
    c.botao_chaves.click()
    assert esperar(lambda: c.botao_chaves.isEnabled())
    assert "recusou" in c.estado_anthropic.text() and not pu.tem_chave(pu.CHAVE_ANTHROPIC)
    assert c.campo_anthropic.text() == "" and c.pagina_atual() == "chaves"   # a chave some
    c.campo_anthropic.setText("sk-ant-boa")
    _foto(c, "3_chaves")
    c.botao_chaves.click()                          # testa, salva e segue sozinho
    assert esperar(lambda: c.pagina_atual() == "ouvido")
    assert pu.provedor_cerebro() == "anthropic"
    assert c.cartoes_ouvido["groq"].escolhido and c.campo_groq_1.isVisible()
    c.botao_ouvido.click()                          # sem a chave do Groq: avisa
    assert "Groq" in c.resultado_ouvido.text() and c.pagina_atual() == "ouvido"
    c.campo_groq_1.setText("gsk_boa")
    _foto(c, "3c_ouvido")
    c.botao_ouvido.click()
    assert esperar(lambda: c.pagina_atual() == "voce")
    assert pu.tem_chave(pu.CHAVE_GROQ) and pu.ouvido() == "groq"
    assert not c.seguir_voce.isEnabled()            # nome e nascimento são obrigatórios
    c.nome.setText("Ana")
    assert not c.seguir_voce.isEnabled()
    c.nascimento.setText("31/02/2012")              # data que não existe
    assert not c.seguir_voce.isEnabled()
    c.nascimento.setText(f"01/01/{time.localtime().tm_year - 14}")
    assert c.seguir_voce.isEnabled()                # a cidade é opcional
    _foto(c, "4_voce")
    c.seguir_voce.click()
    assert c.pagina_atual() == "gostos"
    c.estuda[True].click()
    assert c.caixa_estuda.maximumHeight() > 0       # "onde?" aparece só depois do sim
    assert c.caixa_trabalha.maximumHeight() == 0
    c.onde_estuda.setText("Escola X")
    c.chips_gostos[0].setChecked(True)
    _foto(c, "5_gostos")
    c._enter()
    assert c.pagina_atual() == "voz"
    assert c.chips_voz_prov["edge"].isChecked()       # o Edge continua o padrão
    c.escolher_voz("pt-BR-AntonioNeural", 2)
    _foto(c, "6_voz")
    c._enter()
    assert c.pagina_atual() == "aparece"            # quando ele aparece (padrão: sempre)
    assert c.cartoes_aparece["sempre"].escolhido
    c.escolher_aparece("icone")
    _foto(c, "6b_aparece")
    c._enter()
    from hud.ilha import dados as dados_ilha
    assert dados_ilha.ler_config()["aparece"] == "icone"
    assert c.pagina_atual() == "plugins"            # o pacote recomendado pelas respostas
    assert "escola" in c.chips_pacote and "jogos_voz" in c.chips_pacote   # estuda, gosta de jogos
    assert all(ch.isChecked() for ch in c.chips_pacote.values())
    c.chips_pacote["jogos_voz"].setChecked(False)  # dá para tirar um
    _foto(c, "7_plugins")
    c._enter()                                      # liga o pacote -> configurando -> pronto
    assert esperar(lambda: c.pagina_atual() == "pronto")
    from plugins import carregador as mod
    salvos = mod._prefs()
    assert salvos["escola"]["ligado"] is True and "jogos_voz" not in salvos
    assert "Ana" in c.titulo_pronto.text()
    _foto(c, "8_pronto")
    assert ligou and pu.configurado() and pu.cerebro() == "chaves"
    p = pu.perfil()
    assert p["nome"] == "Ana" and p["idade"] == 14
    assert p["nascimento"] == f"{time.localtime().tm_year - 14}-01-01"
    assert p["respostas"]["estuda"] is True and p["respostas"]["gostos"] == ["Jogos"]
    assert pu.voz_atual() == "pt-BR-AntonioNeural"
    from memoria import memoria
    assert "Escola X" in memoria.ler("perfil.md")
    # voltar refaz o caminho
    c._voltar()
    assert c.pagina_atual() == "configurando"


def test_fluxo_assinatura_confere_sozinho():
    c = _config()
    c.ir("cerebro")
    c._escolher("assinatura")
    assert c.pagina_atual() == "assinatura" and c.chips_assin["claude"].isChecked()
    assert esperar(lambda: c.assinatura_ok)          # testou sozinho ao abrir
    _foto(c, "3b_assinatura")
    c.botao_assin.click()
    assert esperar(lambda: c.pagina_atual() == "ouvido")
    assert pu.cerebro() == "assinatura" and pu.assinatura() == "claude"


def test_tela_configurando():
    c = _config()
    c.animar = True
    c.nome.setText("Bia")
    c.nascimento.setText(f"01/01/{time.localtime().tm_year - 20}")
    c.ir("configurando", animar=False)
    _foto(c, "7_configurando")
    assert esperar(lambda: c.pagina_atual() == "pronto", 8)
    assert pu.perfil()["nome"] == "Bia"


def test_trocar_so_o_cerebro_pelos_ajustes():
    pu.salvar_chave(pu.CHAVE_GROQ, "gsk_x")
    pu.salvar_chave(pu.CHAVE_ANTHROPIC, "sk-ant-x")
    fim = []
    c = _config(so_cerebro=True, ao_terminar=lambda: fim.append(1))
    assert c.pagina_atual() == "cerebro" and not c.voltar.isVisible()
    c._escolher("chaves")
    assert c.botao_chaves.text() == "Continuar"
    c.botao_chaves.click()
    assert fim and pu.cerebro() == "chaves"


def test_cartao_enche_do_ponto_do_clique():
    from PySide6.QtCore import QPointF
    from hud.configurador.pecas import Cartao, Chip
    c = Cartao(clicavel=True)
    c.resize(300, 200)
    c._ultimo_clique = QPointF(20, 30)
    c.escolher(True)
    assert c.cheio.centro == QPointF(20, 30)
    assert esperar(lambda: c.cheio.v > 0.99)
    c.escolher(False)
    assert esperar(lambda: c.cheio.v < 0.01)
    chip = Chip("Jogos")
    chip.setChecked(True)
    assert esperar(lambda: chip.cheio.v > 0.99)


def test_pacote_de_plugins_pode_ser_pulado():
    c = _config()
    c.respostas = {"gostos": [], "quer": []}
    c.ir("plugins", animar=False)
    assert c.chips_pacote                           # sempre tem os úteis para todo mundo
    foi = []
    c.ir = lambda nome, **_k: foi.append(nome)      # sem rodar as etapas de verdade
    c._escolher_pacote(False)                       # "Agora não"
    assert c.pacote == [] and foi == ["configurando"]


def test_pacote_recomenda_pela_profissao():
    from plugins import pacote
    lista = [{"nome": n, "estado": "desligado", "permissoes": []}
             for n in ("programador", "advogado", "escola", "musica", "navegador")]
    lista.append({"nome": "clima", "obrigatorio": True, "estado": "ligado"})
    nomes = [x["nome"] for x in pacote.recomendar(
        {"trabalha": True, "trabalho": "Advogada trabalhista", "gostos": ["Música"]}, 30, lista)]
    assert nomes[0] == "advogado" and "musica" in nomes and "navegador" in nomes
    assert "escola" not in nomes and "programador" not in nomes and "clima" not in nomes


def test_idade_sai_da_data_de_nascimento_e_aniversario():
    import datetime as dt
    assert pu.ler_data("20/06/2011") == dt.date(2011, 6, 20)
    assert pu.ler_data("31/02/2012") is None and pu.ler_data("__/__/____") is None
    assert pu.idade_em("2011-06-20", dt.date(2026, 6, 19)) == 14
    assert pu.idade_em("2011-06-20", dt.date(2026, 6, 20)) == 15
    p = {"nome": "Bia", "nascimento": "2011-06-20"}
    assert "faz aniversário em 20 de junho" in pu.sobre_idade(p, dt.date(2026, 12, 7))
    hoje = pu.sobre_idade(p, dt.date(2027, 6, 20))
    assert "HOJE" in hoje and "fez 16 anos" in hoje
    assert pu.sobre_idade({"nome": "Ana"}) == ""


def test_perfil_recalcula_a_idade_e_lembra_a_serie_com_o_ano(tmp_path):
    pu.concluir("Ana", "", "chaves", "pt-BR-AntonioNeural", nascimento="01/01/2000",
                respostas={"estuda": True, "ano": "9º ano", "ano_letivo": 2026})
    p = pu.perfil()
    assert p["idade"] == pu.idade_em("2000-01-01") and p["nascimento"] == "2000-01-01"
    fatos = pu.fatos_do_perfil(p)
    assert "Faz aniversário em 1 de janeiro (nasceu em 2000)" in fatos
    assert "Estuda, 9º ano (em 2026)" in fatos


def test_whatsapp_email_e_google_vem_para_todo_mundo():
    from plugins import pacote
    lista = [{"nome": n} for n in ("mensagens", "email", "google", "tarefas", "navegador", "escola")]
    nomes = [x["nome"] for x in pacote.recomendar({}, 40, lista=lista)]
    assert nomes[:3] == ["mensagens", "email", "google"]      # primeiro, para qualquer pessoa
    assert "escola" not in nomes


# ------------------------------------------------------------------ plano do Atlas
def test_fluxo_do_plano_entra_na_conta_e_pula_o_ouvido(monkeypatch):
    from config import plano
    monkeypatch.setattr(pu, "EM_BREVE", set())
    pedidos = []

    def entrar(email, senha):
        pedidos.append((email, senha))
        if senha != "certa123":
            raise plano.ErroPlano("Email ou senha errados.")
        pu.salvar_chave(pu.CHAVE_PLANO, "atl_" + "x" * 48)
        return {"nome": "Mãe", "plano": "3x", "porcento": 12, "renova_em_dias": 20}
    monkeypatch.setattr(plano, "entrar", entrar)
    c = _config()
    c.chip_termos.click()
    c._enter()
    c._escolher("plano")
    assert c.pagina_atual() == "plano" and c.chip_maior.isHidden()
    c.email_plano.setText("mae@exemplo.com")
    c.senha_plano.setText("errada")
    c.botao_plano.click()
    assert esperar(lambda: "errados" in c.resultado_plano.text())
    assert c.senha_plano.text() == "" and c.pagina_atual() == "plano"
    c.senha_plano.setText("certa123")
    _foto(c, "3d_plano")
    c.botao_plano.click()
    assert esperar(lambda: c.pagina_atual() == "voce")        # o ouvido vem pelo plano
    assert pu.cerebro() == "plano" and pu.faltando("plano") == []
    assert "3×" in c.resultado_plano.text()


def test_criar_conta_do_plano_pede_termos_e_responsavel(monkeypatch):
    from config import plano
    monkeypatch.setattr(pu, "EM_BREVE", set())
    criou = []
    monkeypatch.setattr(plano, "criar_conta", lambda *a: criou.append(a) or {"plano": None})
    c = _config()
    c.chip_termos.click()
    c._enter()
    c._escolher("plano")
    c.escolher_conta("criar")
    assert not c.chip_maior.isHidden() and not c.chip_termos_plano.isHidden()
    c.nome_plano.setText("Maria")
    c.email_plano.setText("maria@exemplo.com")
    c.senha_plano.setText("12345678")
    c.botao_plano.click()
    assert "caixinhas" in c.resultado_plano.text() and not criou
    c.chip_termos_plano.click()
    c.chip_maior.click()
    c.botao_plano.click()
    assert esperar(lambda: not c.link_planos.isHidden())      # conta sem plano: assinar no site
    assert criou and c.pagina_atual() == "plano"
