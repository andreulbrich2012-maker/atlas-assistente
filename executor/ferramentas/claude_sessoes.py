"""Sessões do app Claude desktop: quais existem e ligar o Remote Control delas.

Os metadados ficam em ~/.config/Claude/claude-code-sessions/<conta>/<org>/local_*.json
(sessionId, title, cwd, isArchived, lastActivityAt em ms, remoteControlUserEnabled...).
Esses arquivos são do app: aqui SÓ LEMOS, nunca escrevemos.

Para ligar o Remote Control não há API: usamos a tela pela acessibilidade (tela.py), sem mexer
no mouse do usuário. O que foi visto de verdade no app (dez/2026, nomes AT-SPI):
  - barra lateral: link "<título> [Em execução] [Remote Control · Conectado|Off-line]" e
    botão "Mais opções para <título>" (o menu dele NÃO tem Remote Control: Abrir em, Fixar,
    Mudar o nome, Fazer fork, Arquivar, Apagar...);
  - no topo da sessão aberta: toggle button "Remote Control" (estado CHECKED quando ligado)
    e botão "Opções do Remote Control".
Então o caminho é: clicar no link da sessão na barra lateral -> esperar abrir -> acionar o
toggle "Remote Control" se não estiver ligado -> conferir (toggle marcado ou o JSON).
NÃO VERIFICADO: o clique de verdade no toggle (não ligamos Remote Control em teste), se o
toggle pede confirmação, e sessões que não aparecem na barra lateral (rolagem/agrupadas).

listar() e ligar_remote() devolvem dicts/listas JSON-serializáveis e não usam gi: o servidor
do celular (celular/servidor.py) também chama essas duas.
"""
import json
import logging
import re
import time
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import normalizar
from plataforma import sistema as plat_sistema

log = logging.getLogger("atlas.claude_sessoes")

PASTA: Path = plat_sistema.pasta_config("Claude") / "claude-code-sessions"   # os testes trocam
APP = "claude"                  # como a tela.py acha o app (AT-SPI: "claude-desktop")
ESPERA_ABRIR = 1.5              # segundos depois de abrir a sessão na barra lateral
ESPERA_CONFERIR = 2.0
MINIMO = 0.6
TODAS_MAX = 15                  # "todas" = as 15 mais recentes, no máximo

# palavras que o usuário fala mas não estão no título ("a sessão do Atlas")
VAZIAS = {"a", "o", "as", "os", "da", "do", "das", "dos", "de", "e", "em", "no", "na", "para",
          "pra", "pro", "com", "um", "uma", "sessao", "sessoes", "conversa", "chat", "claude",
          "aquela", "aquele", "essa", "esse", "que", "sobre"}
# o que vem depois do título no nome do link da barra lateral
_SUFIXO_RE = re.compile(r"\s+(Em execu[çc][ãa]o|Remote Control|Iniciad[oa] pelo Claude|Aguardando)\b",
                        re.IGNORECASE)


# ------------------------------------------------------------------ ler os arquivos
def _ler_todas() -> list:
    sessoes = []
    for arq in sorted(Path(PASTA).glob("*/*/local_*.json")):
        try:
            d = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        sessoes.append(d)
    return sessoes


def _quando(ms) -> str:
    try:
        return datetime.fromtimestamp(float(ms) / 1000).isoformat(timespec="minutes")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def listar(limite: int = 15) -> list:
    """Sessões não arquivadas, da mais recente para a mais antiga, sem título repetido
    (fica a mais recente de cada título). Cada uma:
    {"id", "titulo", "cwd", "ultima_atividade" (ISO), "remote_control" (bool), "repetidas" (n)}."""
    abertas = [d for d in _ler_todas() if not d.get("isArchived")]
    abertas.sort(key=lambda d: d.get("lastActivityAt") or d.get("createdAt") or 0, reverse=True)
    vistas, saida = {}, []
    for d in abertas:
        titulo = (d.get("title") or "").strip() or "Sem título"
        chave = normalizar(titulo)
        if chave in vistas:
            vistas[chave]["repetidas"] += 1
            continue
        item = {"id": d.get("sessionId", ""), "titulo": titulo, "cwd": d.get("cwd", ""),
                "ultima_atividade": _quando(d.get("lastActivityAt")),
                "remote_control": bool(d.get("remoteControlUserEnabled")), "repetidas": 1}
        vistas[chave] = item
        saida.append(item)
    return saida[:max(int(limite), 0)] if limite else saida


# ------------------------------------------------------------------ casar o título falado
def _palavras(texto: str) -> list:
    return [p for p in normalizar(texto).split() if p not in VAZIAS]


def _mesma_palavra(a: str, b: str) -> bool:
    if a == b:
        return True
    raiz = lambda p: p[:-1] if len(p) > 3 and p.endswith("s") else p   # noqa: E731
    if raiz(a) == raiz(b):
        return True
    return len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a))


