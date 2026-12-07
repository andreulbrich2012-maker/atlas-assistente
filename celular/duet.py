"""Mensagens do Claude Duet (agente proativo da Anthropic no celular do usuário).

É a EXCEÇÃO à regra das notificações ("só lê quando pedirem"): o celular marca as
notificações do Duet com {"origem": "duet", "prioridade": true} e manda o texto completo
(só some o conteúdo se parecer código/senha). Aqui:

  * guarda as últimas MAXIMO em <DADOS>/duet.json (só texto e hora);
  * chama os ouvintes registrados com ouvir(callback) — o núcleo (ou outro módulo) liga o
    anúncio por voz assim:   from celular import duet; duet.ouvir(lambda m: falar(m["texto"]))

ao_receber(mensagem) é chamado pelo servidor do celular (celular/notificacoes.py) a cada
mensagem nova do Duet. mensagem = {"titulo", "texto", "quando" (epoch s), "sensivel"}.
Os ouvintes rodam na thread do pedido HTTP: devem ser rápidos (ou abrir a própria thread).
"""
import json
import logging
import threading
from pathlib import Path

log = logging.getLogger("atlas.celular")

MAXIMO = 30
_ouvintes: list = []
_trava = threading.Lock()
_pasta: Path | None = None


def definir_pasta(pasta) -> None:
    """Para os testes (e para quem quiser outra pasta); o padrão é config.ajustes.DADOS."""
    global _pasta
    _pasta = Path(pasta) if pasta is not None else None


def arquivo() -> Path:
    if _pasta is not None:
        return _pasta / "duet.json"
    from config import ajustes
    return Path(ajustes.DADOS) / "duet.json"


def ouvir(callback) -> None:
    """Registra quem quer saber das mensagens novas do Duet (ex.: anunciar por voz)."""
    with _trava:
        if callback not in _ouvintes:
            _ouvintes.append(callback)


def parar_de_ouvir(callback) -> None:
    with _trava:
        if callback in _ouvintes:
            _ouvintes.remove(callback)


def ultimas() -> list:
    """As mensagens guardadas, da mais velha para a mais nova: [{"texto", "quando"}]."""
    try:
        dados = json.loads(arquivo().read_text(encoding="utf-8"))
        return [m for m in dados if isinstance(m, dict) and "texto" in m][-MAXIMO:]
    except FileNotFoundError:
        return []
    except Exception:
        log.exception("duet.json ilegível; começando do zero")
        return []


def _guardar(texto: str, quando: float) -> None:
    lista = ultimas()
    lista.append({"texto": texto, "quando": quando})
    caminho = arquivo()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".json.tmp")
    temporario.write_text(json.dumps(lista[-MAXIMO:], ensure_ascii=False, indent=1), encoding="utf-8")
    temporario.replace(caminho)


def ao_receber(mensagem: dict) -> None:
    """Chegou mensagem do Duet: guarda (texto e hora) e avisa os ouvintes."""
    titulo = (mensagem.get("titulo") or "").strip()
    texto = (mensagem.get("texto") or "").strip()
    if mensagem.get("sensivel"):
        texto = "O Duet mandou uma mensagem com um código ou senha; veja no celular."
    elif not texto:
        texto = titulo
    if not texto:
        return
    mensagem = {**mensagem, "texto": texto}
    with _trava:
        try:
            _guardar(texto, float(mensagem.get("quando") or 0))
        except Exception:
            log.exception("Não consegui guardar a mensagem do Duet")
        ouvintes = list(_ouvintes)
    for cb in ouvintes:
        try:
            cb(mensagem)
        except Exception:
            log.exception("Ouvinte do Duet falhou")
