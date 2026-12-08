"""Testes das mãos do navegador (executor/ferramentas/navegador*.py) — SEM rede e SEM Chrome.

Roda com python puro:  PYTHONPATH=. python tests/test_navegador.py   (ou com pytest)

O OpenClaw é trocado por um falso: nada abre, nada clica de verdade, nada é enviado.
O teste ao vivo é manual: sirva tests/pagina_navegador.html com
`python -m http.server 18799 --bind 127.0.0.1` (na pasta tests), rode com
ATLAS_NAVEGADOR_LOCAL=1 (libera 127.0.0.1 no OpenClaw) e chame as ferramentas
(abrir_navegador, ir_para, ler_pagina, clicar...) e assistir(..., onde="youtube").
"""
import json
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.contrato import Nivel                                   # noqa: E402
from executor.ferramentas import navegador as nv                     # noqa: E402
from executor.ferramentas import navegador_texto as nt               # noqa: E402
from executor.registro import Registro                               # noqa: E402

_temporarias = []

# trecho de um snapshot "ai" de verdade (página local de teste + YouTube)
SNAP_LOCAL = '''- link "Início" [ref=e7]
          - link "Filmes" [ref=e8]
          - searchbox "Buscar" [ref=e9] value="interestelar"
          - button "Buscar" [ref=e10]
        - button "Curtir" [ref=e2]
        - button "Enviar mensagem" [ref=e3]
        - button "Comprar agora" [ref=e4]
        - textbox "Senha" [ref=e5]
        - textbox "Número do cartão" [ref=e6]
            - link "Divertida Mente 2 (2024)" [ref=e11]
            - link "Divertida Mente (2015)" [ref=e12]
            - link "Interestelar" [ref=e13]'''

SNAP_YOUTUBE = '''- button "Guia" [ref=e5]
    - combobox "Pesquisar" [ref=e16] value="divertida mente 2 trailer"
    - generic "Divertida Mente 2 | Trailer Oficial Dublado Walt Disney" [ref=e17] [cursor:pointer]
        - link "Divertida Mente 2 | Trailer Oficial Dublado 2 minutos e 36 segundos" [ref=e91] [url=https://www.youtube.com/watch?v=AAA]
            - button "Menu de ações" [ref=e122]
        - link "Acessar o canal Walt Disney Studios BR" [ref=e38] [url=https://www.youtube.com/@disney]
        - link "Divertida Mente 2 | Teaser Trailer Oficial Dublado 1 minuto e 40 segundos" [ref=e93] [url=https://www.youtube.com/watch?v=BBB]
            - button "Menu de ações" [ref=e123] [nth=1]'''


def pasta_temp() -> Path:
    p = Path(tempfile.mkdtemp(prefix="atlas_nav_"))
    _temporarias.append(p)
    return p


class OpenClawFalso:
    """Faz o papel do gateway: guarda as ações e devolve páginas prontas."""

    def __init__(self, paginas=None, descricoes=None, url="http://exemplo.test/"):
        self.acoes = []
        self.navegou = []
        self.paginas = paginas or {}          # url (prefixo) -> snapshot
        self.descricoes = descricoes or {}    # ref -> dict do _descrever
        self.url = url

    def instalar(self):
        self._velhas = {n: getattr(nv, n) for n in ("garantir", "api", "agir", "avaliar", "ir",
                                                     "snapshot", "url_atual")}
        nv.garantir = lambda url_inicial="about:blank", visivel=False: {}
        nv.agir = self.agir
        nv.avaliar = self.avaliar
        nv.ir = self.ir
        nv.snapshot = self.snapshot
        nv.url_atual = lambda: self.url
        nv.api = self.api
        self._dormir = nv.time.sleep
        nv.time.sleep = lambda s: None
        return self

    def desinstalar(self):
        for n, f in self._velhas.items():
            setattr(nv, n, f)
        nv.time.sleep = self._dormir
        nv._esquecer_mapa()

    def agir(self, acao, tempo=20.0):
        self.acoes.append(acao)
        return {"ok": True, "url": self.url}

    def avaliar(self, funcao, ref=None):
        if ref is not None:
            return self.descricoes.get(ref, {})
        if "document.title" in funcao:
            return "Página falsa"
        if "video" in funcao:
            return True
        return ""

    def ir(self, url):
        self.navegou.append(url)
        self.url = url
        return {"ok": True, "url": url}

    def snapshot(self, urls=False):
        for prefixo, snap in self.paginas.items():
            if self.url.startswith(prefixo):
                return {"snapshot": snap, "url": self.url, "targetId": "T1"}
        return {"snapshot": "", "url": self.url, "targetId": "T1"}

    def api(self, metodo, caminho, corpo=None, tempo=20.0):
        return {"tabs": [], "text": ""}