def nota_titulo(pedido: str, titulo: str) -> float:
    """0..1: quanto o que o usuário falou parece com o título da sessão."""
    p, t = normalizar(pedido), normalizar(titulo)
    if not p or not t:
        return 0.0
    if p == t:
        return 1.0
    pp, tt = _palavras(pedido), _palavras(titulo)
    if not pp:
        return 0.0
    achadas = sum(1 for a in pp if any(_mesma_palavra(a, b) for b in tt))
    cobertura = achadas / len(pp)
    parecido = SequenceMatcher(None, " ".join(pp), " ".join(tt)).ratio()
    nota = max(0.9 * cobertura + 0.1 * parecido, parecido * 0.8)
    if " ".join(pp) and " ".join(pp) in " ".join(tt):
        nota = max(nota, 0.95)
    return round(nota, 3)


def escolher(pedido: str, sessoes: list) -> tuple:
    """(sessão, empatadas). sessões já vêm da mais recente para a mais antiga."""
    notas = [(nota_titulo(pedido, s["titulo"]), -i, s) for i, s in enumerate(sessoes)]
    notas = [n for n in notas if n[0] >= MINIMO]
    if not notas:
        return None, []
    topo = max(n[0] for n in notas)
    perto = [n[2] for n in sorted(notas, key=lambda n: (n[0], n[1]), reverse=True)
             if n[0] >= topo - 0.02]
    return perto[0], perto[1:]


# ------------------------------------------------------------------ ligar pela tela
def _link_da_sessao(titulo: str, itens: list) -> Optional[dict]:
    """O link da barra lateral: o nome é o título e depois só vem estado ("Em execução"...)."""
    t = normalizar(titulo)
    return next((it for it in itens if it.get("p") == "link"
                 and normalizar(titulo_do_link(it["n"])) == t), None)


def titulo_do_link(nome: str) -> str:
    """'Jogos para Steam com Blender Em execução Remote Control · Conectado' -> o título."""
    m = _SUFIXO_RE.search(nome or "")
    return " ".join((nome[:m.start()] if m else nome or "").split())


def sessoes_da_barra_lateral() -> list:
    """Sessões que o app mostra na barra lateral (pela acessibilidade). Serve para as que não
    têm local_*.json (ex.: as iniciadas no terminal com Remote Control). [] se a tela não deu."""
    try:
        from executor.ferramentas import tela
        itens = tela.ler(APP, limite=400)["itens"]
    except Exception:      # noqa: BLE001 — tela inacessível
        return []
    saida = []
    for it in itens:
        if it.get("p") != "link" or not it.get("x", 0) < 400:      # só a barra lateral (à esquerda)
            continue
        titulo = titulo_do_link(it["n"])
        if titulo and normalizar(titulo) not in {normalizar(s["titulo"]) for s in saida}:
            saida.append({"id": "", "titulo": titulo, "cwd": "", "ultima_atividade": "",
                          "remote_control": "remote control" in normalizar(it["n"]),
                          "repetidas": 1, "so_na_tela": True})
    return saida


def _toggle_remote(itens: list) -> Optional[dict]:
    for nome in ("remote control", "controle remoto"):
        for it in itens:
            if it.get("a") and normalizar(it["n"]) == nome:
                return it
    return None


def _ligar_uma(sessao: dict) -> dict:
    """Liga o Remote Control de UMA sessão pela tela. Devolve {"titulo", "ok", "mensagem"}."""
    from executor.ferramentas import tela
    base = {"titulo": sessao["titulo"], "id": sessao["id"]}
    if sessao.get("remote_control"):
        return {**base, "ok": True, "ja_estava": True,
                "mensagem": f"O Remote Control da sessão {sessao['titulo']} já estava ligado."}
    try:
        leitura = tela.ler(APP, limite=400)
    except tela.ErroTela as e:
        return {**base, "ok": False, "motivo": "tela", "mensagem": str(e)}

    link = _link_da_sessao(sessao["titulo"], leitura["itens"])
    if link is None:
        return {**base, "ok": False, "motivo": "nao_achei",
                "mensagem": f"Não achei a sessão {sessao['titulo']} na barra lateral do Claude."}
    if "remote control" in normalizar(link["n"]):
        fora = " (mas a sessão está off-line)" if "off line" in normalizar(link["n"]) else ""
        return {**base, "ok": True, "ja_estava": True,
                "mensagem": f"O Remote Control da sessão {sessao['titulo']} já estava ligado{fora}."}
    r = tela.clicar(link["n"], APP, leitura=leitura)
    if not r["ok"]:
        return {**base, "ok": False, "motivo": r.get("motivo"), "mensagem": r["mensagem"]}
    time.sleep(ESPERA_ABRIR)

    try:
        leitura = tela.ler(APP, limite=400)
    except tela.ErroTela as e:
        return {**base, "ok": False, "motivo": "tela", "mensagem": str(e)}
    botao = _toggle_remote(leitura["itens"])
    if botao is None:
        return {**base, "ok": False, "motivo": "sem_botao",
                "mensagem": "Abri a sessão, mas não achei o botão de Remote Control."}
    if botao.get("k"):
        return {**base, "ok": True, "ja_estava": True,
                "mensagem": f"O Remote Control da sessão {sessao['titulo']} já estava ligado."}
    r = tela.clicar(botao["n"], APP, leitura=leitura)
    if not r["ok"]:
        return {**base, "ok": False, "motivo": r.get("motivo"), "mensagem": r["mensagem"]}
    time.sleep(ESPERA_CONFERIR)
    return {**base, "ok": True, "conferido": _conferir(sessao),
            "mensagem": f"Liguei o Remote Control da sessão {sessao['titulo']}."}


