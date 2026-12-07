"""Ponto de entrada do serviço: dá ao processo o nome "atlas" (o Recursos e o top mostravam
"python") e roda o nucleo.principal como se fosse `python -m nucleo.principal`."""
import ctypes
import runpy


def _nomear(nome: bytes = b"atlas"):
    try:
        ctypes.CDLL(None).prctl(15, ctypes.c_char_p(nome), 0, 0, 0)   # PR_SET_NAME
    except (OSError, AttributeError):
        pass


if __name__ == "__main__":
    _nomear()
    runpy.run_module("nucleo.principal", run_name="__main__", alter_sys=True)
