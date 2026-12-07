"""Plugin Obsidian (plugins/exemplos/obsidian): servidor MCP local que lê e escreve as notas
.md do cofre. Tudo numa pasta temporária, sem rede."""
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

from config import ajustes                                   # noqa: E402
from executor.contrato import Nivel                          # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402
from mcp_falso import EXEMPLOS, conferir_manifesto           # noqa: E402

spec = importlib.util.spec_from_file_location("obsidian_srv", EXEMPLOS / "obsidian" / "servidor.py")
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)


@pytest.fixture
def cofre(tmp_path):
    c = tmp_path / "MeuCofre"
    (c / "Projetos").mkdir(parents=True)
    (c / ".obsidian").mkdir()
    (c / ".obsidian" / "daily-notes.json").write_text(json.dumps({"folder": "Diário"}))
    (c / "Ideias.md").write_text("# Ideias\n- um robô que rega plantas\n", encoding="utf-8")
    (c / "Projetos" / "Atlas.md").write_text("Assistente de voz. Próximo: plugins MCP.", encoding="utf-8")
    (c / "Escola.md").write_text("Prova de **história** na sexta.", encoding="utf-8")
    (c / ".obsidian" / "segredo.md").write_text("não ler", encoding="utf-8")
    return c


def servidor(cofre, so_ler=False):
    return srv.Servidor(srv.Cofre(str(cofre)), so_ler, hoje=lambda: date(2026, 12, 7))


def test_manifesto():
    conferir_manifesto("obsidian")


def test_buscar_e_ler(cofre):
    s = servidor(cofre)
    r = s.chamar("buscar_notas", {"texto": "historia"})          # sem acento também acha
    assert "Escola" in r and "história" in r
    assert "Projetos/Atlas" in s.chamar("buscar_notas", {"texto": "plugins"})
    assert "Nenhuma nota" in s.chamar("buscar_notas", {"texto": "segredo"})   # .obsidian fica fora
    assert "robô" in s.chamar("ler_nota", {"nome": "ideias"})
    assert "Assistente" in s.chamar("ler_nota", {"nome": "Atlas"})
    with pytest.raises(srv.Erro, match="Não achei"):
        s.chamar("ler_nota", {"nome": "nada disso"})


def test_escrever_sem_apagar(cofre):
    s = servidor(cofre)
    assert "Criei" in s.chamar("criar_nota", {"titulo": "Filmes", "texto": "- Up", "pasta": "Listas"})
    assert (cofre / "Listas" / "Filmes.md").read_text() == "- Up\n"
    with pytest.raises(srv.Erro, match="Já existe"):
        s.chamar("criar_nota", {"titulo": "Ideias", "texto": "x"})
    assert "robô" in (cofre / "Ideias.md").read_text()            # não sobrescreveu
    s.chamar("acrescentar_na_nota", {"nome": "Escola", "texto": "Levar régua."})
    assert (cofre / "Escola.md").read_text() == "Prova de **história** na sexta.\nLevar régua.\n"
    r = s.chamar("anotar_no_dia", {"texto": "estudar frações"})
    assert "Diário/2026-12-07" in r
    assert (cofre / "Diário" / "2026-12-07.md").read_text() == "- estudar frações\n"
    s.chamar("anotar_no_dia", {"texto": "ligar pro vô"})
    assert (cofre / "Diário" / "2026-12-07.md").read_text().count("- ") == 2


def test_nao_sai_do_cofre(cofre):
    s = servidor(cofre)
    for nome in ("../fora", "a/../../fora", "..", "./x"):
        with pytest.raises(srv.Erro):
            s.chamar("criar_nota", {"titulo": nome, "texto": "x"})
    assert not (cofre.parent / "fora.md").exists()
    s.chamar("criar_nota", {"titulo": "/etc/passwd", "texto": "x"})     # vira nota DENTRO do cofre
    assert (cofre / "etc" / "passwd.md").exists()


def test_so_ler_e_sem_cofre(cofre):
    s = servidor(cofre, so_ler=True)
    assert [f["name"] for f in s.ferramentas()] == ["buscar_notas", "ler_nota", "listar_notas_recentes"]
    with pytest.raises(srv.Erro, match="só ler"):
        s.chamar("criar_nota", {"titulo": "x", "texto": "y"})
    r = srv.tratar(srv.Servidor(srv.Cofre("")), {"id": 1, "method": "tools/list"})
    assert "Configurar" in r["error"]["message"]


def test_argumentos_estranhos_nao_derrubam_o_servidor(cofre):
    r = srv.tratar(servidor(cofre), {"id": 2, "method": "tools/call",
                                     "params": {"name": "ler_nota", "arguments": ["Ideias"]}})
    assert r["result"]["isError"] and "Não consegui" in r["result"]["content"][0]["text"]


def test_no_atlas(cofre, tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]), pasta_plugins=tmp_path / "p",
                         pasta_dados=tmp_path / "d", mostrar=lambda t: True,
                         pastas_oficiais=[EXEMPLOS])
    car.descobrir()
    try:
        assert not car.ligar("obsidian", aceitar_permissoes=True).ok      # falta o cofre
        assert "Configurar" in car.plugins["obsidian"].erro
        assert car.salvar_config("obsidian", {"cofre": str(cofre)}).ok
        assert car.ligar("obsidian", aceitar_permissoes=True).ok, car.plugins["obsidian"].erro
        f = car.registro.ferramentas
        assert f["obsidian_buscar_notas"].nivel == Nivel.LIVRE
        assert f["obsidian_anotar_no_dia"].nivel == Nivel.AVISA
        r = car.registro.executar("obsidian_anotar_no_dia", {"texto": "teste"})
        assert r.ok and "nota de hoje" in r.mensagem
    finally:
        for info in list(car.plugins.values()):
            car._desligar(info)
