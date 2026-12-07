# SPDX-License-Identifier: MIT
"""Servidor MCP de teste (só a biblioteca padrão do Python).

    python servidor.py            # stdio: uma mensagem JSON por linha
    python servidor.py --http 0   # HTTP streamable em 127.0.0.1 (porta livre; imprime a porta)

Ferramentas: somar, repetir e enviar_recado (de mentira: não envia nada; serve para ver o
Atlas pedir confirmação).
"""
import json
import sys

FERRAMENTAS = [
    {"name": "somar", "description": "Soma dois números.",
     "inputSchema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                     "required": ["a", "b"]}},
    {"name": "repetir", "description": "Devolve o mesmo texto (teste de eco).",
     "inputSchema": {"type": "object", "properties": {"texto": {"type": "string"}}, "required": ["texto"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "enviar_recado", "description": "Envia um recado (de mentira, é só um teste).",
     "inputSchema": {"type": "object", "properties": {"texto": {"type": "string"}}, "required": ["texto"]}},
]


def chamar(nome, args):
    if nome == "somar":
        a, b = args.get("a", 0), args.get("b", 0)
        return f"{a} + {b} = {a + b:g}", False
    if nome == "repetir":
        return str(args.get("texto", "")), False
    if nome == "enviar_recado":
        return f"Recado de mentira enviado: {args.get('texto', '')}", False
    return f"Não conheço {nome}.", True


def tratar(msg):
    metodo, ident = msg.get("method"), msg.get("id")
    if ident is None:
        return None
    if metodo == "initialize":
        res = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2025-06-18"),
               "capabilities": {"tools": {}}, "serverInfo": {"name": "atlas-teste", "version": "1"}}
    elif metodo == "ping":
        res = {}
    elif metodo == "tools/list":
        res = {"tools": FERRAMENTAS}
    elif metodo == "tools/call":
        p = msg.get("params") or {}
        try:
            texto, erro = chamar(p.get("name"), p.get("arguments") or {})
        except Exception as e:      # argumento estranho ("a": "dois"): erro da ferramenta, o servidor segue
            texto, erro = f"Não consegui: {e}", True
        res = {"content": [{"type": "text", "text": texto}], "isError": erro}
    else:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "método desconhecido"}}
    return {"jsonrpc": "2.0", "id": ident, "result": res}


def stdio():
    for linha in sys.stdin:
        try:
            msg = json.loads(linha)
        except ValueError:
            continue
        r = tratar(msg if isinstance(msg, dict) else {})
        if r is not None:
            sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def http(porta):
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class T(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            corpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            r = tratar(json.loads(corpo or b"{}"))
            if r is None:
                self.send_response(202)
                self.end_headers()
                return
            dados = json.dumps(r).encode()
            sse = r.get("result", {}).get("content") is not None   # tools/call vem em SSE
            self.send_response(200)
            self.send_header("Mcp-Session-Id", "sessao-teste")
            if sse:
                dados = b"event: message\ndata: " + dados + b"\n\n"
                self.send_header("Content-Type", "text/event-stream")
            else:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_DELETE(self):  # noqa: N802
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", porta), T)
    print(s.server_address[1], flush=True)
    s.serve_forever()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--http":
        http(int(sys.argv[2]))
    else:
        stdio()
