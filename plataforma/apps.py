"""Interface: os programas instalados (para achar pelo nome falado), abrir e fechar.

Cada app é um dict {id, nome, nomes, genericos, chaves, exec, arquivo, categorias}: nomes/genericos/chaves
já normalizados (sem acento, minúsculas), que é o que executor/ferramentas/apps.py compara
com o que a pessoa falou. categorias: as do freedesktop (Network, Office...), vazio no
Windows.
  Linux:   atalhos .desktop (sistema, usuário, Flatpak, Snap).
  Windows: os apps do Menu Iniciar (Get-StartApps: os de sempre e os da Microsoft Store).
"""
from plataforma import implementacao

_m = implementacao("apps")


def listar_apps(pastas=None) -> list:
    """Todos os apps que dá para abrir. `pastas` só vale no Linux (testes)."""
    return _m.listar_apps(pastas)


def apelidos() -> dict:
    """Nomes em português que o sistema não traz -> nomes/IDs procurados."""
    return _m.apelidos()


def abrir_app(app: dict) -> bool:
    """Abre o app sem esperar. False se este PC não tem como abrir programas."""
    return _m.abrir_app(app)


def fechar_app(app: dict, poupar) -> tuple:
    """Pede para o app fechar. poupar(pid) -> True para processos que não podem ser fechados
    (ex.: o Chrome do próprio Atlas). Devolve (estado, pids):
      ("fechei", [pids])  pediu para fechar (pids pode ser [] quando o sistema fecha sozinho)
      ("nao_aberto", [])  não estava aberto
      ("nao_pode", [])    é um programa que o Atlas não fecha por aqui"""
    return _m.fechar_app(app, poupar)
