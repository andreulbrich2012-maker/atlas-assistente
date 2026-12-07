"""Ajudante da acessibilidade no Windows (UI Automation): os "olhos" do Atlas, sem print.

Mesmo protocolo do ajudante AT-SPI (executor/ferramentas/_atspi_ajudante.py): JSON na entrada,
JSON na saída, comandos ler / janelas / acionar / posicao / digitar, e as mesmas regras (o que
listar, o que é clicável, campo de senha nunca é lido nem digitado). Os papéis do UIA viram os
nomes do AT-SPI para o resto do Atlas não mudar nada.

    python -m plataforma.windows.uia_ajudante     (na pasta do Atlas)

Precisa do pacote `uiautomation` (requirements-windows.txt).
"""
import json
import sys
import time

from executor.ferramentas import _atspi_ajudante as base
from executor.ferramentas._atspi_ajudante import (LIMITE_PADRAO, MAX_NOME, MAX_NOS, PAPEIS_CAMPO,
                                                  TEMPO_MAXIMO, _erro, acao_clique, eh_clicavel,
                                                  eh_senha, normalizar, vale_listar)

# tipo de controle do UIA -> papel do AT-SPI
PAPEIS = {
    "ButtonControl": "push button", "SplitButtonControl": "push button",
    "CheckBoxControl": "check box", "RadioButtonControl": "radio button",
    "MenuItemControl": "menu item", "HyperlinkControl": "link", "TabItemControl": "page tab",
    "ComboBoxControl": "combo box", "ListItemControl": "list item", "TreeItemControl": "tree item",
    "DataItemControl": "table cell", "HeaderItemControl": "table cell", "EditControl": "entry",
    "DocumentControl": "document web", "TextControl": "label", "SliderControl": "slider",
    "SpinnerControl": "spin button", "ImageControl": "image", "WindowControl": "window",
    "PaneControl": "panel", "GroupControl": "grouping", "ToolBarControl": "tool bar",
    "AppBarControl": "tool bar", "StatusBarControl": "status bar", "MenuBarControl": "menu bar",
    "MenuControl": "menu", "ListControl": "list", "TreeControl": "tree", "TableControl": "table",
    "DataGridControl": "table", "CalendarControl": "table", "TabControl": "page tab list",
    "ScrollBarControl": "scroll pane", "TitleBarControl": "filler", "CustomControl": "unknown",
    "SeparatorControl": "separator", "ThumbControl": "separator", "ProgressBarControl": "label",
    "ToolTipControl": "tooltip", "HeaderControl": "panel", "SemanticZoomControl": "panel",
}


