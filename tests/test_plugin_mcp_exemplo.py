"""Servidor MCP de exemplo (plugins/exemplos/mcp_exemplo/servidor.py), chamado direto."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "mcp_exemplo_srv", Path(__file__).resolve().parent.parent / "plugins" / "exemplos" / "mcp_exemplo" / "servidor.py")
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)


def chamar(nome, argumentos):
    return srv.tratar({"id": 1, "method": "tools/call",
                       "params": {"name": nome, "arguments": argumentos}})["result"]


def test_somar():
    r = chamar("somar", {"a": 2, "b": 3})
    assert not r["isError"] and r["content"][0]["text"] == "2 + 3 = 5"


def test_argumento_estranho_vira_erro_e_nao_derruba_o_servidor():
    r = chamar("somar", {"a": "dois", "b": 3})
    assert r["isError"] and "Não consegui" in r["content"][0]["text"]
