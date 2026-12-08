"""Testes do executor e do laço de ferramentas do Haiku.

Roda com python puro (sem pytest):  PYTHONPATH=. python tests/test_executor.py
Também funciona com pytest, se estiver instalado.

Não desliga, não reinicia, não suspende, não mexe no volume e não chama a API:
as ações perigosas são trocadas por ferramentas falsas e o Haiku por um cliente falso.
"""
import shutil
import sqlite3
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.contrato import Ferramenta, Nivel, Resultado          # noqa: E402
from executor.registro import Registro, validar                     # noqa: E402

SEM = {"type": "object", "properties": {}, "required": []}
_temporarias = []


def pasta_temp() -> Path:
    p = Path(tempfile.mkdtemp(prefix="atlas_teste_"))
    _temporarias.append(p)
    return p


def ferramentas_falsas(chamadas: list) -> list:
    def anotar(nome):
        def f(**kw):
            chamadas.append((nome, kw))
            return Resultado(True, f"{nome} feito.", dados=kw or None)
        return f

    def lenta():
        time.sleep(2)
        return Resultado(True, "não devia chegar aqui")

    def explode():
        raise RuntimeError("bum com detalhe técnico")

    estado = {"valor": 1}

    def mudar(valor: int):
        antes = estado["valor"]
        estado["valor"] = valor

        def desfazer():
            estado["valor"] = antes
            return Resultado(True, "Voltei.")
        return Resultado(True, "Mudei.", dados={"agora": valor}, desfazer=desfazer)

    return [
        Ferramenta("livre_teste", "teste", SEM, Nivel.LIVRE, anotar("livre_teste")),
        Ferramenta("desligar_teste", "teste", SEM, Nivel.CONFIRMA, anotar("desligar_teste")),
        Ferramenta("apagar_de_vez", "teste", SEM, Nivel.PROIBIDO, anotar("apagar_de_vez")),
        Ferramenta("lenta", "teste", SEM, Nivel.LIVRE, lenta, tempo_maximo=0.3),
        Ferramenta("explode", "teste", SEM, Nivel.LIVRE, explode),
        Ferramenta("mudar_teste", "teste",
                   {"type": "object", "properties": {"valor": {"type": "integer", "minimum": 0,
                                                               "maximum": 100}},
                    "required": ["valor"]},
                   Nivel.AVISA, mudar,
                   verificar=lambda valor, resultado: estado["valor"] == valor),
        Ferramenta("estado_teste", "teste", SEM, Nivel.LIVRE,
                   lambda: Resultado(True, str(estado["valor"]), dados=dict(estado))),
    ]


def registro_falso(chamadas=None):
    chamadas = [] if chamadas is None else chamadas
    return Registro(pasta_dados=pasta_temp(), modulos=[], ferramentas=ferramentas_falsas(chamadas))


# ---------------- registro ----------------

def test_registro_carrega_modulos_reais():
    r = Registro(pasta_dados=pasta_temp())
    nomes = {t["name"] for t in r.para_api()}
    for esperado in ("ver_hora_data", "ver_uso_pc", "ver_temperatura",
                     "controlar_midia", "abrir_pasta", "buscar_arquivo", "mover_para_lixeira",
                     "bloquear_tela", "desligar_pc", "reiniciar_pc", "suspender_pc",
                     "mostrar_notificacao", "desfazer_ultima"):
        assert esperado in nomes, esperado
    # volume, apps e sites são do plugin obrigatório "controle_pc" (sem dobro no núcleo)
    from executor.ferramentas import apps, audio, web
    do_plugin = {f.nome: f for m in (audio, apps, web) for f in m.FERRAMENTAS}
    for nome in ("mudar_volume", "mudo", "abrir_app", "fechar_app", "abrir_site", "pesquisar"):
        assert nome in do_plugin and nome not in nomes, nome
    assert do_plugin["fechar_app"].nivel == Nivel.AVISA
    for t in r.para_api():
        assert set(t) == {"name", "description", "input_schema"}
        assert t["input_schema"]["type"] == "object"
    # níveis certos nas ações perigosas
    assert r.ferramentas["desligar_pc"].nivel == Nivel.CONFIRMA
    assert r.ferramentas["reiniciar_pc"].nivel == Nivel.CONFIRMA
    assert r.ferramentas["suspender_pc"].nivel == Nivel.CONFIRMA
    assert r.ferramentas["mover_para_lixeira"].nivel == Nivel.CONFIRMA


