# SPDX-License-Identifier: MIT
"""Servidor MCP local do Obsidian (stdio, só a biblioteca padrão; sem internet).

O Obsidian guarda as notas como arquivos .md numa pasta (o "cofre"). Este servidor lê e
escreve essas notas direto, com o Obsidian aberto ou não. Nunca apaga nada e nunca sai da
pasta do cofre.

    python servidor.py --cofre ~/Documentos/MeuCofre [--so-ler true]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

IGNORAR = {".obsidian", ".trash", ".git", "node_modules"}
MAX_TEXTO = 6000


class Erro(Exception):
    pass


def _sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


class Cofre:
    def __init__(self, pasta: str):
        self.raiz = Path(os.path.expanduser(pasta or "")).resolve() if pasta else None

    def conferir(self):
        if not self.raiz:
            raise Erro("Falta a pasta do cofre do Obsidian. Veja em Configurar.")
        if not self.raiz.is_dir():
            raise Erro(f"Não achei a pasta do cofre ({self.raiz.name}). Veja em Configurar.")

    def notas(self) -> list:
        self.conferir()
        saida = []
        for pasta, subpastas, arquivos in os.walk(self.raiz):
            subpastas[:] = [d for d in subpastas if d not in IGNORAR and not d.startswith(".")]
            saida += [Path(pasta) / a for a in arquivos if a.lower().endswith(".md")]
        return saida

    def relativo(self, p: Path) -> str:
        return p.relative_to(self.raiz).with_suffix("").as_posix()

    def dentro(self, nome: str) -> Path:
        """Caminho seguro de uma nota (sempre .md, nunca fora do cofre)."""
        self.conferir()
        nome = (nome or "").strip().strip("/").replace("\\", "/")
        if nome.lower().endswith(".md"):
            nome = nome[:-3]
        nome = re.sub(r'[<>:"|?*\x00-\x1f]', "", nome).strip()
        if not nome or any(parte in ("..", ".") for parte in nome.split("/")):
            raise Erro("Nome de nota inválido.")
        alvo = (self.raiz / f"{nome}.md").resolve()
        if self.raiz not in alvo.parents:
            raise Erro("Essa nota fica fora do cofre.")
        return alvo

    def achar(self, nome: str) -> Path:
        """A nota pelo nome (com ou sem pasta, sem ligar para acento e maiúscula)."""
        try:
            exato = self.dentro(nome)
            if exato.is_file():
                return exato
        except Erro:
            pass
        alvo = _sem_acento(Path(nome.replace("\\", "/")).name.removesuffix(".md"))
        todas = self.notas()
        iguais = [p for p in todas if _sem_acento(p.stem) == alvo]
        if not iguais:
            iguais = [p for p in todas if alvo and alvo in _sem_acento(p.stem)]
        if not iguais:
            raise Erro(f"Não achei a nota \"{nome}\".")
        return min(iguais, key=lambda p: (len(p.stem), -p.stat().st_mtime))

    def pasta_diaria(self) -> tuple:
        """(pasta, formato) das notas diárias (config do plugin Daily notes, se houver)."""
        try:
            cfg = json.loads((self.raiz / ".obsidian" / "daily-notes.json").read_text("utf-8"))
        except (OSError, ValueError):
            cfg = {}
        return str(cfg.get("folder") or "").strip("/"), str(cfg.get("format") or "YYYY-MM-DD")


def _formato_data(fmt: str, d: date) -> str:
    """O básico do formato moment.js que o Obsidian usa (YYYY, MM, DD)."""
    trocas = {"YYYY": f"{d.year:04d}", "YY": f"{d.year % 100:02d}", "MM": f"{d.month:02d}",
              "DD": f"{d.day:02d}", "M": str(d.month), "D": str(d.day)}
    return re.sub(r"YYYY|YY|MM|DD|M|D", lambda m: trocas[m.group(0)], fmt)


FERRAMENTAS = [
    {"name": "buscar_notas",
     "description": "Procura nas notas do Obsidian por um texto (no título e no conteúdo). "
                    "Devolve as notas que casam com um trecho de cada.",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string", "description": "o que procurar"},
         "quantidade": {"type": "integer", "description": "máximo de notas (padrão 5)"}},
         "required": ["texto"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "ler_nota",
     "description": "Lê uma nota do Obsidian pelo nome (com ou sem a pasta).",
     "inputSchema": {"type": "object", "properties": {
         "nome": {"type": "string", "description": "nome da nota, ex.: Ideias ou Projetos/Atlas"}},
         "required": ["nome"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "listar_notas_recentes",
     "description": "As notas do Obsidian mexidas por último.",
     "inputSchema": {"type": "object", "properties": {
         "quantidade": {"type": "integer", "description": "quantas (padrão 5)"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "criar_nota",
     "description": "Cria uma nota nova no Obsidian com título e texto (não sobrescreve uma "
                    "nota que já existe).",
     "inputSchema": {"type": "object", "properties": {
         "titulo": {"type": "string", "description": "título (vira o nome do arquivo)"},
         "texto": {"type": "string", "description": "conteúdo em Markdown"},
         "pasta": {"type": "string", "description": "pasta dentro do cofre (opcional)"}},
         "required": ["titulo", "texto"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
    {"name": "acrescentar_na_nota",
     "description": "Acrescenta texto no fim de uma nota do Obsidian que já existe.",
     "inputSchema": {"type": "object", "properties": {
         "nome": {"type": "string"}, "texto": {"type": "string"}},
         "required": ["nome", "texto"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
    {"name": "anotar_no_dia",
     "description": "Anota algo na nota diária de hoje do Obsidian (cria a nota do dia se não "
                    "existir). Use para \"anota no Obsidian que...\".",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string", "description": "o que anotar"}},
         "required": ["texto"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
]


class Servidor:
    def __init__(self, cofre: Cofre, so_ler: bool = False, hoje=date.today):
        self.cofre, self.so_ler, self.hoje = cofre, so_ler, hoje

    def ferramentas(self) -> list:
        if self.so_ler:
            return [f for f in FERRAMENTAS if f["annotations"]["readOnlyHint"]]
        return FERRAMENTAS

    def chamar(self, nome: str, a: dict) -> str:
        if nome not in {f["name"] for f in self.ferramentas()}:
            raise Erro(f"Não conheço {nome} (ou o modo só ler está ligado).")
        return getattr(self, nome)(**{k: v for k, v in a.items() if isinstance(k, str)})

    # -- leitura
    def buscar_notas(self, texto: str = "", quantidade: int = 5, **_):
        termos = [t for t in _sem_acento(texto).split() if t]
        if not termos:
            raise Erro("Diga o que procurar.")
        achados = []
        for p in self.cofre.notas():
            try:
                conteudo = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            titulo, corpo = _sem_acento(p.stem), _sem_acento(conteudo)
            pontos = sum(3 for t in termos if t in titulo) + sum(1 for t in termos if t in corpo)
            if all(t in titulo or t in corpo for t in termos):
                i = corpo.find(termos[0])
                trecho = conteudo[max(0, i - 60): i + 140].replace("\n", " ").strip() if i >= 0 else ""
                achados.append((pontos, p.stat().st_mtime, p, trecho))
        if not achados:
            return f"Nenhuma nota fala de \"{texto}\"."
        achados.sort(key=lambda x: (-x[0], -x[1]))
        linhas = [f"- {self.cofre.relativo(p)}" + (f": …{t}…" if t else "")
                  for _, _, p, t in achados[:max(1, min(int(quantidade or 5), 20))]]
        return f"{len(achados)} nota(s):\n" + "\n".join(linhas)

    def ler_nota(self, nome: str = "", **_):
        p = self.cofre.achar(nome)
        texto = p.read_text(encoding="utf-8", errors="replace").strip()
        if len(texto) > MAX_TEXTO:
            texto = texto[:MAX_TEXTO] + "\n[…nota cortada…]"
        return f"# {self.cofre.relativo(p)}\n{texto or '(nota vazia)'}"

    def listar_notas_recentes(self, quantidade: int = 5, **_):
        notas = sorted(self.cofre.notas(), key=lambda p: -p.stat().st_mtime)
        if not notas:
            return "O cofre ainda não tem notas."
        n = max(1, min(int(quantidade or 5), 30))
        return "\n".join(f"- {self.cofre.relativo(p)}" for p in notas[:n])

    # -- escrita (nunca apaga, nunca sobrescreve)
    def criar_nota(self, titulo: str = "", texto: str = "", pasta: str = "", **_):
        nome = f"{pasta.strip('/')}/{titulo}" if pasta and pasta.strip("/") else titulo
        p = self.cofre.dentro(nome)
        if p.exists():
            raise Erro(f"Já existe a nota \"{self.cofre.relativo(p)}\". Posso acrescentar nela.")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text((texto or "").rstrip() + "\n", encoding="utf-8")
        return f"Criei a nota \"{self.cofre.relativo(p)}\"."

    def acrescentar_na_nota(self, nome: str = "", texto: str = "", **_):
        if not (texto or "").strip():
            raise Erro("Diga o que acrescentar.")
        p = self.cofre.achar(nome)
        atual = p.read_text(encoding="utf-8", errors="replace")
        sep = "" if not atual or atual.endswith("\n") else "\n"
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{sep}{texto.rstrip()}\n")
        return f"Acrescentei na nota \"{self.cofre.relativo(p)}\"."

    def anotar_no_dia(self, texto: str = "", **_):
        if not (texto or "").strip():
            raise Erro("Diga o que anotar.")
        pasta, fmt = self.cofre.pasta_diaria()
        nome = _formato_data(fmt, self.hoje())
        p = self.cofre.dentro(f"{pasta}/{nome}" if pasta else nome)
        p.parent.mkdir(parents=True, exist_ok=True)
        atual = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
        sep = "" if not atual or atual.endswith("\n") else "\n"
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{sep}- {texto.strip()}\n")
        return f"Anotei na nota de hoje ({self.cofre.relativo(p)})."


def tratar(srv: Servidor, msg: dict):
    metodo, ident = msg.get("method"), msg.get("id")
    if ident is None:
        return None
    if metodo == "initialize":
        res = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2025-06-18"),
               "capabilities": {"tools": {}}, "serverInfo": {"name": "atlas-obsidian", "version": "1"}}
    elif metodo == "ping":
        res = {}
    elif metodo == "tools/list":
        try:
            srv.cofre.conferir()
        except Erro as e:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32000, "message": str(e)}}
        res = {"tools": srv.ferramentas()}
    elif metodo == "tools/call":
        p = msg.get("params") or {}
        try:
            texto, erro = srv.chamar(str(p.get("name")), p.get("arguments") or {}), False
        except Erro as e:
            texto, erro = str(e), True
        except Exception as e:      # qualquer outro erro vira erro da ferramenta, sem derrubar o servidor
            texto, erro = f"Não consegui: {e}", True
        res = {"content": [{"type": "text", "text": texto}], "isError": erro}
    else:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "método desconhecido"}}
    return {"jsonrpc": "2.0", "id": ident, "result": res}


def main(lista=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cofre", default="")
    ap.add_argument("--so-ler", dest="so_ler", default="")
    a = ap.parse_args(lista)
    srv = Servidor(Cofre(a.cofre), str(a.so_ler).lower() in ("1", "true", "sim", "on"))
    for linha in sys.stdin:
        try:
            msg = json.loads(linha)
        except ValueError:
            continue
        r = tratar(srv, msg if isinstance(msg, dict) else {})
        if r is not None:
            sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
