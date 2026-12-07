"""Agendador: uma thread que DORME até o próximo evento e chama ao_disparar(evento).

Gasta quase zero de CPU: sem eventos, espera para sempre; com eventos, acorda na hora do
próximo (no máximo a cada ESPERA_MAXIMA segundos, para não atrasar depois de uma suspensão
do PC). Quando alguém cria, cancela ou adia um evento, o banco avisa e a thread acorda na hora.

Tudo fica no banco, então sobrevive a reinício. Na partida, o que venceu com o PC desligado
(mais de TOLERANCIA segundos de atraso) é avisado UMA vez, sem som de alarme:
"Enquanto o PC estava desligado, passou o alarme das sete da manhã."

O evento entregue a ao_disparar é um dict com as colunas do banco e mais:
  mensagem   frase pronta para a voz
  perdido    True se venceu com o PC desligado (só avisar, sem tocar o alarme)
  tocar_som  True quando é para tocar o som de alarme (tempo/som.py)
ao_disparar roda na thread do agendador: se for demorar (falar), passe para outra thread.

Tarefas "antes de": antes_de(segundos, filtro, funcao) chama funcao(evento) alguns segundos
ANTES de cada evento que passa no filtro (ex.: o resumo da manhã, 10 min antes do despertador).
Usa o mesmo sono: o agendador acorda no que vier primeiro, evento ou tarefa. Cada tarefa roda
uma vez por (evento, horário); se o evento foi criado em cima da hora, roda na mesma hora.

Rotinas (sem evento no banco, sem som, sem fala): todo_dia(hora, minuto, funcao) e
a_cada(segundos, funcao). Usam o mesmo sono e rodam numa thread própria (podem demorar,
ex.: o diário que chama o Haiku). Servem ao diário (00:05 e conferência de hora em hora).
"""
import logging
import threading
import time

from tempo import banco
from tempo import horas

log = logging.getLogger("atlas.tempo")

TOLERANCIA = 120.0        # atraso que ainda conta como "tocou na hora" (ex.: reinício do serviço)
ESPERA_MAXIMA = 60.0      # só com evento marcado; sem eventos dorme até ser acordado


# ---------------- frases ----------------
def _de(nome: str) -> str:
    """'a pizza' -> 'da pizza'; 'o miojo' -> 'do miojo'; 'bolo' -> 'de bolo'."""
    n = (nome or "").strip()
    for art, contr in (("a ", "da "), ("o ", "do "), ("as ", "das "), ("os ", "dos ")):
        if n.lower().startswith(art):
            return contr + n[len(art):]
    return "de " + n


def _da_hora(d) -> str:
    """'das sete da manhã', 'da uma da tarde', 'do meio-dia', 'da meia-noite'."""
    h = horas.falar_hora(d)
    if h.startswith("meio-dia"):
        return "do " + h
    if h.startswith("meia-noite") or h.startswith("uma"):
        return "da " + h
    return "das " + h


def nome_evento(ev: dict) -> str:
    """Como o evento é chamado numa frase: 'o timer da pizza', 'o alarme das sete da manhã'."""
    quando = horas.de_epoca(ev["quando"])
    texto = (ev.get("texto") or "").strip()
    tipo = ev["tipo"]
    if tipo == "timer":
        return f"o timer {_de(texto)}" if texto else f"o timer de {horas.falar_duracao(ev['duracao'])}"
    if tipo == "alarme":
        return f"o alarme {_da_hora(quando)}" + (f", {texto}" if texto else "")
    if tipo == "lembrete":
        return f"o lembrete {_da_hora(quando)}: {texto}" if texto else f"o lembrete {_da_hora(quando)}"
    return f"o compromisso {_da_hora(quando)}: {texto}" if texto else f"o compromisso {_da_hora(quando)}"


