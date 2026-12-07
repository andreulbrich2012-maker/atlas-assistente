"""Ajudante da acessibilidade (AT-SPI) — os "olhos" do Atlas, sem tirar print.

O .venv do Atlas NÃO tem `gi`; o python3 do sistema tem (com Atspi 2.0). Então quem conversa
com o AT-SPI é este script, rodado à parte:

    /usr/bin/python3 -I _atspi_ajudante.py      (comando JSON na entrada, resposta JSON na saída)

Comandos:
    {"cmd": "ler", "app": "ptyxis"|null, "titulo": "título da janela"|null, "limite": 120}
        acha a janela (pelo título que a extensão do GNOME deu; senão pelo nome do app; senão a
        que está ATIVA) e devolve os elementos com nome dela:
        {"ok": true, "janela": {...}, "itens": [{"c": [caminho], "p": papel, "n": nome,
          "x", "y", "w", "h" (relativos à JANELA), "a": clicável, "e": editável, "f": em foco,
          "k": marcado/apertado}]}
    {"cmd": "acionar", "alvo": {...janela...}, "c": [caminho], "n": "nome esperado"}
        aciona a action da acessibilidade do elemento (click/press/activate...). Não mexe no mouse.
    {"cmd": "posicao", "alvo": {...}, "c": [...], "n": "..."}
        caixa do elemento em coordenadas de TELA (só vale fora do Wayland nativo, ver posicao()).
    {"cmd": "digitar", "alvo": {...}, "c": [...], "n": "...", "texto": "..."}
        troca o texto do campo pela interface EditableText.

Erros voltam como {"ok": false, "erro": "codigo", "mensagem": "..."}.

As funções sem `gi` (normalizar, eh_clicavel, ...) também são importadas pelo executor
(executor/ferramentas/tela.py) e pelos testes — por isso o `gi` só é importado dentro de main().

Segurança: campo de senha (papel "password text") nunca é lido nem digitado: é pulado na leitura
e recusado no acionar/digitar.
"""
import json
import sys
import time
import unicodedata
import warnings

LIMITE_PADRAO = 120
MAX_NOS = 6000           # nós visitados no máximo por leitura (Chromium tem árvores enormes)
TEMPO_MAXIMO = 4.0       # segundos andando na árvore
MAX_NOME = 150

# papéis que são clicáveis por natureza
PAPEIS_CLICAVEIS = {
    "push button", "button", "toggle button", "check box", "radio button", "menu item",
    "check menu item", "radio menu item", "link", "page tab", "combo box", "list item",
    "tree item", "table cell", "menu", "switch", "spin button", "slider", "push button menu",
    "tool bar button", "icon",
}
# papéis de campo de texto (onde dá para digitar)
PAPEIS_CAMPO = {"entry", "text", "editbar", "search box", "terminal", "spin button", "combo box"}
# papéis só de estrutura: mesmo com actions (o GTK4 pendura as GActions da janela neles)
# não contam como clicáveis
PAPEIS_ESTRUTURA = {
    "application", "frame", "window", "dialog", "panel", "filler", "grouping", "scroll pane",
    "viewport", "layered pane", "root pane", "split pane", "section", "document frame",
    "document web", "internal frame", "desktop frame", "glass pane", "option pane",
    "redundant object", "unknown", "landmark", "form", "page tab list", "tool bar",
    "status bar", "menu bar", "list", "list box", "table", "tree", "tree table", "separator",
    "image", "table row", "label", "static", "heading", "paragraph", "block quote", "article", "canvas",
}
# papéis de texto que valem ser lidos mesmo sem clique
PAPEIS_TEXTO = {"label", "static", "heading", "paragraph", "caption", "terminal", "status bar",
                "notification", "alert", "tooltip", "page tab list"}
ACOES_CLIQUE = ("click", "press", "activate", "jump", "toggle", "dodefault", "open", "select")


