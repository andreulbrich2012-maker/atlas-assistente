"""macOS: faz o papel da extensão do GNOME (mesmos métodos e respostas).

  listar e monitores: Quartz (CGWindowList, CGDisplay) do PyObjC
  focar, minimizar, tela cheia, mover e fechar: System Events (AppleScript) na janela do app
  print: screencapture      área de transferência: pbpaste / pbcopy

Permissões (Ajustes do Sistema → Privacidade e Segurança): Acessibilidade para mexer nas
janelas e Gravação de Tela para ler os títulos e tirar print. Sem elas, os títulos vêm vazios
e as ações respondem False.

O id de cada janela é o número dela no Quartz (kCGWindowNumber), que não muda enquanto ela
existe. A ilha pergunta o Estado de tempos em tempos (ninguém avisa quando muda).
"""
import json
import logging
import subprocess
from pathlib import Path

from plataforma.mac import osascript

log = logging.getLogger("atlas.janelas")

AVISA_MUDANCAS = False
BARRA_DE_MENUS = 25            # altura da barra de menus em cima de cada tela


class ExtensaoAusente(Exception):
    """O sistema não tem quem faça (aqui: falta o PyObjC)."""


def _quartz():
    try:
        import Quartz
    except ImportError:
        raise ExtensaoAusente("PyObjC (Quartz) não instalado") from None
    return Quartz


# ------------------------------------------------------------------ monitores
def _monitores() -> list:
    Q = _quartz()
    erro, ids, _n = Q.CGGetActiveDisplayList(16, None, None)
    principal = Q.CGMainDisplayID()
    mons = []
    for i, d in enumerate(ids or []):
        b = Q.CGDisplayBounds(d)
        mons.append({"indice": i, "id": d, "x": int(b.origin.x), "y": int(b.origin.y),
                     "largura": int(b.size.width), "altura": int(b.size.height),
                     "primario": d == principal})
    return mons or [{"indice": 0, "id": 0, "x": 0, "y": 0, "largura": 1440, "altura": 900,
                     "primario": True}]


def _indice_monitor(x, y, larg, alt, mons) -> int:
    cx, cy = x + larg / 2, y + alt / 2
    for m in mons:
        if m["x"] <= cx < m["x"] + m["largura"] and m["y"] <= cy < m["y"] + m["altura"]:
            return m["indice"]
    return 0


# ------------------------------------------------------------------ janelas
NAO_SAO_JANELAS = {"Window Server", "Dock", "SystemUIServer", "Control Center", "Spotlight",
                   "Notification Center", "Centro de Controle", "Central de Notificações"}


def _pids_de_apps():
    """Pids dos apps "normais" (os que aparecem no Dock), ou None sem o AppKit."""
    try:
        from AppKit import NSWorkspace
    except ImportError:
        return None
    return {int(a.processIdentifier()) for a in NSWorkspace.sharedWorkspace().runningApplications()
            if a.activationPolicy() == 0}


def _infos(so_visiveis: bool = False) -> list:
    """Janelas normais (camada 0) dos apps, da da frente para a de trás."""
    Q = _quartz()
    opcao = Q.kCGWindowListOptionOnScreenOnly if so_visiveis else Q.kCGWindowListOptionAll
    lista = Q.CGWindowListCopyWindowInfo(opcao | Q.kCGWindowListExcludeDesktopElements,
                                         Q.kCGNullWindowID) or []
    apps = _pids_de_apps()
    saida = []
    for w in lista:
        if w.get("kCGWindowLayer", 1) != 0 or w.get("kCGWindowAlpha", 1) == 0:
            continue
        dono = str(w.get("kCGWindowOwnerName") or "")
        if dono in NAO_SAO_JANELAS:
            continue
        if apps is not None and int(w.get("kCGWindowOwnerPID", 0)) not in apps:
            continue          # serviço do sistema (CursorUIViewService...), não app da pessoa
        b = w.get("kCGWindowBounds") or {}
        if b.get("Width", 0) < 50 or b.get("Height", 0) < 50:
            continue
        saida.append({"id": int(w["kCGWindowNumber"]), "pid": int(w.get("kCGWindowOwnerPID", 0)),
                      "app": dono, "titulo": str(w.get("kCGWindowName") or ""),
                      "x": int(b.get("X", 0)), "y": int(b.get("Y", 0)),
                      "largura": int(b.get("Width", 0)), "altura": int(b.get("Height", 0)),
                      "na_tela": bool(w.get("kCGWindowIsOnscreen", False))})
    return saida


