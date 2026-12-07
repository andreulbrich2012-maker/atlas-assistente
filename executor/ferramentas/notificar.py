"""Mostrar uma notificação na tela (notify-send)."""
from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import rodar, tem


def notificar(titulo: str, texto: str = "") -> Resultado:
    if not tem("notify-send"):
        return Resultado(False, "Não tenho como mostrar notificações neste PC.")
    cmd = ["notify-send", "--app-name=Atlas", "--icon=audio-input-microphone",
           "--", titulo[:120]]
    if texto:
        cmd.append(texto[:500])
    r = rodar(cmd, 5)
    if r.returncode != 0:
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
