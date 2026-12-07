"""Plano do Atlas: a conta no servidor do Atlas e a porcentagem de uso do mês.

No modo plano a pessoa não tem chave nenhuma. Os SDKs da Anthropic e do Groq continuam os
mesmos, mas falam com o servidor do Atlas (site/api/proxy.php) no lugar das empresas: aqui só
trocamos ANTHROPIC_BASE_URL / GROQ_BASE_URL e usamos o token da conta no lugar da chave. O
servidor confere o plano, usa a chave do Atlas e soma o custo de cada chamada.

A pessoa nunca vê créditos: só "Uso do mês: 37%" (docs/planos.md). Os avisos de 80% e 100%
saem uma vez por mês cada (funções em ao_passar).

O token fica no .env (ATLAS_PLANO_TOKEN, permissão 600) e nunca aparece na tela nem no log.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import threading
import time
from pathlib import Path

from config import ajustes

log = logging.getLogger("atlas.plano")

SERVIDOR = "https://cartovane.com.br/atlas/api"
PROXY = SERVIDOR + "/proxy.php"
SITE_PLANOS = "https://cartovane.com.br/atlas/#planos"
TERMOS = "https://cartovane.com.br/atlas/termos.html"
CHAVE_TOKEN = "ATLAS_PLANO_TOKEN"
PLANOS = {"1x": "1×", "3x": "3×", "6x": "6×", "10x": "10×"}
LIMIARES = (80, 100)
CONFERIR_A_CADA = 300          # segundos entre uma consulta de uso e outra (depois de usar)

ao_passar: list = []           # funções(porcento: int)
_ultima_conferida = 0.0


class ErroPlano(Exception):
    """Erro com frase pronta para a tela (senha errada, sem internet...)."""


# ------------------------------------------------------------------ estado
def token() -> str:
    return os.environ.get(CHAVE_TOKEN, "").strip()


def ativo() -> bool:
    """O Atlas está pensando pelo plano (modo plano e conta entrada)?"""
    from config import primeiro_uso
    return primeiro_uso.cerebro() == "plano" and bool(token())


def aplicar() -> bool:
    """Modo plano: os SDKs passam a falar com o servidor do Atlas. Roda ao ligar e ao entrar."""
    try:
        if not ativo():
            return False
    except Exception:
        return False
    t = token()
    os.environ["ANTHROPIC_API_KEY"] = t
    os.environ["ANTHROPIC_BASE_URL"] = PROXY
    os.environ["GROQ_API_KEY"] = t
    os.environ["GROQ_BASE_URL"] = PROXY + "/groq"
    return True


def arquivo() -> Path:
    return Path(ajustes.DADOS) / "plano.json"


def ler() -> dict:
    """O último uso visto: {"plano", "porcento", "renova_em_dias", "trabalhos", "quando",
    "avisos": {"2026-12": [80]}}."""
    try:
        d = json.loads(arquivo().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar(d: dict):
    arq = arquivo()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(arq)


# ------------------------------------------------------------------ servidor
def _pedir(acao: str, corpo: dict | None = None, com_token: str | None = None,
           transporte=None) -> dict:
    import httpx
    cab = {"User-Agent": "Atlas"}
    if com_token:
        cab["x-api-key"] = com_token
    url = f"{SERVIDOR}/conta.php?acao={acao}"
    try:
        with httpx.Client(timeout=15, transport=transporte) as http:
            r = http.post(url, json=corpo or {}, headers=cab) if corpo is not None or \
                acao != "uso" else http.get(url, headers=cab)
    except httpx.HTTPError:
        raise ErroPlano("Não consegui falar com o servidor do Atlas. Confira a internet.")
    try:
        d = r.json()
    except ValueError:
        d = {}
    if r.status_code >= 400:
        raise ErroPlano(d.get("erro") or "O servidor do Atlas recusou. Tente de novo.")
    return d


def _guardar_token(t: str):
    from config import primeiro_uso
    primeiro_uso.salvar_chave(CHAVE_TOKEN, t)
    os.environ[CHAVE_TOKEN] = t


def _guardar_uso(d: dict):
    atual = ler()
    atual.update({k: d.get(k) for k in ("plano", "porcento", "renova_em_dias", "trabalhos")})
    atual["quando"] = time.time()
    _gravar(atual)


def criar_conta(email: str, senha: str, nome: str, aceito_termos: bool,
                maior_ou_responsavel: bool, transporte=None) -> dict:
    d = _pedir("criar", {"email": email.strip(), "senha": senha, "nome": nome.strip(),
                         "aceito_termos": bool(aceito_termos),
                         "maior_ou_responsavel": bool(maior_ou_responsavel)},
               transporte=transporte)
    _guardar_token(d["token"])
    _guardar_uso(d)
    return {k: v for k, v in d.items() if k != "token"}


def entrar(email: str, senha: str, transporte=None) -> dict:
    d = _pedir("entrar", {"email": email.strip(), "senha": senha}, transporte=transporte)
    _guardar_token(d["token"])
    _guardar_uso(d)
    return {k: v for k, v in d.items() if k != "token"}


def sair(transporte=None):
    t = token()
    if t:
        try:
            _pedir("sair", {}, com_token=t, transporte=transporte)
        except ErroPlano:
            pass
    from config import primeiro_uso
    primeiro_uso.apagar_chave(CHAVE_TOKEN)
    try:
        arquivo().unlink()
    except OSError:
        pass


def uso(transporte=None) -> dict:
    """Pergunta ao servidor e guarda. Sem conta: ErroPlano."""
    t = token()
    if not t:
        raise ErroPlano("Entre na sua conta do plano.")
    d = _pedir("uso", None, com_token=t, transporte=transporte)
    _guardar_uso(d)
    return d


# ------------------------------------------------------------------ avisos de 80% e 100%
def conferir(transporte=None, hoje: dt.date | None = None) -> int | None:
    """Atualiza o uso e avisa (uma vez por mês) ao passar de 80% e de 100%."""
    try:
        d = uso(transporte)
    except ErroPlano as e:
        log.info("Uso do plano: %s", e)
        return None
    p = int(d.get("porcento") or 0)
    mes = (hoje or dt.date.today()).strftime("%Y-%m")
    estado = ler()
    feitos = estado.setdefault("avisos", {}).setdefault(mes, [])
    novos = [lim for lim in LIMIARES if p >= lim and lim not in feitos]
    if novos:
        feitos.extend(novos)
        estado["avisos"] = {mes: feitos}              # só o mês atual
        _gravar(estado)
        for f in list(ao_passar):
            try:
                f(max(novos))
            except Exception:
                log.exception("aviso do plano")
    return p


def depois_de_usar():
    """Chamado depois de cada conversa: confere o uso de tempos em tempos, sem travar nada."""
    global _ultima_conferida
    if not ativo() or time.time() - _ultima_conferida < CONFERIR_A_CADA:
        return
    _ultima_conferida = time.time()
    threading.Thread(target=conferir, daemon=True, name="uso-plano").start()


# ------------------------------------------------------------------ textos
def frase_do_erro(erro: BaseException) -> str | None:
    """O que o Atlas fala quando o servidor do plano recusa (ou None se não for do plano)."""
    texto = str(erro)
    if "atlas_plano_limite" in texto:
        return ("O uso do plano deste mês acabou. Dá para trocar para um plano maior no site "
                "ou usar a sua própria chave.")
    if "atlas_plano_sem_plano" in texto:
        return "Sua conta ainda não tem um plano. Dá para assinar no site do Atlas."
    if "atlas_plano_sem_trabalhos" in texto:
        return "O plano de um x não faz trabalhos pesados. Dá para trocar de plano no site."
    if "atlas_plano" in texto:
        return "Preciso que você entre de novo na sua conta do plano, nos Ajustes."
    return None


def barra(porcento: int, largura: int = 10) -> str:
    cheio = round(max(0, min(100, porcento)) * largura / 100)
    return "▓" * cheio + "░" * (largura - cheio)


def texto_uso(d: dict | None = None) -> str:
    """'Uso do mês: 37%  ▓▓▓▓░░░░░░  renova em 12 dias'."""
    d = d if d is not None else ler()
    if not d.get("plano"):
        return "Sem plano ainda."
    p = int(d.get("porcento") or 0)
    dias = int(d.get("renova_em_dias") or 0)
    renova = "renova amanhã" if dias <= 1 else f"renova em {dias} dias"
    return f"Uso do mês: {p}%  {barra(p)}  {renova}"