def test_modulo_que_falta_nao_quebra():
    r = Registro(pasta_dados=pasta_temp(), modulos=["modulo_que_nao_existe.ferramentas"])
    assert "desfazer_ultima" in r.ferramentas


def test_livre_executa_e_audita():
    chamadas = []
    r = registro_falso(chamadas)
    res = r.executar("livre_teste", {})
    assert res.ok and chamadas == [("livre_teste", {})]
    with sqlite3.connect(r.banco) as con:
        linha = con.execute("SELECT ferramenta, ok, nivel FROM auditoria").fetchone()
    assert linha == ("livre_teste", 1, "livre")
    assert r.banco.parent == r.pasta and r.pasta.name.startswith("atlas_teste_")


def test_ferramenta_desconhecida():
    r = registro_falso()
    res = r.executar("formatar_disco", {})
    assert not res.ok
    assert r.ultimas_auditorias(1)[0]["ferramenta"] == "formatar_disco"


def test_confirma_pede_sim():
    chamadas = []
    r = registro_falso(chamadas)
    res = r.executar("desligar_teste", {})
    assert not res.ok and res.dados == {"precisa_confirmar": True}
    assert chamadas == [] and r.tem_pendente()
    res = r.executar_pendente()
    assert res.ok and chamadas == [("desligar_teste", {})]
    assert not r.tem_pendente()
    # e direto com confirmado=True
    assert r.executar("desligar_teste", {}, confirmado=True).ok


def test_confirma_cancelado_nao_executa():
    chamadas = []
    r = registro_falso(chamadas)
    r.executar("desligar_teste", {})
    r.cancelar_pendente()
    assert not r.executar_pendente().ok
    assert chamadas == []


def test_proibido_nunca_executa():
    chamadas = []
    r = registro_falso(chamadas)
    assert "apagar_de_vez" not in {t["name"] for t in r.para_api()}
    assert not r.executar("apagar_de_vez", {}).ok
    assert not r.executar("apagar_de_vez", {}, confirmado=True).ok
    assert chamadas == []


def test_tempo_maximo():
    r = registro_falso()
    t0 = time.time()
    res = r.executar("lenta", {})
    assert not res.ok and time.time() - t0 < 1.5
    assert "Demorou" in res.mensagem


def test_excecao_vira_mensagem_amigavel():
    r = registro_falso()
    res = r.executar("explode", {})
    assert not res.ok and "bum" not in res.mensagem


def test_validacao_e_verificacao_e_desfazer():
    r = registro_falso()
    assert not r.executar("mudar_teste", {}).ok                   # falta valor
    assert not r.executar("mudar_teste", {"valor": "alto"}).ok    # tipo errado
    assert not r.executar("mudar_teste", {"valor": 500}).ok       # acima do máximo
    res = r.executar("mudar_teste", {"valor": 7, "extra": "ignorado"})
    assert res.ok and res.verificado
    assert r.executar("estado_teste").mensagem == "7"
    assert r.executar("desfazer_ultima").ok
    assert r.executar("estado_teste").mensagem == "1"
    assert not r.executar("desfazer_ultima").ok                   # nada mais para desfazer


def test_validar():
    esquema = {"type": "object", "properties": {"a": {"type": "string", "enum": ["x", "y"]}},
               "required": ["a"]}
    assert validar(esquema, {"a": "x"}) is None
    assert validar(esquema, {"a": "z"})
    assert validar(esquema, {})


# ---------------- ferramentas seguras de verdade ----------------

def test_hora_data():
    r = Registro(pasta_dados=pasta_temp())
    res = r.executar("ver_hora_data")
    assert res.ok and res.mensagem.startswith("São ") and "de 20" in res.mensagem


def test_uso_pc():
    r = Registro(pasta_dados=pasta_temp())
    res = r.executar("ver_uso_pc")
    assert res.ok, res.mensagem
    assert 0 <= res.dados["cpu"] <= 100
    assert 0 < res.dados["memoria"]["porcento"] <= 100


