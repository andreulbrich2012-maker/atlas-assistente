"""Música e vídeo tocando (Spotify, navegador, VLC...): plataforma.audio (playerctl/MPRIS
no Linux, controle de mídia do Windows no Windows)."""
from executor.contrato import Ferramenta, Nivel, Resultado
from plataforma import audio as plat_audio

ACOES = {
    "tocar": ("play", "Tocando."),
    "pausar": ("pause", "Pausado."),
    "alternar": ("play-pause", "Pronto."),
    "proxima": ("next", "Próxima."),
    "anterior": ("previous", "Voltei uma."),
}
SEM_PLAYERCTL = "O playerctl não está instalado, então não consigo controlar a música."


def controlar(acao: str) -> Resultado:
    if not plat_audio.tem_midia():
        return Resultado(False, SEM_PLAYERCTL)
    comando, msg = ACOES[acao]
    if not plat_audio.midia(comando):
        return Resultado(False, "Não tem nada tocando agora.")
    return Resultado(True, msg)


def tocando() -> Resultado:
    if not plat_audio.tem_midia():
        return Resultado(False, SEM_PLAYERCTL)
    agora = plat_audio.tocando()
    if not agora:
        return Resultado(True, "Não tem nada tocando agora.", dados=None, verificado=True)
    status, artista, titulo = agora
    if not titulo:
        return Resultado(True, "Tem algo aberto, mas sem nome de música.", verificado=True)
    msg = f"{titulo}" + (f", de {artista}" if artista else "") + "."
    if status == "Paused":
        msg = "Está pausado: " + msg
    return Resultado(True, msg, dados={"status": status, "artista": artista, "titulo": titulo},
                     verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="controlar_midia",
        descricao="Controla a música ou o vídeo que está tocando: tocar, pausar, alternar, "
                  "proxima ou anterior.",
        parametros={
            "type": "object",
            "properties": {"acao": {"type": "string", "enum": list(ACOES)}},
            "required": ["acao"],
        },
        nivel=Nivel.LIVRE, funcao=controlar, tempo_maximo=5, tags=["midia"]),
    Ferramenta(
        nome="o_que_esta_tocando",
        descricao="Diz qual música ou vídeo está tocando agora.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=tocando, tempo_maximo=5, tags=["midia"]),
]
