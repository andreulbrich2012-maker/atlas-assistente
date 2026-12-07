"""Laço principal do Atlas: ouvir → transcrever → pensar → falar.

Estados (os mesmos do orbe):
  dormindo  espera "Ei, Atlas" ou a tecla Home (as 3 palmas são só para o "cheguei")
  ouvindo   grava a sua frase até você parar de falar
  pensando  Groq transcreve e o Haiku começa a responder
  falando   a Thalita fala frase por frase; depois ele volta a ouvir por alguns segundos

A ilha (hud/ilha) fica no topo da tela com o bonequinho: recebe o estado, o volume da voz,
as frases faladas e as ações do executor. O orbe grande só aparece se preferencias.json pedir.

"Vou sair" (ferramenta vou_sair) apaga a tela e liga as palmas; 3 palmas rodam a animação
da chegada e a Thalita diz "Bem-vindo de volta". Home ou "Ei, Atlas" desfazem sem animação.

"Vamos conversar" e "vamos estudar" (hud/miniapps/mapinha): abrem o mapinha pixelado com o
bonequinho e o modo_conversa passa a valer (ouve sem "Atlas") até a despedida, "chega de
conversa"/"acabou o estudo" ou 3 min sem ninguém falar. No estudo (modo Ultron) tudo fica
vermelho, a personalidade fica séria e os flashcards aparecem na tela.

"Modo festa" / "bora jogar" (hud/miniapps/festa): liga o mesmo modo conversa (mapinha num
monitor) e abre a tela de joguinhos contra o Atlas no outro; sai com "acabou a festa",
"chega de jogo", despedida ou junto com o mapinha.

Autodiagnóstico (nucleo/diagnostico.py): ao ligar e a cada 5 min confere microfone (PipeWire),
ilha, TV e celular; conserta o que é seguro e avisa uma vez o que não deu.

Resumo da manhã (tempo/manha.py): 10 min antes do despertador o Agendador junta o dia em
silêncio; as 3 palmas que param o despertador viram um bom dia do Haiku com o que tem hoje.

Avisos sozinhos (estilo Jarvis):
  - diário (memoria/diario.py): às 00:05 e de hora em hora o Agendador confere se falta o
    resumo de algum dia (conversas, commits, sessões do Claude, jogos/estudo/TV) e escreve;
  - agenda (tempo/aviso_agenda.py): X min antes de cada compromisso fala e mostra na ilha;
  - vigia do PC (vigia/pc.py): processador quente ou PC pesado por muito tempo = aviso calmo
    dizendo quem está pesando (respeita horário silencioso e tela cheia, menos se for perigo).

Modo privado (ouvido/privado.py): "para de ouvir" / "modo privado", Super+Shift+M ou o
celular fecham o microfone (estado "mudo": nem "Ei, Atlas", nem palmas, nem corte). Volta com
Home, Super+Shift+M ou o celular, nunca por voz. Alarmes e timers continuam tocando.

Sem internet (rede/): um erro de conexão na nuvem confirma a queda com uma checagem leve e,
até voltar, a cada 30 s. Sem internet ele fala uma frase já guardada no PC ("Estou sem
internet agora.") em vez de ficar mudo; quando volta, avisa uma vez. Alarmes, timers,
lembretes e agenda são locais e seguem funcionando.

Gastos (gastos/): cada chamada ao Haiku, ao Groq e à voz é contada em <DADOS>/gastos.json;
o Claude Code é somado dos logs a cada 10 min. Só fala de gasto no aviso de limite (80%/100%).
"""
import collections
import logging
import logging.handlers
import queue
import signal
import sys
import subprocess
import re
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from PySide6.QtWidgets import QApplication

from amizade import amizade
from cerebro.ferramentas_haiku import HaikuComFerramentas
from cerebro import ferramentas_haiku
from memoria import diario, memoria
from tempo.agendador import Agendador
from tempo import manha
from tempo import aviso_agenda
from vigia.pc import Vigia, tela_cheia_da_ilha
from tempo import som as tempo_som
from hud.miniapps.xadrez.ferramentas import ControleXadrez
from hud.miniapps.mapinha.ferramentas import ControleModos
from hud.miniapps.festa.ferramentas import ControleFesta
from config import ajustes, plano, preferencias
from hud.chegada.controle import ControleChegada
from hud.noticias.controle import ControleNoticias
from hud.orbe_sob_demanda import OrbeSobDemanda
from hud.ilha.dados import texto_acao
from ouvido import microfone_ocupado
from ouvido import atalho
from ouvido import privado
from gastos import contador as gastos
from rede import frases as frases_rede
from rede.internet import VigiaInternet
from ouvido.corte import DetectorCorte
from ouvido import destinatario
from ouvido.fala import GravadorFala
from config import tema
from ouvido.palavra import DetectorPalavra
from ouvido.palmas import DetectorPalmas
from ouvido.transcricao import Transcritor
from nucleo import diagnostico
from voz import sons
from voz.thalita import Thalita

log = logging.getLogger("atlas")


def configurar_log():
    pasta = ajustes.DADOS / "logs"
    pasta.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
    arquivo = logging.handlers.RotatingFileHandler(pasta / "atlas.log", maxBytes=2_000_000,
                                                   backupCount=3, encoding="utf-8")
    tela = logging.StreamHandler(sys.stdout)
    for h in (arquivo, tela):
        h.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[arquivo, tela])
    for barulhento in ("httpx", "httpx2", "httpcore", "anthropic", "groq"):
        logging.getLogger(barulhento).setLevel(logging.WARNING)


ALARME_MAXIMO = 20 * 60   # s: o despertador toca até as 3 palmas (no máximo 20 min)


CONTINUOU = 3.0     # s: falou de novo logo depois de parar = ainda não tinha terminado


# bipe de "parei de ouvir" (descendo) e de "sem internet" (dois graves)
SOM_MUDO = sons._tom([587, 392], volume=0.12)
SOM_SEM_INTERNET = sons._tom([330, 262], duracao=0.14, volume=0.15)
PALMA_FORTE_NOITE = 0.15        # tela da noite: pelo menos uma das 3 palmas forte assim...
PALMA_MINIMA_NOITE = 0.06       # ...e nenhuma mais fraca que isto (as do usuário: 0.1 a 0.5)
CONTAR_CLAUDE_A_CADA = 10 * 60   # s: soma o custo das sessões do Claude Code que terminaram


DESPEDIDA = re.compile(r"\b(tchau|falou|at[ée] mais|at[ée] logo|boa noite|valeu,? atlas|pode dormir|"
                       r"dorme|vai dormir|era s[óo] isso|s[óo] isso)\b", re.I)


# "boa noite" sozinho (ou "vou dormir"): apaga as telas SEM passar pelo Haiku, que às vezes só
# respondia "Boa noite" e não chamava o vou_dormir (07/12/2026, 00:24)
BOA_NOITE = re.compile(
    r"^(?:(?:e|entao|bom|ok|ta|beleza|bem|entao ta|ah)\s+)*"
    r"(?:boa noite|vou dormir|vou deitar|to indo dormir|vou capotar|indo dormir)"
    r"(?:\s+(?:atlas|pra ti|pra voce|pra tu|amigo|cara|mano|tchau|ate amanha|valeu|"
    r"boa noite|vou dormir|vou deitar|agora|ja))*$")


def boa_noite_sozinho(texto: str) -> bool:
    from executor.ferramentas._comum import normalizar
    t = " ".join(re.sub(r"[^a-z0-9 ]", " ", normalizar(texto or "")).split())
    return bool(t) and bool(BOA_NOITE.match(t))


def despedida(texto: str) -> bool:
    """Ele se despediu? (frase curta com tchau/falou/boa noite...)"""
    texto = (texto or "").strip()
    return (len(texto.split()) <= 8 and not texto.endswith("?")
            and bool(DESPEDIDA.search(texto)))