def test_temperatura():
    from executor.ferramentas import sistema
    falsa = pasta_temp()
    for i, (tipo, mili) in enumerate([("acpitz", 27800), ("x86_pkg_temp", 91000)]):
        (falsa / f"thermal_zone{i}").mkdir()
        (falsa / f"thermal_zone{i}" / "type").write_text(tipo)
        (falsa / f"thermal_zone{i}" / "temp").write_text(str(mili))
    assert sistema.ler_temperaturas(falsa) == {"acpitz": 27.8, "x86_pkg_temp": 91.0}
    res = Registro(pasta_dados=pasta_temp()).executar("ver_temperatura")
    assert res.ok or "Não consegui" in res.mensagem


def test_buscar_arquivo():
    from executor.ferramentas import arquivos
    raiz = pasta_temp()
    (raiz / "Documentos" / "escola").mkdir(parents=True)
    (raiz / "Documentos" / "escola" / "Relatório de Ciências.pdf").write_text("x")
    (raiz / ".escondida").mkdir()
    (raiz / ".escondida" / "relatorio secreto.txt").write_text("x")
    (raiz / "node_modules").mkdir()
    (raiz / "node_modules" / "relatorio.js").write_text("x")
    achados, _ = arquivos.buscar("relatorio ciencias", raiz=raiz)
    assert [p.name for p in achados] == ["Relatório de Ciências.pdf"]
    achados, _ = arquivos.buscar("relatorio", raiz=raiz)
    assert all(".escondida" not in str(p) and "node_modules" not in str(p) for p in achados)
    assert arquivos.buscar("nada_disso_existe", raiz=raiz)[0] == []
    # na pasta pessoal de verdade, com limite de tempo
    t0 = time.time()
    res = Registro(pasta_dados=pasta_temp()).executar("buscar_arquivo", {"nome": "zzqqxx_inexistente"})
    assert res.ok and time.time() - t0 < arquivos.BUSCA_TEMPO + 2


def test_lixeira_protege():
    from executor.ferramentas import arquivos
    r = Registro(pasta_dados=pasta_temp())
    fora = pasta_temp() / "arquivo.txt"
    fora.write_text("x")
    # fora da pasta pessoal e a própria pasta pessoal: recusa, mesmo confirmado
    assert not r.executar("mover_para_lixeira", {"caminho": str(fora)}, confirmado=True).ok
    assert fora.exists()
    assert not r.executar("mover_para_lixeira", {"caminho": str(Path.home())}, confirmado=True).ok
    assert arquivos._protegido(Path.home() / ".atlas")


def test_achar_app():
    from executor.ferramentas import apps
    pasta = pasta_temp()
    (pasta / "org.gnome.Calculator.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Calculator\nName[pt_BR]=Calculadora\n"
        "Exec=gnome-calculator\n")
    (pasta / "com.discordapp.Discord.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Discord\n"
        "Exec=/usr/bin/flatpak run com.discordapp.Discord\n")
    (pasta / "escondido.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Escondido\nNoDisplay=true\nExec=x\n")
    (pasta / "firefox.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Firefox Web Browser\nName[pt_BR]=Navegador Firefox\n"
        "Exec=firefox %u\n")
    lista = apps.listar_apps([pasta])
    assert {a["id"] for a in lista} == {"org.gnome.Calculator", "com.discordapp.Discord", "firefox"}
    assert apps.achar_app("calculadora", lista)[0]["id"] == "org.gnome.Calculator"
    assert apps.achar_app("a Calculadora", lista)[0]["id"] == "org.gnome.Calculator"
    assert apps.achar_app("discórdi", lista)[0]["id"] == "com.discordapp.Discord"
    assert apps.achar_app("navegador", lista)[0]["id"] == "firefox"
    assert apps.achar_app("photoshop", lista)[0] is None
    assert apps._binario(lista[[a["id"] for a in lista].index("firefox")]) == "firefox"
    # os apps de verdade deste PC são lidos sem erro
    assert isinstance(apps.listar_apps(), list)


