"""Ponto de entrada do serviço: dá ao processo o nome "atlas" (o Recursos e o top mostravam
"python") e roda o nucleo.principal como se fosse `python -m nucleo.principal`."""
import runpy


def _nomear(nome: bytes = b"atlas"):
    try:
        from plataforma import sistema as plat_sistema
        plat_sistema.nomear_processo(nome.decode())
    except Exception:
        pass


if __name__ == "__main__":
    _nomear()
    runpy.run_module("nucleo.principal", run_name="__main__", alter_sys=True)
