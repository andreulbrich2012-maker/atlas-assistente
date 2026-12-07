"""Ajudante da acessibilidade no macOS (AXUIElement): os "olhos" do Atlas, sem print.

Mesmo protocolo do ajudante AT-SPI (executor/ferramentas/_atspi_ajudante.py): JSON na entrada,
JSON na saída, comandos ler / janelas / acionar / posicao / digitar, e as mesmas regras (o que
listar, o que é clicável, campo de senha nunca é lido nem digitado). Os papéis do macOS
(AXButton, AXTextField...) viram os nomes do AT-SPI para o resto do Atlas não mudar nada.

    python plataforma/mac/ax_ajudante.py

Precisa do PyObjC (requirements-mac.txt) e da permissão de Acessibilidade para o Atlas
(Ajustes do Sistema → Privacidade e Segurança → Acessibilidade).
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))     # roda como script solto

from executor.ferramentas import _atspi_ajudante as base  # noqa: E402
from executor.ferramentas._atspi_ajudante import (LIMITE_PADRAO, MAX_NOME, MAX_NOS,  # noqa: E402
                                                  PAPEIS_CAMPO, TEMPO_MAXIMO, _erro, acao_clique,
                                                  eh_clicavel, eh_senha, normalizar, vale_listar)

# papel do macOS -> papel do AT-SPI
PAPEIS = {
    "AXButton": "push button", "AXMenuButton": "push button", "AXPopUpButton": "combo box",
    "AXCheckBox": "check box", "AXRadioButton": "radio button", "AXMenuItem": "menu item",
    "AXMenuBarItem": "menu item", "AXLink": "link", "AXTab": "page tab", "AXComboBox": "combo box",
    "AXRow": "list item", "AXCell": "table cell", "AXOutlineRow": "tree item",
    "AXTextField": "entry", "AXTextArea": "text", "AXSearchField": "search box",
    "AXWebArea": "document web", "AXStaticText": "label", "AXHeading": "heading",
    "AXSlider": "slider", "AXIncrementor": "spin button", "AXImage": "image",
    "AXWindow": "window", "AXSheet": "dialog", "AXDialog": "dialog", "AXGroup": "grouping",
    "AXScrollArea": "scroll pane", "AXSplitGroup": "split pane", "AXToolbar": "tool bar",
    "AXMenuBar": "menu bar", "AXMenu": "menu", "AXList": "list", "AXTable": "table",
    "AXOutline": "tree", "AXTabGroup": "page tab list", "AXScrollBar": "scroll pane",
    "AXSplitter": "separator", "AXProgressIndicator": "label", "AXValueIndicator": "label",
    "AXUnknown": "unknown", "AXApplication": "application", "AXSwitch": "switch",
    "AXDisclosureTriangle": "toggle button", "AXColorWell": "push button",
}
# ação do macOS -> nome da action do AT-SPI (o acao_clique escolhe pela ordem dele)
ACOES = {"AXPress": "click", "AXPick": "select", "AXConfirm": "activate", "AXOpen": "open",
         "AXShowMenu": "show menu"}


class Olhos:
    def __init__(self):
        import ApplicationServices as AX          # pyobjc-framework-ApplicationServices
        from AppKit import NSWorkspace
        self.AX = AX
        self.ws = NSWorkspace.sharedWorkspace()
        if not AX.AXIsProcessTrusted():
            raise PermissionError("o Atlas não tem a permissão de Acessibilidade")

    # ---------- básicos
    def attr(self, el, nome, padrao=None):
        try:
            erro, valor = self.AX.AXUIElementCopyAttributeValue(el, nome, None)
        except Exception:          # noqa: BLE001
            return padrao
        return valor if erro == 0 and valor is not None else padrao

    def filhos_de(self, el) -> list:
        return list(self.attr(el, "AXChildren", []) or [])

    def papel(self, el) -> str:
        papel = self.attr(el, "AXRole", "") or ""
        if self.attr(el, "AXSubrole", "") == "AXSecureTextField" or papel == "AXSecureTextField":
            return "password text"
        return PAPEIS.get(papel, "unknown")

    def nome(self, el) -> str:
        for chave in ("AXTitle", "AXDescription", "AXValue", "AXHelp"):
            valor = self.attr(el, chave)
            if isinstance(valor, str) and valor.strip():
                if chave == "AXValue" and self.papel(el) not in ("label", "heading", "link"):
                    continue          # o valor de um campo é o que está escrito, não o nome
                return " ".join(valor.split())
        return ""

    def acoes(self, el) -> list:
        try:
            erro, nomes = self.AX.AXUIElementCopyActionNames(el, None)
        except Exception:          # noqa: BLE001
            return []
        return [ACOES.get(n, n) for n in (nomes or [])] if erro == 0 else []

    def _acoes_mac(self, el) -> list:
        try:
            erro, nomes = self.AX.AXUIElementCopyActionNames(el, None)
        except Exception:          # noqa: BLE001
            return []
        return list(nomes or []) if erro == 0 else []

    def marcado(self, el) -> bool:
        valor = self.attr(el, "AXValue")
        return valor in (1, True) and self.papel(el) in ("check box", "radio button", "switch",
                                                         "toggle button")

    def editavel(self, el) -> bool:
        try:
            erro, pode = self.AX.AXUIElementIsAttributeSettable(el, "AXValue", None)
        except Exception:          # noqa: BLE001
            return False
        return erro == 0 and bool(pode) and self.attr(el, "AXEnabled", True) is not False

    def caixa(self, el, origem=(0, 0)):
        pos, tam = self.attr(el, "AXPosition"), self.attr(el, "AXSize")
        if pos is None or tam is None:
            return None
        try:
            _, p = self.AX.AXValueGetValue(pos, self.AX.kAXValueCGPointType, None)
            _, s = self.AX.AXValueGetValue(tam, self.AX.kAXValueCGSizeType, None)
        except Exception:          # noqa: BLE001
            return None
        return (int(p.x - origem[0]), int(p.y - origem[1]), int(s.width), int(s.height))

    # ---------- janelas
    def _apps(self) -> list:
        return [a for a in self.ws.runningApplications() if a.activationPolicy() == 0]

    def janelas(self) -> list:
        saida = []
        for i, app in enumerate(self._apps()):
            pid = int(app.processIdentifier())
            el_app = self.AX.AXUIElementCreateApplication(pid)
            foco = self.attr(el_app, "AXFocusedWindow")
            for j, jan in enumerate(self.filhos_janelas(el_app)):
                titulo = " ".join((self.attr(jan, "AXTitle", "") or "").split())
                if not titulo:
                    continue
                saida.append({"app_i": i, "frame_i": j, "hwnd": f"{pid}:{j}",
                              "app": str(app.localizedName() or ""), "pid": pid,
                              "toolkit": str(app.bundleIdentifier() or ""), "titulo": titulo,
                              "ativa": bool(app.isActive()) and foco is not None and foco == jan,
                              "filhos": 1})
        return saida

    def filhos_janelas(self, el_app) -> list:
        return list(self.attr(el_app, "AXWindows", []) or [])

    def escolher_janela(self, pedido: dict):
        return base.Olhos.escolher_janela(self, pedido)

    def frame(self, alvo: dict):
        """Reacha a janela de uma leitura anterior (mesmo pid e mesmo título)."""
        pid = alvo.get("pid")
        if not isinstance(pid, int):
            return None
        titulo = " ".join((alvo.get("titulo") or "").split())
        for jan in self.filhos_janelas(self.AX.AXUIElementCreateApplication(pid)):
            if " ".join((self.attr(jan, "AXTitle", "") or "").split()) == titulo:
                return jan
        return None

    def _origem(self, jan) -> tuple:
        cx = self.caixa(jan)
        return (cx[0], cx[1]) if cx else (0, 0)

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
            el, caminho, pai_clicavel = pilha.pop()
            nos += 1
            if nos > MAX_NOS or time.monotonic() - inicio > TEMPO_MAXIMO or len(itens) >= limite:
                cortado = True
                break
            papel = self.papel(el)
            if eh_senha(papel):
                continue
            if caminho:
                nome = self.nome(el)
                if nome:
                    clicavel = eh_clicavel(papel, self.acoes(el))
                    editavel = papel in PAPEIS_CAMPO and self.editavel(el)
                    if vale_listar(papel, nome, clicavel, editavel, pai_clicavel, vistos):
                        vistos.add((papel, nome))
                        vistos.add(("", normalizar(nome)))
                        cx = self.caixa(el, origem) or (0, 0, 0, 0)
                        itens.append({"c": caminho, "p": papel, "n": nome[:MAX_NOME],
                                      "x": cx[0], "y": cx[1], "w": cx[2], "h": cx[3],
                                      "a": clicavel, "e": editavel,
                                      "f": bool(self.attr(el, "AXFocused", False)),
                                      "k": self.marcado(el)})
                    if clicavel:
                        pai_clicavel = normalizar(nome)
            filhos = self.filhos_de(el)[:500]
            for i in reversed(range(len(filhos))):
                pilha.append((filhos[i], caminho + [i], pai_clicavel))
        return {"ok": True, "janela": jan, "itens": itens, "cortado": cortado, "nos": nos}

    # ---------- agir
    def achar(self, pedido: dict):
        fr = self.frame(pedido["alvo"])
        if fr is None:
            return None, _erro("sem_janela", "A janela mudou ou fechou.")
        el = fr
        for i in pedido.get("c") or []:
            filhos = self.filhos_de(el)
            if int(i) >= len(filhos):
                return None, _erro("sumiu", "O elemento sumiu da tela.")
            el = filhos[int(i)]
        if eh_senha(self.papel(el)):
            return None, _erro("senha", "Campo de senha: não mexo.")
        if self.nome(el)[:MAX_NOME] != pedido.get("n"):
            return None, _erro("mudou", "A tela mudou antes do clique.")
        return el, None

    def posicao(self, pedido: dict) -> dict:
        el, erro = self.achar(pedido)
        if erro:
            return erro
        cx = self.caixa(el)
        if not cx:
            return _erro("sem_posicao", "sem posição")
        return {"ok": True, "x": cx[0], "y": cx[1], "w": cx[2], "h": cx[3]}

    def acionar(self, pedido: dict) -> dict:
        el, erro = self.achar(pedido)
        if erro:
            return erro
        mac = self._acoes_mac(el)
        nomes = [ACOES.get(n, n) for n in mac]
        indice = acao_clique(nomes)
        if indice < 0:
            indice = 0 if mac else -1
        if indice < 0:
            if self.AX.AXUIElementSetAttributeValue(el, "AXFocused", True) == 0:
                return {"ok": True, "acao": "foco"}
            return _erro("sem_acao", "Esse elemento não aceita clique pela acessibilidade.")
        if self.AX.AXUIElementPerformAction(el, mac[indice]) != 0:
            return _erro("falhou", "O app não aceitou o clique.")
        return {"ok": True, "acao": nomes[indice]}

    def digitar(self, pedido: dict) -> dict:
        el, erro = self.achar(pedido)
        if erro:
            return erro
        if not self.editavel(el):
            return _erro("nao_editavel", "Esse campo não deixa escrever.")
        self.AX.AXUIElementSetAttributeValue(el, "AXFocused", True)
        texto = str(pedido.get("texto") or "")
        atual = self.attr(el, "AXValue", "") or ""
        novo = (str(atual) + texto) if pedido.get("acrescentar") else texto
        if self.AX.AXUIElementSetAttributeValue(el, "AXValue", novo) != 0:
            return _erro("falhou", "O campo não aceitou o texto.")
        depois = self.attr(el, "AXValue")
        return {"ok": True, "conferido": isinstance(depois, str) and texto in depois}


def main():
    try:
        pedido = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print(json.dumps(_erro("pedido", "JSON inválido")))
        return
    try:
        olhos = Olhos()
    except PermissionError as e:
        print(json.dumps(_erro("sem_permissao", f"{e}. Libere em Ajustes do Sistema → "
                                                "Privacidade e Segurança → Acessibilidade.")))
        return
    except Exception as e:      # noqa: BLE001 — sem PyObjC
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
