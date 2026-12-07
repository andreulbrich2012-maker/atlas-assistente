"""Notificações do celular no PC: só na memória (RAM), só lidas quando o usuário pede.

O app do celular (LeitorNotificacoes) manda as notificações novas por POST /api/notificacoes
(o mesmo canal com token do resto). Aqui ficam as últimas MAXIMO numa fila em memória —
nada vai para o disco e tudo some quando o Atlas fecha. O Atlas NÃO fala delas sozinho:
a ferramenta notificacoes_do_celular só roda quando o usuário pergunta ("quem me mandou
mensagem?", "chegou algo no WhatsApp?").

Exceção: o Claude Duet (agente proativo da Anthropic no celular) chega marcado
{"origem": "duet", "prioridade": true}, com o texto completo, e vai na hora para
celular/duet.py (guarda as últimas 30 em <DADOS>/duet.json e chama quem anuncia por voz).

Segunda barreira (o celular já filtra): app de banco/senha/autenticador ou texto com cara de
código ("código", "senha", "OTP", números de 4 a 8 dígitos...) perde o conteúdo e vira
"chegou uma notificação do <app>".
"""
import re
import threading
import time
from collections import deque
from datetime import datetime

from executor.contrato import Ferramenta, Nivel, Resultado

MAXIMO = 50
TEXTO_MAXIMO = 200

PACOTES_SENSIVEIS = (
    "br.com.bb.", "com.bb.", "com.itau", "br.com.itau", "com.bradesco", "br.com.bradesco",
    "com.santander", "br.com.santander", "com.nu.production", "br.com.intermedium", "com.c6bank",
    "br.com.caixa", "com.caixa", "com.picpay", "com.mercadopago", "br.com.original", "com.btg",
    "br.com.btg", "com.neon", "br.com.neon", "br.com.sicredi", "br.com.sicoob", "com.pagbank",
    "com.paypal", "com.xp.", "br.com.xp", "com.nubank", "br.com.bancopan", "com.samsung.android.spay",
    "com.google.android.apps.walletnfcrel", "com.x8bit.bitwarden", "com.lastpass",
    "com.agilebits.onepassword", "com.onepassword", "com.dashlane",
    "com.google.android.apps.authenticator", "com.azure.authenticator", "com.authy",
    "com.okta", "com.duosecurity", "proton.android.pass", "com.samsung.android.samsungpass",
)
SENSIVEL = re.compile(
    r"c[oó]digo|senha|\bpin\b|\botp\b|\btoken\b|verifica[çc][ãa]o|autentica|2fa|password|"
    r"passcode|\bcode\b|\b\d{3}[ -]?\d{3}\b|\b\d{4,8}\b",
    re.IGNORECASE,
)


# Duet: só esconde o que parece mesmo código/senha (o texto do Duet é para ser ouvido inteiro)
CODIGO_DUET = re.compile(
    r"c[oó]digo de (verifica|acesso|seguran|login)|senha|\botp\b|password|passcode|2fa|"
    r"verification code|\b\d{6}\b|\b\d{3}[ -]\d{3}\b",
    re.IGNORECASE,
)
DUET_MAXIMO = 2000


def eh_duet(item: dict) -> bool:
    """Notificação do Claude Duet? O celular já marca (origem "duet"); por garantia, também
    pelo pacote (com.anthropic.*) ou por "duet" no pacote/app."""
    if str(item.get("origem") or "").lower() == "duet":
        return True
    pacote = str(item.get("pacote") or "").lower()
    app = str(item.get("app") or "").lower()
    return pacote.startswith("com.anthropic") or "duet" in pacote or "duet" in app


def _curto(valor, limite: int = TEXTO_MAXIMO) -> str:
    texto = re.sub(r"\s+", " ", str(valor or "")).strip()
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


def eh_sensivel(pacote: str, titulo: str, texto: str) -> bool:
    pacote = (pacote or "").lower()
    if any(pacote.startswith(p) for p in PACOTES_SENSIVEIS) or "keepass" in pacote:
        return True
    return bool(SENSIVEL.search(titulo or "") or SENSIVEL.search(texto or ""))


def limpar(item: dict, agora: float | None = None) -> dict | None:
    """Normaliza o que veio do celular; None se não dá para usar."""
    if not isinstance(item, dict):
        return None
    pacote = _curto(item.get("pacote"), 120)
    app = _curto(item.get("app"), 60) or pacote
    if not app:
        return None
    duet = eh_duet(item)
    if duet:
        titulo, texto = _curto(item.get("titulo")), _curto(item.get("texto"), DUET_MAXIMO)
        sensivel = bool(item.get("sensivel")) or bool(CODIGO_DUET.search(titulo) or CODIGO_DUET.search(texto))
    else:
        titulo, texto = _curto(item.get("titulo")), _curto(item.get("texto"))
        sensivel = bool(item.get("sensivel")) or eh_sensivel(pacote, titulo, texto)
    if sensivel:
        titulo = texto = ""
    agora = time.time() if agora is None else agora
    try:
        quando = float(item.get("quando"))
    except (TypeError, ValueError):
        quando = agora
    if not (0 < quando <= agora + 300):          # relógio do celular doido: usa a hora que chegou
        quando = agora
    n = {"app": app, "pacote": pacote, "titulo": titulo, "texto": texto, "quando": quando,
         "sensivel": sensivel}
    if duet:
        n.update(origem="duet", prioridade=True)
    return n