class Olhos:
    def __init__(self):
        import uiautomation as auto
        self.A = auto
        self.raiz = auto.GetRootControl()

    def _seguro(self, f, padrao=None):
        try:
            return f()
        except Exception:      # noqa: BLE001 — app que fechou no meio, acesso negado...
            return padrao

    # ---------- básicos
    def filhos_de(self, ctrl) -> list:
        return self._seguro(ctrl.GetChildren, []) or []

    def papel(self, ctrl) -> str:
        tipo = self._seguro(lambda: ctrl.ControlTypeName, "") or ""
        if tipo == "EditControl" and self._seguro(lambda: ctrl.IsPassword, False):
            return "password text"
        return PAPEIS.get(tipo, "unknown")

    def nome(self, ctrl) -> str:
        return " ".join((self._seguro(lambda: ctrl.Name, "") or "").split())

    def acoes(self, ctrl) -> list:
        acoes = []
        if self._seguro(lambda: ctrl.GetInvokePattern(), None):
            acoes.append("click")
        if self._seguro(lambda: ctrl.GetTogglePattern(), None):
            acoes.append("toggle")
        if self._seguro(lambda: ctrl.GetSelectionItemPattern(), None):
            acoes.append("select")
        if self._seguro(lambda: ctrl.GetExpandCollapsePattern(), None):
            acoes.append("open")
        legado = self._seguro(lambda: ctrl.GetLegacyIAccessiblePattern(), None)
        if legado and self._seguro(lambda: legado.DefaultAction, ""):
            acoes.append("dodefault")
        return acoes

    def marcado(self, ctrl) -> bool:
        t = self._seguro(lambda: ctrl.GetTogglePattern(), None)
        if t and self._seguro(lambda: t.ToggleState, 0) == 1:
            return True
        s = self._seguro(lambda: ctrl.GetSelectionItemPattern(), None)
        return bool(s and self._seguro(lambda: s.IsSelected, False))

    def editavel(self, ctrl) -> bool:
        v = self._seguro(lambda: ctrl.GetValuePattern(), None)
        return bool(v) and not self._seguro(lambda: v.IsReadOnly, True) \
            and self._seguro(lambda: ctrl.IsEnabled, True)

    def caixa(self, ctrl, origem=(0, 0)):
        r = self._seguro(lambda: ctrl.BoundingRectangle)
        if not r:
            return None
        return (int(r.left - origem[0]), int(r.top - origem[1]),
                int(r.right - r.left), int(r.bottom - r.top))

    # ---------- janelas
    def janelas(self) -> list:
        import ctypes
        foco = ctypes.windll.user32.GetForegroundWindow()
        saida = []
        for i, fr in enumerate(self.filhos_de(self.raiz)):
            hwnd = self._seguro(lambda: fr.NativeWindowHandle, 0) or 0
            titulo = self.nome(fr)
            if not hwnd or not titulo:
                continue
            pid = self._seguro(lambda: fr.ProcessId, -1)
            app = ""
            try:
                import psutil
                app = psutil.Process(pid).name().removesuffix(".exe")
            except Exception:      # noqa: BLE001
                pass
            saida.append({"app_i": i, "frame_i": 0, "hwnd": hwnd, "app": app, "pid": pid,
                          "toolkit": self._seguro(lambda: fr.FrameworkId, "") or "",
                          "titulo": titulo, "ativa": hwnd == foco, "filhos": 1})
        return saida

    def escolher_janela(self, pedido: dict):
        return base.Olhos.escolher_janela(self, pedido)

    def frame(self, alvo: dict):
        """Reacha a janela de uma leitura anterior (confere pid e título)."""
        fr = self._seguro(lambda: self.A.ControlFromHandle(int(alvo.get("hwnd") or 0)))
        if fr is None or self._seguro(lambda: fr.ProcessId, -1) != alvo.get("pid"):
            return None
        if self.nome(fr) != " ".join((alvo.get("titulo") or "").split()):
            return None
        return fr

    def _origem(self, fr) -> tuple:
        r = self._seguro(lambda: fr.BoundingRectangle)
        return (r.left, r.top) if r else (0, 0)

    # ---------- ler
    def ler(self, pedido: dict) -> dict:
        jan = self.escolher_janela(pedido)
        if jan is None:
            return _erro("sem_janela", "Não achei essa janela na acessibilidade.")
        fr = self.frame(jan)
        if fr is None:
            return _erro("sem_janela", "A janela sumiu enquanto eu olhava.")
        origem = self._origem(fr)
        limite = int(pedido.get("limite") or LIMITE_PADRAO)
        itens, vistos, nos = [], set(), 0
        inicio = time.monotonic()
        pilha = [(fr, [], "")]
        cortado = False
        while pilha:
            ctrl, caminho, pai_clicavel = pilha.pop()
            nos += 1
            if nos > MAX_NOS or time.monotonic() - inicio > TEMPO_MAXIMO or len(itens) >= limite:
                cortado = True
                break
            papel = self.papel(ctrl)
            if eh_senha(papel):
                continue
            if caminho and self._seguro(lambda: ctrl.IsOffscreen, False):
                continue
            if caminho:
                nome = self.nome(ctrl)
                if nome:
                    clicavel = eh_clicavel(papel, self.acoes(ctrl))
                    editavel = papel in PAPEIS_CAMPO and self.editavel(ctrl)
                    if vale_listar(papel, nome, clicavel, editavel, pai_clicavel, vistos):
                        vistos.add((papel, nome))
                        vistos.add(("", normalizar(nome)))
                        cx = self.caixa(ctrl, origem) or (0, 0, 0, 0)
                        itens.append({"c": caminho, "p": papel, "n": nome[:MAX_NOME],
                                      "x": cx[0], "y": cx[1], "w": cx[2], "h": cx[3],
                                      "a": clicavel, "e": editavel,
                                      "f": bool(self._seguro(lambda: ctrl.HasKeyboardFocus, False)),
                                      "k": self.marcado(ctrl)})
                    if clicavel:
                        pai_clicavel = normalizar(nome)
            filhos = self.filhos_de(ctrl)[:500]
            for i in reversed(range(len(filhos))):
                pilha.append((filhos[i], caminho + [i], pai_clicavel))
        return {"ok": True, "janela": jan, "itens": itens, "cortado": cortado, "nos": nos}

    # ---------- agir
    def achar(self, pedido: dict):
        fr = self.frame(pedido["alvo"])
        if fr is None:
            return None, _erro("sem_janela", "A janela mudou ou fechou.")
        ctrl = fr
        for i in pedido.get("c") or []:
            filhos = self.filhos_de(ctrl)
            if int(i) >= len(filhos):
                return None, _erro("sumiu", "O elemento sumiu da tela.")
            ctrl = filhos[int(i)]
        if eh_senha(self.papel(ctrl)):
            return None, _erro("senha", "Campo de senha: não mexo.")
        if self.nome(ctrl)[:MAX_NOME] != pedido.get("n"):
            return None, _erro("mudou", "A tela mudou antes do clique.")
        return ctrl, None

    def posicao(self, pedido: dict) -> dict:
        ctrl, erro = self.achar(pedido)
        if erro:
            return erro
        cx = self.caixa(ctrl)
        if not cx:
            return _erro("sem_posicao", "sem posição")
        return {"ok": True, "x": cx[0], "y": cx[1], "w": cx[2], "h": cx[3]}

    def acionar(self, pedido: dict) -> dict:
        ctrl, erro = self.achar(pedido)
        if erro:
            return erro
        acoes = self.acoes(ctrl)
        indice = acao_clique(acoes)
        if indice < 0:
            indice = 0 if acoes else -1
        if indice < 0:
            if self._seguro(ctrl.SetFocus, False):
                return {"ok": True, "acao": "foco"}
            return _erro("sem_acao", "Esse elemento não aceita clique pela acessibilidade.")
        acao = acoes[indice]
        fazer = {
            "click": lambda: ctrl.GetInvokePattern().Invoke(),
            "toggle": lambda: ctrl.GetTogglePattern().Toggle(),
            "select": lambda: ctrl.GetSelectionItemPattern().Select(),
            "open": lambda: ctrl.GetExpandCollapsePattern().Expand(),
            "dodefault": lambda: ctrl.GetLegacyIAccessiblePattern().DoDefaultAction(),
        }[acao]
        try:
            fazer()
        except Exception:      # noqa: BLE001
            return _erro("falhou", "O app não aceitou o clique.")
        return {"ok": True, "acao": acao}

    def digitar(self, pedido: dict) -> dict:
        ctrl, erro = self.achar(pedido)
        if erro:
            return erro
        if not self.editavel(ctrl):
            return _erro("nao_editavel", "Esse campo não deixa escrever.")
        self._seguro(ctrl.SetFocus)
        valor = ctrl.GetValuePattern()
        texto = str(pedido.get("texto") or "")
        novo = (self._seguro(lambda: valor.Value, "") or "") + texto if pedido.get("acrescentar") \
            else texto
        try:
            valor.SetValue(novo)
        except Exception:      # noqa: BLE001
            return _erro("falhou", "O campo não aceitou o texto.")
        atual = self._seguro(lambda: valor.Value, None)
        return {"ok": True, "conferido": atual is not None and texto in atual}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        pedido = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print(json.dumps(_erro("pedido", "JSON inválido")))
        return
    try:
        olhos = Olhos()
    except Exception as e:      # noqa: BLE001 — sem uiautomation
        print(json.dumps(_erro("sem_atspi", f"{type(e).__name__}: {e}")))
        return
    cmd = pedido.get("cmd")
    try:
        acoes = {"ler": olhos.ler, "acionar": olhos.acionar, "posicao": olhos.posicao,
                 "digitar": olhos.digitar}
        if cmd == "janelas":
            resp = {"ok": True, "janelas": olhos.janelas()}
        elif cmd in acoes:
            resp = acoes[cmd](pedido)
        else:
            resp = _erro("pedido", f"comando desconhecido: {cmd}")
    except Exception as e:      # noqa: BLE001
        resp = _erro("excecao", f"{type(e).__name__}: {e}")
    print(json.dumps(resp, ensure_ascii=False))


if __name__ == "__main__":
    main()