def _cobre(info, mons) -> bool:
    m = mons[_indice_monitor(info["x"], info["y"], info["largura"], info["altura"], mons)]
    return info["x"] <= m["x"] and info["y"] <= m["y"] \
        and info["x"] + info["largura"] >= m["x"] + m["largura"] \
        and info["y"] + info["altura"] >= m["y"] + m["altura"]


def _maximizada(info, mons) -> bool:
    m = mons[_indice_monitor(info["x"], info["y"], info["largura"], info["altura"], mons)]
    return not _cobre(info, mons) and info["largura"] >= m["largura"] - 4 \
        and info["altura"] >= m["altura"] - BARRA_DE_MENUS - 4


def _descrever(info, foco_id, mons) -> dict:
    return {
        "id": str(info["id"]), "titulo": info["titulo"], "app": info["app"],
        "app_id": str(info["pid"]), "classe": "",
        "monitor": _indice_monitor(info["x"], info["y"], info["largura"], info["altura"], mons),
        "minimizada": not info["na_tela"], "tela_cheia": _cobre(info, mons),
        "maximizada": _maximizada(info, mons), "em_foco": info["id"] == foco_id,
        "area_de_trabalho": 0, "x": info["x"], "y": info["y"],
        "visivel": {"x": info["x"], "y": info["y"], "largura": info["largura"],
                    "altura": info["altura"]},
    }


def _foco_id():
    visiveis = _infos(so_visiveis=True)
    return visiveis[0]["id"] if visiveis else None


def _achar(id_):
    try:
        alvo = int(id_)
    except (TypeError, ValueError):
        return None
    return next((i for i in _infos() if i["id"] == alvo), None)


# ------------------------------------------------------------------ ações (System Events)
_CABECA = [
    'tell application "System Events"',
    "set p to first process whose unix id is ((item 1 of argv) as integer)",
    'if (item 2 of argv) is "" then',
    "set w to window 1 of p",
    "else",
    "set w to first window of p whose name is (item 2 of argv)",
    "end if",
]


def _na_janela(info, *linhas, extras=()) -> bool:
    try:
        r = osascript(*_CABECA, *linhas, "end tell",
                      args=(info["pid"], info["titulo"], *extras), tempo=8)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Ação na janela %s falhou: %s", info["id"], e)
        return False
    if r.returncode != 0:
        log.info("Janela %s: %s", info["id"], (r.stderr or "").strip()[-200:])
    return r.returncode == 0


def _focar(info) -> bool:
    return _na_janela(info, 'set value of attribute "AXMinimized" of w to false',
                      "set frontmost of p to true", 'perform action "AXRaise" of w')


def _minimizar(info) -> bool:
    return _na_janela(info, 'set value of attribute "AXMinimized" of w to true')


def _tela_cheia(info, liga: bool) -> bool:
    return _na_janela(info, 'set value of attribute "AXFullScreen" of w to '
                      + ("true" if liga else "false"))


_antes_de_maximizar: dict = {}         # id -> (x, y, largura, altura)


def _posicionar(info, x, y, larg, alt) -> bool:
    return _na_janela(info, "set position of w to {(item 3 of argv) as integer, "
                      "(item 4 of argv) as integer}",
                      "set size of w to {(item 5 of argv) as integer, (item 6 of argv) as integer}",
                      extras=(x, y, larg, alt))


def _maximizar(info, liga: bool) -> bool:
    if liga:
        mons = _monitores()
        m = mons[_indice_monitor(info["x"], info["y"], info["largura"], info["altura"], mons)]
        _antes_de_maximizar.setdefault(info["id"], (info["x"], info["y"], info["largura"],
                                                    info["altura"]))
        return _focar(info) and _posicionar(info, m["x"], m["y"] + BARRA_DE_MENUS, m["largura"],
                                            m["altura"] - BARRA_DE_MENUS)
    antes = _antes_de_maximizar.pop(info["id"], None)
    return _posicionar(info, *antes) if antes else True


