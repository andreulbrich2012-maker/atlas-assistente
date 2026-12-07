"""Ferramentas das notícias para o Haiku (LIVRE): ver_noticias, noticia_detalhe,
noticias_todas, noticia_so_essa, ler_noticia e fechar_noticias.

Quem decide qual notícia (uma, várias, todas) é o Haiku: o contexto do controle diz quais estão
na tela, qual está sendo lida e qual é "a outra". Aqui não há frase fixa nenhuma.

"Tem notícia?", "o que tá acontecendo no mundo?", "me conta as novidades": busca as notícias
do dia (ou reusa as de agora há pouco), espera ficarem prontas e manda o líquido sair do
bonequinho. Quem fala os resumos é o próprio ciclo dos cartões (controle.py): o Haiku não diz
nada, senão a voz dele atropelaria a leitura.
"""
import logging

from executor.contrato import Ferramenta, Nivel, Resultado

log = logging.getLogger("atlas.noticias")

ESPERA = 28.0          # segundos esperando a busca + o Haiku (normalmente ~10 s)


def ver_noticias() -> Resultado:
    from hud.noticias.controle import controle
    c = controle()
    if c is None:
        return Resultado(False, "As notícias não estão ligadas agora.")
    if c.ativo:
        return Resultado(True, "Os cartões das notícias já estão na tela. Não diga nada.",
                         verificado=True)
    lista = c.obter(ESPERA)
    if not lista:
        return Resultado(False, "Não consegui buscar as notícias agora (internet?). "
                                "Diga isso em uma frase curta.")
    c.mostrar(lista)
    return Resultado(True, "Os cartões das notícias estão aparecendo e o Atlas já vai ler os "
                           "resumos sozinho. Não diga NADA: responda só com a emoção.",
                     dados={"manchetes": [n.manchete for n in lista]}, verificado=True)


def ler_noticia(numeros: list) -> Resultado:
    """ "Me fala mais da segunda", "e a outra?", "de todas": página grande + resumo maior."""
    from hud.noticias.controle import controle
    c = controle()
    if c is None or not c.recentes():
        return Resultado(False, "Não tem notícia na tela agora. Se ele quer notícias, use "
                                "ver_noticias.")
    if not c.ler(numeros if isinstance(numeros, list) else [numeros]):
        return Resultado(False, f"Só tem {len(c.recentes())} notícias. Pergunte qual, em uma "
                                "frase curta.")
    return Resultado(True, "A notícia está abrindo em tela cheia e o Atlas já vai ler o resumo "
                           "sozinho. Não diga NADA: responda só com a emoção.", verificado=True)


_CALADO = ("Não diga NADA: responda só com a emoção.")


def _sem_noticias(c) -> Resultado | None:
    if c is None or not c.recentes():
        return Resultado(False, "Não tem notícia na tela agora. Se ele quer notícias, use "
                                "ver_noticias.")
    return None


def noticia_detalhe(indice: int) -> Resultado:
    """ "Me fala mais dessa", "da da OpenAI", "e a outra?": só essa notícia em tela cheia."""
    from hud.noticias.controle import controle
    c = controle()
    erro = _sem_noticias(c)
    if erro:
        return erro
    if not c.detalhe(indice):
        return Resultado(False, f"Só tem {len(c.recentes())} notícias. Pergunte qual, em uma "
                                "frase curta.")
    return Resultado(True, "A notícia está em tela cheia e o Atlas já vai ler o resumo maior "
                           "sozinho. " + _CALADO, verificado=True)


def noticias_todas(a_partir_de: int = 1) -> Resultado:
    """ "Fala de todas": uma por uma em tela cheia, sozinho, na ordem."""
    from hud.noticias.controle import controle
    c = controle()
    erro = _sem_noticias(c)
    if erro:
        return erro
    if not c.todas(a_partir_de):
        return Resultado(False, f"Só tem {len(c.recentes())} notícias. Pergunte de qual "
                                "começar, em uma frase curta.")
    return Resultado(True, "As notícias vão passar uma por uma em tela cheia e o Atlas lê cada "
                           "uma sozinho. " + _CALADO, verificado=True)


