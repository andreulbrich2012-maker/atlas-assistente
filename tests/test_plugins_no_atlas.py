"""Os plugins ligados ao Atlas: pacote grátis aparece, o app liga pelo preferencias.json e o
filtro de prompt chega ao Haiku."""
import pytest

from config import ajustes, preferencias


@pytest.fixture(autouse=True)
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    return tmp_path


def test_pacote_gratis_aparece_e_o_app_liga_pelo_arquivo(tmp_path):
    from executor.registro import Registro
    from plugins.carregador import Carregador
    r = Registro(pasta_dados=tmp_path, modulos=[])
    c = Carregador(r)
    nomes = {p["nome"] for p in c.lista()}
    assert {"jogos_voz", "visual"} <= nomes                # embutidos em plugins/exemplos
    obrigatorios = {p["nome"] for p in c.lista() if p["obrigatorio"]}
    assert set(c.sincronizar()) == obrigatorios            # os obrigatórios ligam sozinhos
    # o app de ajustes grava "ligado" (com as permissões aceitas) e o Atlas segue sozinho
    preferencias.salvar_extra("plugins", {"visual": {"ligado": True, "permissoes": [],
                                                     "config": {"nome": "Jarvis"}}})
    assert c.sincronizar() == ["visual"]
    assert "mudar_nome_assistente" in r.ferramentas
    assert c.filtrar("prompt", "Você é o Atlas.") == "Você é o Jarvis."
    preferencias.salvar_extra("plugins", {"visual": {"ligado": False}})
    assert c.sincronizar() == ["visual"]
    assert c.filtrar("prompt", "Você é o Atlas.") == "Você é o Atlas."


def test_filtro_de_prompt_do_haiku():
    from cerebro import ferramentas_haiku as fh
    try:
        fh.FILTRO_PROMPT = lambda t: t.replace("Atlas", "Jarvis")
        assert fh.filtrar_prompt("Sou o Atlas") == "Sou o Jarvis"
        fh.FILTRO_PROMPT = lambda t: 1 / 0                  # plugin quebrado não derruba
        assert fh.filtrar_prompt("Sou o Atlas") == "Sou o Atlas"
    finally:
        fh.FILTRO_PROMPT = None


def test_estado_vivo_e_o_que_mostrou(tmp_path):
    from executor.registro import Registro
    from plugins import carregador as mod
    mostrado = []
    c = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]), mostrar=mostrado.append)
    c.arquivo_estado = tmp_path / "plugins_estado.json"
    assert c.ligar("jogos_voz").ok
    vivo = mod.ler_estado(c.arquivo_estado)["plugins"]
    assert vivo["jogos_voz"]["estado"] == "ligado" and "rolar_dado" in vivo["jogos_voz"]["ferramentas"]
    assert "rola um dado de 20" in [p for p in c.lista() if p["nome"] == "jogos_voz"][0]["exemplos"]
    import time
    antes = time.time()
    c.registro.ferramentas["rolar_dado"].funcao(lados=20)
    assert mostrado and mostrado[-1].startswith("🎲") and c.mostrou_em >= antes