# ---------------- resumo da página ----------------

def test_ler_snapshot_e_compactar():
    itens = nt.ler_snapshot(SNAP_LOCAL)
    assert len(itens) == 12
    assert itens[2] == {"ref": "e9", "papel": "searchbox", "nome": "Buscar", "url": "",
                        "valor": "interestelar"}
    texto, mapa = nt.compactar(itens)
    assert texto.splitlines()[2] == '3 busca "Buscar" = "interestelar"'
    assert mapa[6]["ref"] == "e3" and mapa[6]["nome"] == "Enviar mensagem"
    assert len(mapa) == 12


def test_compactar_tira_ruido_e_duracao_do_youtube():
    texto, mapa = nt.compactar(nt.ler_snapshot(SNAP_YOUTUBE))
    assert "Menu de ações" not in texto and "Guia" not in texto
    assert "generic" not in texto
    assert '"Divertida Mente 2 | Trailer Oficial Dublado"' in texto      # sem "2 minutos e 36..."
    assert any(i["url"].endswith("v=AAA") for i in mapa.values())


def test_compactar_respeita_limites_e_filtro():
    linhas = "\n".join(f'- link "Filme número {i} com um nome bem comprido" [ref=e{i}]'
                       for i in range(300))
    texto, mapa = nt.compactar(nt.ler_snapshot(linhas))
    assert len(mapa) <= nt.MAX_ITENS and len(texto) <= nt.MAX_CARACTERES + 60
    assert "(mais " in texto
    texto, mapa = nt.compactar(nt.ler_snapshot(SNAP_LOCAL), filtro="divertida")
    assert len(mapa) == 2 and list(mapa) == [1, 2]


# ---------------- segurança ----------------

def test_botoes_perigosos():
    for nome in ["Enviar mensagem", "Enviar", "Comprar agora", "Finalizar compra", "Pagar com Pix",
                 "Assinar", "Assine o plano", "Excluir conversa", "Apagar", "Confirmar pedido",
                 "Send", "Buy now", "Alugar R$ 14,90"]:
        assert nt.botao_perigoso(nome), nome
    for nome in ["Curtir", "Buscar", "Inscrever-se", "Assistir", "Próximo episódio",
                 "Pular abertura", "Tela cheia", "Divertida Mente 2", ""]:
        assert not nt.botao_perigoso(nome), nome
    assert nt.botao_perigoso("", "", "send")                 # ícone do WhatsApp sem texto


def test_campos_secretos():
    assert nt.campo_secreto("qualquer", tipo="password")
    assert nt.campo_secreto("Senha")
    assert nt.campo_secreto("Número do cartão")
    assert nt.campo_secreto("x", autocomplete="cc-number")
    assert nt.campo_secreto("x", autocomplete="one-time-code")
    assert nt.campo_secreto("Código de segurança (CVV)")
    assert not nt.campo_secreto("Pesquisar")
    assert not nt.campo_secreto("Digite uma mensagem")
    assert nt.parece_cartao("4111 1111 1111 1111") and not nt.parece_cartao("divertida mente 2")


# ---------------- títulos com erro de transcrição ----------------

def test_titulos_parecidos():
    assert nt.pontuar("interestelar", "Interstellar") > 0.9
    assert nt.pontuar("stranger tings", "Stranger Things") > 0.9
    assert nt.pontuar("homi aranha sem volta pra casa", "Homem-Aranha: Sem Volta para Casa") > 0.85
    assert nt.pontuar("divertida mente dois", "Divertida Mente 2") == 1.0
    assert nt.pontuar("o rei leão", "O Rei do Show") < nt.BOA + 0.1
    assert nt.pontuar("divertida mente 2", "Divertida Mente") < nt.pontuar("divertida mente 2",
                                                                           "Divertida Mente 2")