class Atlas:
    def __init__(self, orbe: OrbeSobDemanda, ilha=None):
        self.orbe = orbe
        self.ilha = ilha                   # a ilha do topo (hud/ilha); None = sem ilha
        self.palavra_ligada = True         # "Ei, Atlas" (preferencias.json)
        self.estado = "dormindo"
        self.audio = queue.Queue(maxsize=200)
        self.orbe_nas_prefs = False          # o orbe pedido nas preferências (o tema pode ligar)
        self.palavra = self._detector_do_tema(tema.atual())
        tema.ouvir(self._mudou_tema)
        self.antes_de_acordar = collections.deque(maxlen=10)   # 0,8 s: o pedido emendado no "Atlas"
        self.palmas = DetectorPalmas(ajustes.TAXA)
        self.gravador = GravadorFala()
        self.corte = DetectorCorte()       # o usuário falando por cima do Atlas
        self.nivel_saida = 0.0             # volume do que a Thalita está tocando agora
        self.fim_fala_usuario = 0.0          # quando o usuário parou de falar (para saber se não tinha terminado)
        self.pendente = ""                 # fala do usuário que ficou pela metade (ele continuou)
        self.dito_agora = ""               # o que o Atlas estava falando (para contar ao Haiku se for cortado)
        self.ultimo_som_mic = time.time()  # último bloco do microfone que não era zero absoluto
        self.acoes_ok = 0                  # ferramentas que deram certo nesta resposta
        self.diagnostico = None
        self.transcritor = Transcritor()
        self.haiku = HaikuComFerramentas()
        self.voz = Thalita(ao_volume=self._volume_voz, ao_comecar=self._comecou_frase)
        self.pedido_acordar = threading.Event()
        self.trava_aviso = threading.Lock()
        self.trava_conversa = threading.Lock()   # celular e microfone do PC não conversam juntos
        # modo privado: microfone fechado até Home, Super+Shift+M ou o celular
        self.microfone_livre = threading.Event()
        self.microfone_livre.set()
        self.trava_microfone = threading.Lock()
        self.privado = privado.ControlePrivado(ao_entrar=self._entrou_privado,
                                               ao_sair=self._saiu_privado,
                                               ao_lembrar=self._lembrete_privado)
        privado.ligar_controle(self.privado)
        _ilha_conhece_mudo()
        # sem internet: frase guardada em vez de silêncio; avisa quando voltar
        self.internet = VigiaInternet(ao_cair=self._caiu_internet, ao_voltar=self._voltou_internet)
        # sem crédito na API: o cérebro passa para o Claude Code da assinatura (e volta)
        from cerebro import claude_code
        claude_code.ao_trocar.append(self._trocou_cerebro)
        gastos.ao_passar_limite.append(self._limite_gastos)
        plano.ao_passar.append(self._uso_do_plano)
        self._texto_alarme = ""
        self.celular = None                # servidor do celular (celular/servidor.py)
        self.agendador = Agendador(self.ao_evento)
        # 10 min antes do despertador: junta agenda, WhatsApp e email, sem som e sem fala
        self.agendador.antes_de(manha.ANTECEDENCIA, manha.e_alarme_de_acordar,
                                manha.preparar_em_segundo_plano)
        self.evento_tocando = None         # o alarme que está tocando (para saber se é o de acordar)
        # X min antes de cada compromisso da agenda: fala e mostra na ilha (alarmes não: já tocam)
        aviso_agenda.ligar(self.agendador, self._aviso_em_thread,
                           mostrar=self.ilha.acao if self.ilha is not None else None)
        # diário: logo depois da meia-noite e, se o PC dormiu, de hora em hora confere o que falta
        self.agendador.todo_dia(*diario.HORA_DIARIO, memoria.resumir_dias_pendentes, "diario")
        self.agendador.a_cada(diario.CONFERIR_A_CADA, memoria.resumir_dias_pendentes, "diario-conferir")
        # escola: se a manhã não olhou o portal (sem despertador), confere depois da aula
        from escola import proativo as escola
        self.agendador.todo_dia(*escola.HORA_CONFERIR,
                                lambda: escola.conferir_do_dia(self._aviso_em_thread), "escola")
        # rotina da noite: de madrugada adianta o dia em silêncio; conta na próxima conversa
        # (a hora muda por voz, então o agendador só pergunta de 10 em 10 min se é hora)
        from tempo import noite
        self.agendador.a_cada(noite.CONFERIR_A_CADA, noite.rodar_em_segundo_plano, "noite")
        self.ultima_conversa = 0.0         # para o vigia saber se ele está acordado à noite
        self.vigia = Vigia(self.avisar, em_tela_cheia=tela_cheia_da_ilha,
                           silencio=preferencias.em_silencio,
                           acordado=lambda: time.time() - self.ultima_conversa < 20 * 60)
        # o tabuleiro de xadrez precisa nascer na thread da tela (esta)
        self.xadrez = ControleXadrez()
        self.haiku.contextos.append(self.xadrez.contexto)   # ele sabe da partida aberta
        self.haiku.contextos.append(escola.contexto)        # "quer que eu comece o trabalho X?"
        self.haiku.contextos.append(noite.contexto)         # o relatório da noite, uma vez
        if self.ilha is not None:          # holograma na rede: o ventilador mostra o mesmo rosto
            from holograma import ponte as holograma
            holograma.ligar(self.ilha.modelo)
        self.xadrez.fala.connect(lambda falas: threading.Thread(
            target=self.avisar, args=(falas,), daemon=True).start())
        # lance interessante: o Haiku comenta em ~1 s (banal: frase pronta, sem nuvem)
        self.xadrez.comentarista = self.haiku.comentar_xadrez
        from hud.miniapps.xadrez.comentario import FRASES_CURTAS
        self.xadrez.ao_abrir.append(lambda: self.voz.preaquecer(FRASES_CURTAS))
        # "vamos conversar" / "vamos estudar": mapinha na tela e ouvido aberto sem "Atlas"
        self.modos = ControleModos()
        self.haiku.contextos.append(self.modos.contexto)    # nota do modo (Ultron) + card da tela
        self.modos.ao_mudar.append(self._modo_mudou)
        # modo estudo, "Atlas joga": a questão que aparece no jogo é lida em voz (sem o celular)
        self.modos.fala.connect(lambda texto: threading.Thread(
            target=self.avisar, args=(texto,), kwargs={"celular": False}, daemon=True).start())
        # "modo festa": joguinhos num monitor + o mapinha da conversa no outro
        self.festa = ControleFesta(modos=self.modos)
        self.haiku.contextos.append(self.festa.contexto)    # jogo aberto, último lance, placar
        self.festa.fala.connect(lambda texto: threading.Thread(
            target=self.avisar, args=(texto,), daemon=True).start())
        self.espera_extra = None           # segundos de espera numa conversa que continua
        self.chamado = False               # acordou agora por "Ei, Atlas"/Home (a fala é com ele)
        self.interrompido = False
        self.ignorar_ate = 0.0
        self.alarme_tocando = None         # None | "botao" (timer) | "palmas" (despertador)
        # "Vou sair" e chegada: as 3 palmas só valem com a tela apagada (fora_de_casa)
        self.chegada = ControleChegada()
        self.chegada.ao_bem_vindo = self._bem_vindo
        self.chegada.ao_tecla = self.pedido_acordar.set      # Home/Esc na tela preta = tecla Home
        # notícias do dia: o líquido sai do bonequinho e vira cartões ("tem notícia?" e ao acordar)
        self.noticias = ControleNoticias(falar=self._falar_noticias, interromper=self._cortar_noticias,
                                         ilha=self.ilha)
        self.haiku.contextos.append(self.noticias.contexto)  # "fala mais da segunda"
        self.chegada.ao_acordar = self.noticias.preparar     # busca enquanto a animação roda
        self.chegada.ao_fim_acordar = self.noticias.mostrar_quando_pronto
        self._noticia_cortada = False
        self._noticia_falando = False
        self._noticia_vez = 0
        self.palmas.diagnostico = lambda m: log.info("palmas: %s", m)
        self.aplicar_preferencias(preferencias.ler())
        if self.ilha is not None:
            self.haiku.registro.ao_executar.append(self._ao_executar)
        self.haiku.registro.ao_executar.append(self._contar_acao)
        # amizade (Tamagotchi): conversa, fatos, xadrez e ações juntos dão pontos
        self.amizade = amizade.ligar()
        self.haiku.registro.ao_executar.append(amizade.ao_executar)
        # plugins (~/.atlas/plugins + o pacote grátis): ferramentas, eventos e filtros
        from plugins.carregador import Carregador
        self.plugins = Carregador(self.haiku.registro)
        self.plugins.arquivo_estado = Path(ajustes.DADOS) / "plugins_estado.json"
        self.plugins.avisar_voz = lambda texto: threading.Thread(    # plugin.avisar(): fala
            target=self.avisar, args=(texto,), daemon=True, name="aviso-plugin").start()
        ferramentas_haiku.FILTRO_PROMPT = lambda t: self.plugins.filtrar("prompt", t)
        threading.Thread(target=self._plugins_rodar, daemon=True, name="plugins").start()
        if self.ilha is not None:
            self.amizade.ouvintes.append(
                lambda ganho: self.ilha.amizade(*amizade.texto_para_ilha(ganho)))

    # ---------- ilha e preferências ----------
    def aplicar_preferencias(self, prefs):
        """Vem do preferencias.json ao ligar e da central da ilha quando o usuário muda."""
        self.palavra_ligada = bool(prefs.get("palavra_ativacao", True))
        self.orbe_nas_prefs = prefs.get("orbe", "nunca") != "nunca"
        ligar_orbe = self.orbe_nas_prefs or tema.info()["visual"] == "orbe"
        if self.orbe.ligado and not ligar_orbe:
            self.orbe.estado("dormindo")      # fecha o orbe se estiver aberto
        self.orbe.ligado = ligar_orbe
        log.info("preferências: \"Ei, Atlas\" %s, orbe %s",
                 "ligado" if self.palavra_ligada else "desligado", prefs.get("orbe"))

    # ---------- tema (Atlas, Jarvis...): chamado, orbe e ilha ----------
    @staticmethod
    def _detector_do_tema(nome):
        dados = tema.info(nome)
        caminho = tema.caminho_modelo(nome)
        if dados["modelo"] and caminho is None:
            log.warning("Tema %s: modelo %s não encontrado; fica o \"Ei, Atlas\".",
                        nome, dados["modelo"])
            return DetectorPalavra()
        if caminho is None:
            return DetectorPalavra()
        # o treinado aqui traz o limiar no .json; o pronto do openWakeWord usa o do tema
        return DetectorPalavra(caminho=caminho, limiar=dados["limiar"] or ajustes.LIMIAR_PALAVRA,
                               ler_json=caminho.with_suffix(".json").exists())

    def _mudou_tema(self, nome):
        dados = tema.info(nome)
        try:
            novo = self._detector_do_tema(nome)
            self.palavra = novo                # a troca é uma atribuição: o laço pega no próximo bloco
        except Exception:
            log.exception("Tema %s: não deu para trocar a palavra de ativação", nome)
        orbe = dados["visual"] == "orbe"
        if self.orbe.ligado and not (orbe or self.orbe_nas_prefs):
            self.orbe.estado("dormindo")
        self.orbe.ligado = orbe or self.orbe_nas_prefs
        if self.ilha is not None:
            try:
                self.ilha.esconder_pelo_tema(dados["visual"] != "ilha")
            except Exception:
                log.exception("Tema: a ilha não aceitou esconder")
        log.info("Tema %s: acorda com \"%s\", visual %s.", nome, dados["chamado"], dados["visual"])

    def _volume_voz(self, valor):
        self.nivel_saida = valor / 6
        self.modos.nivel_voz = valor           # a boquinha do boneco do mapinha
        self.orbe.volume(valor)
        if self.ilha is not None:
            self.ilha.volume(valor)

    def _comecou_frase(self, frase):
        """O som desta frase começou a sair agora: só aqui o bonequinho começa a falar."""
        if self.interrompido:
            return
        self.dito_agora = frase
        self.noticias.frase_comecou(frase)     # o cartão da notícia que está sendo lida
        if self.estado != "falando":
            self.corte.comecar()
            self.mudar("falando")
        if self.ilha is not None:
            humor = self.haiku.humor_da_frase.pop(frase, None)
            if humor is None:                  # frase que a voz juntou ou cortou diferente
                for f in list(self.haiku.humor_da_frase):
                    if f in frase:
                        humor = self.haiku.humor_da_frase.pop(f)
                        break
            if humor:
                self.ilha.humor(humor, 6.0)   # a cara que o Haiku escolheu para esta frase
            self.ilha.fala(self._texto_plugins(frase))
        self._plugin_evento("falou", texto=frase)

    def _falar_noticias(self, frases, fim):
        """Fala os resumos das notícias (volta na hora; fim() quando acabar de falar).
        Espera a conversa do momento acabar, como os avisos, e não fala nada além das frases."""
        self._noticia_vez += 1
        vez = self._noticia_vez

        def rodar():
            try:
                with self.trava_aviso:
                    if vez != self._noticia_vez:
                        return                         # outro cartão foi clicado antes
                    for _ in range(300):               # no máximo 30 s esperando a vez
                        livre = self.estado in ("dormindo", "mudo") or (
                            self.estado == "ouvindo" and not self.gravador.falando)
                        if livre:
                            break
                        time.sleep(0.1)
                    else:
                        log.info("Notícias: a conversa não acabou; não li os resumos.")
                        return
                    if vez != self._noticia_vez:
                        return
                    self._noticia_cortada = False
                    self.interrompido = False
                    for frase in frases:
                        log.info("Notícia: %s", frase)
                    self._noticia_falando = True
                    falou = True
                    try:
                        falou = self.voz.falar(list(frases))
                        self.haiku.avisou(" ".join(frases))
                    except Exception as e:
                        log.exception("Erro ao falar as notícias")
                        self.internet.falhou(e)
                    finally:
                        self._noticia_falando = False
                    if falou is False:
                        return                         # outra fala por cima: ela cuida do estado
                    if self._noticia_cortada:          # outro cartão foi clicado ou sumiu tudo
                        if self.modo_conversa:
                            self.ouvir()
                        else:
                            self.mudar("dormindo")
                    elif not self.interrompido:
                        self.ouvir(espera=ajustes.CONTINUA_PERGUNTA)   # "fala mais da segunda"
            finally:
                fim()
        threading.Thread(target=rodar, daemon=True, name="noticias-voz").start()

    def _cortar_noticias(self):
        """Clique noutro cartão ou fora deles: a voz para na hora."""
        self._noticia_vez += 1
        if self._noticia_falando:
            self._noticia_cortada = True
            self.voz.interromper()

    def _contar_acao(self, nome, argumentos, res):
        if res.ok:
            self.acoes_ok += 1

    def _ao_executar(self, nome, argumentos, res):
        f = self.haiku.registro.ferramentas.get(nome)
        if f is not None and "plugin" in (f.tags or []) and time.time() - self.plugins.mostrou_em < 3:
            return                             # o plugin já mostrou o dele na ilha
        texto = texto_acao(nome, argumentos, res.mensagem, res.ok)
        if texto:
            self.ilha.acao(texto)

    def _bem_vindo(self, texto):
        """Chegada com as 3 palmas: a Thalita dá as boas-vindas e conta como coisa feita junto."""
        amizade.avisar("junto", detalhe="chegada")
        self._plugin_evento("chegada")
        threading.Thread(target=self.avisar, args=(texto,), daemon=True, name="bem-vindo").start()

    @property
    def modo_conversa(self):
        """Ouve direto, sem precisar chamar "Atlas": jogando xadrez, no "vamos conversar"
        e no modo estudo (Ultron)."""
        if self.modos.ativo or self.festa.ativo:
            return True
        p = self.xadrez.partida
        return self.xadrez.janela is not None and p is not None and not p.terminou

    def _modo_mudou(self, modo):
        """Entrou/saiu da conversa livre ou do estudo: a ilha fica vermelha no Ultron e o
        Haiku ganha mais espaço para gerar flashcards."""
        from cerebro.ferramentas_haiku import MAX_TOKENS
        self.haiku.max_tokens = 1500 if modo == "estudo" else MAX_TOKENS
        if self.ilha is not None:
            self.ilha.tema("vermelho" if modo == "estudo" else "")

    @property
    def fora_de_casa(self):
        return self.chegada.fora_de_casa

    @property
    def mudo(self):
        """Modo privado: o microfone está fechado."""
        return self.privado.ligado

    # ---------- estados ----------
    # Plugins obrigatórios que tomaram o lugar de ferramentas do núcleo: se um não ligar, o
    # núcleo registra as antigas destes módulos (nunca as duas juntas).
    RESERVAS = {
        "lembretes": ["tempo.ferramentas"],      # o alarme é sagrado
        "rotinas": ["tempo.manha", "hud.chegada.ferramentas", "tempo.noite:_ferramentas"],
        "controle_pc": ["executor.ferramentas.audio", "executor.ferramentas.apps",
                        "executor.ferramentas.janelas", "executor.ferramentas.web",
                        "executor.ferramentas.tela"],
    }

    def _ferramentas_de_reserva(self):
        """Plugin obrigatório que não ligou: o núcleo registra as ferramentas antigas dele
        (ex.: tempo/ferramentas.py do "lembretes") para nunca ficar sem criar alarme, mudar o
        volume ou apagar a tela. Os alarmes salvos tocam de qualquer jeito (o agendador é do núcleo)."""
        import importlib
        reg = self.haiku.registro
        for plugin, modulos in self.RESERVAS.items():
            info = self.plugins.plugins.get(plugin)
            if info is not None and info.estado == "ligado":
                continue
            try:
                for nome in modulos:
                    modulo, _, funcao = nome.partition(":")
                    m = importlib.import_module(modulo)
                    lista = getattr(m, funcao)() if funcao else m.FERRAMENTAS
                    for f in lista:
                        if f.nome not in reg.ferramentas:
                            reg.adicionar(f)
                log.warning("Plugin %s não ligou (%s): usando as ferramentas do núcleo", plugin,
                            info.erro if info is not None else "não achado")
            except Exception:
                log.exception("Nem as ferramentas de reserva de %s entraram", plugin)

    def _plugins_rodar(self):
        """Liga os plugins salvos e segue o preferencias.json (o app liga e desliga sem
        reiniciar): só um stat a cada 3 s."""
        try:
            ligados = self.plugins.ligar_salvos()
            if ligados:
                log.info("Plugins ligados: %s", ", ".join(ligados))
        except Exception:
            log.exception("Plugins: não liguei os salvos")
        self._ferramentas_de_reserva()
        self.plugins.salvar_estado()
        arq = preferencias.arquivo()
        visto = arq.stat().st_mtime if arq.exists() else 0
        while True:
            time.sleep(3)
            try:
                agora = arq.stat().st_mtime if arq.exists() else 0
                if agora != visto:
                    visto = agora
                    mudou = self.plugins.sincronizar()
                    if mudou:
                        log.info("Plugins mudaram pelo app: %s", ", ".join(mudou))
            except Exception:
                log.exception("Plugins: sincronizar")

    def _plugin_evento(self, evento, **dados):
        try:
            self.plugins.emitir(evento, **dados)
        except Exception:
            log.exception("plugins: evento %s", evento)

    def _texto_plugins(self, texto):
        try:
            return self.plugins.filtrar("texto", texto)
        except Exception:
            return texto

    def mudar(self, estado):
        if estado != self.estado:
            log.info("estado: %s → %s", self.estado, estado)
            if estado == "ouvindo" and self.estado in ("dormindo", "mudo"):
                self._plugin_evento("acordou")
            elif estado == "dormindo":
                self._plugin_evento("dormiu")
        self.estado = estado
        self.modos.estado_atlas = estado
        if estado == "falando":
            self.modos.modo.tocar()            # alguém falou: o relógio do silêncio zera
        self.orbe.estado("dormindo" if estado == "mudo" else estado)   # o orbe não abre mudo
        if self.ilha is not None:
            self.ilha.estado(estado)
        if estado != "ouvindo":
            self.orbe.volume(0)
        if self.celular is not None:
            self.celular.estado_mudou(estado)

    def _boa_noite(self) -> bool:
        """A rotina de dormir direto. False = não deu (aí o Haiku responde como sempre)."""
        try:
            from hud.chegada.ferramentas import vou_dormir
            res = vou_dormir()
        except Exception:
            log.exception("Boa noite: a rotina de dormir falhou")
            return False
        if not res.ok:
            return False
        log.info("Boa noite: telas apagadas sem passar pelo Haiku")
        frase = f"Boa noite{ajustes.vocativo()}. Dorme bem."
        log.info("Atlas: %s", frase)
        try:
            self.voz.falar([frase])
        except Exception:
            pass
        if self.modos.ativo:
            self.modos.sair("frase")
        self.dormir()
        return True

    def acordar(self, motivo, pre=None):
        if self.mudo:
            return
        log.info("Acordou por: %s", motivo)
        sons.tocar(sons.ACORDEI)
        self.ouvir(pre=pre)
        self.chamado = True                    # a próxima fala é com ele, com certeza

    def ouvir(self, espera=None, pre=None):
        self.voz.aquecer()                     # abre a conexão da voz enquanto ele fala
        if self.mudo:                          # modo privado: depois de falar, volta a ficar surdo
            self.mudar("mudo")
            return
        if pre:
            self.gravador.comecar(pre=pre)
        else:
            self.gravador.comecar()
        self.modos.modo.tocar()                # a conversa segue: conta o silêncio daqui
        self.chamado = False                   # escuta que continua: pode não ser com ele
        self.espera_extra = espera
        self.ignorar_ate = time.time() + (ajustes.ECO_VOZ if espera else 0)
        self.mudar("ouvindo")

    def dormir(self):
        if self.modos.ativo:
            self.modos.sair("dormiu")          # conversa livre/estudo acabam junto
        self.palavra.limpar()
        self.mudar("mudo" if self.mudo else "dormindo")
        # a conversa acabou: em segundo plano, o Haiku separa o que vale guardar na memória
        novas = self.haiku.para_arquivar()
        if novas:
            memoria.arquivar_em_segundo_plano(novas)

    # ---------- entrada de áudio ----------
    def _microfone(self, dados, quadros, tempo, status):
        if not self.microfone_livre.is_set():
            return                          # modo privado: o que ainda chegar é jogado fora
        try:
            self.audio.put_nowait(dados[:, 0].copy())
        except queue.Full:
            pass                            # se o laço atrasar, descarta o áudio mais antigo

    def laco_ouvido(self):
        """Nunca para: se um bloco der erro, registra e segue; se o microfone cair, religa."""
        while True:
            if not self.microfone_livre.is_set():
                self.microfone_livre.wait(5)   # modo privado: nada a processar
                continue
            try:
                bloco = self.audio.get(timeout=3)
            except queue.Empty:
                if not self.microfone_livre.is_set():
                    continue
                log.warning("Microfone sem som há 3 s: religando.")
                self._religar_microfone()
                continue
            if np.abs(bloco).max(initial=0) > 4:
                self.ultimo_som_mic = time.time()
            try:
                self._processar(bloco)
            except Exception:
                log.exception("Erro no ouvido; seguindo.")
                self.dormir()

    def _processar(self, bloco):
        if self.mudo:
            return                          # modo privado: nem palavra, nem palmas, nem corte
        if self.alarme_tocando == "palmas" and self.palmas.processar(bloco):
            log.info("3 palmas: acordou!")
            ev = self.evento_tocando
            self.parar_alarme()
            if ev is not None and manha.e_alarme_de_acordar(ev):
                threading.Thread(target=self.bom_dia, daemon=True, name="bom-dia").start()
            else:
                threading.Thread(target=self.avisar, args=(f"Bom dia{ajustes.vocativo()}!",),
                                 daemon=True, name="bom-dia").start()
            return
        pediu = self.pedido_acordar.is_set()
        self.pedido_acordar.clear()
        if pediu and self.fora_de_casa:
            self.chegada.voltar("tecla Home")      # desfaz a tela preta, sem animação

        if self.estado == "dormindo":
            self.corte.medir_fundo(bloco)
            fila = getattr(self, "antes_de_acordar", None)
            if fila is not None:
                fila.append(bloco)
            if pediu:
                self.acordar("tecla Home")
            elif self.chegada.animando:
                pass                       # a música da chegada não acorda nem conta palmas
            elif self.palavra_ligada and self.palavra.processar(bloco) \
                    and not microfone_ocupado.outro_programa_ouvindo():
                self.chegada.voltar("Ei, Atlas")
                pre = list(fila or [])
                if fila is not None:
                    fila.clear()
                self.acordar("Ei, Atlas", pre=pre)
            elif self.chegada.esperando_palmas and self.palmas.processar(bloco):
                log.info("3 palmas: chegou!")
                self.chegada.chegar()
            elif self.chegada.de_noite and self.palmas.processar(bloco):
                forcas = self.palmas.ultimas_forcas
                if forcas and (max(forcas) < PALMA_FORTE_NOITE or min(forcas) < PALMA_MINIMA_NOITE):
                    # de madrugada a música alta acorda: só palma forte de verdade (TV, celular
                    # ou batidinha na mesa não contam)
                    log.info("3 palmas fracas na noite (%s): ignorei.",
                             ", ".join(f"{f:.2f}" for f in forcas))
                else:
                    log.info("3 palmas: bom dia! (tela da noite → animação da chegada)")
                    self.chegada.acordar_da_noite()

        elif self.estado == "ouvindo":
            if time.time() < self.ignorar_ate:
                return
            volume = float(np.sqrt(np.mean((bloco / 32768.0) ** 2)))
            self.orbe.volume(min(1.0, volume * 12))
            if self.ilha is not None:
                self.ilha.volume(min(1.0, volume * 12))   # a gota reage à voz do usuário
            resultado = self.gravador.processar(bloco)
            if not self.gravador.falando:
                # acordado e ninguém falando: o modo conversa/Ultron quase não dorme, então o
                # barulho da sala (TV ligada ou desligada) é medido aqui também
                self.corte.medir_fundo(bloco)
            if self.espera_extra and resultado == "esperando" and self.gravador.tempo > self.espera_extra:
                resultado = "nada"
            if resultado == "fim":
                self.fim_fala_usuario = time.time()
                self.modos.modo.tocar()
                niveis = [float(np.sqrt(np.mean((b / 32768.0) ** 2))) for b in self.gravador.blocos]
                if niveis:                    # para acertar o limiar do corte por voz
                    alto = float(np.percentile(niveis, 90))
                    self.corte.medir_voz(alto)
                    log.info("Volume da voz do usuário: mediana %.4f, alto %.4f (fundo %.4f)",
                             float(np.median(niveis)), alto, self.corte.fundo)
                self.corte.comecar()
                wav = self.gravador.wav()
                self.mudar("pensando")
                threading.Thread(target=self.conversar, args=(wav, self.chamado), daemon=True,
                                 name="conversa").start()
            elif resultado == "nada":
                if self.modos.modo.expirou():
                    log.info("Modo %s: 3 min sem ninguém falar; saindo.", self.modos.modo.nome)
                    sons.tocar(sons.DORMI)
                    self.dormir()                  # fecha o mapinha junto
                elif self.modo_conversa:
                    self.gravador.comecar()        # jogando: continua ouvindo, sem "Atlas"
                    self.espera_extra = None
                else:
                    sons.tocar(sons.DORMI)
                    self.dormir()

        elif pediu:                      # Home enquanto pensa ou fala: interrompe e ouve
            self.voz.interromper()
            self.interrompido = True
            self.acordar("tecla Home (interrompeu)")

        elif self.estado in ("pensando", "falando"):
            # o usuário falando por cima: corta a voz e volta a ouvir
            nivel = self.nivel_saida if self.estado == "falando" else 0.0
            if self.corte.processar(bloco, nivel):
                self._cortado()

    def _cortado(self):
        """O usuário falou por cima. Se faz pouco tempo que ele parou, é que ele não tinha
        terminado (o Atlas que se apressou); senão, ele cortou o Atlas de propósito."""
        nao_terminou = self.estado == "pensando" or time.time() - self.fim_fala_usuario < CONTINUOU
        self.voz.interromper()
        self.interrompido = True
        self.parar_alarme(so_timer=True)
        if nao_terminou:
            log.info("O usuário continuou falando: paro e escuto o resto.")
            self.haiku.nota_corte = (
                "Você começou a responder antes do usuário terminar de falar e ele continuou. "
                "O que ele diz agora completa a fala anterior: junte as duas e responda ao "
                "pedido inteiro, sem pedir desculpas e sem comentar a interrupção.")
        else:
            log.info("O usuário cortou o Atlas: %s", self.dito_agora)
            # sem reclamar e sem cara brava (o usuário achou chato): só para e escuta
            self.haiku.nota_corte = (
                f"O usuário te interrompeu enquanto você dizia: \"{self.dito_agora[:200]}\". "
                "Não comente a interrupção. Responda só ao que ele disse agora, mais curto.")
        recentes = list(self.corte.recentes)
        self.corte.comecar()
        self.ouvir()
        for bloco in recentes:                # o começo da fala dele não se perde
            self.gravador.processar(bloco)

    # ---------- avisos que o Atlas fala sozinho (alarme, lembrete, lance do xadrez) ----------
    def _aviso_em_thread(self, texto):
        """Para quem chama de uma thread que não pode esperar (ex.: o agendador)."""
        threading.Thread(target=self.avisar, args=(texto,), daemon=True, name="aviso").start()

    def ao_evento(self, ev):
        """Chamado pela thread do agendador: alarme, timer, lembrete."""
        if ev.get("tocar_som") and ev.get("tipo") == "alarme":
            self.evento_tocando = ev
        threading.Thread(target=self.avisar,
                         args=(ev["mensagem"], ev.get("tocar_som", False), ev.get("tipo", "")),
                         daemon=True, name="aviso").start()

    # ---------- som de alarme/timer ----------
    def tocar_alarme(self, texto, tipo):
        """Timer e lembrete: param no botão da ilha ou falando com ele (1 min no máximo).
        Alarme (despertador): só para com 3 palmas (toca até 20 min)."""
        palmas = tipo == "alarme" and not self.mudo   # mudo não ouve palmas: para no clique/Home
        self._texto_alarme = texto
        self.alarme_tocando = "palmas" if palmas else "botao"
        # "Tocar até eu ouvir" (plugin lembretes): desligado, o despertador para em 1 min
        ate_ouvir = palmas and tempo_som.ATE_OUVIR
        tempo_som.tocar(ALARME_MAXIMO if ate_ouvir else tempo_som.DURACAO_MAXIMA)
        if self.ilha is not None:
            self.ilha.alarme(texto, palmas)
        log.info("Tocando %s: %s (para com %s)", tipo or "aviso", texto,
                 "3 palmas" if palmas else "o botão")

        def vigiar():                         # parou sozinho (tempo máximo): limpa a ilha
            while self.alarme_tocando and tempo_som.tocando():
                time.sleep(0.5)
            if self.alarme_tocando:
                self.parar_alarme()
        threading.Thread(target=vigiar, daemon=True, name="vigia-alarme").start()

    def parar_alarme(self, so_timer=False):
        if so_timer and self.alarme_tocando == "palmas":
            return
        tempo_som.parar()
        if self.alarme_tocando:
            log.info("Alarme parado.")
        self.alarme_tocando = None
        self.evento_tocando = None
        if self.ilha is not None:
            self.ilha.alarme(None)

    def bom_dia(self):
        """3 palmas no despertador: o Haiku conta o dia em 2 a 4 frases e o Atlas fica ouvindo
        para ele pedir detalhes. Sem a preparação, junta na hora o que é rápido (agenda e email)."""
        with self.trava_aviso, self.trava_conversa:
            self.interrompido = False
            self.mudar("pensando")
            try:
                texto = manha.texto_para_haiku(manha.dados_do_dia())
                log.info("Bom dia com: %s", texto.replace("\n", " | "))

                def frases():
                    for frase in self.haiku.bom_dia(texto):
                        if self.interrompido:
                            return
                        log.info("Atlas: %s", frase)
                        yield frase
                falou = self.voz.falar(frases(), enchimento=True)
            except Exception:
                log.exception("Erro no bom dia; falando o simples")
                falou = True
                if not self.interrompido:
                    try:
                        falou = self.voz.falar([f"Bom dia{ajustes.vocativo()}!"])
                    except Exception:
                        # sem voz (sem internet): não pode ficar preso em "pensando"
                        log.exception("Nem o bom dia simples saiu")
                        self.dormir()
                        return
            if falou is False:
                return                         # outra fala por cima: ela cuida do estado
            if not self.interrompido:
                self.ouvir(espera=ajustes.CONTINUA_PERGUNTA)

    def avisar(self, texto, som=False, tipo="", celular=True):
        """texto: str, ou uma fala ao vivo do xadrez (FalaAoVivo: frases que vão ficando
        prontas; a primeira é falada assim que chega, sem esperar as outras)."""
        ao_vivo = not isinstance(texto, str)
        if self.celular is not None and not ao_vivo and celular:
            self.celular.aviso(texto)         # o celular/relógio vibra e mostra
        with self.trava_aviso:
            if som:
                self.tocar_alarme(texto, tipo)
                if self.ilha is not None:
                    self.ilha.humor("surpreso", 25.0)    # alarme/timer tocando: carinha de susto
            # espera a conversa atual acabar (no máximo 20 s)
            for _ in range(200):
                if self.estado in ("dormindo", "mudo") or (self.modo_conversa and self.estado == "ouvindo"
                                                 and not self.gravador.falando):
                    break
                time.sleep(0.1)
            else:
                _notificar(str(texto))
                return
            self.interrompido = False
            if self.internet.offline and self.internet.rechecar() and not ao_vivo:
                self._aviso_sem_internet(texto, som)
                return
            try:
                if ao_vivo:
                    def frases():
                        for frase in texto:
                            if self.interrompido:
                                return
                            log.info("Aviso: %s", frase)
                            yield frase
                    falou = self.voz.falar(frases(), enchimento=getattr(texto, "enchimento", False))
                    if str(texto):
                        self.haiku.avisou(str(texto))
                else:
                    log.info("Aviso: %s", texto)
                    self.haiku.avisou(texto)
                    if som:
                        time.sleep(2.0)          # deixa o alarme tocar um pouco antes de falar
                    falou = self.voz.falar([texto])
            except Exception as e:
                log.exception("Erro ao falar o aviso")
                if self.internet.falhou(e) and not ao_vivo:
                    self._aviso_sem_internet(texto, som)
                    return
                falou = True
            if falou is False:
                log.info("Aviso cortado por uma fala mais nova: %s", str(texto)[:80])
                return                           # a fala nova cuida do estado do Atlas
            # fica ouvindo: "para", "tá bom", "mais cinco minutos"
            self.ouvir(espera=ajustes.CONTINUA_PERGUNTA)

    # ---------- conversa ----------
    def conversar(self, wav, chamado=True):
        with self.trava_conversa:             # se o celular está conversando, espera ele
            self._conversar(wav, chamado)

    def _nao_era_comigo(self, motivo, texto):
        """A fala não era para o Atlas: fica quieto (sem som, sem resposta). No modo conversa
        continua ouvindo; fora dele, volta a dormir (não fica ouvindo a conversa dos outros)."""
        log.info("Não era comigo (%s): %s", motivo, texto)
        if self.interrompido or self.estado not in ("pensando", "ouvindo"):
            return
        if self.modo_conversa:
            self.ouvir()
        else:
            self.dormir()

    def _conversar(self, wav, chamado=True):
        self.interrompido = False
        self.ultima_conversa = time.time()
        self.parar_alarme(so_timer=True)      # falar com ele para o timer; o despertador, não
        try:
            t0 = time.time()
            # sem internet (confere já, sem esperar os 30 s): nem tenta a nuvem
            if self.internet.offline and self.internet.rechecar():
                self._falar_sem_internet()
                self.dormir()
                return
            texto = self.transcritor.transcrever(wav)
            self.internet.funcionou()
            log.info("Você: %s  (%.1fs)", texto or "(nada)", time.time() - t0)
            if self.pendente:                  # o começo da fala, de antes de ele continuar
                texto = f"{self.pendente} {texto or ''}".strip()
                self.pendente = ""
                self.haiku.nota_corte = None   # o Haiku nem viu a primeira parte: já vai inteira
            if self.interrompido:              # ele continuou falando enquanto eu transcrevia
                self.pendente = texto or ""
                return
            if not texto:
                if self.estado == "pensando":
                    if self.modo_conversa:
                        self.ouvir()               # barulho no modo conversa: segue ouvindo
                    else:
                        self.dormir()
                return

            # falando com outra pessoa ("Mãe, ..."), ou "não tô falando contigo": fica quieto
            motivo = destinatario.nao_e_comigo(texto, chamado)
            if motivo:
                self._nao_era_comigo(motivo, texto)
                return

            # "para de ouvir" / "modo privado": fecha o microfone sem passar pelo Haiku
            if privado.e_pedido(texto):
                self.privado.entrar("voz")
                frases_rede.pronta_na_voz(self.voz, privado.FRASE_ENTRAR)   # do disco, se tiver
                try:
                    self.voz.falar([privado.FRASE_ENTRAR])
                except Exception:
                    sons.tocar(SOM_MUDO)
                self.dormir()                      # mudo: vai para o estado "mudo"
                return

            # "boa noite" sozinho: dorme na hora (telas pretas), sem depender do Haiku
            if boa_noite_sozinho(texto) and self._boa_noite():
                return

            # "chega de conversa", "acabou o estudo", tchau: sai do modo antes de responder
            saiu_da_festa = self.festa.e_saida(texto)
            saiu_do_modo = self.modos.ativo and (self.modos.modo.e_saida(texto) or despedida(texto))
            nota = None
            if saiu_da_festa:
                self.festa.sair("frase")           # fecha os jogos e o mapinha juntos
                saiu_do_modo = True
                chamado = True                     # "acabou a festa" é com ele
                nota = ("O usuário acabou com o modo festa. Despeça-se em uma frase curta, "
                        "comentando o placar da noite se quiser, sem usar ferramentas. "
                        + self.festa.frase_placar())
            elif saiu_do_modo:
                chamado = True                     # "chega de conversa" é com ele
                antes = self.modos.modo.nome
                self.modos.sair("frase")
                nota = ("O usuário acabou de sair do " + ("modo conversa livre" if antes == "conversa"
                        else "modo estudo (Ultron); você voltou ao seu jeito normal")
                        + ". Despeça-se em uma frase curta, sem usar ferramentas.")
            if not chamado:                        # escuta contínua: o Haiku pode ficar quieto
                nota = "\n\n".join(n for n in (nota, destinatario.nota(chamado)) if n)

            primeira = [True]

            def frases():
                for frase in self.haiku.responder(texto, nota=nota):
                    if self.interrompido:
                        return
                    if primeira[0]:
                        log.info("Primeira frase em %.1fs", time.time() - t0)
                        primeira[0] = False
                    log.info("Atlas: %s", frase)
                    yield frase

            if self.interrompido:
                return
            self.acoes_ok = 0
            # o "hmm" conta do fim da fala do usuário (se for de agora mesmo)
            desde = self.fim_fala_usuario if time.time() - self.fim_fala_usuario < 10 else None
            # o "hmm" só quando ele chamou: na escuta contínua pode ser que nem seja com ele
            falou = self.voz.falar(frases(), enchimento=chamado, desde=desde)
            if falou is False:
                return                         # outra fala começou por cima: ela cuida do estado
            if getattr(self.haiku, "ignorou", False) and primeira[0]:
                self._nao_era_comigo("o Haiku achou que não era", texto)
                return
            plano.depois_de_usar()             # modo plano: confere o uso de vez em quando
            if primeira[0] and not self.interrompido:
                self._so_confirmar()
            if not self.interrompido and (despedida(texto) or saiu_do_modo):
                self.dormir()                  # "valeu, tchau": não fica ouvindo a sala
            elif not self.interrompido:
                # continua a conversa sem chamar: 2 s, ou mais se ele fez uma pergunta
                ultima = self.haiku.historico[-1]["content"] if self.haiku.historico else ""
                perguntou = ultima.rstrip().endswith("?")
                self.ouvir(espera=ajustes.CONTINUA_PERGUNTA if perguntou else ajustes.CONTINUA_OUVINDO)
        except Exception as e:
            log.exception("Erro na conversa")
            if self.interrompido:
                return
            if self.internet.falhou(e):
                self._falar_sem_internet()
                self.dormir()
                return
            self.mudar("erro")
            self._avisar_erro(e)
            time.sleep(2.5)
            self.dormir()

    def _so_confirmar(self):
        """Resposta sem fala (ação simples, como dar play): a cara do Haiku e um som curto."""
        humor = getattr(self.haiku, "humor_sem_fala", None)
        if humor and self.ilha is not None:
            self.ilha.humor(humor, 4.0)
        if self.acoes_ok:
            sons.tocar(sons.FEITO)

    def _avisar_erro(self, erro):
        frase = (plano.frase_do_erro(erro)
                 or "Tive um problema para falar com a nuvem. Tenta de novo daqui a pouco.")
        try:
            self.voz.falar([frase])
        except Exception:
            _notificar(f"{frase}\n{type(erro).__name__}")

    # ---------- ligar ----------
    def iniciar(self):
        atalho.instalar_atalho_gnome()
        atalho.ServidorAtalho(self._comando)
        self._religar_microfone()
        threading.Thread(target=self.laco_ouvido, daemon=True, name="ouvido").start()
        formas = ["tecla Home"] + ([f"\"{tema.info()['chamado']}\""] if self.palavra.ativo else [])
        if tema.atual() != "atlas":
            self._mudou_tema(tema.atual())     # um plugin de tema ligou antes do Atlas
        log.info("Atlas ligado. Acorda com: %s.", ", ".join(formas))
        threading.Thread(target=memoria.resumir_dias_pendentes, daemon=True, name="resumo").start()
        self.agendador.iniciar()
        self.vigia.iniciar()
        try:                                  # Duet -> Atlas: celular/duet.py chama duet.ouvir
            from executor.ferramentas import duet
            duet.ligar_avisos(self.avisar, self)
        except Exception:
            log.exception("Avisos do Duet não ligaram")
        try:                                  # avisa por voz quando uma sessão do Claude termina
            from executor.ferramentas import claude_trabalhos
            claude_trabalhos.ligar_vigia(self.avisar)
        except Exception:
            log.exception("Vigia das sessões do Claude não ligou")
        self._ligar_celular()
        self._ligar_diagnostico()
        # frases de emergência (sem internet / modo privado) guardadas enquanto há internet
        self._preparar_frases()
        self.agendador.a_cada(CONTAR_CLAUDE_A_CADA, gastos.contar_claude_code, "gastos-claude")
        self.dormir()

    def _ligar_diagnostico(self):
        """Confere microfone, ilha, TV e celular ao ligar e a cada 5 min (nucleo/diagnostico.py)."""
        self.diagnostico = diagnostico.Diagnostico(
            religar_microfone=self._religar_microfone,
            segundos_sem_som=lambda: time.time() - self.ultimo_som_mic,
            religar_celular=self._religar_celular,
            avisar=self._aviso_diagnostico)
        diagnostico.atual = self.diagnostico
        self.diagnostico.iniciar()

    def _aviso_diagnostico(self, texto):
        if self.fora_de_casa or self.alarme_tocando:
            return                             # ninguém para ouvir: fica só a notificação
        self.avisar(texto)

    def _religar_celular(self):
        """O servidor do celular caiu: sobe outro (sem recriar o QR, que é da thread da tela)."""
        if not hasattr(self, "qr"):
            raise RuntimeError("o celular nunca ligou neste Atlas")
        from celular.ponte import PonteAtlas
        from celular.servidor import ServidorCelular
        if self.celular is not None:
            self.celular.parar()
            time.sleep(1.0)
        servidor = ServidorCelular(PonteAtlas(self))
        servidor.iniciar()
        self.celular = servidor

    def _ligar_celular(self):
        """Servidor do celular/relógio (porta 8765). Se falhar, o Atlas segue sem ele."""
        try:
            from celular.ponte import PonteAtlas
            from celular.qr import ControleQR
            from celular.servidor import ServidorCelular
            self.qr = ControleQR()             # nasce aqui, na thread da tela
            servidor = ServidorCelular(PonteAtlas(self))
            servidor.iniciar()
            self.celular = servidor
        except Exception:
            log.exception("O servidor do celular não ligou; seguindo sem ele.")

    def _fechar_microfone(self):
        """Solta o stream do microfone (o PipeWire mostra que ninguém está gravando)."""
        with self.trava_microfone:
            antigo, self.stream = getattr(self, "stream", None), None
        if antigo is not None:
            try:
                antigo.abort()
                antigo.close()
            except Exception:
                pass

    def _religar_microfone(self):
        self._fechar_microfone()
        while True:
            if not self.microfone_livre.is_set():
                return                       # entrou no modo privado enquanto tentava
            try:
                self.stream = sd.InputStream(samplerate=ajustes.TAXA, channels=1, dtype="int16",
                                             blocksize=ajustes.BLOCO, callback=self._microfone)
                self.stream.start()
                return
            except Exception as e:
                log.warning("Não consegui abrir o microfone (%s). Tento de novo em 5 s.", e)
                time.sleep(5)

    def _comando(self, comando):
        if comando == "acordar":
            if self.mudo:                      # Home: sai do modo privado e já ouve
                if self.alarme_tocando:
                    self.parar_alarme()
                self.privado.sair("tecla Home")
            self.pedido_acordar.set()
        elif comando == "privado":             # Super+Shift+M
            self.privado.alternar("atalho")

    # ---------- modo privado ----------
    def _entrou_privado(self, motivo):
        self.microfone_livre.clear()
        self._fechar_microfone()
        _esvaziar(self.audio)
        if self.festa.ativo:
            try:
                self.festa.sair("privado")
            except Exception:
                log.exception("festa.sair")
        if self.modos.ativo:
            self.modos.sair("privado")          # conversa livre/estudo precisam do microfone
        if self.alarme_tocando == "palmas":     # despertador: sem palmas, para no clique/Home
            self.alarme_tocando = "botao"
            if self.ilha is not None:
                self.ilha.alarme(self._texto_alarme, False)
        if self.estado in ("dormindo", "ouvindo", "erro"):
            self.mudar("mudo")                  # pensando/falando: termina e depois fica mudo
        if motivo != "voz":
            sons.tocar(SOM_MUDO)                # pela voz, a Thalita confirma
        if self.ilha is not None:
            self.ilha.acao("🔇 " + privado.TEXTO_ILHA)

    def _saiu_privado(self, motivo):
        _esvaziar(self.audio)
        self.palavra.limpar()
        self.microfone_livre.set()
        threading.Thread(target=self._religar_microfone, daemon=True, name="microfone").start()
        if self.estado == "mudo":
            self.mudar("dormindo")
        if motivo != "tecla Home":              # Home já toca o som de acordar
            sons.tocar(sons.ACORDEI)
        if self.ilha is not None:
            self.ilha.acao("🎙  Voltei a ouvir")

    def _lembrete_privado(self, horas):
        """De hora em hora, só na ilha (sem voz, sem notificação)."""
        if self.ilha is None:
            return
        texto = privado.TEXTO_LEMBRETE + (" (1 hora)" if horas == 1 else f" ({horas} horas)")
        self.ilha.humor("pensando", 8.0)
        self.ilha.amizade(texto)                 # 2ª linha da ilha por alguns segundos
        self.ilha.acao("🔇 " + texto)

    # ---------- sem internet ----------
    def _preparar_frases(self):
        threading.Thread(target=frases_rede.preparar, daemon=True, name="frases-emergencia",
                         args=(self.voz._sintetizar, frases_rede.FRASES + [privado.FRASE_ENTRAR])
                         ).start()

    def _falar_sem_internet(self, frase=frases_rede.SEM_INTERNET):
        """Frase guardada no PC (sem nuvem); se ainda não foi guardada, só um bipe."""
        if self.ilha is not None:
            self.ilha.humor("triste", 8.0)
            self.ilha.acao("📡 Sem internet agora")
        if frases_rede.pronta_na_voz(self.voz, frase):
            try:
                self.voz.falar([frase])
                return
            except Exception:
                log.exception("Frase de emergência")
        sons.tocar(SOM_SEM_INTERNET)

    def _aviso_sem_internet(self, texto, som):
        """Alarme/lembrete sem internet: o som (se tiver) já está tocando; o texto vai para a
        ilha e para a notificação, porque a voz da Thalita precisa da nuvem."""
        log.info("Aviso sem internet: %s", texto)
        if self.ilha is not None:
            self.ilha.acao(("⏰ " if som else "🔔 ") + str(texto))
        if not som:
            sons.tocar(SOM_SEM_INTERNET)
        _notificar(str(texto))

    def _caiu_internet(self):
        if self.ilha is not None:
            self.ilha.humor("triste", 8.0)
            self.ilha.acao("📡 Sem internet · alarmes e timers seguem")

    def _voltou_internet(self):
        if self.ilha is not None:
            self.ilha.acao("📡 A internet voltou")
        self._preparar_frases()                 # se alguma frase de emergência faltava
        if not preferencias.em_silencio():
            self._aviso_em_thread(frases_rede.VOLTOU)

    # ---------- API sem crédito → Claude Code da assinatura ----------
    def _trocou_cerebro(self, caminho, motivo):
        """Avisa uma vez por troca, curto (a fala espera a conversa atual acabar)."""
        from cerebro import claude_code
        if caminho == claude_code.CLAUDE_CODE:
            texto = "Os créditos da API acabaram, tô usando o Claude Code."
        else:
            texto = "A API voltou, saí do Claude Code."
        if self.ilha is not None:
            self.ilha.acao("🧠 " + claude_code.NOMES[caminho])
        self._aviso_em_thread(texto)

    # ---------- limite de gastos (o único momento em que ele fala de gasto sozinho) ----------
    def _uso_do_plano(self, porcento):
        if porcento >= 100:
            texto = ("Aviso rápido: o uso do plano deste mês acabou. Dá para trocar para um "
                     "plano maior no site ou usar a sua própria chave.")
        else:
            texto = f"Aviso rápido: você já usou {porcento} por cento do plano deste mês."
        self._aviso_em_thread(texto)

    def _limite_gastos(self, porcento, gasto, limite):
        if porcento >= 100:
            texto = "Aviso rápido: passei do limite de gastos do mês."
        else:
            texto = f"Aviso rápido: já usei {porcento} por cento do limite de gastos do mês."
        log.info("Gastos: %.2f de %.2f dólares (%d%%).", gasto, limite, porcento)
        self._aviso_em_thread(texto)


