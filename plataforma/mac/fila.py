"""Fila das coisas pesadas no macOS (o `flock arquivo comando` do Linux, que o Mac não tem).

    python fila.py /tmp/atlas-pesado.lock nice -n 19 ffmpeg ...

Trava o arquivo (espera se outra coisa pesada estiver rodando) e vira o comando com exec:
a trava fica presa ao processo do comando e solta sozinha quando ele termina.
"""
import fcntl
import os
import sys


def main(argv: list) -> int:
    if len(argv) < 2:
        print("uso: fila.py <arquivo de trava> <comando...>", file=sys.stderr)
        return 2
    trava, cmd = argv[0], argv[1:]
    fd = os.open(trava, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.set_inheritable(fd, True)          # a trava passa para o comando
    os.execvp(cmd[0], cmd)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
