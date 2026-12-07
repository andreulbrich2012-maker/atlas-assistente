"""Servidor MCP (stdio) que o Claude Code abre para usar as ferramentas do Atlas.

    python -m cerebro.mcp_ponte <caminho do ferramentas.sock>

Fala JSON-RPC, uma mensagem por linha, e repassa tudo para o núcleo pelo socket
(cerebro/ponte_ferramentas.py). Não importa nada pesado do Atlas: sobe em milissegundos.
"""
from __future__ import annotations

import json
import socket
import sys

VERSAO_PADRAO = "2025-06-18"


def perguntar(arquivo: str, pedido: dict, tempo: float = 120) -> dict:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(tempo)
        s.connect(arquivo)
        s.sendall(json.dumps(pedido, ensure_ascii=False).encode() + b"\n")
        dados = b""
        while not dados.endswith(b"\n"):
            parte = s.recv(65536)
            if not parte:
                break
            dados += parte
    return json.loads(dados or b"{}")


def tratar(msg: dict, arquivo: str, perguntar=perguntar):
    """Resposta JSON-RPC para uma mensagem (None para notificações)."""
    metodo = msg.get("method")
    ident = msg.get("id")
    if ident is None:                       # notificação (ex.: notifications/initialized)
        return None
    try:
        if metodo == "initialize":
            versao = (msg.get("params") or {}).get("protocolVersion") or VERSAO_PADRAO
            resultado = {"protocolVersion": versao, "capabilities": {"tools": {}},
                         "serverInfo": {"name": "atlas", "version": "1"}}
        elif metodo == "ping":
            resultado = {}
        elif metodo == "tools/list":
            lista = perguntar(arquivo, {"op": "listar"}).get("ferramentas") or []
            resultado = {"tools": [{"name": f["name"], "description": f.get("description", ""),
                                    "inputSchema": f.get("input_schema") or {"type": "object"}}
                                   for f in lista]}
        elif metodo == "tools/call":
            p = msg.get("params") or {}
            r = perguntar(arquivo, {"op": "executar", "nome": p.get("name"),
                                    "argumentos": p.get("arguments") or {}})
            texto = r.get("texto") or r.get("erro") or "Sem resposta do Atlas."
            resultado = {"content": [{"type": "text", "text": texto}],
                         "isError": not r.get("ok", False)}
        else:
            return {"jsonrpc": "2.0", "id": ident,
                    "error": {"code": -32601, "message": f"método desconhecido: {metodo}"}}
    except OSError:
        resultado = {"content": [{"type": "text", "text": "O Atlas não está respondendo."}],
                     "isError": True} if metodo == "tools/call" else None
        if resultado is None:
            return {"jsonrpc": "2.0", "id": ident,
                    "error": {"code": -32000, "message": "O Atlas não está respondendo."}}
    return {"jsonrpc": "2.0", "id": ident, "result": resultado}


def main():
    arquivo = sys.argv[1]
    for linha in sys.stdin:
        linha = linha.strip()
        if not linha:
            continue
        try:
            msg = json.loads(linha)
        except ValueError:
            continue
        resposta = tratar(msg if isinstance(msg, dict) else {}, arquivo)
        if resposta is not None:
            sys.stdout.write(json.dumps(resposta, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
