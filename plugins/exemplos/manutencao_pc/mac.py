# SPDX-License-Identifier: GPL-3.0-or-later
"""Manutenção do PC: o que é só do Mac (Lixeira do Finder, softwareupdate, brew, rsync).

Cada função recebe o `rodar` do plugin (que os testes trocam) em vez de chamar direto."""
import shutil
from pathlib import Path

CACHES = [("cache do pip", "Library/Caches/pip"), ("cache do npm", ".npm/_cacache"),
          ("cache do yarn", "Library/Caches/Yarn"), ("cache do Homebrew", "Library/Caches/Homebrew")]
NOMES_ATUALIZACOES = {"sistema": "do macOS", "brew": "do Homebrew"}
FALTA_COPIADOR = "Falta o programa rsync para copiar."


def _lixeira(casa: Path) -> Path:
    return casa / ".Trash"


def tamanho_lixeira(casa: Path, tamanho) -> int:
    return tamanho(_lixeira(casa))


def esvaziar_lixeira(casa: Path, rodar, apagar_conteudo) -> None:
    from plataforma import sistema
    if not sistema.lixeira_esvaziar(60):
        apagar_conteudo(_lixeira(casa))


def maiores_pastas(casa: Path, rodar, tamanho) -> list:
    """[(bytes, nome)] das pastas da casa (o du do Mac conta em blocos de 1 kB com -k)."""
    cod, saida = rodar(["du", "-skx", *[str(p) for p in casa.iterdir()
                                        if not p.is_symlink() and p.name != "Library"]], tempo=30)
    maiores = []
    for linha in saida.splitlines():
        n, _, caminho = linha.partition("\t")
        if n.isdigit():
            maiores.append((int(n) * 1024, Path(caminho).name))
    return maiores


def contar_atualizacoes(rodar) -> dict:
    contas = {}
    if shutil.which("softwareupdate"):
        cod, saida = rodar(["softwareupdate", "--list"], tempo=60)
        if cod == 0:
            contas["sistema"] = sum(1 for l in saida.splitlines() if l.strip().startswith("* Label:"))
    if shutil.which("brew"):
        cod, saida = rodar(["brew", "outdated", "--quiet"], tempo=60)
        if cod == 0:
            contas["brew"] = len([l for l in saida.splitlines() if l.strip()])
    return contas


def abrir_loja(abrir) -> None:
    abrir(["open", "x-apple.systempreferences:com.apple.Software-Update-Settings.extension"])


def tem_copiador() -> bool:
    return bool(shutil.which("rsync"))


def copiar_pasta(rodar, origem: Path, alvo: Path) -> bool:
    """Copia e atualiza (não apaga nada no destino), em prioridade mínima."""
    cod, _ = rodar(["nice", "-n", "19", "rsync", "-a", "--update", "--exclude=.cache",
                    str(origem) + "/", str(alvo / origem.name) + "/"], tempo=6 * 3600)
    return cod == 0