def _conferir(sessao: dict) -> bool:
    """Lê de novo: o JSON do app ou o toggle marcado."""
    for d in _ler_todas():
        if sessao["id"] and d.get("sessionId") == sessao["id"] and d.get("remoteControlUserEnabled"):
            return True
    try:
        from executor.ferramentas import tela
        botao = _toggle_remote(tela.ler(APP, limite=400)["itens"])
        return bool(botao and botao.get("k"))
    except Exception:      # noqa: BLE001
        return False


def ligar_remote(titulo: str) -> dict:
    """Liga o Remote Control de uma sessão (título como foi falado) ou de "todas" (as
    TODAS_MAX mais recentes). Devolve {"ok", "mensagem", "sessoes": [{titulo, ok, mensagem}]}."""
    sessoes = listar(limite=0)
    if not sessoes:
        return {"ok": False, "mensagem": "Não achei nenhuma sessão do Claude.", "sessoes": []}
    if normalizar(titulo) in ("todas", "todas as sessoes", "tudo", "todos"):
        alvo = sessoes[:TODAS_MAX]
    else:
        s, empatadas = escolher(titulo, sessoes)
        if s is None:       # talvez só exista na barra lateral (sessão do terminal, por ex.)
            s, empatadas = escolher(titulo, sessoes_da_barra_lateral())
        if s is None:
            return {"ok": False, "sessoes": [],
                    "mensagem": f"Não achei nenhuma sessão parecida com '{titulo}'."}
        alvo = [s]
        if empatadas:
            log.info("Sessão '%s': escolhi a mais recente entre %d parecidas", titulo, len(empatadas) + 1)
    resultados = []
    for s in alvo:
        r = _ligar_uma(s)
        resultados.append(r)
        if not r["ok"] and r.get("motivo") == "tela":
            break       # a tela não está acessível: não adianta tentar as outras
    ok = [r for r in resultados if r["ok"]]
    if len(alvo) == 1:
        return {"ok": resultados[0]["ok"], "mensagem": resultados[0]["mensagem"], "sessoes": resultados}
    if not ok:
        return {"ok": False, "mensagem": resultados[-1]["mensagem"], "sessoes": resultados}
    falhas = len(alvo) - len(ok)
    msg = f"Remote Control ligado em {len(ok)} sessões"
    msg += f"; {falhas} não deram." if falhas else "."
    return {"ok": True, "mensagem": msg, "sessoes": resultados}


# ------------------------------------------------------------------ ferramentas do Haiku
def sessoes_do_claude() -> Resultado:
    sessoes = listar()
    if not sessoes:
        return Resultado(False, "Não achei nenhuma sessão do Claude.")
    partes = []
    for s in sessoes:
        partes.append(s["titulo"] + (" (Remote Control ligado)" if s["remote_control"] else ""))
    return Resultado(True, f"{len(sessoes)} sessões do Claude, da mais recente: " + "; ".join(partes) + ".",
                     dados=sessoes, verificado=True)


def ligar_remote_control(sessao: str) -> Resultado:
    r = ligar_remote(sessao)
    conferido = all(x.get("conferido") or x.get("ja_estava") for x in r["sessoes"]) if r["sessoes"] else False
    return Resultado(r["ok"], r["mensagem"], dados=r["sessoes"], verificado=r["ok"] and conferido)


FERRAMENTAS = [
    Ferramenta(
        nome="sessoes_do_claude",
        descricao="Lista as sessões do app Claude (as mais recentes) e quais estão com o "
                  "Remote Control ligado.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=sessoes_do_claude, tempo_maximo=5, tags=["claude"]),
    Ferramenta(
        nome="ligar_remote_control",
        descricao="Liga o Remote Control de uma sessão do app Claude (para continuar pelo "
                  "celular). Ex.: 'liga o remote da sessão do Atlas'. 'todas' liga nas recentes.",
        parametros={"type": "object", "properties": {
            "sessao": {"type": "string",
                       "description": "título da sessão como foi falado (ex.: 'atlas', 'jogos "
                                      "para blender') ou 'todas'"}},
            "required": ["sessao"]},
        nivel=Nivel.AVISA, funcao=ligar_remote_control, tempo_maximo=90, tags=["claude"]),
]
