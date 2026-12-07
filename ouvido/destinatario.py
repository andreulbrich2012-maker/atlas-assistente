"""Era com o Atlas? Decide, sem nuvem nenhuma, quando uma fala NÃO é para ele.

O Atlas continua ouvindo alguns segundos depois de cada resposta, e no modo conversa / Ultron /
festa ouve sem precisar do "Atlas". Por isso ele pegava a conversa do usuário com outra pessoa
("Mãe, cadê o carregador?") ou com o Claude ("ele fala em espanhol") e respondia mesmo assim.

Duas camadas, as duas grátis:
  1. Aqui (local, na hora): frases que dizem claramente que não é com ele ("não tô falando
     contigo") ou que começam chamando outra pessoa ("Mãe, ...", "Claude, ...") quando ele não
     foi chamado agora. Nem vai para o Haiku.
  2. No Haiku (a mesma chamada de sempre, sem custo a mais): quando o usuário não chamou o Atlas
     agora, a fala vai com NOTA_ESCUTA e o Haiku pode responder só [ignorar]; o núcleo então
     fica quieto (cerebro/ferramentas_haiku.py: HaikuComFerramentas.ignorou).

"Chamado" = acordou agora pelo "Ei, Atlas" ou pela tecla Home. Na escuta que continua depois
de uma resposta, no modo conversa e depois de um corte, não é chamado.
"""
import re
import unicodedata

from config import ajustes

# "não tô falando contigo", "não é com você", "não era pra você", "não falei com você"
NAO_E_COMIGO = re.compile(
    r"\bn[aã]o\s+(?:(?:t[oôó]|estou|estava|tava|to)\s+falando|falei|foi|era|é|e)\s+"
    r"(?:com|contigo|pra|para)\s*(?:voc[eê]|vc|tu|ti|o\s+atlas|contigo)?\b", re.I)
# "não é contigo" (sem "com")
NAO_E_CONTIGO = re.compile(r"\bn[aã]o\s+(?:é|e|era|foi|t[oô]\s+falando|estou\s+falando)\s+contigo\b", re.I)
# "Atlas, fica quieto", "cala a boca, Atlas" etc. ficam com o Haiku (são pedidos para ele)

# Quem o usuário chama em casa e no PC (sem o Atlas). Dá para aumentar em config/ajustes.py
# com OUTRAS_PESSOAS = [...] (ex.: nomes de amigos).
OUTRAS_PESSOAS_PADRAO = [
    "mae", "mamae", "manhe", "pai", "papai", "vo", "vovo", "vozinha", "tia", "tio", "mano",
    "maninho", "maninha", "irmao", "irma", "claude", "alexa", "ok google", "hey google",
    "ei google", "siri", "gemini", "chatgpt",
]
CHAMADAS = r"(?:o|ó|oh|oi|ei|ow|olha|fala|e ai|eai)"   # "ô mãe", "ei, Claude", "fala, mano"
NOME = re.compile(r"\batlas\b", re.I)
MAX_PALAVRAS_SO_AVISO = 14   # "não tô falando contigo" longo demais: quem decide é o Haiku

NOTA_ESCUTA = (
    "O usuário não te chamou pelo nome agora: esta fala veio da escuta que continua aberta "
    "depois da sua resposta (ou do modo conversa). Pode ser que não seja com você: ele "
    "conversando com outra pessoa na sala, no celular ou no jogo, falando com o Claude, "
    "pensando alto, ou a TV. Se não for claramente para você (nem continuação da conversa "
    "com você), responda exatamente [ignorar] e nada mais, sem ferramentas. Na dúvida "
    "pequena, se for continuação do assunto com você, responda normal.")


def _sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def _outras_pessoas():
    extras = [_sem_acento(n) for n in getattr(ajustes, "OUTRAS_PESSOAS", []) or []]
    return OUTRAS_PESSOAS_PADRAO + extras


def disse_que_nao_e_comigo(texto: str) -> bool:
    """'Atlas, não tô falando contigo', 'não é com você' (frase curta)."""
    texto = (texto or "").strip()
    if not texto or len(texto.split()) > MAX_PALAVRAS_SO_AVISO:
        return False
    return bool(NAO_E_COMIGO.search(texto) or NAO_E_CONTIGO.search(texto))


def chamou_outra_pessoa(texto: str) -> str:
    """A fala começa chamando outra pessoa ('Mãe, ...', 'ô pai', 'Claude, ...')?
    Devolve quem ('mae') ou ''."""
    limpo = _sem_acento(texto or "").strip(" .!?…\"'")
    limpo = re.sub(r"^" + CHAMADAS + r"[\s,!]+", "", limpo)
    for nome in _outras_pessoas():
        if re.match(r"^" + re.escape(nome) + r"(?:[\s,!?.]|$)", limpo):
            return nome
    return ""


def nao_e_comigo(texto: str, chamado: bool) -> str:
    """Motivo para o Atlas ficar quieto, ou '' se é para responder (ou o Haiku decide).

    chamado: ele acordou o Atlas agora mesmo (Ei, Atlas / Home)."""
    if disse_que_nao_e_comigo(texto):
        return "ele disse que não era comigo"
    if chamado or NOME.search(_sem_acento(texto or "")):
        return ""                      # chamou o Atlas: é com ele
    quem = chamou_outra_pessoa(texto)
    if quem:
        return f"falando com {quem}"
    return ""


def nota(chamado: bool) -> str:
    """Nota extra para o Haiku quando o usuário não chamou o Atlas agora ('' se chamou)."""
    return "" if chamado else NOTA_ESCUTA