def _mover_para_monitor(info, destino: int) -> bool:
    mons = _monitores()
    if not 0 <= destino < len(mons):
        return False
    origem = mons[_indice_monitor(info["x"], info["y"], info["largura"], info["altura"], mons)]
    alvo = mons[destino]
    larg = min(info["largura"], alvo["largura"])
    alt = min(info["altura"], alvo["altura"] - BARRA_DE_MENUS)
    x = alvo["x"] + min(max(info["x"] - origem["x"], 0), max(alvo["largura"] - larg, 0))
    y = alvo["y"] + max(BARRA_DE_MENUS, min(max(info["y"] - origem["y"], 0),
                                            max(alvo["altura"] - alt, 0)))
    return _posicionar(info, x, y, larg, alt)


def _fechar(info) -> bool:
    return _na_janela(info, 'click (first button of w whose subrole is "AXCloseButton")')


def _com_janela(id_, acao) -> bool:
    info = _achar(id_)
    if info is None:
        return False
    try:
        return bool(acao(info))
    except ExtensaoAusente:
        raise
    except Exception as e:                            # noqa: BLE001
        log.warning("Ação na janela %s falhou: %s", id_, e)
        return False


# ------------------------------------------------------------------ todas de uma vez
def _minimizar_tudo() -> list:
    feitas = []
    for info in _infos(so_visiveis=True):
        if _minimizar(info):
            feitas.append(str(info["id"]))
    return feitas


def _restaurar_tudo(ids) -> int:
    alvos = [str(i) for i in ids or []]
    por_id = {str(i["id"]): i for i in _infos()}
    feitas = 0
    for id_ in reversed(alvos):
        info = por_id.get(id_)
        if info and _na_janela(info, 'set value of attribute "AXMinimized" of w to false'):
            feitas += 1
    if alvos and alvos[0] in por_id:
        _focar(por_id[alvos[0]])
    return feitas


# ------------------------------------------------------------------ estado, print, área
def _estado() -> dict:
    mons = _monitores()
    cheio = None
    visiveis = _infos(so_visiveis=True)
    if visiveis and _cobre(visiveis[0], mons):
        v = visiveis[0]
        cheio = _indice_monitor(v["x"], v["y"], v["largura"], v["altura"], mons)
    primario = next((m["indice"] for m in mons if m["primario"]), 0)
    return {"primario": primario,
            "monitores": [{"indice": m["indice"], "x": m["x"], "y": m["y"],
                           "largura": m["largura"], "altura": m["altura"],
                           "tela_cheia": m["indice"] == cheio} for m in mons]}


def _print(caminho: str) -> bool:
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(["screencapture", "-x", str(caminho)], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and Path(caminho).is_file()


def _ler_area() -> str:
    try:
        return subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _copiar_area(texto: str) -> bool:
    try:
        return subprocess.run(["pbcopy"], input=texto, text=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


METODOS = {
    "Estado": lambda: json.dumps(_estado()),
    "ListarJanelas": lambda: json.dumps(
        [_descrever(i, _foco_id(), _monitores()) for i in _infos()]),
    "Focar": lambda id_: _com_janela(id_, _focar),
    "Minimizar": lambda id_: _com_janela(id_, _minimizar),
    "Restaurar": lambda id_: _com_janela(id_, _focar),
    "TelaCheia": lambda id_, liga: _com_janela(id_, lambda i: _tela_cheia(i, bool(liga))),
    "Maximizar": lambda id_, liga: _com_janela(id_, lambda i: _maximizar(i, bool(liga))),
    "MoverParaMonitor": lambda id_, monitor: _com_janela(
        id_, lambda i: _mover_para_monitor(i, int(monitor))),
    "Fechar": lambda id_: _com_janela(id_, _fechar),
    "MinimizarTudo": lambda: json.dumps(_minimizar_tudo()),
    "RestaurarTudo": _restaurar_tudo,
    "CursorEsconder": lambda: None,
    "Print": _print,
    "LerArea": _ler_area,
    "CopiarArea": lambda texto: _copiar_area(str(texto)),
}


def chamar(metodo: str, *argumentos, endereco=None, espera_ms: int = 3000):
    if metodo == "CursorIr":
        return 0           # sem a animação do cursor (o mouse da pessoa nunca se mexe)
    funcao = METODOS.get(metodo)
    if funcao is None:
        raise ExtensaoAusente(f"UnknownMethod {metodo}")
    return funcao(*argumentos)