def noticia_so_essa() -> Resultado:
    """ "Só essa": para de passar para as outras; termina a atual e fecha."""
    from hud.noticias.controle import controle
    c = controle()
    if c is None or c.em_tela_cheia is None:
        return Resultado(False, "Não tem notícia em tela cheia agora. Se ele quer uma notícia "
                                "só, use noticia_detalhe.")
    c.so_essa()
    return Resultado(True, "Fica só nesta notícia; quando acabar de ler, ela fecha. " + _CALADO,
                     verificado=True)


def fechar_noticias() -> Resultado:
    from hud.noticias.controle import controle
    c = controle()
    if c is None or not c.ativo:
        return Resultado(True, "Não tem notícia na tela. Não diga nada.", verificado=True)
    c.sumir_agora()
    return Resultado(True, "As notícias foram fechadas. Não diga NADA: responda só com a "
                           "emoção.", verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="ver_noticias",
        descricao="Use quando o usuário quiser saber das notícias ou novidades do dia ('tem "
                  "notícia?', 'o que tá acontecendo no mundo?', 'alguma novidade de tecnologia?'): "
                  "mostra na tela as notícias de tecnologia mais importantes para ele (e da cidade, "
                  "se tiver algo sério) e lê um resumo de cada uma.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=ver_noticias, tempo_maximo=ESPERA + 4, tags=["rotina"]),
    Ferramenta(
        nome="noticia_detalhe",
        descricao="Use quando o usuário quiser saber MAIS de UMA notícia que está na tela ou que o "
                  "Atlas acabou de contar: abre só ela em tela cheia (foto, manchete, texto maior) "
                  "e lê o resumo maior. Se a tela cheia já está aberta, desliza para ela. Escolha "
                  "o número pelo contexto: 'dessa' = a que está sendo lida; 'a da OpenAI' / 'a da "
                  "minha cidade' = a que mais combina; 'e a outra?' / 'a próxima' / 'agora a "
                  "segunda' = a que o contexto indica. 'Repete' = o número da atual. Não resuma "
                  "você: a ferramenta lê.",
        parametros={"type": "object", "properties": {
            "indice": {"type": "integer", "minimum": 1,
                       "description": "O número da notícia (1 = a primeira)."}},
            "required": ["indice"]},
        nivel=Nivel.LIVRE, funcao=noticia_detalhe, tempo_maximo=5),
    Ferramenta(
        nome="noticias_todas",
        descricao="Use quando o usuário quiser saber mais de TODAS as notícias ('fala de todas', "
                  "'de cada uma', 'lê tudo'): passa uma por uma em tela cheia, sozinho, na ordem, "
                  "lendo o resumo maior de cada. 'Daqui pra frente' / 'a partir da segunda' → "
                  "a_partir_de.",
        parametros={"type": "object", "properties": {
            "a_partir_de": {"type": "integer", "minimum": 1,
                            "description": "De qual notícia começar (padrão 1)."}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=noticias_todas, tempo_maximo=5),
    Ferramenta(
        nome="noticia_so_essa",
        descricao="Use quando, com uma notícia em tela cheia, o usuário disser que quer só ela "
                  "('só essa', 'não precisa das outras', 'para nessa'): termina de ler esta e "
                  "fecha, sem passar para as outras.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=noticia_so_essa, tempo_maximo=5),
    Ferramenta(
        nome="ler_noticia",
        descricao="Use quando o usuário quiser saber mais de ALGUMAS notícias escolhidas (duas ou "
                  "mais, não todas): 'a primeira e a terceira' → [1,3]. Abre em tela cheia e lê "
                  "o resumo maior de cada uma, uma depois da outra. Para uma só use "
                  "noticia_detalhe; para todas, noticias_todas. Não resuma você: a ferramenta lê.",
        parametros={"type": "object", "properties": {
            "numeros": {"type": "array", "items": {"type": "integer", "minimum": 1},
                        "description": "Os números das notícias (1 = a primeira), na ordem de "
                                       "leitura."}},
            "required": ["numeros"]},
        nivel=Nivel.LIVRE, funcao=ler_noticia, tempo_maximo=5),
    Ferramenta(
        nome="fechar_noticias",
        descricao="Use quando o usuário quiser parar ou fechar as notícias da tela ('para', "
                  "'pode fechar', 'chega de notícia', 'para as notícias'): fecha a tela cheia ou "
                  "os cartões na hora e corta a leitura.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=fechar_noticias, tempo_maximo=5),
]
