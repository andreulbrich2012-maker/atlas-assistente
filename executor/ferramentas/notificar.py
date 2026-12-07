"""Mostrar uma notificação na tela (a do sistema: plataforma.sistema.notificar)."""
from executor.contrato import Ferramenta, Nivel, Resultado
from plataforma import sistema as plat_sistema


def notificar(titulo: str, texto: str = "") -> Resultado:
    if not plat_sistema.tem_notificacao():
        return Resultado(False, "Não tenho como mostrar notificações neste PC.")
    if not plat_sistema.notificar(titulo, texto, "audio-input-microphone"):
        return Resultado(False, "Não consegui mostrar a notificação.")
    return Resultado(True, "Notificação na tela.")


FERRAMENTAS = [
    Ferramenta(
        nome="mostrar_notificacao",
        descricao="Mostra uma notificação na tela com um título e um texto curto "
                  "(por exemplo, para deixar anotado algo que o usuário pediu).",
        parametros={
            "type": "object",
            "properties": {"titulo": {"type": "string"}, "texto": {"type": "string"}},
            "required": ["titulo"],
        },
        nivel=Nivel.LIVRE, funcao=notificar, tempo_maximo=6, tags=["tela"]),
]
