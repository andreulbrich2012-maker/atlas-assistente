# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Acessibilidade (Linux com GNOME, só gsettings do usuário, sem senha).

Letras, cursor, alto contraste, lupa, leitor de tela Orca e teclas de aderência. Antes da
PRIMEIRA mudança de cada chave, guarda o valor antigo (antes.json); "volta ao normal" e
desligar o plugin põem tudo como era.
Modo só voz: filtro do prompt para o Atlas descrever em voz e nunca mandar olhar a tela.
Ler o que está na tela já é do Atlas (ler_janela) e do plugin Controle do PC (explicar_tela).
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

# recurso -> (schema, chave)
CHAVES = {
    "letras": ("org.gnome.desktop.interface", "text-scaling-factor"),
    "cursor": ("org.gnome.desktop.interface", "cursor-size"),
    "contraste": ("org.gnome.desktop.a11y.interface", "high-contrast"),
    "lupa": ("org.gnome.desktop.a11y.applications", "screen-magnifier-enabled"),
    "zoom": ("org.gnome.desktop.a11y.magnifier", "mag-factor"),
    "leitor": ("org.gnome.desktop.a11y.applications", "screen-reader-enabled"),
    "aderencia": ("org.gnome.desktop.a11y.keyboard", "stickykeys-enable"),
}
LETRAS = [1.0, 1.25, 1.5, 1.75, 2.0]
CURSORES = [24, 32, 48, 64, 96]
SO_VOZ = ("\n\n[Acessibilidade: modo só voz] O usuário está usando o PC só pela voz. Descreva "
          "em palavras o que aparece e o que você fez; nunca diga 'olha na tela', 'veja aqui' "
          "nem dependa de cor ou posição. Leia números e nomes por inteiro.")


def gsettings(*args: str) -> tuple[bool, str]:
    """gsettings do usuário (os testes trocam esta função)."""
    try:
        r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
        return r.returncode == 0, r.stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


_trava = threading.Lock()


def _arquivo():
    return plugin.pasta / "antes.json"