def test_web_endereco():
    from executor.ferramentas import web
    assert web.montar_endereco("YouTube") == "https://www.youtube.com"
    assert web.montar_endereco("g1.globo.com") == "https://g1.globo.com"
    assert web.montar_endereco("http://exemplo.com.br/a") == "http://exemplo.com.br/a"
    assert web.montar_endereco("file:///etc/passwd") is None
    assert web.montar_endereco("rm -rf") is None


def test_ver_volume_so_le():
    from executor.ferramentas import _comum
    if not _comum.tem("wpctl"):
        return
    res = Registro(pasta_dados=pasta_temp()).executar("ver_volume")
    assert res.ok or res.mensagem       # só lê; não muda nada


# ---------------- laço do Haiku com cliente falso ----------------

class FluxoFalso:
    def __init__(self, resposta):
        self.resposta = resposta

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    @property
    def text_stream(self):
        for bloco in self.resposta["blocos"]:
            if bloco.type == "text":
                # manda em pedaços pequenos, como o streaming de verdade
                for i in range(0, len(bloco.text), 7):
                    yield bloco.text[i:i + 7]

    def get_final_message(self):
        return SimpleNamespace(content=self.resposta["blocos"], stop_reason=self.resposta["fim"])


class ClienteFalso:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.pedidos = []
        self.messages = self

    def stream(self, **kw):
        import copy
        self.pedidos.append(copy.deepcopy(kw))
        return FluxoFalso(self.respostas.pop(0))


def texto(t):
    return SimpleNamespace(type="text", text=t)


def uso(id_, nome, entrada=None):
    return SimpleNamespace(type="tool_use", id=id_, name=nome, input=entrada or {})


def test_laco_ferramenta_simples():
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    chamadas = []
    r = registro_falso(chamadas)
    cliente = ClienteFalso([
        {"blocos": [texto("Deixa eu ver isso para você."), uso("t1", "livre_teste")],
         "fim": "tool_use"},
        {"blocos": [texto("Pronto, fiz o que você pediu. Mais alguma coisa?")], "fim": "end_turn"},
    ])
    msgs = [{"role": "user", "content": "faz o teste"}]
    frases = list(conversar_com_ferramentas(cliente, "claude-haiku-5-5", "sis", msgs, r))
    assert frases == ["Deixa eu ver isso para você.", "Pronto, fiz o que você pediu.",
                      "Mais alguma coisa?"], frases
    assert chamadas == [("livre_teste", {})]
    # pedido certo à API
    p = cliente.pedidos[0]
    assert p["model"] == "claude-haiku-5-5" and p["thinking"] == {"type": "disabled"}
    assert any(t["name"] == "livre_teste" for t in p["tools"])
    # tool_result voltou numa mensagem só, ligado ao id certo
    segunda = cliente.pedidos[1]["messages"]
    assert segunda[-1]["role"] == "user"
    assert segunda[-1]["content"][0]["type"] == "tool_result"
    assert segunda[-1]["content"][0]["tool_use_id"] == "t1"
    assert segunda[-1]["content"][0]["is_error"] is False
    assert msgs[-1]["role"] == "assistant"


def test_laco_varias_ferramentas_numa_volta():
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    chamadas = []
    r = registro_falso(chamadas)
    cliente = ClienteFalso([
        {"blocos": [uso("a", "livre_teste"), uso("b", "explode")], "fim": "tool_use"},
        {"blocos": [texto("Uma deu certo e a outra falhou.")], "fim": "end_turn"},
    ])
    msgs = [{"role": "user", "content": "faz duas"}]
    list(conversar_com_ferramentas(cliente, "m", "s", msgs, r))
    resultados = cliente.pedidos[1]["messages"][-1]["content"]
    assert [x["tool_use_id"] for x in resultados] == ["a", "b"]
    assert [x["is_error"] for x in resultados] == [False, True]