class CaixaNotificacoes:
    """As últimas MAXIMO notificações, só em memória. Segura para várias threads."""

    def __init__(self, maximo: int = MAXIMO):
        self._fila = deque(maxlen=maximo)
        self._trava = threading.Lock()

    def guardar(self, itens) -> int:
        limpos = [n for n in (limpar(i) for i in (itens or [])) if n]
        with self._trava:
            self._fila.extend(limpos)
        # o Duet é a exceção: avisa na hora (celular/duet.py guarda e chama quem anuncia)
        for n in limpos:
            if n.get("origem") == "duet":
                from celular import duet
                duet.ao_receber(n)
        return len(limpos)

    def listar(self, app: str | None = None) -> list:
        with self._trava:
            lista = list(self._fila)
        if app:
            alvo = app.strip().lower()
            lista = [n for n in lista if alvo in n["app"].lower() or alvo in n["pacote"].lower()]
        return sorted(lista, key=lambda n: n["quando"], reverse=True)

    def __len__(self):
        with self._trava:
            return len(self._fila)

    def limpar(self):
        with self._trava:
            self._fila.clear()


def _hora(quando: float, agora: float) -> str:
    d = datetime.fromtimestamp(quando)
    if agora - quando < 3600:
        minutos = max(1, int((agora - quando) // 60))
        return "agora há pouco" if agora - quando < 60 else f"há {minutos} min"
    if datetime.fromtimestamp(agora).date() == d.date():
        return f"às {d:%H:%M}"
    return f"em {d:%d/%m} às {d:%H:%M}"


def frase(n: dict, agora: float | None = None) -> str:
    agora = time.time() if agora is None else agora
    quando = _hora(n["quando"], agora)
    if n["sensivel"] or not (n["titulo"] or n["texto"]):
        return f"chegou uma notificação do {n['app']} {quando}"
    corpo = ": ".join(p for p in (n["titulo"], n["texto"]) if p)
    return f"{n['app']}, {quando} — {corpo}"


_INICIO = time.time()                    # só chega o que o celular mandar depois de o Atlas abrir


def _desde(agora: float | None = None) -> str:
    """Desde quando o Atlas está olhando. Se ele acabou de abrir, "nada" quer dizer pouco: avisa."""
    seg = (time.time() if agora is None else agora) - _INICIO
    if seg < 600:
        return (f"nos {max(1, int(seg // 60))} min desde que o Atlas abriu. Como ele acabou de "
                "abrir, pode ter coisa de antes que eu não vi")
    return "desde " + time.strftime("%H:%M", time.localtime(_INICIO)) + ", quando o Atlas abriu"


def resumir(lista: list, app: str | None = None, quantas: int = 8, agora: float | None = None) -> str:
    if not lista:
        desde = _desde(agora)
        if app:
            return f"Não chegou nenhuma notificação do {app} {desde}."
        return f"Não chegou nenhuma notificação no celular {desde}."
    mostradas = lista[:quantas]
    partes = "; ".join(frase(n, agora) for n in mostradas)
    resto = len(lista) - len(mostradas)
    extra = f" E mais {resto} antes dessas." if resto > 0 else ""
    total = "1 notificação" if len(lista) == 1 else f"{len(lista)} notificações"
    return f"{total} recentes, da mais nova para a mais velha: {partes}.{extra}"


# ---------------------------------------------------------------- ferramenta do Haiku
def notificacoes_do_celular(app: str | None = None) -> Resultado:
    from celular.servidor import servidor_atual
    s = servidor_atual()
    if s is None:
        return Resultado(False, "O servidor do celular não está ligado agora.")
    lista = s.notificacoes.listar(app or None)
    return Resultado(True, resumir(lista, app or None),
                     dados=[{k: n[k] for k in ("app", "titulo", "texto", "quando", "sensivel")}
                            for n in lista[:20]])


FERRAMENTAS = [
    Ferramenta(
        nome="notificacoes_do_celular",
        descricao="Lê as notificações recentes que chegaram no celular do usuário (WhatsApp, SMS, "
                  "e-mail...): app, quem mandou, o texto curto e a hora. Use SÓ quando ele "
                  "perguntar, ex.: 'quem me mandou mensagem?', 'chegou algo no WhatsApp?', "
                  "'tem notificação no celular?'. Nunca leia sem ele pedir. Banco, senhas e "
                  "códigos vêm sem conteúdo: diga só que chegou uma notificação daquele app.",
        parametros={"type": "object",
                    "properties": {"app": {"type": "string",
                                           "description": "Filtra por app (ex.: 'WhatsApp', "
                                                          "'Gmail'). Vazio = todas."}},
                    "required": []},
        nivel=Nivel.LIVRE, funcao=notificacoes_do_celular, tempo_maximo=5, tags=["celular"]),
]
