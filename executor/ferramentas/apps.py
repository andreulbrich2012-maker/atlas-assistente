"""Abrir e fechar programas pelo nome falado ("abre a calculadora", "fecha o Discord").

A lista de programas vem da camada de plataforma (atalhos .desktop no Linux, Menu Iniciar no
Windows) e aqui só escolhemos o que mais parece com o nome dito (sem acento, aceitando nome
em português e palavras-chave).
"""
import difflib
import time
from pathlib import Path

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import normalizar
from plataforma import apps as plat_apps
from plataforma import sistema as plat_sistema

# Nomes em português que o sistema não traz: falado (sem acento) -> nomes/IDs procurados.
APELIDOS = plat_apps.apelidos()

# Apps favoritos do usuário (plugin "controle_pc" → configurações): falado (normalizado) ->
# nomes/IDs procurados. Vêm antes dos APELIDOS.
FAVORITOS: dict = {}

# O Chrome do Atlas (perfil próprio) não é o Chrome do usuário: fechar_app nunca mexe nele
PERFIL_ATLAS = str(Path.home() / ".atlas" / "navegador")

MINIMO = 0.6        # nota mínima para aceitar um app

_cache = {"quando": 0.0, "apps": []}


def listar_apps(pastas=None) -> list:
    """Lista de apps: {id, nome, nomes (normalizados), exec, arquivo}. Guardada 60 s."""
    if pastas is None and time.time() - _cache["quando"] < 60:
        return _cache["apps"]
    apps = plat_apps.listar_apps(pastas)
    if pastas is None:
        _cache.update(quando=time.time(), apps=apps)
    return apps


def _parecido(pedido: str, nomes) -> float:
    melhor = 0.0
    for n in nomes:
        if pedido == n:
            return 1.0
        if n.startswith(pedido) or pedido.startswith(n):
            melhor = max(melhor, 0.9)
        elif f" {pedido} " in f" {n} ":
            melhor = max(melhor, 0.85)
        melhor = max(melhor, difflib.SequenceMatcher(None, pedido, n).ratio())
    return melhor


def _nota(pedido: str, app: dict) -> float:
    # o nome do app vale mais que o nome genérico ("Text Editor" do VS Code)
    melhor = max(_parecido(pedido, app["nomes"]),
                 0.9 * _parecido(pedido, app.get("genericos", ())))
    if pedido in app["chaves"]:
        melhor = max(melhor, 0.75)
    return melhor


def achar_app(nome: str, apps=None):
    """Devolve (app, nota) do app que mais parece com o nome falado, ou (None, 0)."""
    apps = listar_apps() if apps is None else apps
    pedido = normalizar(nome)
    for artigo in ("o ", "a ", "os ", "as ", "app ", "aplicativo ", "programa "):
        if pedido.startswith(artigo):
            pedido = pedido[len(artigo):]
    if not pedido:
        return None, 0.0
    # quando é um apelido conhecido, ele vem antes do nome cru (que daria falsos parecidos)
    candidatos = FAVORITOS.get(pedido, []) + APELIDOS.get(pedido, []) + [pedido]
    melhor, nota_melhor = None, 0.0
    for i, cand in enumerate(candidatos):
        for app in apps:
            nota = _nota(cand, app) - 0.03 * i      # o primeiro da lista vale um pouco mais
            if nota > nota_melhor:
                melhor, nota_melhor = app, nota
    if nota_melhor < MINIMO:
        return None, nota_melhor
    return melhor, nota_melhor


def abrir_app(nome: str) -> Resultado:
    app, _nota_ = achar_app(nome)
    if app is None:
        return Resultado(False, f"Não achei nenhum programa chamado {nome}.")
    if not plat_apps.abrir_app(app):
        return Resultado(False, "Não tenho como abrir programas neste PC.")
    return Resultado(True, f"Abrindo {app['nome']}.", dados={"id": app["id"], "nome": app["nome"]})


def _do_atlas(pid: int) -> bool:
    return PERFIL_ATLAS in plat_sistema.linha_de_comando(pid)


def _fala_do_atlas(nome: str) -> bool:
    return bool({"atlas", "teu", "tua"} & set(normalizar(nome).split()))


def fechar_app(nome: str) -> Resultado:
    if _fala_do_atlas(nome):          # "fecha o teu Chrome" / "navegador do Atlas"
        from executor.ferramentas import navegador
        return navegador.fechar_navegador()
    app, _nota_ = achar_app(nome)
    if app is None:
        return Resultado(False, f"Não achei nenhum programa chamado {nome}.")
    estado, alvos = plat_apps.fechar_app(app, _do_atlas)
    if estado == "nao_pode":
        return Resultado(False, f"Não posso fechar o {app['nome']} por aqui.")
    if estado != "fechei":
        return Resultado(False, f"O {app['nome']} não estava aberto.")
    dados = {"id": app["id"], "pids": alvos} if alvos else {"id": app["id"]}
    return Resultado(True, f"Fechei o {app['nome']}.", dados=dados,
                     desfazer=lambda: abrir_app(app["nome"]))


def _verificar_fechado(resultado: Resultado, **_) -> bool:
    pids = (resultado.dados or {}).get("pids")
    if not pids:
        return True
    for _ in range(10):
        if not any(plat_sistema.pid_vivo(pid) for pid in pids):
            return True
        time.sleep(0.2)
    return False


PARAM_NOME = {
    "type": "object",
    "properties": {"nome": {"type": "string", "description": "nome do programa como foi falado"}},
    "required": ["nome"],
}

FERRAMENTAS = [
    Ferramenta(
        nome="abrir_app",
        descricao="Abre um programa do PC pelo nome (ex.: calculadora, Discord, Steam). "
                  "\"Abre o Chrome\" / \"abre o navegador\" é AQUI (o Chrome do usuário, com "
                  "janela), nunca abrir_navegador.",
        parametros=PARAM_NOME, nivel=Nivel.LIVRE, funcao=abrir_app,
        tempo_maximo=8, tags=["apps"]),
    Ferramenta(
        nome="fechar_app",
        descricao="Fecha um programa aberto pelo nome. Pode perder o que não foi salvo nele. "
                  "\"Chrome\" é o Chrome do usuário; para o do Atlas use fechar_navegador.",
        parametros=PARAM_NOME, nivel=Nivel.AVISA, funcao=fechar_app,
        verificar=_verificar_fechado, tempo_maximo=8, tags=["apps"]),
]