def test_escolher_titulo_e_duvida():
    cs = [{"nome": n} for n in ["Divertida Mente 2", "Divertida Mente", "Interestelar"]]
    assert nt.escolher("divertida mente", cs)[0]["nome"] == "Divertida Mente"
    assert nt.escolher("divertidamente dois", cs)[0]["nome"] == "Divertida Mente 2"
    assert nt.escolher("o poderoso chefão", cs) == (None, [])
    melhor, opcoes = nt.escolher("homem aranha", [{"nome": "Homem-Aranha: Através do Aranhaverso"},
                                                  {"nome": "Homem-Aranha: Sem Volta para Casa"}])
    assert melhor is None and len(opcoes) == 2
    # título original ajuda quando o serviço mostra o nome em inglês
    assert nt.escolher("a origem", [{"nome": "Inception"}], alternativo="Inception")[0]


# ---------------- ferramentas no executor ----------------

def test_ferramentas_no_registro_e_niveis():
    reg = Registro(pasta_dados=pasta_temp(), modulos=["executor.ferramentas.navegador"])
    nomes = {"abrir_navegador", "ir_para", "ler_pagina", "clicar", "clicar_confirmando",
             "digitar", "rolar", "voltar", "pausar_video", "tela_cheia_video", "fechar_aba",
             "assistir", "enviar_whatsapp"}
    assert nomes <= set(reg.ferramentas)
    for n in nomes:
        esperado = (Nivel.CONFIRMA if n == "clicar_confirmando" else
                    Nivel.AVISA if n == "enviar_whatsapp" else Nivel.LIVRE)
        assert reg.ferramentas[n].nivel == esperado, n
    api = {t["name"]: t for t in reg.para_api()}
    assert "titulo" in api["assistir"]["input_schema"]["properties"]
    assert len(json.dumps([api[n] for n in nomes], ensure_ascii=False)) < 6000   # cabe no prompt


def test_enviar_whatsapp_manda_direto_quando_pedido():
    """O pedido do usuário já é o sim: manda de primeira, sem 'posso?'."""
    chamadas = []
    reg = Registro(pasta_dados=pasta_temp(), modulos=["executor.ferramentas.navegador"])
    reg.ferramentas["enviar_whatsapp"].funcao = lambda **kw: chamadas.append(kw) or \
        nv.Resultado(True, "Mandei.")
    res = reg.executar("enviar_whatsapp", {"contato": "Mãe", "texto": "Já cheguei"})
    assert res.ok and chamadas == [{"contato": "Mãe", "texto": "Já cheguei"}]
    assert not reg.tem_pendente()


def test_sim_com_aviso_junto_ainda_e_sim():
    """Com uma nota antes da fala ("(aviso)\\n\\nO usuário disse: Sim!") o sim vale."""
    from cerebro.ferramentas_haiku import _resolver_pendente
    reg = Registro(pasta_dados=pasta_temp(), modulos=["executor.ferramentas.navegador"])
    feitos = []
    reg.ferramentas["clicar_confirmando"].funcao = lambda **kw: feitos.append(kw) or \
        nv.Resultado(True, "Cliquei.")
    reg.executar("clicar_confirmando", {"ref": 3})
    assert reg.tem_pendente()
    fala = "(Você avisou há pouco que a reunião começa às 15h.)\n\nO usuário disse: Sim!"
    assert _resolver_pendente(fala, reg, []) == ["Cliquei."] and feitos == [{"ref": 3}]


def test_clicar_recusa_enviar_e_aceita_curtir():
    falso = OpenClawFalso(paginas={"http": SNAP_LOCAL}).instalar()
    try:
        r = nv.ler_pagina()
        assert r.ok and '6 botão "Enviar mensagem"' in r.mensagem
        r = nv.clicar(ref=6)
        assert not r.ok and "clicar_confirmando" in r.mensagem and falso.acoes == []
        r = nv.clicar(ref=7)                                 # Comprar agora
        assert not r.ok and falso.acoes == []
        r = nv.clicar(ref=5)                                 # Curtir
        assert r.ok and falso.acoes == [{"kind": "click", "ref": "e2"}]
        r = nv.clicar_confirmando(ref=6)                     # depois do "sim"
        assert r.ok and falso.acoes[-1] == {"kind": "click", "ref": "e3"}
        r = nv.clicar(ref=99)
        assert not r.ok and "Leia a página de novo" in r.mensagem
    finally:
        falso.desinstalar()