def _antes() -> dict:
    try:
        d = json.loads(_arquivo().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def ler(recurso: str) -> str | None:
    ok, valor = gsettings("get", *CHAVES[recurso])
    return valor if ok else None


def mudar(recurso: str, valor) -> bool:
    """Grava a chave, guardando o valor de antes na primeira vez."""
    valor = ("true" if valor else "false") if isinstance(valor, bool) else str(valor)
    with _trava:
        antes = _antes()
        if recurso not in antes:
            atual = ler(recurso)
            if atual is None:
                return False
            antes[recurso] = atual
            _arquivo().write_text(json.dumps(antes), encoding="utf-8")
    ok, _ = gsettings("set", *CHAVES[recurso], valor)
    return ok


def disponivel() -> str | None:
    if not sys.platform.startswith("linux"):
        return "Isso só funciona no Linux por enquanto."
    if ler("letras") is None:
        return "Isso só funciona no GNOME."
    return None


def _num(txt: str | None, padrao: float) -> float:
    try:
        return float((txt or "").split()[-1])
    except (ValueError, IndexError):
        return padrao


def _passo(lista: list, atual: float, acao: str):
    if acao == "normal":
        return lista[0]
    if acao == "maior":
        return next((v for v in lista if v > atual + 1e-6), lista[-1])
    return next((v for v in reversed(lista) if v < atual - 1e-6), lista[0])


@plugin.ferramenta(
    descricao="Deixa as letras (o texto de tudo no PC) ou o cursor do mouse maiores, menores ou "
              "no normal ('aumenta as letras', 'não estou enxergando o mouse', 'letra normal').",
    parametros={"o_que": {"type": "string", "enum": ["letras", "cursor"]},
                "acao": {"type": "string", "enum": ["maior", "menor", "normal"]}},
    obrigatorios=["o_que", "acao"], tempo_maximo=8)
def tamanho_na_tela(o_que: str, acao: str) -> Resultado:
    erro = disponivel()
    if erro:
        return Resultado(False, erro)
    if o_que == "cursor":
        atual = _num(ler("cursor"), 24)
        novo = int(_passo(CURSORES, atual, acao))
        if novo == atual:
            return Resultado(True, "O cursor já está no " + ("maior tamanho." if acao == "maior"
                                                             else "tamanho normal."))
        mudar("cursor", novo)
        return Resultado(True, "Pronto, cursor " + {"maior": "maior.", "menor": "menor.",
                                                    "normal": "no normal."}[acao],
                         verificado=True)
    atual = _num(ler("letras"), 1.0)
    novo = _passo(LETRAS, atual, acao)
    if abs(novo - atual) < 1e-6:
        return Resultado(True, "As letras já estão no " + ("maior tamanho." if acao == "maior"
                                                          else "tamanho normal."))
    mudar("letras", novo)
    pct = round(novo * 100)
    return Resultado(True, f"Pronto, letras em {pct}%." if pct != 100 else
                     "Pronto, letras no tamanho normal.", verificado=True)


NOMES = {"contraste": "o alto contraste", "lupa": "a lupa", "leitor": "o leitor de tela",
         "aderencia": "as teclas de aderência"}


@plugin.ferramenta(
    descricao="Liga ou desliga um recurso de acessibilidade do PC: contraste (alto contraste), "
              "lupa (aumenta a parte da tela perto do mouse; zoom de 1.5 a 5), leitor (Orca, que "
              "lê em voz o que está na tela) ou aderencia (teclas de aderência: Ctrl, Shift e Alt "
              "ficam presos, para atalhos com uma mão).",
    parametros={"recurso": {"type": "string", "enum": list(NOMES)},
                "ligar": {"type": "boolean"},
                "zoom": {"type": "number", "minimum": 1.5, "maximum": 5}},
    obrigatorios=["recurso", "ligar"], tempo_maximo=8)
def acessibilidade(recurso: str, ligar: bool, zoom: float = 0) -> Resultado:
    erro = disponivel()
    if erro:
        return Resultado(False, erro)
    if recurso == "lupa" and zoom:
        mudar("zoom", round(min(5.0, max(1.5, float(zoom))), 2))
    if not mudar(recurso, bool(ligar)):
        return Resultado(False, f"Este PC não tem {NOMES[recurso]}.")
    msg = f"{'Liguei' if ligar else 'Desliguei'} {NOMES[recurso]}."
    if recurso == "lupa" and ligar:
        msg += " Para tirar, é só pedir para desligar a lupa."
    if recurso == "leitor" and ligar:
        msg += " Ele vai falar junto comigo; para desligar, Super+Alt+S."
    return Resultado(True, msg, verificado=True)


def restaurar() -> int:
    """Põe tudo como era antes do plugin. Devolve quantas chaves voltaram."""
    with _trava:
        antes = _antes()
        voltaram = sum(gsettings("set", *CHAVES[r], v)[0] for r, v in antes.items() if r in CHAVES)
        _arquivo().write_text("{}", encoding="utf-8")
    return voltaram


@plugin.ferramenta(
    descricao="Volta a tela ao normal: desfaz tudo que o plugin de acessibilidade mudou (letras, "
              "cursor, contraste, lupa, leitor, teclas de aderência).",
    tempo_maximo=8)
def acessibilidade_normal() -> Resultado:
    n = restaurar()
    if not n:
        return Resultado(True, "Já está tudo como era.")
    return Resultado(True, "Pronto, voltei tudo como era.", verificado=True)


# ------------------------------------------------------------------ modo só voz
_so_voz = {"ligado": False}


@plugin.filtro("prompt")
def no_prompt(prompt: str) -> str:
    return prompt + SO_VOZ if _so_voz["ligado"] else prompt


@plugin.ferramenta(
    descricao="Liga ou desliga o modo só voz: o usuário não está olhando a tela (ou não "
              "consegue), então o Atlas descreve tudo falando ('modo só voz', 'não estou vendo "
              "a tela').",
    parametros={"ligar": {"type": "boolean"}}, obrigatorios=["ligar"], tempo_maximo=3)
def modo_so_voz(ligar: bool) -> Resultado:
    _so_voz["ligado"] = bool(ligar)
    if ligar:
        return Resultado(True, "Modo só voz ligado: vou descrever tudo falando.", verificado=True)
    return Resultado(True, "Modo só voz desligado.", verificado=True)


@plugin.ao_ligar
def _ligar():
    _so_voz["ligado"] = bool(plugin.configuracao("so_voz", False))


@plugin.ao_mudar_configuracoes
def _mudou(config: dict):
    _so_voz["ligado"] = bool(config.get("so_voz", False))


@plugin.ao_desligar
def _desligar():
    _so_voz["ligado"] = False
    if plugin.configuracao("voltar_ao_desligar", True):
        restaurar()
