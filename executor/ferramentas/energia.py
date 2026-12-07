"""Bloquear a tela (livre); suspender, reiniciar e desligar (pedem o sim do usuário)."""
from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import rodar, tem

SEM_PARAMETROS = {"type": "object", "properties": {}, "required": []}


def bloquear_tela() -> Resultado:
    if tem("loginctl"):
        r = rodar(["loginctl", "lock-session"], 5)
        if r.returncode == 0:
            return Resultado(True, "Tela bloqueada.")
    # serviço do systemd às vezes não tem sessão própria: pede direto ao GNOME
    if tem("gdbus"):
        r = rodar(["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
                   "--object-path", "/org/gnome/ScreenSaver",
                   "--method", "org.gnome.ScreenSaver.Lock"], 5)
        if r.returncode == 0:
            return Resultado(True, "Tela bloqueada.")
    return Resultado(False, "Não consegui bloquear a tela.")


def _systemctl(acao: str, msg: str) -> Resultado:
    if not tem("systemctl"):
        return Resultado(False, "Não tenho como fazer isso neste PC.")
    r = rodar(["systemctl", acao], 10)
    if r.returncode != 0:
        return Resultado(False, "O sistema não deixou. Talvez precise de senha.")
    return Resultado(True, msg)


def suspender() -> Resultado:
    return _systemctl("suspend", "Suspendendo. Até já.")


def reiniciar() -> Resultado:
    return _systemctl("reboot", "Reiniciando.")


def desligar() -> Resultado:
    return _systemctl("poweroff", "Desligando. Até mais.")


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