def mensagem_disparo(ev: dict) -> str:
    texto = (ev.get("texto") or "").strip()
    tipo = ev["tipo"]
    if tipo == "timer":
        return f"Acabou o tempo {_de(texto)}." if texto else \
            f"Acabou o timer de {horas.falar_duracao(ev['duracao'])}."
    if tipo == "alarme":
        frase = f"Alarme {_da_hora(horas.de_epoca(ev['quando']))}."
        return frase + (f" {texto[:1].upper()}{texto[1:]}." if texto else "")
    if tipo == "lembrete":
        return f"Lembrete: {texto}." if texto else "Lembrete!"
    return f"Tá na hora: {texto}." if texto else "Tá na hora do seu compromisso."


def mensagem_perdido(ev: dict, agora: float) -> str:
    nome = nome_evento(ev)
    verbo = "acabou" if ev["tipo"] == "timer" else "passou"
    quando = horas.de_epoca(ev["quando"])
    dia = horas.falar_dia(quando, horas.de_epoca(agora))
    extra = f", {dia}" if dia not in ("hoje",) else ""
    return f"Enquanto o PC estava desligado, {verbo} {nome}{extra}."


# ---------------- agendador ----------------
class Agendador:
    def __init__(self, ao_disparar, relogio=time.time):
        self.ao_disparar = ao_disparar
        self.relogio = relogio              # os testes passam um relógio falso
        self._antes: list = []              # (segundos, filtro, funcao)
        self._feitas: set = set()           # (n da tarefa, id do evento, quando) já rodadas
        self._rotinas: list = []            # dicts {nome, proxima, intervalo|hora, funcao}
        self._acordar = threading.Event()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self._trava = threading.Lock()

    def iniciar(self):
        with self._trava:
            if self._thread and self._thread.is_alive():
                return
            self._parar.clear()
            banco.ao_mudar(self.acordar)
            self._thread = threading.Thread(target=self._laco, daemon=True, name="agendador")
            self._thread.start()

    def parar(self, espera: float = 2.0):
        with self._trava:
            banco.sair_de_ao_mudar(self.acordar)
            self._parar.set()
            self._acordar.set()
            t = self._thread
        if t and t is not threading.current_thread():
            t.join(espera)

    def acordar(self):
        """Seguro de qualquer thread: faz o agendador reler o banco agora."""
        self._acordar.set()

    def antes_de(self, segundos: float, filtro, funcao):
        """Chama funcao(evento) 'segundos' antes de cada evento pendente em que filtro(evento)
        é verdadeiro. funcao roda na thread do agendador: se demorar, passe para outra thread.
        segundos pode ser uma função sem argumentos (ex.: o aviso da agenda, que muda no app)."""
        self._antes.append((segundos if callable(segundos) else float(segundos), filtro, funcao))
        self.acordar()

    # ---------------- rotinas ----------------
    def _proxima_diaria(self, hora: int, minuto: int) -> float:
        return horas.proxima_ocorrencia(hora, minuto, 0, depois=horas.de_epoca(self.relogio())).timestamp()

    def todo_dia(self, hora: int, minuto: int, funcao, nome: str = ""):
        """Chama funcao() todo dia às hora:minuto (horário local)."""
        self._rotinas.append({"nome": nome or getattr(funcao, "__name__", "rotina"),
                              "hora": (int(hora), int(minuto)), "funcao": funcao,
                              "proxima": self._proxima_diaria(hora, minuto)})
        self.acordar()

    def a_cada(self, segundos: float, funcao, nome: str = "", ja: bool = False):
        """Chama funcao() a cada 'segundos' (a primeira vez já agora se ja=True)."""
        self._rotinas.append({"nome": nome or getattr(funcao, "__name__", "rotina"),
                              "intervalo": float(segundos), "funcao": funcao,
                              "proxima": self.relogio() + (0 if ja else float(segundos))})
        self.acordar()

    def rodar_rotinas(self, em_thread: bool = True) -> float | None:
        """Roda as rotinas vencidas; devolve quando vence a próxima (ou None)."""
        if not self._rotinas:
            return None
        agora = self.relogio()
        for r in self._rotinas:
            if r["proxima"] > agora:
                continue
            if "intervalo" in r:
                r["proxima"] = agora + r["intervalo"]
            else:
                r["proxima"] = self._proxima_diaria(*r["hora"])
            log.info("rotina: %s", r["nome"])
            if em_thread:
                threading.Thread(target=self._rodar_rotina, args=(r,), daemon=True,
                                 name=f"rotina-{r['nome']}").start()
            else:
                self._rodar_rotina(r)
        return min(r["proxima"] for r in self._rotinas)

    @staticmethod
    def _rodar_rotina(r):
        try:
            r["funcao"]()
        except Exception:
            log.exception("agendador: erro na rotina %s", r["nome"])

    def rodar_antecipadas(self) -> float | None:
        """Roda as tarefas "antes de" que venceram; devolve quando vence a próxima (ou None)."""
        if not self._antes:
            return None
        agora = self.relogio()
        futuros = banco.pendentes(desde=agora)
        proxima = None
        vivas = set()
        for n, (segundos, filtro, funcao) in enumerate(self._antes):
            if callable(segundos):
                try:
                    segundos = float(segundos())
                except Exception:
                    log.exception("agendador: erro lendo a antecedência")
                    continue
            for ev in futuros:
                try:
                    if not filtro(ev):
                        continue
                except Exception:
                    log.exception("agendador: erro no filtro")
                    continue
                chave = (n, ev["id"], ev["quando"])
                vivas.add(chave)
                hora = ev["quando"] - segundos
                if hora > agora:
                    proxima = hora if proxima is None else min(proxima, hora)
                elif chave not in self._feitas:
                    self._feitas.add(chave)
                    log.info("tarefa antes do evento %s", ev["id"])
                    try:
                        funcao(dict(ev))
                    except Exception:
                        log.exception("agendador: erro na tarefa antes do evento")
        self._feitas &= vivas                # esquece os eventos que já passaram
        return proxima

    def _laco(self):
        while not self._parar.is_set():
            self._acordar.clear()           # antes de ler o banco: mudança depois disto acorda
            try:
                self._disparar_vencidos()
                prox = banco.proximo()
                quando = prox["quando"] if prox else None
                for extra in (self.rodar_antecipadas(), self.rodar_rotinas()):
                    if extra is not None:
                        quando = extra if quando is None else min(quando, extra)
            except Exception:
                log.exception("agendador: erro lendo o banco")
                quando = None
                self._parar.wait(5)
            if self._parar.is_set():
                break
            if quando is None:
                self._acordar.wait()
            else:
                self._acordar.wait(max(0.0, min(quando - self.relogio(), ESPERA_MAXIMA)))

    def _disparar_vencidos(self):
        agora = self.relogio()
        for ev in banco.pendentes(ate=agora):
            perdido = agora - ev["quando"] > TOLERANCIA
            if ev["repetir"]:
                q = horas.de_epoca(ev["quando"])
                prox = horas.proxima_ocorrencia(q.hour, q.minute, q.second, horas.dias_de(ev["repetir"]),
                                                depois=horas.de_epoca(agora))
                banco.atualizar(ev["id"], quando=prox.timestamp(), estado="ativo",
                                **({} if perdido else {"disparado_em": agora}))
            else:
                banco.atualizar(ev["id"], estado="disparado",
                                **({} if perdido else {"disparado_em": agora}))
            entregue = dict(ev)
            entregue["perdido"] = perdido
            entregue["tocar_som"] = not perdido
            entregue["mensagem"] = mensagem_perdido(ev, agora) if perdido else mensagem_disparo(ev)
            log.info("evento %s: %s", ev["id"], entregue["mensagem"])
            try:
                self.ao_disparar(entregue)
            except Exception:
                log.exception("agendador: erro no ao_disparar")