def test_laco_confirmacao_sim():
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    chamadas = []
    r = registro_falso(chamadas)
    cliente = ClienteFalso([
        {"blocos": [uso("d1", "desligar_teste")], "fim": "tool_use"},
        {"blocos": [texto("Vou desligar o computador, posso?")], "fim": "end_turn"},
    ])
    msgs = [{"role": "user", "content": "desliga o pc"}]
    frases = list(conversar_com_ferramentas(cliente, "m", "s", msgs, r))
    assert frases[-1].endswith("posso?") and chamadas == [] and r.tem_pendente()
    resultado = cliente.pedidos[1]["messages"][-1]["content"][0]
    assert resultado["is_error"] is False and "posso" in resultado["content"]
    # próxima fala: "sim" executa sem chamar a API
    msgs.append({"role": "user", "content": "Sim, pode."})
    frases = list(conversar_com_ferramentas(cliente, "m", "s", msgs, r))
    assert chamadas == [("desligar_teste", {})] and len(frases) == 1 and "feito" in frases[0]
    assert len(cliente.pedidos) == 2
    linhas = r.ultimas_auditorias(5)
    assert linhas[0]["ferramenta"] == "desligar_teste" and linhas[0]["confirmado"] == 1


def test_laco_confirmacao_nao_e_posso_automatico():
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    chamadas = []
    r = registro_falso(chamadas)
    # o Haiku esqueceu de perguntar: o Atlas pergunta sozinho
    cliente = ClienteFalso([
        {"blocos": [uso("d1", "desligar_teste")], "fim": "tool_use"},
        {"blocos": [texto("Certo, vou desligar o computador agora.")], "fim": "end_turn"},
    ])
    msgs = [{"role": "user", "content": "desliga"}]
    frases = list(conversar_com_ferramentas(cliente, "m", "s", msgs, r))
    assert frases[-1] == "Posso?"
    msgs.append({"role": "user", "content": "não"})
    frases = list(conversar_com_ferramentas(cliente, "m", "s", msgs, r))
    assert chamadas == [] and not r.tem_pendente() and "não fiz" in frases[0]


def test_laco_confirmacao_outro_pedido_cancela():
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    chamadas = []
    r = registro_falso(chamadas)
    r.executar("desligar_teste", {})          # ficou esperando o sim
    cliente = ClienteFalso([{"blocos": [texto("São três da tarde.")], "fim": "end_turn"}])
    msgs = [{"role": "user", "content": "que horas são?"}]
    frases = list(conversar_com_ferramentas(cliente, "m", "s", msgs, r))
    assert frases == ["São três da tarde."] and chamadas == [] and not r.tem_pendente()


def test_sim_e_nao():
    from cerebro.ferramentas_haiku import e_sim, e_so_nao
    for s in ("sim", "Sim!", "pode", "pode sim", "manda ver", "claro, pode desligar", "isso"):
        assert e_sim(s), s
    for s in ("não", "não, espera", "deixa pra lá", "que horas são", "", "sim mas não agora"):
        assert not e_sim(s), s
    assert e_so_nao("não") and e_so_nao("cancela") and not e_so_nao("que horas são")


def test_haiku_com_ferramentas_interface():
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    r = registro_falso()
    cliente = ClienteFalso([{"blocos": [texto("Oi, Bia. Tudo certo por aqui?")], "fim": "end_turn"}])
    h = HaikuComFerramentas(registro=r, cliente=cliente, modelo="claude-haiku-5-5",
                            personalidade="Você é o Atlas.\nPor enquanto você só conversa: x")
    frases = list(h.responder("oi"))
    assert frases == ["Oi, Bia.", "Tudo certo por aqui?"] or frases == ["Oi, Bia. Tudo certo por aqui?"]
    assert h.historico[-1]["content"].endswith("?")          # o núcleo lê isso
    from cerebro.ferramentas_haiku import sistema_texto
    sistema = sistema_texto(cliente.pedidos[0]["system"])
    assert "Por enquanto você só conversa" not in sistema and "ferramentas" in sistema


