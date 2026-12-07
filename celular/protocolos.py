"""Protocolos: atalhos de um toque (relógio, tile, mostrador e celular) que rodam no Atlas
direto, sem passar pelo Haiku — por isso são instantâneos.

  cheguei  roda a animação da chegada (a mesma das 3 palmas), mesmo sem o "vou sair" antes
  sair     a ferramenta vou_sair (pausa a música, tela preta, espera as 3 palmas)
  dormir   pausa música e TV, a Thalita diz boa noite, apaga os monitores (3 palmas voltam) e o Atlas dorme
           (os passos ficam em PASSOS_DORMIR: é só mexer na lista)
  festa    a ferramenta abrir_modo_festa (se ainda não existir: "ainda não está pronto")
  ultron   a ferramenta vamos_estudar (modo estudo, vermelho, flashcards)
  privado  liga/desliga o modo privado (microfone mudo); sem voz, porque ele não ouve

As ferramentas são chamadas pelo nome no registro do Atlas (atlas.haiku.registro), então
ficam na auditoria e aparecem na ilha como qualquer outra ação. O "posso?" já aconteceu
no relógio (toque + confirmação), por isso vão com confirmado=True.

executar(atlas, nome) -> {"ok", "mensagem", "humor"}; a mensagem é curta, para o pulso.
"""
import logging
import threading
import time

log = logging.getLogger("atlas.celular")

# a lista que o relógio e o celular mostram (o app do relógio tem uma cópia com os mesmos nomes)
PROTOCOLOS = [
    {"nome": "cheguei", "titulo": "Cheguei em casa", "emoji": "🏠", "cor": "#8CDCA0",
     "descricao": "Animação da chegada e a música no PC."},
    {"nome": "sair", "titulo": "Sair de casa", "emoji": "👋", "cor": "#FFB040",
     "descricao": "Pausa a música, apaga a tela e espera 3 palmas."},
    {"nome": "dormir", "titulo": "Dormir", "emoji": "🌙", "cor": "#AAB4FF",
     "descricao": "Pausa música e TV, boa noite e apaga as telas. 3 palmas voltam."},
    {"nome": "festa", "titulo": "Modo festa", "emoji": "🎉", "cor": "#FFB6D5",
     "descricao": "Liga o modo festa no PC."},
    {"nome": "ultron", "titulo": "Modo Ultron", "emoji": "🤖", "cor": "#FF8A8A",
     "descricao": "Modo estudo: Atlas vermelho e flashcards."},
    {"nome": "privado", "titulo": "Modo privado", "emoji": "🔇", "cor": "#B4B4BE",
     "descricao": "Liga/desliga o microfone do Atlas (ele para de ouvir)."},
]
NOMES = [p["nome"] for p in PROTOCOLOS]

# Boa noite, passo a passo (fácil de mudar). Tipos:
#   ("pausar_tudo", None)          playerctl -a pause (todos os players do PC)
#   ("pausar_tv", None)            aperta Play na Roku só se ela estiver tocando
#   ("falar", "texto")             a Thalita fala (sem abrir o ouvido depois)
#   ("ferramenta", ("nome", {}))   qualquer ferramenta do registro
#   ("dormir", None)               sai do modo conversa/estudo e o Atlas volta a dormir
#   ("tela_noite", None)           tela preta do Atlas em todos os monitores (3 palmas, Home ou
#                                  "Ei, Atlas" tiram); não usa o bloqueio do GNOME, que pede senha
PASSOS_DORMIR = [
    ("pausar_tudo", None),
    ("pausar_tv", None),
    ("dormir", None),
    ("falar", "Boa noite{nome}. Dorme bem."),   # depois de falar, volta a dormir sozinho
    ("tela_noite", None),
]

ESPERA_FALA = 20.0           # segundos esperando a conversa atual acabar antes de falar


class ProtocoloDesconhecido(Exception):
    pass


def _vocativo() -> str:
    """", Nome" do perfil para as frases ("Boa noite{nome}."); sem nome, vazio."""
    try:
        from config import ajustes
        return ajustes.vocativo()
    except Exception:
        return ""


def _registro(atlas):
    return atlas.haiku.registro


def _ferramenta(atlas, nome: str, argumentos: dict | None = None):
    """Roda uma ferramenta do registro pelo nome. None se ela não existe (ainda)."""
    reg = _registro(atlas)
    if nome not in reg.ferramentas:
        return None
    return reg.executar(nome, argumentos or {}, confirmado=True)


def _em_fundo(funcao, nome: str):
    threading.Thread(target=funcao, daemon=True, name=f"protocolo-{nome}").start()


def falar(atlas, texto: str, ouvir_depois: bool = False):
    """A Thalita fala, como o avisar() do núcleo, mas sem mandar aviso ao celular/relógio
    (ele já recebeu a resposta do protocolo) e sem abrir o ouvido (a não ser que peça)."""
    with atlas.trava_aviso:
        for _ in range(int(ESPERA_FALA * 10)):
            if atlas.estado in ("dormindo", "mudo") or (getattr(atlas, "modo_conversa", False)
                                              and atlas.estado == "ouvindo"
                                              and not atlas.gravador.falando):
                break
            time.sleep(0.1)
        else:
            log.info("Protocolo: o Atlas seguiu ocupado; não falei %r", texto)
            return
        try:
            atlas.haiku.avisou(texto)
            if atlas.voz.falar([texto]) is False:
                return                        # outra fala começou por cima: ela cuida do estado
        except Exception:
            log.exception("Protocolo: erro ao falar")
        if ouvir_depois:
            atlas.ouvir()
        elif atlas.estado == "falando":
            atlas.dormir()                    # volta a dormir: só dormindo ele ouve as palmas


