"""Ferramentas da ilha (LIVRE):
  mostrar_humor   o Haiku muda a carinha do bonequinho na ilha
  mover_ilha      "Atlas, põe a ilha no canto de baixo à direita" / "volta lá pra cima"
  formato_ilha    "Atlas, muda a ilha para a carinha" / "deixa a ilha maior"

A ilha é criada pelo núcleo na thread da tela; aqui só chamamos métodos dela que são seguros
de qualquer thread (vão por sinal).
"""
from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import normalizar
from hud.ilha import dados
from hud.ilha.rosto import NOMES

HUMORES = [n for n in NOMES if n not in ("ouvindo", "falando", "dormindo", "pensando")]


def mostrar_humor(humor: str) -> Resultado:
    from hud.ilha.janela import ilha_atual
    ilha = ilha_atual()
    if ilha is None:
        return Resultado(False, "A ilha não está ligada agora.")
    ilha.humor(humor)
    return Resultado(True, f"Carinha de {humor.replace('_', ' ')} na ilha.", verificado=True)


def _monitor_de_texto(texto: str) -> str:
    t = f" {normalizar(texto)} "
    if any(p in t for p in (" outro monitor ", " outra tela ", " segundo monitor ")):
        return "outro"
    return ""


def mover_ilha(lugar: str) -> Resultado:
    from hud.ilha.janela import ilha_atual
    ilha = ilha_atual()
    if ilha is None:
        return Resultado(False, "A ilha não está ligada agora.")
    monitor = _monitor_de_texto(lugar)
    destino = dados.lugar_de_texto(lugar) if normalizar(lugar) not in ("outro monitor", "outra tela") \
        else None
    if destino is None and not monitor:
        return Resultado(False, "Não entendi o lugar. Posso pôr em cima no meio, embaixo no meio "
                                "ou num dos quatro cantos.")
    ilha.mover_para(destino or "", monitor)
    partes = []
    if destino:
        partes.append(dados.NOMES_LUGAR[destino])
    if monitor:
        partes.append("no outro monitor")
    return Resultado(True, "Pronto, a ilha está " + " ".join(partes) + ".", verificado=True)


def formato_ilha(formato: str = "mesmo", tamanho: str = "") -> Resultado:
    from hud.ilha.janela import ilha_atual
    ilha = ilha_atual()
    if ilha is None:
        return Resultado(False, "A ilha não está ligada agora.")
    novo = "" if formato in ("", "mesmo") else dados.formato_de_texto(formato)
    if formato not in ("", "mesmo") and novo is None:
        return Resultado(False, "Os formatos são pílula, quadradinha ou carinha.")
    escala = 0.0
    if tamanho not in (None, ""):
        escala = dados.escala_de_texto(tamanho, ilha.escala) or 0.0
        if not escala:
            return Resultado(False, "Não entendi o tamanho. Pode ser de 60 a 200 por cento, "
                                    "maior, menor ou normal.")
    if not novo and not escala:
        return Resultado(False, "Faltou dizer o formato ou o tamanho.")
    ilha.mudar_formato(novo, escala)
    partes = []
    if novo:
        partes.append(f"a ilha agora é {dados.NOMES_FORMATO[novo].lower()}")
    if escala:
        partes.append(f"{'em' if novo else 'a ilha está em'} {round(escala * 100)} por cento")
    return Resultado(True, "Pronto, " + ", ".join(partes) + ".", verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="mostrar_humor",
        descricao="Muda a carinha do seu bonequinho na ilha do topo da tela para mostrar o que "
                  "você sente agora (feliz quando algo dá certo ou ele te elogia, triste, bravo "
                  "de brincadeira, surpreso, envergonhado, piscadinha numa piada...). Use com "
                  "moderação, só quando combinar com a conversa; não precisa avisar que usou.",
        parametros={
            "type": "object",
            "properties": {"humor": {"type": "string", "enum": HUMORES}},
            "required": ["humor"],
        },
        nivel=Nivel.LIVRE, funcao=mostrar_humor, tempo_maximo=2, tags=["ilha"]),
    Ferramenta(
        nome="mover_ilha",
        descricao="Muda a ilha (a barrinha com seu bonequinho) de lugar na tela: em cima no "
                  "meio (o normal), embaixo no meio, ou num dos cantos (de cima/de baixo, à "
                  "esquerda/à direita), ou para o outro monitor. Use quando o usuário pedir "
                  "'põe a ilha no canto', 'tira a ilha daí', 'volta a ilha pra cima'.",
        parametros={
            "type": "object",
            "properties": {"lugar": {"type": "string", "description":
                                     "onde, como o usuário falou: 'canto de baixo à direita', "
                                     "'em cima', 'embaixo à esquerda', 'outro monitor'"}},
            "required": ["lugar"],
        },
        nivel=Nivel.LIVRE, funcao=mover_ilha, tempo_maximo=2, tags=["ilha"]),
    Ferramenta(
        nome="formato_ilha",
        descricao="Muda o formato e/ou o tamanho da ilha: 'pilula' (barra reta, o normal), "
                  "'quadrada' (quadradinha, mais alta, texto em 2 linhas) ou 'carinha' (só o "
                  "rostinho grande com a legenda embaixo). Tamanho de 60% a 200%, ou 'maior', "
                  "'menor', 'normal'. Use para 'Atlas, muda a ilha para a carinha', 'deixa a "
                  "ilha maior'.",
        parametros={
            "type": "object",
            "properties": {
                "formato": {"type": "string", "enum": ["pilula", "quadrada", "carinha", "mesmo"],
                            "description": "'mesmo' = só muda o tamanho"},
                "tamanho": {"type": "string", "description":
                            "opcional: '150%', '80', 'maior', 'menor', 'normal'"}},
            "required": ["formato"],
        },
        nivel=Nivel.LIVRE, funcao=formato_ilha, tempo_maximo=2, tags=["ilha"]),
]
