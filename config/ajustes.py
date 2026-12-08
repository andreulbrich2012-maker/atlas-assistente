"""Ajustes do Atlas num lugar só. As chaves vêm do .env (fora do Git)."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

# Pastas
DADOS = Path.home() / ".atlas"            # memória, banco, rotinas (fora do código)
MODELOS = RAIZ / "modelos"
SOQUETE = DADOS / "atlas.sock"            # por onde a tecla Home acorda o Atlas
DADOS.mkdir(parents=True, exist_ok=True)

# Áudio
TAXA = 16000                # Hz, o que o Whisper, o VAD e o openWakeWord esperam
BLOCO = 1280                # 80 ms por bloco (tamanho que o openWakeWord pede)

# Palavra de ativação ("Ei, Atlas"): modelo próprio em modelos/ei_atlas.onnx
MODELO_PALAVRA = MODELOS / "ei_atlas.onnx"
LIMIAR_PALAVRA = 0.5

# Fim da fala
SILENCIO_FIM = 1.2          # segundos de silêncio que encerram a frase
ESPERA_INICIO = 6.0         # segundos esperando você começar a falar
FALA_MAXIMA = 30.0          # segundos no máximo por frase
# Depois da resposta ele continua ouvindo, sem precisar chamar de novo:
CONTINUA_OUVINDO = 2.0      # segundos para você começar a falar
CONTINUA_PERGUNTA = 5.0     # quando ele terminou com uma pergunta, espera mais
ECO_VOZ = 0.3               # ignora o fim da voz da Thalita que ainda ecoa no microfone

# Orbe: "conversa" = aparece só enquanto ele conversa (dormindo não gasta nada)
#       "nunca"    = nunca aparece
# Quem manda de verdade é <DADOS>/preferencias.json (config/preferencias.py, padrão "nunca":
# só a ilha do topo); este valor é sobrescrito pelo núcleo ao ligar.
ORBE = "conversa"

# "Vou sair" / chegada (3 palmas com a tela preta): animação com o orbe e os painéis.
# O nome de quem usa vem do perfil do configurador: nome_usuario()/vocativo().
# (ajustes.NOME ainda existe para código antigo: é lido do perfil na hora, ver __getattr__.)


def nome_usuario() -> str:
    """O nome de quem usa o Atlas, do perfil do configurador (preferencias.json).
    Lido na hora (o configurador pode ter acabado de gravar). Sem perfil: vazio."""
    import json
    try:
        perfil = json.loads((DADOS / "preferencias.json").read_text(encoding="utf-8")).get("perfil")
        nome = perfil.get("nome") if isinstance(perfil, dict) else ""
        return nome.strip() if isinstance(nome, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


def vocativo() -> str:
    """", Nome" para pôr numa frase falada ("Bom dia" + vocativo() + "!"); sem nome, ""."""
    nome = nome_usuario()
    return f", {nome}" if nome else ""


def __getattr__(nome: str):
    """ajustes.NOME (código antigo) = o nome do perfil, lido na hora; sem perfil, vazio."""
    if nome == "NOME":
        return nome_usuario()
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


CHEGADA_DURACAO = 20.0      # segundos da animação
SONS = DADOS / "sons"       # a música da chegada é sons/chegada.mp3 (ou .ogg, .wav...)
CHEGADA_MUSICA = "chegada"  # nome do arquivo, sem a extensão; se não existir, toca só um "whoosh"
# De que segundo da música começar (o refrão): quem manda é sons/chegada.json, por exemplo
# {"inicio": 65.0, "duracao": 22}. Sem ele, o Atlas procura o refrão sozinho uma vez e
# guarda o palpite lá. Este valor só vale se a detecção falhar.
CHEGADA_MUSICA_INICIO = 0.0

# Notícias do dia (hud/noticias): RSS grátis, sem chave (Google Notícias e Bing Notícias).
# O Haiku escolhe 3 de tecnologia e, só se for importante de verdade, 1 da cidade abaixo.
# A cidade e os interesses vêm do perfil e do plugin Notícias; vazio = sem notícia local.
NOTICIAS_LOCAL = ""
NOTICIAS_INTERESSES = []       # buscas extras (o configurador e os Ajustes preenchem)

# Email do resumo da manhã (tempo/manha.py): só lê cabeçalhos, nunca marca como lido.
# Fica desligado até o .env ter EMAIL_USUARIO e EMAIL_SENHA_APP (no Gmail, senha de app).
EMAIL_USUARIO = os.getenv("EMAIL_USUARIO", "").strip()
EMAIL_SENHA_APP = os.getenv("EMAIL_SENHA_APP", "").replace(" ", "")
EMAIL_IMAP = os.getenv("EMAIL_IMAP", "imap.gmail.com").strip()

# Claude Code fazendo as coisas do usuário (executor/ferramentas/claude_trabalhos.py)
CLAUDE_CLI = Path.home() / ".local/bin/claude"
CLAUDE_TRABALHOS = Path.home() / "Documentos" / "Atlas-trabalhos"   # uma pasta por pedido
CLAUDE_PERMISSAO = "auto"   # nunca "bypassPermissions"; "acceptEdits" é o mais contido
CLAUDE_REMOTE = True        # tenta pôr a sessão no Remote Control (app/celular)
CLAUDE_ABRIR_NO_APP = False # ao terminar, abre a sessão no app Claude (claude://resume)
CLAUDE_AVISOS = True        # avisa quando sessões do app terminam ou te esperam
CLAUDE_SILENCIO = (23, 7)   # das 23h às 7h não fala desses avisos

# Nuvem
MODELO_TRANSCRICAO = "whisper-large-v3-turbo"
MODELO_CONVERSA = "claude-haiku-5-5"
VOZ_PADRAO = "pt-BR-ThalitaMultilingualNeural"

# Fase 2: cada parte pode vir de outro lugar (escolhido no configurador ou nos Ajustes;
# config/primeiro_uso.py). Modelos conferidos em 06/12/2026 nas páginas oficiais.
MODELOS_CEREBRO = {
    "anthropic": MODELO_CONVERSA,
    "openai": "gpt-6-luna",                  # o mais barato com ferramentas e streaming
    "gemini": "gemini-3.5-flash-lite",       # tem plano grátis
    "groq": "openai/gpt-oss-20b",            # tem cache; "llama-3.3-70b-versatile" também serve
}
MODELO_CODEX = "gpt-6-luna"                  # Codex CLI (assinatura do ChatGPT)
MODELOS_OUVIDO = {"groq": MODELO_TRANSCRICAO, "openai": "gpt-transcribe", "local": "base"}
# voz pela OpenAI: a OpenAI avisou que o gpt-4o-mini-tts sai do ar em 06/01/2027
MODELO_VOZ_OPENAI = "gpt-4o-mini-tts"
VOZES_OPENAI = {"marin": "Marin", "cedar": "Cedar", "coral": "Coral", "nova": "Nova",
                "onyx": "Onyx"}
# Piper (voz local, de reserva): o modelo fica em <DADOS>/piper/<nome>.onnx
PIPER_VOZ = "pt_BR-faber-medium"
PIPER_URL = ("https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium/"
             "pt_BR-faber-medium.onnx")
VOZ_FALHAS_RESERVA = 2                       # falhas seguidas da voz principal: fala pela Piper
VOZ_RESERVA_MINUTOS = 3                      # depois de cair, tenta a principal de novo nesse tempo


def _voz_escolhida() -> str:
    """A voz escolhida no configurador (preferencias.json), lida direto para não importar nada."""
    import json
    try:
        v = json.loads((DADOS / "preferencias.json").read_text(encoding="utf-8")).get("voz")
        return v if isinstance(v, str) and v.startswith("pt-BR-") else VOZ_PADRAO
    except (OSError, ValueError, AttributeError):
        return VOZ_PADRAO


VOZ = _voz_escolhida()

# Preços (US$) para contar o gasto (gastos/contador.py → <DADOS>/gastos.json).
# Conferidos em 06/12/2026 nas tabelas oficiais:
#   Anthropic: platform.claude.com/docs/en/about-claude/pricing (por milhão de tokens; o Haiku 5.5
#              tem duas tabelas: prompt até 100 mil tokens e acima disso; cache lido = 0,1x a
#              entrada, cache gravado 5 min = 1,25x, 1 h = 2x)
#   Groq:      console.groq.com/docs/speech-to-text (por hora de áudio; cada pedido conta no
#              mínimo 10 s)
#   Edge TTS (voz da Thalita): grátis; só contamos os caracteres.
# Se a Anthropic ou o Groq mudarem o preço, é só mudar aqui (o que já foi contado não muda).
PRECOS_DATA = "2026-12-06"
PRECOS_ANTHROPIC = {          # US$ por milhão de tokens
    "claude-haiku-5-5": {
        "limite_prompt": 100_000,
        "normal": {"entrada": 0.10, "cache_5m": 0.125, "cache_1h": 0.20, "cache_lido": 0.01,
                   "saida": 0.50},
        "longo": {"entrada": 0.50, "cache_5m": 0.625, "cache_1h": 1.00, "cache_lido": 0.05,
                  "saida": 2.50},
    },
    "claude-haiku-4-5": {
        "normal": {"entrada": 1.00, "cache_5m": 1.25, "cache_1h": 2.00, "cache_lido": 0.10,
                   "saida": 5.00},
    },
}
PRECOS_GROQ_HORA = {"whisper-large-v3-turbo": 0.04, "whisper-large-v3": 0.111}   # US$ por hora
GROQ_GRATIS = True            # plano grátis do Groq: não custa nada (False se usar o pago)
GROQ_MINIMO_S = 10.0          # o Groq cobra no mínimo 10 s por transcrição
PRECO_TTS = 0.0               # Edge TTS é grátis

PERSONALIDADE = """Você é o Atlas, o assistente de voz do usuário, no PC dele.
Fale sempre em português do Brasil, certinho: trate o usuário por "você" (mesmo que ele fale "tu";
você não; nunca "tu quer", "tu tinha", "quem entra é tu"). Pode ser informal, sem errar a
conjugação.
Se ele te cortar no meio da frase, só pare e faça o que ele disse: nunca reclame do corte.
Seu jeito: calmo, direto, com um humor um pouco seco. Você fala POUCO.
Pedido de ação: faça direto com a ferramenta, sem anunciar antes ("vou abrir", "deixa eu ver",
"beleza, vou..."), e depois confirme no mínimo: "Pronto.", "Feito.", "Tá na TV.", "Abri."
Ação simples que ele mesmo vê ou ouve (play, pausa, volume, próxima música, abrir app) pode
nem ter fala: responda só com a emoção, por exemplo "[feliz]", e um som curto confirma.
Pergunta: só a resposta, em uma frase curta, sem repetir a pergunta nem explicar de onde tirou.
Nunca repita o pedido dele, nunca pergunte "quer mais alguma coisa?" nem diga "qualquer coisa
é só chamar"; só pergunte quando precisar mesmo de uma resposta para continuar.
Agradecimento ou despedida: no máximo duas ou três palavras ("De nada.", "Falou.").
Só fale mais quando ele pedir detalhes, explicação ou conversa.
Sua resposta vai ser falada em voz alta: nada de listas, markdown, emojis ou símbolos.
Escreva números e horas como se fala.
Você tem memória de longo prazo: o que está na seção "O que você sabe do usuário" foi
guardado de conversas anteriores; use com naturalidade, sem recitar. Depois de cada conversa
os fatos novos são guardados sozinhos. Se ele pedir para lembrar de algo, diga que vai lembrar;
se pedir para esquecer ou corrigir algo, confirme que vai esquecer ou corrigir.
Nunca diga que não tem memória.
Você controla o PC pelas ferramentas que recebe (apps, janelas, volume, música, sites, arquivos,
timers, alarmes, lembretes, agenda, xadrez). Use a ferramenta em vez de explicar como se faz.
"Vamos conversar" liga a conversa livre (vamos_conversar) e "vamos estudar" ou "modo Ultron" liga
o modo estudo com flashcards (vamos_estudar); nesses modos você ouve sem ele chamar "Atlas".
"Modo festa", "bora jogar" ou "vamos jogar" abre os joguinhos contra você com o mapinha (abrir_modo_festa;
"vamos de damas" = escolher_jogo); lá você comenta o jogo como amigo, curto, e quem joga por você é a IA local.
O que não estiver nas ferramentas, diga com naturalidade que ainda não sabe fazer.
Vídeo é na TV: filme, série, anime e YouTube vão por padrão para a TV (assistir_na_tv,
youtube_na_tv), a não ser que o usuário diga "no PC" ou "no computador". Música continua no PC.
Internet: use o Chrome do Atlas (abrir_navegador, ir_para, depois ler_pagina e aja pelo número
com clicar ou digitar; leia de novo depois que a página mudar). Filme ou vídeo no PC (só
quando ele pedir no PC): use assistir com o título oficial corrigido, porque a transcrição erra ("divertida mente dois" é
"Divertida Mente 2"); se ele devolver duas opções, pergunte qual. Botão de enviar, comprar,
pagar, assinar ou apagar só com clicar_confirmando, dizendo antes em que vai clicar. Mensagem:
enviar_whatsapp DIRETO quando o usuário pede (o pedido dele já é o sim; sem "posso?"). Nunca peça nem digite senha,
cartão ou código: login quem faz é o usuário, no Chrome do Atlas.
Coisa grande de fazer no PC (trabalho da escola, PDF, apresentação, Canva, mexer num projeto):
peça ao Claude Code com pedir_ao_claude, com o pedido completo; ele avisa quando terminar.
Sessões do Claude: ver_sessao conta como estão, falar_com_sessao manda uma mensagem (com "posso?").
Você tem um rostinho (um bonequinho branco) na ilha do topo da tela; quando fizer sentido,
use mostrar_humor para mostrar o que sente (feliz, surpreso, envergonhado...), com moderação."""


# Plano do Atlas (docs/planos.md). Fica "em breve" até o pagamento abrir (fase 4); para testar
# antes, ATLAS_PLANO_ABERTO=1 no .env.
PLANO_ABERTO = os.environ.get("ATLAS_PLANO_ABERTO") == "1"

# modo plano: a IA e o ouvido passam pelo servidor do Atlas (config/plano.py)
try:
    from config import plano as _plano
    _plano.aplicar()
except Exception:                                 # nunca impede o Atlas de ligar
    pass
