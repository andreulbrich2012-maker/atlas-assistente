"""Bloquear a tela (livre); suspender, reiniciar e desligar (pedem o sim do usuário)."""
from executor.contrato import Ferramenta, Nivel, Resultado
from plataforma import energia as plat_energia

SEM_PARAMETROS = {"type": "object", "properties": {}, "required": []}


def bloquear_tela() -> Resultado:
    if plat_energia.bloquear_tela():
        return Resultado(True, "Tela bloqueada.")
    return Resultado(False, "Não consegui bloquear a tela.")


def _desligamento(acao: str, msg: str) -> Resultado:
    r = plat_energia.desligamento(acao)
    if r == "sem":
        return Resultado(False, "Não tenho como fazer isso neste PC.")
    if r != "ok":
        return Resultado(False, "O sistema não deixou. Talvez precise de senha.")
    return Resultado(True, msg)


def suspender() -> Resultado:
    return _desligamento("suspender", "Suspendendo. Até já.")


def reiniciar() -> Resultado:
    return _desligamento("reiniciar", "Reiniciando.")


def desligar() -> Resultado:
    return _desligamento("desligar", "Desligando. Até mais.")


FERRAMENTAS = [
    Ferramenta(
        nome="bloquear_tela", descricao="Bloqueia a tela do PC (precisa da senha para voltar).",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=bloquear_tela,
        tempo_maximo=8, tags=["energia"]),
    Ferramenta(
        nome="suspender_pc", descricao="Suspende o PC (modo de espera). Precisa do sim do usuário.",
        parametros=SEM_PARAMETROS, nivel=Nivel.CONFIRMA, funcao=suspender,
        tempo_maximo=12, tags=["energia"]),
    Ferramenta(
        nome="reiniciar_pc", descricao="Reinicia o PC. Precisa do sim do usuário.",
        parametros=SEM_PARAMETROS, nivel=Nivel.CONFIRMA, funcao=reiniciar,
        tempo_maximo=12, tags=["energia"]),
    Ferramenta(
        nome="desligar_pc", descricao="Desliga o PC. Precisa do sim do usuário.",
        parametros=SEM_PARAMETROS, nivel=Nivel.CONFIRMA, funcao=desligar,
        tempo_maximo=12, tags=["energia"]),
]