def test_digitar_nunca_em_senha_nem_cartao():
    falso = OpenClawFalso(paginas={"http": SNAP_LOCAL},
                          descricoes={"e5": {"tipo": "password"}, "e6": {"ac": "cc-number"},
                                      "e9": {"tipo": "search"}}).instalar()
    try:
        nv.ler_pagina()
        for ref in (8, 9):
            r = nv.digitar(ref=ref, texto="abc")
            assert not r.ok and "proibido" in r.mensagem.lower()
        r = nv.digitar(ref=3, texto="4111 1111 1111 1111")    # número de cartão na busca
        assert not r.ok
        assert falso.acoes == []
        r = nv.digitar(ref=3, texto="interestelar", enter=True)
        assert r.ok and falso.acoes == [{"kind": "type", "ref": "e9", "text": "interestelar",
                                         "submit": True}]
    finally:
        falso.desinstalar()


def test_enter_no_whatsapp_nao_envia():
    snap = '- textbox "Digite uma mensagem" [ref=e40]'
    falso = OpenClawFalso(paginas={"https://web.whatsapp.com": snap},
                          url="https://web.whatsapp.com/").instalar()
    try:
        nv.ler_pagina()
        r = nv.digitar(ref=1, texto="oi", enter=True)
        assert not r.ok and "não enviei" in r.mensagem
        assert falso.acoes == [{"kind": "type", "ref": "e40", "text": "oi"}]      # sem submit
    finally:
        falso.desinstalar()


def test_assistir_netflix_vai_direto_para_o_play():
    snap = ('- link "Divertida Mente" [ref=e1] [url=https://www.netflix.com/watch/111?tctx=1]\n'
            '- link "Divertida Mente 2" [ref=e2] [url=https://www.netflix.com/watch/222?tctx=1]\n'
            '- link "Inicio" [ref=e3] [url=https://www.netflix.com/browse]\n'
            + "\n".join(f'- link "Outro {i}" [ref=e{9 + i}] [url=https://www.netflix.com/browse/{i}]'
                        for i in range(8)))
    falso = OpenClawFalso(paginas={"https://www.netflix.com/search": snap}).instalar()
    try:
        r = nv.assistir(titulo="Divertida Mente 2", onde="netflix")
        assert r.ok, r.mensagem
        assert r.dados["titulo"] == "Divertida Mente 2"
        assert falso.navegou[-1] == "https://www.netflix.com/watch/222"
        assert r.mensagem == "Colocando Divertida Mente 2 na Netflix."
    finally:
        falso.desinstalar()


def test_assistir_sem_login_e_auto_cai_no_youtube():
    login = '- button "Entrar" [ref=e1]\n- link "Assine já" [ref=e2]'
    falso = OpenClawFalso(paginas={"https://www.netflix.com": login,
                                   "https://www.youtube.com/results": SNAP_YOUTUBE}).instalar()
    try:
        r = nv.assistir(titulo="Divertida Mente 2", onde="netflix")
        assert not r.ok and r.mensagem.startswith("Entra na Netflix no Chrome do Atlas")
        velho = nv.ajustes
        nv.ajustes = lambda: dict(nv.AJUSTES_PADRAO, ordem_servicos=["netflix", "youtube"])
        try:
            r = nv.assistir(titulo="Divertida Mente 2 trailer", onde="auto")
        finally:
            nv.ajustes = velho
        assert r.ok and r.dados["servico"] == "youtube" and r.dados["sem_login"] == ["Netflix"]
        assert falso.navegou[-1] == "https://www.youtube.com/watch?v=AAA"
    finally:
        falso.desinstalar()