# ---------------------------------------------------------------- cada protocolo
def _cheguei(atlas) -> dict:
    c = getattr(atlas, "chegada", None)
    if c is None:
        return {"ok": False, "mensagem": "A chegada não está ligada no PC agora."}
    if c.animando:
        return {"ok": True, "mensagem": "A chegada já está rodando!", "humor": "muito_feliz"}
    if getattr(c, "de_noite", False):        # tela da noite (Dormir): bom dia com a animação
        c.acordar_da_noite()
        return {"ok": True, "mensagem": "Bom dia! Olha o PC.", "humor": "muito_feliz"}
    if not c.chegar_agora():
        return {"ok": False, "mensagem": "Não consegui começar a chegada."}
    return {"ok": True, "mensagem": "Bem-vindo de volta! Olha o PC.", "humor": "muito_feliz"}


def _sair(atlas) -> dict:
    r = _ferramenta(atlas, "vou_sair")
    if r is None or not r.ok:
        return {"ok": False, "mensagem": r.mensagem if r else "A rotina de saída não está ligada."}
    falar_depois = "Até mais. Bate três palmas quando voltar."
    _em_fundo(lambda: falar(atlas, falar_depois), "sair")
    return {"ok": True, "mensagem": "Até mais! Bate 3 palmas quando voltar.", "humor": "piscadinha"}


def _pausar_tv(atlas):
    r = _ferramenta(atlas, "o_que_ta_passando")
    if r is not None and r.ok and isinstance(r.dados, dict) and r.dados.get("estado") == "play":
        _ferramenta(atlas, "apertar_botao_tv", {"botao": "Play"})


def rodar_passos(atlas, passos):
    nome = _vocativo()
    for tipo, valor in passos:
        try:
            if tipo == "pausar_tudo":
                from hud.chegada.ferramentas import pausar_midia
                pausar_midia()
            elif tipo == "pausar_tv":
                _pausar_tv(atlas)
            elif tipo == "falar":
                falar(atlas, valor.format(nome=nome))
            elif tipo == "ferramenta":
                _ferramenta(atlas, valor[0], valor[1])
            elif tipo == "tela_noite":
                c = getattr(atlas, "chegada", None)
                if c is not None:
                    c.dormir_tela()
            elif tipo == "dormir":
                modos = getattr(atlas, "modos", None)
                if modos is not None and modos.ativo:
                    modos.sair("boa noite")
                if atlas.estado in ("ouvindo", "falando"):
                    atlas.dormir()
            else:
                log.warning("Protocolo: passo desconhecido %r", tipo)
        except Exception:
            log.exception("Protocolo dormir: o passo %s falhou; sigo", tipo)


def _dormir(atlas) -> dict:
    # TV, voz e bloqueio demoram uns segundos: o relógio já recebe a resposta
    _em_fundo(lambda: rodar_passos(atlas, PASSOS_DORMIR), "dormir")
    return {"ok": True, "mensagem": "Boa noite! Apagando tudo.", "humor": "dormindo"}


def _festa(atlas) -> dict:
    r = _ferramenta(atlas, "abrir_modo_festa")
    if r is None:
        return {"ok": False, "mensagem": "O modo festa ainda não está pronto.", "humor": "envergonhado"}
    if not r.ok:
        return {"ok": False, "mensagem": r.mensagem}
    return {"ok": True, "mensagem": "Modo festa ligado!", "humor": "muito_feliz"}


def _ultron(atlas) -> dict:
    r = _ferramenta(atlas, "vamos_estudar")
    if r is None:
        return {"ok": False, "mensagem": "O modo estudo não está disponível agora."}
    if not r.ok:
        return {"ok": False, "mensagem": r.mensagem}
    # entra em modo conversa: fala e já fica ouvindo o assunto
    _em_fundo(lambda: falar(atlas, "Modo Ultron ligado. O que vamos estudar?", ouvir_depois=True),
              "ultron")
    return {"ok": True, "mensagem": "Modo Ultron ligado. Bora estudar!", "humor": "bravo"}


def _privado(atlas) -> dict:
    """Alterna o modo privado (ouvido/privado.py). É o jeito de voltar sem estar no PC."""
    c = getattr(atlas, "privado", None)
    if c is None:
        return {"ok": False, "mensagem": "O modo privado não está disponível agora."}
    if c.alternar("celular"):
        return {"ok": True, "mensagem": "Modo privado: parei de ouvir.", "humor": "neutro"}
    return {"ok": True, "mensagem": "Voltei a ouvir.", "humor": "feliz"}


ACOES = {"privado": _privado, "cheguei": _cheguei, "sair": _sair, "dormir": _dormir, "festa": _festa, "ultron": _ultron}


def executar(atlas, nome: str) -> dict:
    nome = (nome or "").strip().lower()
    acao = ACOES.get(nome)
    if acao is None:
        raise ProtocoloDesconhecido(nome)
    log.info("Protocolo pelo relógio/celular: %s", nome)
    r = acao(atlas)
    r.setdefault("humor", "feliz" if r.get("ok") else "triste")
    r["nome"] = nome
    return r