def _notificar(texto: str):
    """Notificação do sistema. Nunca levanta erro nem trava: sem notify-send (outro desktop)
    ou com ele preso, quem chamou (ex.: o tratamento de erro da conversa) segue e volta a
    dormir, em vez de deixar o Atlas preso no estado "erro"."""
    try:
        subprocess.run(["notify-send", "Atlas", texto], check=False, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        log.info("Sem notificação do sistema (%s): %s", type(e).__name__, texto[:80])


def _esvaziar(fila):
    try:
        while True:
            fila.get_nowait()
    except queue.Empty:
        pass


def _ilha_conhece_mudo():
    """Texto e cara do estado "mudo" na ilha, se ela ainda não tiver (hud/ilha é de outro
    agente: só preenche o que falta, sem mexer no que ela já definir)."""
    try:
        from hud.ilha import janela
        janela.TEXTO_ESTADO.setdefault("mudo", "🔇  " + privado.TEXTO_ILHA)
        janela.ROSTO_ESTADO.setdefault("mudo", "neutro")
    except Exception:
        pass


def main():
    configurar_log()
    if atalho.enviar("ping"):
        print("O Atlas já está ligado.")
        return
    signal.signal(signal.SIGINT, signal.SIG_DFL)      # Ctrl+C fecha
    app = QApplication(sys.argv)
    app.setApplicationName("Atlas")
    app.setQuitOnLastWindowClosed(False)     # o orbe abre e fecha; o Atlas continua
    prefs = preferencias.ler()
    ajustes.ORBE = prefs["orbe"]             # padrão novo: "nunca" (a ilha substitui o orbe)
    orbe = OrbeSobDemanda()
    try:
        from hud.ilha.janela import Ilha
        ilha = Ilha()
    except Exception:
        log.exception("A ilha não abriu; seguindo sem ela.")
        ilha = None
    atlas = Atlas(orbe, ilha)
    if ilha is not None:
        ilha.preferencias_mudaram.connect(atlas.aplicar_preferencias)
        ilha.parar_alarme.connect(lambda: atlas.parar_alarme(so_timer=True))
    atlas.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
