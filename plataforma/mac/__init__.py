"""Implementação do macOS (open, osascript, launchctl, pmset, psutil e PyObjC quando tem).

Tudo no usuário, sem sudo. O que o macOS só deixa com permissão (Acessibilidade, Gravação
de Tela, Monitoramento de Entrada, Automação do Finder) avisa na primeira vez e a pessoa
libera em Ajustes do Sistema → Privacidade e Segurança.
"""
import subprocess


def osascript(*linhas: str, args=(), tempo: float = 10.0) -> subprocess.CompletedProcess:
    """Roda AppleScript. Os valores vão em `args` (lidos com `item N of argv` dentro de
    `on run argv`), nunca colados no texto do script."""
    cmd = ["osascript"]
    for linha in ("on run argv", *linhas, "end run"):
        cmd += ["-e", linha]
    cmd += [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)
