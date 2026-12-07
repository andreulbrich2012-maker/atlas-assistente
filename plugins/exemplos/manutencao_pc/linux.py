# SPDX-License-Identifier: GPL-3.0-or-later
"""Manutenção do PC: o que é só do Linux (gio, apt, flatpak, snap, du, rsync).

Cada função recebe o `rodar` do plugin (que os testes trocam) em vez de chamar direto."""
import shutil
from pathlib import Path

# (nome falado, caminho relativo à casa) — só caches que os programas refazem sozinhos
CACHES = [("miniaturas", ".cache/thumbnails"), ("cache do pip", ".cache/pip"),
          ("cache do npm", ".npm/_cacache"), ("cache do yarn", ".cache/yarn"),
          ("cache da loja de apps", ".cache/gnome-software")]
NOMES_ATUALIZACOES = {"sistema": "do sistema", "flatpak": "de apps Flatpak", "snap": "de apps Snap"}
FALTA_COPIADOR = "Falta o programa rsync para copiar."


def _lixeira(casa: Path) -> Path:
    return casa / ".local" / "share" / "Trash"


def tamanho_lixeira(casa: Path, tamanho) -> int:
    return tamanho(_lixeira(casa))


def esvaziar_lixeira(casa: Path, rodar, apagar_conteudo) -> None:
    cod, _ = rodar(["gio", "trash", "--empty"], tempo=60)
    if cod != 0:
        for sub in ("files", "info"):
            apagar_conteudo(_lixeira(casa) / sub)


def maiores_pastas(casa: Path, rodar, tamanho) -> list:
    """[(bytes, nome)] das pastas da casa."""
    cod, saida = rodar(["du", "-sx", "--block-size=1", *[
        str(p) for p in casa.iterdir() if not p.is_symlink()]], tempo=30)
    maiores = []
    for linha in saida.splitlines():
        n, _, caminho = linha.partition("\t")
        if n.isdigit():
            maiores.append((int(n), Path(caminho).name))
    return maiores


def contar_atualizacoes(rodar) -> dict:
    contas = {}
    if shutil.which("apt"):
        cod, saida = rodar(["apt", "list", "--upgradable"], tempo=30)
        if cod == 0:
            contas["sistema"] = sum(1 for l in saida.splitlines() if "/" in l and "[" in l)
    if shutil.which("flatpak"):
        cod, saida = rodar(["flatpak", "remote-ls", "--updates", "--columns=application"], tempo=30)
        if cod == 0:
            contas["flatpak"] = len([l for l in saida.splitlines() if l.strip()])
    if shutil.which("snap"):
        cod, saida = rodar(["snap", "refresh", "--list"], tempo=30)
        if cod == 0:
            contas["snap"] = max(0, len([l for l in saida.splitlines() if l.strip()]) - 1)
    return contas


def abrir_loja(abrir) -> None:
    if shutil.which("gnome-software"):
        abrir(["gnome-software", "--mode=updates"])


def tem_copiador() -> bool:
    return bool(shutil.which("rsync"))


def copiar_pasta(rodar, origem: Path, alvo: Path) -> bool:
    """Copia e atualiza (não apaga nada no destino), em prioridade mínima."""
    cod, _ = rodar(["nice", "-n", "19", "rsync", "-a", "--update", "--exclude=.cache",
                    str(origem) + "/", str(alvo / origem.name) + "/"], tempo=6 * 3600)
    return cod == 0