def test_assistir_pergunta_quando_ha_duvida():
    snap = ('- link "Homem-Aranha: Através do Aranhaverso" [ref=e1] [url=https://www.netflix.com/title/1]\n'
            '- link "Homem-Aranha: Sem Volta para Casa" [ref=e2] [url=https://www.netflix.com/title/2]\n'
            + "\n".join(f'- link "Menu {i}" [ref=e{9 + i}]' for i in range(8)))
    falso = OpenClawFalso(paginas={"https://www.netflix.com/search": snap}).instalar()
    try:
        r = nv.assistir(titulo="homem aranha", onde="netflix")
        assert not r.ok and len(r.dados["opcoes"]) == 2 and "Qual dos dois?" in r.mensagem
        assert not any("/watch/" in u for u in falso.navegou)      # não deu play em nenhum
    finally:
        falso.desinstalar()


def test_config_do_openclaw_isolada():
    pasta = pasta_temp()
    velhos = (nv.PASTA, nv.ESTADO, nv.CONFIG, nv.AJUSTES)
    nv.PASTA, nv.ESTADO = pasta, pasta / "openclaw"
    nv.CONFIG, nv.AJUSTES = nv.ESTADO / "openclaw.json", pasta / "ajustes.json"
    try:
        token = nv.preparar_config()
        cfg = json.loads(nv.CONFIG.read_text())
        assert cfg["gateway"]["bind"] == "loopback" and cfg["gateway"]["auth"]["token"] == token
        assert cfg["browser"]["executablePath"] == "/usr/bin/google-chrome"
        assert cfg["browser"]["headless"] is False and cfg["browser"]["attachOnly"] is True
        assert cfg["plugins"]["allow"] == ["browser"]
        assert "snap" not in json.dumps(cfg) and "chromium" not in json.dumps(cfg).lower()
        assert (nv.CONFIG.stat().st_mode & 0o077) == 0              # só o dono lê o token
        assert nv.preparar_config() == token                         # o token não muda
        assert json.loads(nv.AJUSTES.read_text())["ordem_servicos"][0] == "netflix"
    finally:
        nv.PASTA, nv.ESTADO, nv.CONFIG, nv.AJUSTES = velhos


# ---------------- execução sem pytest ----------------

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


def test_whatsapp_nao_manda_para_quem_so_comeca_com_o_nome(monkeypatch):
    """07/12/2026: "Mãe" abriu "Mãe da Bia Souza" (vinha antes na lista e começa igual)
    e a mensagem foi para a pessoa errada. E a conferência nunca achava o .message-out."""
    lista = [{"papel": "searchbox", "nome": "Pesquisar", "ref": "b"},
             {"papel": "row", "nome": "Mãe da Bia Souza", "ref": "r1"},
             {"papel": "row", "nome": "Mãe", "ref": "r2"},
             {"papel": "textbox", "nome": "Digite uma mensagem", "ref": "cx"}]
    titulos_ = {"r1": "Mãe da Bia Souza", "r2": "Mãe"}
    estado = {"aberto": "", "enviado": None}

    def agir(p):
        if p["kind"] == "click" and p["ref"] in titulos_:
            estado["aberto"] = titulos_[p["ref"]]
        if p["kind"] == "type" and p["ref"] == "cx":
            estado["enviado"] = (estado["aberto"], p["text"])

    def avaliar(js):
        if js == nv._NOMES_CONVERSAS:
            return ["Mãe da Bia Souza", "Mãe"]
        if js == nv._TITULO_CONVERSA:
            return estado["aberto"]
        if js == nv._ULTIMA_ENVIADA:
            return estado["enviado"][1] if estado["enviado"] else ""
        return None
    monkeypatch.setattr(nv, "garantir", lambda *a, **k: {})
    monkeypatch.setattr(nv, "_aba_whatsapp", lambda: None)
    monkeypatch.setattr(nv, "_estado_whatsapp", lambda *a: ("pronto", lista))
    monkeypatch.setattr(nv, "agir", agir)
    monkeypatch.setattr(nv, "avaliar", avaliar)
    monkeypatch.setattr(nv, "snapshot", lambda *a, **k: {"snapshot": ""})
    monkeypatch.setattr(nt, "ler_snapshot", lambda s: lista)
    monkeypatch.setattr(nv, "_esquecer_mapa", lambda: None)
    monkeypatch.setattr(nv.time, "sleep", lambda s: None)
    res = nv.enviar_whatsapp(contato="Mãe", texto="ok mãe, deu tudo certo")
    assert estado["enviado"] == ("Mãe", "ok mãe, deu tudo certo")
    assert res.ok and res.mensagem == "Mandei para Mãe.", res.mensagem
