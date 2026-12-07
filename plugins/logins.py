"""Logins que faltam: quais plugins LIGADOS ainda precisam que a pessoa entre na conta.

O app mostra uma bolinha com o número na aba Plugins e uma lista "Faça login nos que
precisam", com um botão por plugin. Cada botão abre só a página de login do serviço: a pessoa
digita e-mail e senha direto lá. Nada passa pelo Atlas; o token fica só neste PC.

Três jeitos de faltar login:
  - MCP pela ponte (Canva, Notion, Google...): a conta OAuth ainda não tem token;
  - MCP pela ponte com token colado (GitHub): sem o token o plugin nem liga;
  - campo de login marcado `necessario = true` no plugin.toml e ainda não conectado.

Jeitos fáceis de entrar:
  - GitHub: se o `gh` deste PC já está entrado, usa essa conta (um clique, sem copiar nada);
  - OAuth (ponte ou campo oauth): abre o navegador, a pessoa entra e toca em Permitir.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from executor.contrato import Resultado
from plugins import segredos

PONTE = Path(__file__).parent / "exemplos" / "qualquer_mcp"


def _ponte_mod():
    if str(PONTE) not in sys.path:
        sys.path.insert(0, str(PONTE))
    import ponte
    return ponte


@contextmanager
def _ambiente(env: dict):
    antes = {k: os.environ.get(k) for k in env}
    os.environ.update({k: v for k, v in env.items() if v})
    try:
        yield
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _montar_ponte(car, info, abrir=None):
    """A mesma ponte que o Atlas sobe para o plugin (mesmos argumentos e pasta de dados)."""
    m = info.mcp or {}
    args = [str(a) for a in m.get("args") or []]
    if not any(a.endswith("ponte.py") for a in args):
        return None
    config = car.config_de(info.nome)
    r = lambda v: car._resolver(info, config, v)                 # noqa: E731
    lista = [r(a) for a in args]
    lista = lista[next(i for i, a in enumerate(lista) if a.endswith("ponte.py")) + 1:]
    env = {k: r(v) for k, v in (m.get("env") or {}).items()}
    ponte = _ponte_mod()
    with _ambiente(env):
        try:
            return ponte.montar(lista, abrir=abrir)
        except SystemExit:
            return None


def _gh_token() -> str:
    if not shutil.which("gh"):
        return ""
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    t = (r.stdout or "").strip()
    return t if r.returncode == 0 and t.startswith(("gho_", "ghp_", "github_pat_", "ghu_")) else ""


def pendentes(car, lista: list | None = None, salvos: dict | None = None) -> list:
    """[{"nome", "servico", "como", "titulo", "icone"}] dos plugins ligados sem login.
    como: "oauth_ponte" | "token_ponte" | "oauth" | "token"."""
    from plugins import carregador as mod, grupos
    lista = car.lista() if lista is None else lista
    salvos = mod._prefs() if salvos is None else salvos
    faltam = []
    for x in lista:
        nome = x["nome"]
        if not (salvos.get(nome) or {}).get("ligado") and not x.get("obrigatorio"):
            continue
        info = car._info(nome)
        if info is None:
            continue
        base = {"nome": nome, "titulo": grupos.titulo(nome), "icone": grupos.icone(nome)}
        if info.mcp:
            try:
                p = _montar_ponte(car, info)
            except Exception:                 # noqa: BLE001 — sem a ponte, sem aviso
                p = None
            if p is not None:
                vistos = set()
                for c in p.conexoes:
                    if c.token or c.grupo in vistos:
                        continue
                    vistos.add(c.grupo)
                    if c.pode_entrar():
                        if not (c.conta and c.conta.info.get("access_token")) and not c.precisa_app:
                            faltam.append({**base, "servico": c.grupo, "como": "oauth_ponte",
                                           "conexao": c.nome})
                    elif c.url and c.ajuda:
                        servico = next((cp["servico"] for cp in info.configuracoes
                                        if cp["tipo"] == "login" and cp["servico"] == c.id),
                                       c.id)
                        faltam.append({**base, "servico": servico, "como": "token_ponte",
                                       "conexao": c.nome, "ajuda": c.ajuda})
        for cp in info.configuracoes:
            if cp["tipo"] != "login" or not cp.get("necessario"):
                continue
            if segredos.conectado(nome, cp["servico"]):
                continue
            faltam.append({**base, "servico": cp["servico"],
                           "como": "oauth" if cp.get("oauth") else "token",
                           "conexao": cp.get("titulo", ""), "ajuda": cp.get("ajuda", "")})
    return faltam + _whatsapp_pendente(salvos)


# WhatsApp Web no Chrome do Atlas: conectado = o Atlas viu a lista de conversas (marca salva
# pelo navegador). O tamanho da pasta não serve: só a tela do QR já guarda vários MB.
def whatsapp_conectado() -> bool:
    try:
        from executor.ferramentas import navegador
        return navegador.whatsapp_conectado()
    except Exception:                         # noqa: BLE001
        return False


def _whatsapp_pendente(salvos: dict) -> list:
    if not (salvos.get("navegador") or {}).get("ligado") or whatsapp_conectado():
        return []
    return [{"nome": "navegador", "servico": "whatsapp", "como": "whatsapp",
             "titulo": "WhatsApp", "icone": "💬", "conexao": "WhatsApp"}]


def jeito_facil(p: dict) -> str:
    """O texto do botão (e se dá para entrar com um clique)."""
    if p["servico"] == "github" and _gh_token():
        return "Usar a conta do GitHub deste PC"
    if p["como"] == "whatsapp":
        return "Mostrar o QR do WhatsApp"
    if p["como"] in ("oauth_ponte", "oauth"):
        return f"Entrar no {p['conexao'] or p['titulo']}"
    return ""


def abrir_no_atlas(url: str) -> bool:
    """A página de login numa janelinha do Chrome do Atlas (sem abas nem barra de endereço).
    Sem o Chrome, cai no navegador do sistema."""
    try:
        from executor.ferramentas import navegador
        if navegador.janela_login(url):
            return True
    except Exception:                         # noqa: BLE001
        pass
    return webbrowser.open(url)


def _fechar_janelas(contendo: str = "127.0.0.1:"):
    try:
        from executor.ferramentas import navegador
        navegador.fechar_janelas_login(contendo)
    except Exception:                         # noqa: BLE001
        pass


def entrar(car, p: dict, abrir=None) -> Resultado:
    """Faz o login de um pendente (bloqueia até a pessoa voltar do navegador: use thread)."""
    res = _entrar(car, p, abrir or abrir_no_atlas)
    if p["como"] in ("oauth", "oauth_ponte"):
        _fechar_janelas()
    return res


def entrar_em_todas(car, pend: list, abrir=None, ao_mudar=None) -> list:
    """Um depois do outro: abre o login do 1º, espera a pessoa entrar, passa para o próximo.
    ao_mudar(i, total, item, fase) avisa o app ("entrando" / "pronto" / "erro").
    Os que só se resolvem colando chave ficam de fora. Devolve os nomes que entraram."""
    feitos = []
    fila = [p for p in pend if jeito_facil(p)]
    for i, p in enumerate(fila):
        if ao_mudar:
            ao_mudar(i, len(fila), p, "entrando")
        res = entrar(car, p, abrir)
        if ao_mudar:
            ao_mudar(i, len(fila), p, "pronto" if res.ok else "erro")
        if res.ok:
            feitos.append(p["nome"])
    return feitos


def _pronto_agora() -> bool:
    from executor.ferramentas import navegador
    return navegador.whatsapp_pronto_agora()


def _entrar_whatsapp(abrir, tempo: float = 240.0) -> Resultado:
    """Abre o WhatsApp Web na janelinha: a pessoa escaneia o QR com o celular (WhatsApp →
    Aparelhos conectados). Espera a conversa começar a ser salva e fecha a janelinha."""
    import time
    abrir("https://web.whatsapp.com")
    limite = time.time() + tempo
    time.sleep(6)                             # deixa a página do QR abrir
    while time.time() < limite:
        if _pronto_agora():
            time.sleep(8)                     # deixa terminar de baixar as conversas
            _fechar_janelas("web.whatsapp.com")
            return Resultado(True, "Pronto: o WhatsApp está conectado no Atlas.", verificado=True)
        time.sleep(4)
    return Resultado(False, "Não vi o WhatsApp conectar. Tente de novo.")


def _entrar(car, p: dict, abrir) -> Resultado:
    if p["como"] == "whatsapp":
        return _entrar_whatsapp(abrir)
    if p["servico"] == "github":
        t = _gh_token()
        if t:
            res = car.guardar_token(p["nome"], "github", t)
            if res.ok:
                return Resultado(True, "Pronto: o Atlas usa a sua conta do GitHub.", verificado=True)
            return res
    if p["como"] == "oauth":
        return car.entrar(p["nome"], p["servico"], abrir=abrir)
    if p["como"] == "oauth_ponte":
        info = car._info(p["nome"])
        ponte = _montar_ponte(car, info, abrir=abrir)
        if ponte is None:
            return Resultado(False, "Não deu para abrir o login agora.")
        conta = ponte.contas.get(p["servico"])
        if conta is None:
            return Resultado(False, "Esse plugin não tem login pelo navegador.")
        try:
            conta.entrar()
        except Exception as e:                # noqa: BLE001
            return Resultado(False, str(e) or "O login não terminou.")
        return Resultado(True, f"Pronto, entrou no {p['conexao'] or p['titulo']}.", verificado=True)
    return Resultado(False, "Esse precisa colar a chave em Configurar.")
