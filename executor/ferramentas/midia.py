"""Música e vídeo tocando (Spotify, navegador, VLC...) via playerctl (MPRIS)."""
from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import rodar, tem

ACOES = {
    "tocar": ("play", "Tocando."),
    "pausar": ("pause", "Pausado."),
    "alternar": ("play-pause", "Pronto."),
    "proxima": ("next", "Próxima."),
    "anterior": ("previous", "Voltei uma."),
}
SEM_PLAYERCTL = "O playerctl não está instalado, então não consigo controlar a música."


def controlar(acao: str) -> Resultado:
    if not tem("playerctl"):
        return Resultado(False, SEM_PLAYERCTL)
    comando, msg = ACOES[acao]
    r = rodar(["playerctl", comando], 4)
    if r.returncode != 0:
        return Resultado(False, "Não tem nada tocando agora.")
    return Resultado(True, msg)


def tocando() -> Resultado:
    if not tem("playerctl"):
        return Resultado(False, SEM_PLAYERCTL)
    r = rodar(["playerctl", "metadata", "--format", "{{status}}|{{artist}}|{{title}}"], 4)
    if r.returncode != 0 or not r.stdout.strip():
        return Resultado(True, "Não tem nada tocando agora.", dados=None, verificado=True)
    status, artista, titulo = (r.stdout.strip().split("|") + ["", "", ""])[:3]
    if not titulo:
        return Resultado(True, "Tem algo aberto, mas sem nome de música.", verificado=True)
    msg = f"{titulo}" + (f", de {artista}" if artista else "") + "."
    if status == "Paused":
        msg = "Está pausado: " + msg
    return Resultado(True, msg, dados={"status": status, "artista": artista, "titulo": titulo},
                     verificado=True)


def _estado_pc() -> str:
    """"tocando", "pausado" ou "" (nada aberto no PC)."""
    if not tem("playerctl"):
        return ""
    r = rodar(["playerctl", "status"], 4)
    return {"Playing": "tocando", "Paused": "pausado"}.get(r.stdout.strip(), "") \
        if r.returncode == 0 else ""


def _estado_tv() -> str:
    """"tocando", "pausado" ou "" (sem TV ou nada passando)."""
    try:
        from tv import roku as r
        from tv.ferramentas import TOCANDO
        estado = (r.com_tv(lambda tv: tv.tocador()) or {}).get("estado", "")
    except Exception:
        return ""
    if estado in TOCANDO:
        return "tocando"
    return "pausado" if estado == "pause" else ""


def pausar_ou_continuar(acao: str = "pausar", onde: str = "") -> Resultado:
    """Olha o que toca no PC e na TV e pausa (ou continua) o certo. Com "onde", só lá."""
    pausar = acao != "continuar"
    onde = (onde or "").lower()
    if "tv" in onde or "telev" in onde:
        from tv.ferramentas import pausar_tv
        return pausar_tv(acao)
    if onde in ("pc", "computador"):
        return controlar("pausar" if pausar else "tocar")
    import threading
    estados = {}
    t = threading.Thread(target=lambda: estados.__setitem__("tv", _estado_tv()), daemon=True)
    t.start()
    estados["pc"] = _estado_pc()
    t.join(6)
    procura = "tocando" if pausar else "pausado"
    alvos = [k for k in ("tv", "pc") if estados.get(k) == procura]
    if not alvos:
        return Resultado(False, "Não tem nada tocando no PC nem na TV." if pausar
                         else "Não tem nada pausado no PC nem na TV.")
    if not pausar and len(alvos) == 2:
        return Resultado(False, "Os dois estão pausados. Continuo no PC ou na TV?")
    feitos = []
    for alvo in alvos:
        if alvo == "tv":
            from tv.ferramentas import pausar_tv
            res = pausar_tv(acao)
        else:
            res = controlar("pausar" if pausar else "tocar")
        if not res.ok:
            return res
        feitos.append("a TV" if alvo == "tv" else "o PC")
    verbo = "Pausei" if pausar else "Continuei"
    return Resultado(True, f"{verbo} {' e '.join(feitos)}.", verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="pausar_ou_continuar",
        descricao="PADRÃO para pausar ou continuar (despausar) música, vídeo, filme ou anime: "
                  "olha o que está tocando no PC e na TV e pausa o certo. Só passe 'onde' se "
                  "o usuário disser (pc ou tv).",
        parametros={
            "type": "object",
            "properties": {"acao": {"type": "string", "enum": ["pausar", "continuar"]},
                           "onde": {"type": "string", "enum": ["", "pc", "tv"]}},
            "required": ["acao"],
        },
        nivel=Nivel.LIVRE, funcao=pausar_ou_continuar, tempo_maximo=20, tags=["midia"]),
    Ferramenta(
        nome="controlar_midia",
        descricao="Próxima, anterior ou alternar a música ou o vídeo NO PC (Spotify, "
                  "navegador). Para pausar ou continuar, use pausar_ou_continuar.",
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
