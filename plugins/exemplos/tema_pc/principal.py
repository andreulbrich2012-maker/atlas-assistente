# SPDX-License-Identifier: MIT
"""Plugin Tema do PC (só Linux com GNOME): troca o modo claro/escuro e a cor de destaque do
sistema pela paleta escolhida, só com gsettings (sem sudo, só no usuário).

Antes da PRIMEIRA troca, guarda como o PC estava (antes.json na pasta do plugin). "Voltar ao
tema de antes" põe tudo como era, por mais trocas que tenham acontecido no meio.
"""
from __future__ import annotations

import subprocess
import sys

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

INTERFACE = "org.gnome.desktop.interface"
CHAVES = ("color-scheme", "accent-color", "gtk-theme")
# paleta: (nome falado, escuro?, cor de destaque do GNOME 47+)
PALETAS = {
    "gotinha": ("as cores da gotinha", True, "pink"),
    "estudo": ("o modo estudo", True, "red"),
    "ceu": ("o céu", False, "blue"),
    "noite": ("a noite", True, "purple"),
    "floresta": ("a floresta", False, "green"),
    "sol": ("o sol", False, "orange"),
    "escuro": ("o modo escuro", True, None),
    "claro": ("o modo claro", False, None),
}


def gsettings(*args: str) -> tuple[bool, str]:
    """Roda o gsettings do usuário (os testes trocam esta função)."""
    try:
        r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
        return r.returncode == 0, r.stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


def disponivel() -> str | None:
    """None se dá para mudar o tema; senão a frase explicando por quê não."""
    if not sys.platform.startswith("linux"):
        return "Trocar o tema do PC só funciona no Linux."
    ok, _ = gsettings("get", INTERFACE, "color-scheme")
    if not ok:
        return "Trocar o tema só funciona no GNOME."
    return None


def _tem_chave(chave: str) -> bool:
    ok, saida = gsettings("list-keys", INTERFACE)
    return ok and chave in saida.split()


def _ler() -> dict:
    estado = {}
    for chave in CHAVES:
        ok, valor = gsettings("get", INTERFACE, chave)
        if ok:
            estado[chave] = valor.strip().strip("'")
    return estado


def _guardar_antes():
    if not plugin.config.ler("antes"):
        plugin.config.salvar(antes=_ler())


def aplicar(paleta: str) -> Resultado:
    erro = disponivel()
    if erro:
        return Resultado(False, erro)
    nome, escuro, destaque = PALETAS[paleta]
    _guardar_antes()
    feitos = gsettings("set", INTERFACE, "color-scheme", "prefer-dark" if escuro else "default")[0]
    gsettings("set", INTERFACE, "gtk-theme", "Adwaita-dark" if escuro else "Adwaita")
    cor_ok = True
    if destaque:
        cor_ok = _tem_chave("accent-color") and gsettings("set", INTERFACE, "accent-color", destaque)[0]
    if not feitos:
        return Resultado(False, "O GNOME não deixou trocar o tema.")
    plugin.config.salvar(atual=paleta)
    extra = "" if cor_ok else " A cor de destaque precisa do GNOME 47 ou mais novo."
    return Resultado(True, f"Pronto, o PC está com {nome}.{extra}", verificado=True)


@plugin.ferramenta(
    descricao=("Muda o tema do computador (modo claro/escuro e cor de destaque do GNOME) para uma "
               "paleta: gotinha (cores do Atlas), estudo, ceu, noite, floresta, sol, ou só "
               "escuro/claro. Sem paleta, usa a preferida. Dá para voltar ao de antes."),
    parametros={"paleta": {"type": "string", "enum": list(PALETAS)}},
    nivel="avisa")
def mudar_tema_pc(paleta: str = "") -> Resultado:
    paleta = paleta if paleta in PALETAS else plugin.configuracao("paleta", "gotinha")
    return aplicar(paleta)


def restaurar() -> Resultado:
    antes = plugin.config.ler("antes")
    if not antes:
        return Resultado(False, "O tema já é o de antes: eu não tinha mudado nada.")
    erro = disponivel()
    if erro:
        return Resultado(False, erro)
    for chave, valor in antes.items():
        if chave in CHAVES and (chave != "accent-color" or _tem_chave(chave)):
            gsettings("set", INTERFACE, chave, valor)
    plugin.config.salvar(antes=None, atual=None)
    return Resultado(True, "Pronto, o tema do PC voltou a ser o de antes.", verificado=True)


@plugin.ferramenta(
    descricao="Volta o tema do computador para como era antes de o Atlas mudar.",
    nivel="avisa")
def voltar_tema_pc() -> Resultado:
    return restaurar()


@plugin.ao_desligar
def _desligar():
    if plugin.configuracao("voltar_ao_desligar", True) and plugin.config.ler("antes"):
        restaurar()