def normalizar(texto: str) -> str:
    """minúsculas, sem acento e sem pontuação (igual ao _comum.normalizar)."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    texto = "".join(c if c.isalnum() else " " for c in texto)
    return " ".join(texto.split())


def eh_senha(papel: str) -> bool:
    return "password" in (papel or "").lower()


def acao_clique(nomes_acoes: list) -> int:
    """Índice da action que é 'clicar' (-1 se não tem nenhuma)."""
    baixas = [(n or "").lower().replace("_", "").replace("-", "") for n in nomes_acoes]
    for preferida in ACOES_CLIQUE:
        for i, n in enumerate(baixas):
            if n == preferida:
                return i
    for i, n in enumerate(baixas):      # "default.activate", "row.activate"...
        if any(n.endswith("." + p) for p in ACOES_CLIQUE):
            return i
    return -1


def eh_clicavel(papel: str, nomes_acoes: list) -> bool:
    if eh_senha(papel):
        return False
    if papel in PAPEIS_CLICAVEIS:
        return True
    if papel in PAPEIS_ESTRUTURA:
        return False
    return acao_clique(nomes_acoes) >= 0


def nota_janela(pedido: str, app_nome: str, titulo: str) -> float:
    """Quanto um pedido ('terminal', 'claude') parece com o app/título de uma janela."""
    p = normalizar(pedido)
    if not p:
        return 0.0
    a, t = normalizar(app_nome), normalizar(titulo)
    if p == a or p == t:
        return 1.0
    if a and (p in a.split() or a in p.split()):
        return 0.9
    if a and (p in a or a in p):
        return 0.8
    if t and f" {p} " in f" {t} ":
        return 0.7
    if t and p in t:
        return 0.6
    return 0.0


def vale_listar(papel: str, nome: str, clicavel: bool, editavel: bool, pai_clicavel: str,
                vistos: set) -> bool:
    """Entra na lista curta? Clicáveis, campos e textos; estrutura (painel, landmark...) não.
    Texto repetido (o rótulo dentro do próprio botão, o mesmo texto de novo) também não."""
    if eh_senha(papel) or not nome.strip() or (papel, nome) in vistos:
        return False
    if clicavel or editavel:
        return True
    if papel not in PAPEIS_TEXTO:
        return False
    n = normalizar(nome)
    if not n or ("", n) in vistos:
        return False
    return not (pai_clicavel and n in pai_clicavel)


# ------------------------------------------------------------------ o que precisa do gi
def _erro(codigo: str, mensagem: str = "") -> dict:
    return {"ok": False, "erro": codigo, "mensagem": mensagem}


class Olhos:
    def __init__(self):
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        warnings.filterwarnings("ignore", category=DeprecationWarning)
        self.A = Atspi
        self.desktop = Atspi.get_desktop(0)

    # ---------- básicos (cada um pode dar erro de D-Bus: vira valor vazio)
    def _seguro(self, f, padrao=None):
        try:
            return f()
        except Exception:      # noqa: BLE001 — app que fechou no meio, D-Bus negado...
            return padrao

    def filhos(self, acc) -> int:
        return max(self._seguro(acc.get_child_count, 0) or 0, 0)

    def filho(self, acc, i):
        return self._seguro(lambda: acc.get_child_at_index(i))

    def estado(self, acc, nome: str) -> bool:
        st = self._seguro(acc.get_state_set)
        return bool(st and st.contains(getattr(self.A.StateType, nome)))

    def acoes(self, acc) -> list:
        ai = self._seguro(acc.get_action_iface)
        if not ai:
            return []
        n = self._seguro(ai.get_n_actions, 0) or 0
        return [self._seguro(lambda k=k: ai.get_action_name(k), "") or "" for k in range(n)]

    def caixa(self, acc):
        comp = self._seguro(acc.get_component_iface)
        if not comp:
            return None
        e = self._seguro(lambda: comp.get_extents(self.A.CoordType.WINDOW))
        if not e:
            return None
        return int(e.x), int(e.y), int(e.width), int(e.height)

    # ---------- janelas
    def janelas(self) -> list:
        """[{app_i, frame_i, app, pid, toolkit, titulo, ativa, filhos}] de todos os apps."""
        saida = []
        for ai in range(self.filhos(self.desktop)):
            app = self.filho(self.desktop, ai)
            if app is None:
                continue
            nome = self._seguro(app.get_name, "") or ""
            if nome in ("gnome-shell", "mutter-x11-frames"):
                continue
            pid = self._seguro(app.get_process_id, -1)
            toolkit = self._seguro(app.get_toolkit_name, "") or ""
            for fi in range(self.filhos(app)):
                fr = self.filho(app, fi)
                if fr is None:
                    continue
                papel = self._seguro(fr.get_role_name, "") or ""
                if papel not in ("frame", "window", "dialog", "alert", "file chooser"):
                    continue
                saida.append({
                    "app_i": ai, "frame_i": fi, "app": nome, "pid": pid, "toolkit": toolkit,
                    "titulo": self._seguro(fr.get_name, "") or "", "ativa": self.estado(fr, "ACTIVE"),
                    "filhos": self.filhos(fr)})
        return saida

    def escolher_janela(self, pedido: dict):
        todas = self.janelas()
        if not todas:
            return None
        titulo = normalizar(pedido.get("titulo") or "")
        app = pedido.get("app") or ""
        if titulo:      # a extensão do GNOME já disse qual janela é: casa pelo título
            iguais = [j for j in todas if normalizar(j["titulo"]) == titulo]
            if iguais:
                app_ext = pedido.get("app_ext") or app
                return max(iguais, key=lambda j: (nota_janela(app_ext, j["app"], "") if app_ext else 0,
                                                  j["ativa"], j["filhos"] > 0))
        if app:
            notas = [(nota_janela(app, j["app"], j["titulo"]), j) for j in todas]
            notas = [n for n in notas if n[0] > 0]
            if not notas:
                return None
            topo = max(n[0] for n in notas)
            perto = [j for nota, j in notas if nota == topo]
            return max(perto, key=lambda j: (j["ativa"], bool(j["titulo"]), j["filhos"] > 0))
        ativas = [j for j in todas if j["ativa"] and not j["titulo"].startswith("Atlas")]
        return ativas[0] if ativas else None

    def frame(self, alvo: dict):
        """Reacha a janela de uma leitura anterior (confere pid e título)."""
        app = self.filho(self.desktop, int(alvo["app_i"]))
        if app is None or self._seguro(app.get_process_id, -1) != alvo.get("pid"):
            return None
        fr = self.filho(app, int(alvo["frame_i"]))
        if fr is None or (self._seguro(fr.get_name, "") or "") != alvo.get("titulo", ""):
            return None
        return fr

    # ---------- ler
    def ler(self, pedido: dict) -> dict:
        jan = self.escolher_janela(pedido)
        if jan is None:
            return _erro("sem_janela", "Não achei essa janela na acessibilidade.")
        fr = self.frame(jan)
        if fr is None:
            return _erro("sem_janela", "A janela sumiu enquanto eu olhava.")
        limite = int(pedido.get("limite") or LIMITE_PADRAO)
        itens, vistos, nos = [], set(), 0
        inicio = time.monotonic()
        pilha = [(fr, [], "")]
        cortado = False
        while pilha:
            acc, caminho, pai_clicavel = pilha.pop()
            nos += 1
            if nos > MAX_NOS or time.monotonic() - inicio > TEMPO_MAXIMO or len(itens) >= limite:
                cortado = True
                break
            papel = self._seguro(acc.get_role_name, "") or ""
            if eh_senha(papel):
                continue        # nem o nome do campo de senha
            if caminho and not self.estado(acc, "SHOWING"):
                continue        # escondido (aba de trás, menu fechado): pula o galho inteiro
            if caminho:
                nome = " ".join((self._seguro(acc.get_name, "") or "").split())
                if nome:
                    clicavel = eh_clicavel(papel, self.acoes(acc))
                    editavel = papel in PAPEIS_CAMPO and self.estado(acc, "EDITABLE")
                    if vale_listar(papel, nome, clicavel, editavel, pai_clicavel, vistos):
                        vistos.add((papel, nome))
                        vistos.add(("", normalizar(nome)))
                        cx = self.caixa(acc) or (0, 0, 0, 0)
                        itens.append({"c": caminho, "p": papel, "n": nome[:MAX_NOME],
                                      "x": cx[0], "y": cx[1], "w": cx[2], "h": cx[3],
                                      "a": clicavel, "e": editavel,
                                      "f": self.estado(acc, "FOCUSED"),
                                      "k": self.estado(acc, "CHECKED") or self.estado(acc, "PRESSED")})
                    if clicavel:
                        pai_clicavel = normalizar(nome)
            n = self.filhos(acc)
            for i in reversed(range(min(n, 500))):     # reversed: a pilha sai em ordem
                filho = self.filho(acc, i)
                if filho is not None:
                    pilha.append((filho, caminho + [i], pai_clicavel))
        return {"ok": True, "janela": jan, "itens": itens, "cortado": cortado, "nos": nos}

    # ---------- agir
    def achar(self, pedido: dict):
        fr = self.frame(pedido["alvo"])
        if fr is None:
            return None, _erro("sem_janela", "A janela mudou ou fechou.")
        acc = fr
        for i in pedido.get("c") or []:
            acc = self.filho(acc, int(i))
            if acc is None:
                return None, _erro("sumiu", "O elemento sumiu da tela.")
        papel = self._seguro(acc.get_role_name, "") or ""
        if eh_senha(papel):
            return None, _erro("senha", "Campo de senha: não mexo.")
        nome = " ".join((self._seguro(acc.get_name, "") or "").split())[:MAX_NOME]
        if nome != pedido.get("n"):
            return None, _erro("mudou", "A tela mudou antes do clique.")
        return acc, None

    def posicao(self, pedido: dict) -> dict:
        """Caixa do elemento em coordenadas de TELA (CoordType.SCREEN). No Wayland nativo
        (GTK4) vem (0, 0) e não serve; em app via XWayland (Electron/Chrome) costuma valer."""
        acc, erro = self.achar(pedido)
        if erro:
            return erro
        comp = self._seguro(acc.get_component_iface)
        e = self._seguro(lambda: comp.get_extents(self.A.CoordType.SCREEN)) if comp else None
        if not e:
            return _erro("sem_posicao", "sem posição")
        return {"ok": True, "x": int(e.x), "y": int(e.y), "w": int(e.width), "h": int(e.height)}

    def acionar(self, pedido: dict) -> dict:
        acc, erro = self.achar(pedido)
        if erro:
            return erro
        acoes = self.acoes(acc)
        indice = acao_clique(acoes)
        if indice < 0:
            indice = 0 if acoes else -1
        if indice < 0:
            # sem action: o máximo que dá sem mexer no mouse é dar o foco
            comp = self._seguro(acc.get_component_iface)
            if comp and self._seguro(comp.grab_focus, False):
                return {"ok": True, "acao": "foco"}
            return _erro("sem_acao", "Esse elemento não aceita clique pela acessibilidade.")
        ai = acc.get_action_iface()
        ok = self._seguro(lambda: ai.do_action(indice), False)
        return {"ok": bool(ok), "acao": acoes[indice]} if ok else \
            _erro("falhou", "O app não aceitou o clique.")

    def digitar(self, pedido: dict) -> dict:
        acc, erro = self.achar(pedido)
        if erro:
            return erro
        if not self.estado(acc, "EDITABLE"):
            return _erro("nao_editavel", "Esse campo não deixa escrever.")
        comp = self._seguro(acc.get_component_iface)
        if comp:
            self._seguro(comp.grab_focus)
        ed = self._seguro(acc.get_editable_text_iface)
        if not ed:
            return _erro("sem_editable", "Esse campo não deixa escrever pela acessibilidade.")
        texto = str(pedido.get("texto") or "")
        if pedido.get("acrescentar"):
            # ditar: escreve onde está o cursor do campo (ou no fim), sem apagar o que já tinha
            ti = self._seguro(acc.get_text_iface)
            fim = self._seguro(ti.get_character_count, 0) if ti else 0
            pos = self._seguro(ti.get_caret_offset, -1) if ti else -1
            pos = pos if isinstance(pos, int) and 0 <= pos <= (fim or 0) else (fim or 0)
            ok = self._seguro(lambda: ed.insert_text(pos, texto, len(texto.encode())), False)
        else:
            ok = self._seguro(lambda: ed.set_text_contents(texto), False)
        if not ok and not pedido.get("acrescentar"):
            ti = self._seguro(acc.get_text_iface)
            fim = self._seguro(ti.get_character_count, 0) if ti else 0
            ok = self._seguro(lambda: ed.insert_text(fim or 0, texto, len(texto.encode())), False)
        if not ok:
            return _erro("falhou", "O campo não aceitou o texto.")
        ti = self._seguro(acc.get_text_iface)
        conferido = None
        if ti:
            atual = self._seguro(lambda: ti.get_text(0, -1), None)
            conferido = atual is not None and texto in atual
        return {"ok": True, "conferido": conferido}


def main():
    try:
        pedido = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print(json.dumps(_erro("pedido", "JSON inválido")))
        return
    try:
        olhos = Olhos()
    except Exception as e:      # noqa: BLE001 — sem gi, sem Atspi, sem barramento
        print(json.dumps(_erro("sem_atspi", f"{type(e).__name__}: {e}")))
        return
    cmd = pedido.get("cmd")
    try:
        if cmd == "ler":
            resp = olhos.ler(pedido)
        elif cmd == "janelas":
            resp = {"ok": True, "janelas": olhos.janelas()}
        elif cmd == "acionar":
            resp = olhos.acionar(pedido)
        elif cmd == "posicao":
            resp = olhos.posicao(pedido)
        elif cmd == "digitar":
            resp = olhos.digitar(pedido)
        else:
            resp = _erro("pedido", f"comando desconhecido: {cmd}")
    except Exception as e:      # noqa: BLE001
        resp = _erro("excecao", f"{type(e).__name__}: {e}")
    print(json.dumps(resp, ensure_ascii=False))


if __name__ == "__main__":
    main()