def test_corte_com_ferramenta_rodando_nao_quebra_o_historico():
    """07/12/2026: o usuário cortou enquanto o WhatsApp era enviado e já falou outra coisa; a
    fala nova foi para a API com um tool_use sem tool_result (400, "erro na conversa")."""
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    r = registro_falso()
    cliente = ClienteFalso([
        {"blocos": [texto("Mandando."), uso("t1", "livre_teste")], "fim": "tool_use"},
        {"blocos": [texto("Certo, para a Mãe então.")], "fim": "end_turn"},     # fala nova
    ])
    h = HaikuComFerramentas(registro=r, cliente=cliente, modelo="claude-haiku-5-5",
                            personalidade="Você é o Atlas.")
    executar = r.executar
    nova = []

    def executar_cortado(nome, entrada):
        # enquanto a ferramenta roda, o usuário corta e fala de novo
        nova.extend(h.responder("não, o nome é mãe"))
        return executar(nome, entrada)
    r.executar = executar_cortado
    antiga = list(h.responder("manda pra minha mãe"))
    assert antiga == ["Mandando."] and nova == ["Certo, para a Mãe então."]
    msgs = cliente.pedidos[1]["messages"]
    for i, m in enumerate(msgs):                 # todo tool_use com o tool_result logo depois
        ids = [b["id"] for b in m["content"] if isinstance(m["content"], list)
               and b.get("type") == "tool_use"] if m["role"] == "assistant" else []
        if ids:
            seguinte = msgs[i + 1]["content"]
            assert [b["tool_use_id"] for b in seguinte] == ids, msgs
    assert len(cliente.pedidos) == 2             # a resposta antiga não pediu mais nada à API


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


def test_haiku_usa_cache_com_hora_no_fim(tmp_path):
    """Ferramentas + texto fixo + memória ficam no cache; a hora vai junto da fala (assim o
    histórico também vem do cache na fala seguinte)."""
    from executor.registro import Registro
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    r = Registro(pasta_dados=tmp_path, modulos=[])
    cliente = ClienteFalso([{"blocos": [texto("Oi.")], "fim": "end_turn"},
                            {"blocos": [texto("Oi de novo.")], "fim": "end_turn"}])
    h = HaikuComFerramentas(registro=r, cliente=cliente, modelo="claude-haiku-5-5",
                            personalidade="Você é o Atlas.")
    list(h.responder("oi"))
    list(h.responder("e aí"))
    p1, p2 = cliente.pedidos[0], cliente.pedidos[1]
    assert p1["cache_control"] == {"type": "ephemeral"}
    assert p1["system"][0]["cache_control"]["ttl"] == "1h"
    assert all("Agora são" not in b["text"] for b in p1["system"])
    assert "Agora são" in p1["messages"][0]["content"]
    assert p1["system"] == p2["system"]                # as instruções não mudam entre as falas
    assert p2["messages"][0] == p1["messages"][0]      # e o começo da conversa também não


def test_historico_corta_de_uma_vez_para_o_cache_durar():
    from cerebro.ferramentas_haiku import HISTORICO_MAX, _aparar
    msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"}
            for i in range(HISTORICO_MAX)]
    assert _aparar(msgs) == msgs                       # até o limite: nada muda (cache vale)
    msgs.append({"role": "user", "content": "nova"})
    cortado = _aparar(msgs)
    assert len(cortado) <= HISTORICO_MAX // 2 + 1 and cortado[0]["role"] == "user"
    assert _aparar(cortado + [{"role": "assistant", "content": "x"}])[:len(cortado)] == cortado


def test_ferramentas_de_plugin_ficam_escondidas_e_a_ia_procura(tmp_path):
    """Só as essenciais vão em toda fala; as dos plugins vão adiadas, com a busca da API."""
    from executor.registro import Registro
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    r = Registro(pasta_dados=tmp_path, modulos=[])
    vazio = {"type": "object", "properties": {}}
    r.adicionar(Ferramenta("criar_design", "Cria design no Canva.", vazio, Nivel.LIVRE,
                           lambda: Resultado(True, "ok"), tags=["plugin", "canva"], adiada=True))
    cliente = ClienteFalso([{"blocos": [texto("Oi.")], "fim": "end_turn"}])
    h = HaikuComFerramentas(registro=r, cliente=cliente, modelo="claude-haiku-5-5",
                            personalidade="Você é o Atlas.")
    list(h.responder("oi"))
    tools = cliente.pedidos[0]["tools"]
    canva = next(t for t in tools if t.get("name") == "criar_design")
    assert canva["defer_loading"] is True
    assert any(t.get("type", "").startswith("tool_search_tool") for t in tools)
    assert not any(t.get("defer_loading") for t in tools if t.get("name") == "desfazer_ultima")
    assert "Canva" in cliente.pedidos[0]["system"][0]["text"]      # a IA sabe que existe
