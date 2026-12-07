"""Ferramentas do mapinha para o Haiku (todas LIVRE) + ControleModos.

Como no xadrez: o núcleo cria UM ControleModos na thread da tela (depois do QApplication);
as ferramentas rodam na thread do executor e só pedem para a tela abrir/fechar/redesenhar por
sinais. O núcleo também escreve aqui o estado do Atlas e o volume da voz (atributos simples,
lidos pela janela a cada quadro) e pergunta `modo.ativo` para ouvir sem "Atlas".

    "vamos conversar"  -> vamos_conversar   (mapinha + conversa livre)
    "vamos estudar"    -> vamos_estudar     (modo Ultron: vermelho, sério, flashcards)

Modo estudo: o Ultron abre SEMPRE no monitor da direita (tela cheia menos a barra do GNOME) e
o app do Claude desktop vai maximizado para o da esquerda (layout.py; abre se estiver
fechado). A gotinha joga a fase Ultron e, nos checkpoints, aparece uma questão de múltipla
escolha (quiz.py) feita do baralho aberto. "Atlas joga" (padrão): o Atlas lê a questão em voz
(sinal `fala`) e o usuário responde falando -> o Haiku chama responder_questao. "Eu jogo":
teclado e clique na janela. modo_jogo_estudo alterna; mostrar_cards volta o card simples.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal, Slot

from executor.contrato import Ferramenta, Nivel, Resultado
from hud.miniapps.mapinha import estudo, layout, posicao
from hud.miniapps.mapinha.estudo import LETRAS
from hud.miniapps.mapinha.modo import ModoLivre
from hud.miniapps.mapinha.quiz import Quiz, texto_para_ler

log = logging.getLogger("atlas.mapinha")

_controle: Optional["ControleModos"] = None


class ControleModos(QObject):
    _sinal_abrir = Signal(str, str)        # modo, lado do monitor
    _sinal_fechar = Signal()
    _sinal_redesenhar = Signal()
    _sinal_quem = Signal(str)
    fala = Signal(str)                     # o Atlas fala sozinho (lê a questão; o núcleo liga)

    def __init__(self, parent=None, lado: Optional[Callable[[], str]] = None,
                 organizar: Optional[Callable[[Callable[[], bool]], object]] = None):
        super().__init__(parent)
        global _controle
        _controle = self
        self.modo = ModoLivre()
        self.janela = None
        self.sessao: Optional[estudo.Sessao] = None
        self.quiz = Quiz(lambda: self.sessao)
        self.quiz.ao_perguntar.append(self._ao_perguntar)
        self.quem = "atlas"                # quem joga no estudo: "atlas" ou "eu"
        self.cards_visiveis = False        # "mostra os cards": o card simples no lugar do jogo
        self._organizar = organizar or (lambda ainda: layout.organizar_claude(ainda))
        self._geracao = 0                  # muda ao sair: a arrumação das janelas desiste
        self.estado_atlas = "dormindo"     # o núcleo atualiza (mudar)
        self.nivel_voz = 0.0               # o núcleo atualiza (_volume_voz)
        self.ao_mudar: list = []           # funções (modo ou None): a ilha fica vermelha...
        self._lado = lado or posicao.lado_agora
        self._trava = threading.RLock()
        self._sinal_abrir.connect(self._abrir)
        self._sinal_fechar.connect(self._fechar)
        self._sinal_redesenhar.connect(self._redesenhar)
        self._sinal_quem.connect(self._quem_na_tela)

    # ------------------------------------------------------------ thread da tela
    @Slot(str, str)
    def _abrir(self, modo: str, lado: str):
        from hud.miniapps.mapinha.janela import JanelaMapinha
        novo = self.janela is None
        if novo:
            self.janela = JanelaMapinha(modo, estado=lambda: self.estado_atlas,
                                        voz=lambda: self.nivel_voz, card=self.card_na_tela,
                                        quiz=self.quiz, responder=self.responder_tecla,
                                        trocar_quem=self.trocar_quem,
                                        cards_visiveis=lambda: self.cards_visiveis)
            self.janela.pediu_fechar.connect(lambda: threading.Thread(
                target=self.sair, daemon=True).start())
        if novo or self.janela.modo != modo or self.janela.lado != lado:
            # estudo (Ultron): sempre o monitor da direita, em tela cheia de verdade
            self.janela.posicionar(lado, tela_cheia=(modo == "estudo"))
        self.janela.definir_modo(modo)
        self.janela.definir_quem(self.quem)
        self.janela.show()
        self.janela.raise_()

    @Slot(str)
    def _quem_na_tela(self, quem: str):
        if self.janela is not None:
            self.janela.definir_quem(quem)

    @Slot()
    def _fechar(self):
        if self.janela is not None:
            self.janela.hide()             # para o timer
            self.janela.deleteLater()      # fechado não gasta nada
            self.janela = None

    @Slot()
    def _redesenhar(self):
        if self.janela is not None:
            self.janela.update()

    # ------------------------------------------------------------ qualquer thread
    @property
    def ativo(self) -> bool:
        return self.modo.ativo

    def entrar(self, nome: str, lado: Optional[str] = None) -> Resultado:
        """lado força o monitor ("esquerdo"/"direito"); None = a regra da posicao.py.
        (O modo festa força o mapinha na esquerda.)"""
        with self._trava:
            antes = self.modo.entrar(nome)
            # o Ultron fica SEMPRE no monitor da direita; a festa escolhe o lado; a conversa
            # foge do jogo (posicao.py)
            lado = "direito" if nome == "estudo" else (lado or self._lado())
            if nome != "estudo":
                self.sessao = None
            if nome == "estudo" and antes != "estudo":
                self.quiz.zerar()
                self.quem, self.cards_visiveis = "atlas", False
                self._geracao += 1
                geracao = self._geracao
                threading.Thread(target=self._arrumar_telas, args=(geracao,), daemon=True,
                                 name="estudo-telas").start()
        log.info("Modo %s ligado (antes: %s), mapinha no monitor %s", nome, antes, lado)
        self._sinal_abrir.emit(nome, lado)
        self._avisar(nome)
        if nome == "conversa":
            msg = ("Modo conversa ligado: o mapinha abriu e eu ouço sem você chamar. "
                   "Responda curto e animado, tipo \"Bora!\".")
        else:
            msg = ("Modo Ultron ligado: fiquei vermelho e sério, o jogo de questões abriu no monitor "
                   "da direita e o Claude vai para o da esquerda para ele pesquisar; ouço sem você "
                   "chamar. Pergunte o assunto (ou use criar_flashcards / revisar_flashcards se ele "
                   "já disse).")
            baralhos = [b for b in estudo.listar_baralhos() if b["para_hoje"]]
            if baralhos:
                msg += " Baralhos com revisão para hoje: " + ", ".join(
                    f"{b['assunto']} ({b['para_hoje']})" for b in baralhos[:5]) + "."
        return Resultado(True, msg, dados={"modo": nome, "monitor": lado}, verificado=True)

    def _arrumar_telas(self, geracao: int):
        """Claude maximizado no monitor da esquerda (thread; desiste se saiu do modo)."""
        ainda = lambda: self._geracao == geracao and self.modo.nome == "estudo"   # noqa: E731
        try:
            r = self._organizar(ainda)
            log.info("Modo estudo: Claude no monitor esquerdo: %s", r)
        except Exception:
            log.exception("arrumar as telas do estudo")

    def sair(self, motivo: str = "") -> Resultado:
        with self._trava:
            antes = self.modo.sair()
            self._geracao += 1             # não mexe mais nas janelas
            self.quiz.cancelar()
            self.sessao = None
        if antes is None:
            return Resultado(True, "Nenhum modo estava ligado.")
        log.info("Modo %s desligado%s", antes, f" ({motivo})" if motivo else "")
        self._sinal_fechar.emit()
        self._avisar(None)
        nome = "a conversa livre" if antes == "conversa" else "o modo estudo"
        return Resultado(True, f"Desliguei {nome} e fechei o mapinha.", verificado=True)

    def _avisar(self, modo):
        for f in list(self.ao_mudar):
            try:
                f(modo)
            except Exception:
                log.exception("ao_mudar falhou")

    def contexto(self) -> str:
        """Para o prompt do Haiku: o modo ligado e, no estudo, a questão/card na tela."""
        if not self.modo.ativo:
            return ""
        texto = self.modo.nota()
        s = self.sessao
        if self.modo.nome == "estudo":
            pl = self.quiz.placar()
            texto += (f"\nJogo do estudo: {'o ATLAS joga (o usuário responde falando)' if self.quem != 'eu' else 'o USUÁRIO joga pelo teclado'}; "
                      f"placar {pl['acertos']} acertos, {pl['erros']} erros, sequência {pl['sequencia']}.")
            q = self.quiz.atual
            if q is not None:
                alternativas = " | ".join(f"{LETRAS[i]}) {o}" for i, o in enumerate(q.opcoes))
                texto += (f"\nQUESTÃO NA TELA AGORA (esperando a resposta dele): {q.pergunta} | "
                          f"{alternativas} | CERTA: {q.letra_certa}) {q.opcoes[q.certa]}. "
                          "Quando ele responder (letra, número ou o texto), chame "
                          "responder_questao com o que ele disse.")
            elif self.quiz.ultimo is not None:
                u = self.quiz.ultimo
                texto += (f"\nÚltima questão: \"{u['pergunta']}\" — ele "
                          f"{'ACERTOU' if u['certo'] else 'ERROU (disse ' + (u['letra'] or 'não sei') + ')'}; "
                          f"a certa era {u['letra_certa']}) {u['texto_certo']}.")
        if self.modo.nome == "estudo" and s is not None and self.quiz.atual is None:
            pl = s.placar()
            if s.terminou:
                texto += (f"\nBaralho \"{pl['assunto']}\": a rodada acabou ({pl['acertos']} acertos, "
                          f"{pl['erros']} erros). Ofereça revisar de novo ou outro assunto.")
            elif not self.cards_visiveis:
                texto += (f"\nBaralho \"{pl['assunto']}\": questão {pl['card']} de {pl['total']} "
                          "é a próxima do jogo (aparece no próximo checkpoint; eu leio sozinho).")
            else:
                c = s.card
                texto += (f"\nBaralho \"{pl['assunto']}\", card {pl['card']} de {pl['total']} "
                          f"(acertos {pl['acertos']}, erros {pl['erros']}). Na tela agora: "
                          f"FRENTE: {c.frente} | VERSO (resposta certa, "
                          f"{'já mostrada' if s.virado else 'o usuário ainda não viu'}): {c.verso}")
        return texto

    # ------------------------------------------------------------ jogo de questões
    def _ao_perguntar(self, q):
        """A questão apareceu (thread da tela): no "Atlas joga", ele lê em voz."""
        self.modo.tocar()
        if self.quem != "eu":
            self.fala.emit(texto_para_ler(q))

    def responder_questao(self, resposta) -> Resultado:
        """A resposta falada (o Haiku passa o que ele disse) ou a tecla/clique (índice)."""
        r = self.quiz.responder(resposta)
        self._sinal_redesenhar.emit()
        if not r.get("ok"):
            if r.get("erro") == "sem_questao":
                return Resultado(False, "Não tem questão na tela agora. Espere o jogo chegar no "
                                        "próximo checkpoint.")
            q = r.get("questao") or {}
            return Resultado(False, "Não entendi qual alternativa ele escolheu. Pergunte de novo "
                                    "(letra A a D). Alternativas: " + " | ".join(
                                        f"{LETRAS[i]}) {o}" for i, o in enumerate(q.get("opcoes", []))))
        pl = r["placar"]
        if r["certo"]:
            msg = (f"ACERTOU ({r['letra_certa']}: {r['texto_certo']}). Placar {pl['acertos']} x "
                   f"{pl['erros']}, sequência {pl['sequencia']}. Comemore em 2 a 5 palavras, sério; "
                   "o jogo segue sozinho.")
        else:
            disse = f"{r['letra']} ({r['texto']})" if r["letra"] else "que não sabia"
            msg = (f"ERROU: disse {disse}; a certa é {r['letra_certa']}: {r['texto_certo']}. "
                   f"A gotinha morre e volta ao checkpoint; essa questão volta mais tarde. "
                   "Explique em UMA frase por que a certa é essa.")
        return Resultado(True, msg, dados=r, verificado=True)

    def responder_tecla(self, indice: int):
        """O usuário escolheu pelo teclado/clique (thread da tela): sem Haiku, frase pronta."""
        r = self.quiz.responder(int(indice))
        if r.get("ok") and not r["certo"]:
            self.fala.emit(f"Era a {r['letra_certa']}: {r['texto_certo']}.")
        return r

    def trocar_quem(self, quem: str) -> Resultado:
        quem = "eu" if str(quem).lower() in ("eu", "humano", "usuário", "usuario", "voce", "você") else "atlas"
        self.quem = quem
        self.cards_visiveis = False
        self._sinal_quem.emit(quem)
        if quem == "eu":
            return Resultado(True, "Agora ele joga: setas andam, espaço pula; na questão, teclas "
                                   "1 a 4, A a D ou clique. Tab devolve para você.", verificado=True)
        return Resultado(True, "Agora eu jogo sozinho; leio as questões e ele responde falando.",
                         verificado=True)

    def mostrar_cards(self, liga: bool = True) -> Resultado:
        self.cards_visiveis = bool(liga)
        self._sinal_redesenhar.emit()
        if liga:
            return self._falar_card("Mostrei o card simples (o jogo pausou). ")
        return Resultado(True, "Voltei para o jogo de questões.", verificado=True)

    def card_na_tela(self) -> Optional[dict]:
        s = self.sessao
        if s is None:
            return None
        c = s.card
        return {"frente": c.frente if c else "", "verso": c.verso if c else "",
                "virado": s.virado, "placar": s.placar()}

    # ------------------------------------------------------------ flashcards
    def _garantir_estudo(self):
        if self.modo.nome != "estudo":
            self.entrar("estudo")

    def _falar_card(self, prefixo: str = "") -> Resultado:
        s = self.sessao
        self._sinal_redesenhar.emit()
        if s is None:
            return Resultado(False, "Não tem baralho aberto. Use criar_flashcards ou revisar_flashcards.")
        pl = s.placar()
        if s.terminou:
            return Resultado(True, f"{prefixo}Acabaram os cards desta rodada: {pl['acertos']} "
                                   f"acertos e {pl['erros']} erros.", dados=pl, verificado=True)
        c = s.card
        if self.modo.nome == "estudo" and not self.cards_visiveis:
            return Resultado(True, f"{prefixo}As questões de múltipla escolha saem desse baralho "
                                   f"({pl['total']} na fila) e aparecem no jogo nos checkpoints; "
                                   "eu leio cada uma quando aparecer. Não leia nenhuma agora: só "
                                   "diga que o jogo começou.", dados=pl, verificado=True)
        if s.virado:
            return Resultado(True, f"{prefixo}Mostrei a resposta: {c.verso}", dados=pl, verificado=True)
        return Resultado(True, f"{prefixo}Card {pl['card']} de {pl['total']}. Leia em voz alta: "
                               f"{c.frente}", dados=pl, verificado=True)

    def criar_flashcards(self, assunto: str, cards: list) -> Resultado:
        self._garantir_estudo()
        with self._trava:
            b = estudo.Baralho.abrir_ou_criar(assunto)
            novos = b.adicionar(cards or [])
            if not b.cards:
                return Resultado(False, "Nenhum card válido: cada um precisa de frente e verso.")
            b.salvar()
            self.quiz.cancelar()
            self.sessao = estudo.Sessao(b)
            if self.sessao.terminou:            # nada vence hoje: estuda os novos/todos
                self.sessao = estudo.Sessao(b, todos=True)
        return self._falar_card(f"Criei {novos} cards de {b.assunto} (o baralho tem "
                                f"{len(b.cards)}). ")

    def revisar(self, assunto: str = "", todos: bool = False) -> Resultado:
        self._garantir_estudo()
        with self._trava:
            if assunto:
                b = estudo.achar_baralho(assunto)
                if b is None:
                    return Resultado(False, f"Não tenho baralho de {assunto}. Posso criar.")
            else:
                lista = sorted(estudo.listar_baralhos(), key=lambda x: -x["para_hoje"])
                if not lista:
                    return Resultado(False, "Ainda não tem nenhum baralho guardado.")
                b = estudo.Baralho.carregar(lista[0]["assunto"])
            self.quiz.cancelar()
            self.sessao = estudo.Sessao(b, todos=todos)
            if self.sessao.terminou and not todos:
                return Resultado(True, f"Nada de {b.assunto} vence hoje. Posso revisar tudo "
                                       "mesmo assim (todos=true).", dados=self.sessao.placar())
        return self._falar_card(f"Revisão de {b.assunto}. ")

    def virar(self) -> Resultado:
        with self._trava:
            if self.sessao is None:
                return self._falar_card()
            self.sessao.virar()
        return self._falar_card()

    def proximo(self) -> Resultado:
        with self._trava:
            if self.sessao is None:
                return self._falar_card()
            self.sessao.proximo()
        return self._falar_card()

    def marcar(self, acertou: bool) -> Resultado:
        with self._trava:
            s = self.sessao
            if s is None or s.terminou:
                return self._falar_card()
            c = s.card
            s.marcar(bool(acertou))
            volta = estudo.INTERVALOS[c.caixa]
        quando = "ainda hoje" if volta == 0 else ("amanhã" if volta == 1 else f"daqui a {volta} dias")
        return self._falar_card(f"Marquei {'acerto' if acertou else 'erro'}; esse volta {quando}. ")


# ---------------------------------------------------------------- ferramentas

def _sem_tela() -> Resultado:
    return Resultado(False, "O mapinha não está ligado.")


def vamos_conversar() -> Resultado:
    return _controle.entrar("conversa") if _controle else _sem_tela()


def parar_conversa() -> Resultado:
    return _controle.sair("pediu") if _controle else _sem_tela()


def vamos_estudar(assunto: str = "") -> Resultado:
    if not _controle:
        return _sem_tela()
    r = _controle.entrar("estudo")
    if assunto:
        r.mensagem += f" Ele quer estudar: {assunto}. Gere os cards com criar_flashcards " \
                      "(ou revisar_flashcards se já existir baralho desse assunto)."
    return r


def sair_modo_estudo() -> Resultado:
    return _controle.sair("pediu") if _controle else _sem_tela()


def criar_flashcards(assunto: str, cards: list) -> Resultado:
    return _controle.criar_flashcards(assunto, cards) if _controle else _sem_tela()


def revisar_flashcards(assunto: str = "", todos: bool = False) -> Resultado:
    return _controle.revisar(assunto, bool(todos)) if _controle else _sem_tela()


def virar_card() -> Resultado:
    return _controle.virar() if _controle else _sem_tela()


def proximo_card() -> Resultado:
    return _controle.proximo() if _controle else _sem_tela()


def marcar_card(acertou: bool) -> Resultado:
    return _controle.marcar(bool(acertou)) if _controle else _sem_tela()


def responder_questao(resposta: str) -> Resultado:
    return _controle.responder_questao(resposta) if _controle else _sem_tela()


def modo_jogo_estudo(quem: str = "atlas") -> Resultado:
    return _controle.trocar_quem(quem) if _controle else _sem_tela()


def mostrar_cards(liga: bool = True) -> Resultado:
    return _controle.mostrar_cards(bool(liga)) if _controle else _sem_tela()


def listar_flashcards() -> Resultado:
    lista = estudo.listar_baralhos()
    if not lista:
        return Resultado(True, "Ainda não tem nenhum baralho de flashcards.", dados=[])
    partes = [f"{b['assunto']}: {b['cards']} cards, {b['para_hoje']} para hoje" for b in lista]
    return Resultado(True, "; ".join(partes) + ".", dados=lista, verificado=True)


_VAZIO = {"type": "object", "properties": {}, "required": []}

FERRAMENTAS = [
    Ferramenta(
        nome="vamos_conversar",
        descricao="Liga o modo conversa livre: abre o mapinha (o Atlas andando num cenário "
                  "pixelado) e passa a ouvir sem o usuário dizer \"Atlas\". Use quando ele disser "
                  "\"vamos conversar\", \"bora bater um papo\" ou parecido.",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=vamos_conversar, tempo_maximo=8,
        tags=["conversa", "mapinha"]),
    Ferramenta(
        nome="parar_conversa",
        descricao="Desliga o modo conversa livre e fecha o mapinha (\"chega de conversa\", "
                  "\"pode parar\", \"fecha o mapinha\").",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=parar_conversa, tempo_maximo=5,
        tags=["conversa", "mapinha"]),
]

# Modo estudo (Ultron, flashcards, quiz, revisão espaçada): quem registra é o plugin
# "modo_estudo" (plugins/exemplos/modo_estudo). A conversa livre acima continua no núcleo.
FERRAMENTAS_ESTUDO = [
    Ferramenta(
        nome="vamos_estudar",
        descricao="Liga o modo estudo (\"modo Ultron\"): o Atlas fica vermelho e sério, abre os "
                  "flashcards e ouve sem \"Atlas\". Use quando ele disser \"vamos estudar\", "
                  "\"modo Ultron\" ou \"me ajuda a estudar X\".",
        parametros={"type": "object", "properties": {
            "assunto": {"type": "string", "description": "O assunto, se ele já disse."},
        }, "required": []},
        nivel=Nivel.LIVRE, funcao=vamos_estudar, tempo_maximo=8, tags=["estudo"]),
    Ferramenta(
        nome="sair_modo_estudo",
        descricao="Desliga o modo estudo/Ultron e fecha os flashcards (\"acabou o estudo\", "
                  "\"sair do modo estudo\").",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=sair_modo_estudo, tempo_maximo=5,
        tags=["estudo"]),
    Ferramenta(
        nome="criar_flashcards",
        descricao="Cria (ou aumenta) um baralho de flashcards sobre um assunto; eles viram as "
                  "questões de múltipla escolha do jogo. Gere você os cards: frente = pergunta "
                  "curta; verso = resposta curta e correta; alternativas = 3 respostas ERRADAS "
                  "mas plausíveis (do mesmo tipo e tamanho do verso). De 5 a 12 cards.",
        parametros={"type": "object", "properties": {
            "assunto": {"type": "string", "description": "Ex.: 'Biologia celular'."},
            "cards": {"type": "array", "description": "Os cards.", "items": {
                "type": "object", "properties": {
                    "frente": {"type": "string"}, "verso": {"type": "string"},
                    "alternativas": {"type": "array", "items": {"type": "string"},
                                     "description": "3 distratores: erradas, plausíveis, curtas."}},
                "required": ["frente", "verso", "alternativas"]}},
        }, "required": ["assunto", "cards"]},
        nivel=Nivel.LIVRE, funcao=criar_flashcards, tempo_maximo=8, tags=["estudo"]),
    Ferramenta(
        nome="revisar_flashcards",
        descricao="Abre um baralho guardado para revisar os cards que vencem hoje (repetição "
                  "espaçada). Sem assunto, pega o que tem mais revisão para hoje.",
        parametros={"type": "object", "properties": {
            "assunto": {"type": "string"},
            "todos": {"type": "boolean", "description": "true = revisa o baralho inteiro."},
        }, "required": []},
        nivel=Nivel.LIVRE, funcao=revisar_flashcards, tempo_maximo=8, tags=["estudo"]),
    Ferramenta(
        nome="marcar_card",
        descricao="Depois que o usuário respondeu FALANDO o card da tela: marca se ele acertou "
                  "(compare com o verso) e passa para o próximo card.",
        parametros={"type": "object", "properties": {
            "acertou": {"type": "boolean"},
        }, "required": ["acertou"]},
        nivel=Nivel.LIVRE, funcao=marcar_card, tempo_maximo=5, tags=["estudo"]),
    Ferramenta(
        nome="virar_card",
        descricao="Vira o flashcard da tela e mostra a resposta (\"vira\", \"mostra a resposta\", "
                  "\"não sei\").",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=virar_card, tempo_maximo=5, tags=["estudo"]),
    Ferramenta(
        nome="proximo_card",
        descricao="Pula para o próximo flashcard sem marcar acerto nem erro (\"próximo\", \"pula\").",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=proximo_card, tempo_maximo=5, tags=["estudo"]),
    Ferramenta(
        nome="responder_questao",
        descricao="O usuário respondeu a QUESTÃO de múltipla escolha que está na tela do modo "
                  "estudo: passe o que ele disse (a letra, ex. 'B', o número, ou o texto da "
                  "alternativa; 'não sei' conta como erro). O jogo mostra acerto/erro sozinho.",
        parametros={"type": "object", "properties": {
            "resposta": {"type": "string", "description": "Ex.: 'B', 'a segunda', 'fotossíntese'."},
        }, "required": ["resposta"]},
        nivel=Nivel.LIVRE, funcao=responder_questao, tempo_maximo=5, tags=["estudo"]),
    Ferramenta(
        nome="modo_jogo_estudo",
        descricao="Quem joga o jogo de questões do modo estudo: \"eu\" = o usuário joga pelo "
                  "teclado (\"deixa eu jogar\"); \"atlas\" = você joga sozinho e ele só responde "
                  "falando (\"joga você\").",
        parametros={"type": "object", "properties": {
            "quem": {"type": "string", "enum": ["atlas", "eu"]},
        }, "required": ["quem"]},
        nivel=Nivel.LIVRE, funcao=modo_jogo_estudo, tempo_maximo=5, tags=["estudo"]),
    Ferramenta(
        nome="mostrar_cards",
        descricao="Mostra o flashcard simples no lugar do jogo (\"mostra os cards\"); "
                  "liga=false volta para o jogo de questões (\"volta pro jogo\").",
        parametros={"type": "object", "properties": {
            "liga": {"type": "boolean"},
        }, "required": []},
        nivel=Nivel.LIVRE, funcao=mostrar_cards, tempo_maximo=5, tags=["estudo"]),
    Ferramenta(
        nome="listar_flashcards",
        descricao="Diz quais baralhos de flashcards existem e quantos cards vencem hoje.",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=listar_flashcards, tempo_maximo=5,
        tags=["estudo"]),
]
