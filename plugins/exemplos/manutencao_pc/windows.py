# SPDX-License-Identifier: GPL-3.0-or-later
"""Manutenção do PC: o que é só do Windows (lixeira do Windows, winget, robocopy).

Cada função recebe o `rodar` do plugin (que os testes trocam) em vez de chamar direto."""
import ctypes
import shutil
from pathlib import Path

CACHES = [("miniaturas", "AppData/Local/Microsoft/Windows/Explorer/thumbcache_cache"),
          ("cache do pip", "AppData/Local/pip/Cache"),
          ("cache do npm", "AppData/Local/npm-cache/_cacache"),
          ("cache do yarn", "AppData/Local/Yarn/Cache"),
          ("arquivos temporários", "AppData/Local/Temp")]
NOMES_ATUALIZACOES = {"winget": "de programas"}
FALTA_COPIADOR = "Falta o robocopy do Windows para copiar."


class _INFO_LIXEIRA(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("i64Size", ctypes.c_int64),
                ("i64NumItems", ctypes.c_int64)]


def tamanho_lixeira(casa: Path, tamanho) -> int:
    info = _INFO_LIXEIRA(ctypes.sizeof(_INFO_LIXEIRA), 0, 0)
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
        return 0
    return int(info.i64Size)


def esvaziar_lixeira(casa: Path, rodar, apagar_conteudo) -> None:
    from plataforma import sistema
    sistema.lixeira_esvaziar(60)


def maiores_pastas(casa: Path, rodar, tamanho) -> list:
    return [(tamanho(p), p.name) for p in casa.iterdir()
            if p.is_dir() and not p.is_symlink() and p.name != "AppData"]


def contar_atualizacoes(rodar) -> dict:
    if not shutil.which("winget"):
        return {}
    cod, saida = rodar(["winget", "upgrade", "--accept-source-agreements",
                        "--disable-interactivity"], tempo=60)
    linhas = saida.splitlines()
    inicio = next((i for i, l in enumerate(linhas) if l.startswith("---")), None)
    if inicio is None:
        return {"winget": 0} if cod in (0, -1978335212) else {}
    # cada programa com atualização é uma linha da tabela que termina na origem (winget/msstore)
    conta = sum(1 for l in linhas[inicio + 1:] if l.rstrip().endswith(("winget", "msstore")))
    return {"winget": conta}


def abrir_loja(abrir) -> None:
    abrir(["explorer.exe", "ms-settings:windowsupdate"])


def tem_copiador() -> bool:
    return bool(shutil.which("robocopy"))


def copiar_pasta(rodar, origem: Path, alvo: Path) -> bool:
    """robocopy /E /XO: copia e atualiza, sem apagar nada no destino."""
    cod, _ = rodar(["robocopy", str(origem), str(alvo / origem.name), "/E", "/XO", "/XD", ".cache",
                    "/R:1", "/W:1", "/NFL", "/NDL", "/NP"], tempo=6 * 3600)
    return 0 <= cod < 8              # robocopy: abaixo de 8 é sucesso
