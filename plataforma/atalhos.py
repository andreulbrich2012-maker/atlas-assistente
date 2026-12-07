"""Interface: teclas globais do Atlas e o canal local por onde `atlas acordar` fala com ele.

Teclas: por padrão Home acorda o Atlas e Super+Shift+M liga/desliga o modo privado (microfone
mudo); a pessoa troca nos Ajustes (preferencias.json "teclas", no formato do GTK:
"Home", "<Super><Shift>m", "<Control><Alt>a", "F9").
  Linux (Wayland): quem escuta é o GNOME (atalho personalizado que roda `atlas.sh <comando>`,
                   que manda o comando pelo canal).
  Windows:         o próprio Atlas registra as teclas (RegisterHotKey) e chama ao_receber.

Canal: mensagens curtas ("acordar", "privado", "ping") de outro processo para o Atlas.
  Linux: soquete local (AF_UNIX) em ~/.atlas/atlas.sock.
  Windows: UDP só em 127.0.0.1, porta anotada em ~/.atlas/atlas.porta.
"""
import re
from pathlib import Path

from plataforma import implementacao

_m = implementacao("atalhos")

TECLAS_PADRAO = dict(_m.TECLAS_PADRAO)        # {"acordar": "Home", "privado": "<Super><Shift>m"}
TECLA = TECLAS_PADRAO["acordar"]
TECLA_PRIVADO = TECLAS_PADRAO["privado"]

_RE_TECLA = re.compile(r"(<(Super|Shift|Control|Primary|Alt)>)*[A-Za-z0-9_]{1,12}")
MODIFICADORES = {"Super": "Super", "Shift": "Shift", "Control": "Ctrl", "Primary": "Ctrl", "Alt": "Alt"}
_DO_QT = {"Meta": "Super", "Shift": "Shift", "Ctrl": "Control", "Alt": "Alt"}
NOMES_TECLA = {"Page_Up": "Page Up", "Page_Down": "Page Down", "Print": "Print Screen",
               "Scroll_Lock": "Scroll Lock", "space": "Espaço"}


def tecla_valida(acel) -> bool:
    return isinstance(acel, str) and bool(_RE_TECLA.fullmatch(acel))


def teclas_escolhidas() -> dict:
    """{"acordar": acel, "privado": acel}: as que a pessoa escolheu, ou as padrão."""
    from config import preferencias
    escolhidas = preferencias.extra("teclas") or {}
    return {k: escolhidas.get(k) if tecla_valida(escolhidas.get(k)) else padrao
            for k, padrao in TECLAS_PADRAO.items()}


def texto_tecla(acel: str) -> str:
    """"<Super><Shift>m" -> "Super+Shift+M" (para mostrar e falar)."""
    mods = re.findall(r"<(\w+)>", acel or "")
    tecla = re.sub(r"<\w+>", "", acel or "")
    tecla = NOMES_TECLA.get(tecla, tecla.upper() if len(tecla) == 1 else tecla)
    return "+".join([MODIFICADORES.get(m, m) for m in mods] + [tecla])


def de_sequencia_qt(texto: str) -> str:
    """Texto de um QKeySequence ("Meta+Shift+M", "Home", "Ctrl+Alt+F5") -> "<Super><Shift>m".
    "" se não der para usar (vazio, só modificador, mais de uma tecla)."""
    partes = [p for p in (texto or "").split(",")[0].strip().split("+") if p]
    if not partes or partes[-1] in _DO_QT:
        return ""
    *mods, tecla = partes
    if any(m not in _DO_QT for m in mods):
        return ""
    tecla = {"PgUp": "Page_Up", "PgDown": "Page_Down", "Space": "space", "ScrollLock": "Scroll_Lock"
             }.get(tecla, tecla)
    if len(tecla) == 1:
        tecla = tecla.lower()
    acel = "".join(f"<{_DO_QT[m]}>" for m in mods) + tecla
    return acel if tecla_valida(acel) else ""


def instalar_atalhos(raiz: Path, ao_receber, teclas: dict | None = None) -> str:
    """Cadastra (ou troca) as teclas. Nunca levanta erro (o Atlas liga do mesmo jeito): devolve
    um texto curto para o log dizendo como ficou."""
    return _m.instalar_atalhos(Path(raiz), ao_receber, teclas or teclas_escolhidas())


class ServidorCanal:
    """Escuta o canal em `caminho` e chama `ao_receber(comando)` para cada mensagem."""

    def __new__(cls, caminho: Path, ao_receber):
        return _m.ServidorCanal(Path(caminho), ao_receber)


def enviar(caminho: Path, comando: str) -> bool:
    """Manda um comando ao Atlas que está ligado. False se ele não está ouvindo."""
    return _m.enviar(Path(caminho), comando)
