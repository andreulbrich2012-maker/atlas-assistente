# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Redação no modelo do ENEM.

Fluxo (o Haiku decide, sem frase fixa):
  1. corrigir_redacao lê o texto (falado/colado, um arquivo ou o arquivo mais novo com "reda"
     no nome), faz a análise local (analise.py: tamanho, parágrafos, conectivos, os 5
     elementos da proposta, repertório, repetições) e devolve o texto + pistas + a rubrica.
  2. O Haiku dá a nota de cada competência (0, 40, 80, 120, 160 ou 200) e chama
     guardar_correcao com um comentário por competência.
  3. guardar_correcao arredonda para o nível certo, soma, guarda no histórico e escreve a
     correção inteira num .md na pasta do plugin (a ilha mostra o resumo).
"""
from __future__ import annotations

import datetime as dt
import random
import zipfile
from pathlib import Path
from xml.etree.ElementTree import ParseError

from atlas_sdk import Plugin, Resultado

from . import analise, temas

plugin = Plugin()
_sorte = random.Random()

MAX_TEXTO = 8000           # letras: redação do ENEM tem ~2500; mais que isso não é redação
PASTAS_PADRAO = ["~/Documentos", "~/Documents", "~/Downloads", "~/Área de Trabalho", "~/Desktop"]


def _pastas() -> list:
    p = str(plugin.configuracao("pasta", "") or "").strip()
    return [p] if p else PASTAS_PADRAO


def _rubrica() -> str:
    return " ".join(f"{k.upper()} ({analise.NOMES[k]}): {v}" for k, v in analise.COMPETENCIAS.items())


@plugin.ferramenta(
    descricao="Corrige uma redação no modelo do ENEM. Passe o texto se ele ditou ou colou; ou "
              "o caminho do arquivo; sem nada, pega o arquivo mais novo com 'reda' no nome nos "
              "Documentos/Downloads. Depois dê a nota de cada competência e chame guardar_correcao.",
    parametros={
        "texto": {"type": "string", "description": "A redação inteira, se ele ditou ou colou."},
        "arquivo": {"type": "string", "description": "Caminho de um .txt, .docx, .odt ou .md."},
        "tema": {"type": "string", "description": "O tema da proposta, se ele disse."},
    }, nome="corrigir_redacao", tempo_maximo=20)
def corrigir_redacao(texto: str = "", arquivo: str = "", tema: str = "") -> Resultado:
    origem = "o que você me passou"
    if not (texto or "").strip():
        caminho = Path(arquivo).expanduser() if arquivo else analise.achar_recente(_pastas())
        if caminho is None:
            return Resultado(False, "Não achei a redação. Peça para ele colar o texto, dizer onde "
                                    "está o arquivo, ou salvar com 'redação' no nome nos Documentos.")
        try:
            texto = analise.ler_arquivo(caminho)
        except FileNotFoundError:
            return Resultado(False, f"Não achei o arquivo {Path(caminho).name}.")
        except (zipfile.BadZipFile, ParseError):
            return Resultado(False, f"Não consegui ler {Path(caminho).name}: o arquivo está corrompido.")
        except (OSError, ValueError, KeyError) as e:
            return Resultado(False, f"Não consegui ler {Path(caminho).name}: {e}")
        origem = Path(caminho).name
    texto = texto.strip()[:MAX_TEXTO]
    if len(texto.split()) < 20:
        return Resultado(False, "Esse texto é curto demais para ser uma redação.")
    a = analise.analisar(texto)
    tema = (tema or plugin.config.ler("tema_treino", "") or "").strip()
    plugin.config.salvar(em_correcao={"texto": texto, "tema": tema, "origem": origem,
                                      "analise": a, "quando": dt.datetime.now().isoformat(timespec="minutes")})
    plugin.mostrar(f"📝 Corrigindo {origem}: {a['palavras']} palavras, ~{a['linhas_estimadas']} linhas")
    jeito = ("Comece cada comentário pelo que ficou bom." if plugin.configuracao("rigor", "enem") == "treino"
             else "Seja rigoroso como a banca do ENEM.")
    return Resultado(True, (
        f"Redação ({origem}){' — tema: ' + tema if tema else ' — tema não informado (julgue pelo texto)'}.\n"
        f"PISTAS DA ANÁLISE: {' '.join(analise.pistas(a))}\n"
        f"RUBRICA: {_rubrica()} Notas possíveis em cada uma: 0, 40, 80, 120, 160 ou 200.\n"
        f"TEXTO:\n{texto}\n\n"
        f"Agora dê a nota de cada competência, com um comentário curto e concreto (cite trechos), "
        f"e chame guardar_correcao. {jeito} Depois fale só o total, a melhor e a pior competência "
        f"e UMA dica principal."), dados={"analise": a})


@plugin.ferramenta(
    descricao="Guarda a correção da redação que você acabou de avaliar com corrigir_redacao: "
              "nota de cada competência (0 a 200, de 40 em 40), um comentário por competência "
              "e a dica principal.",
    parametros={
        "c1": {"type": "integer"}, "c2": {"type": "integer"}, "c3": {"type": "integer"},
        "c4": {"type": "integer"}, "c5": {"type": "integer"},
        "comentarios": {"type": "object", "description": "{c1: '...', ..., c5: '...'}",
                        "properties": {k: {"type": "string"} for k in analise.COMPETENCIAS}},
        "dica": {"type": "string", "description": "A dica mais importante, numa frase."},
    }, obrigatorios=["c1", "c2", "c3", "c4", "c5"], nome="guardar_correcao")
def guardar_correcao(c1, c2, c3, c4, c5, comentarios: dict | None = None, dica: str = "") -> Resultado:
    atual = plugin.config.ler("em_correcao")
    if not atual:
        return Resultado(False, "Não tem redação em correção. Use corrigir_redacao primeiro.")
    notas = {k: analise.nivel(v) for k, v in zip(analise.COMPETENCIAS, (c1, c2, c3, c4, c5))}
    a = atual.get("analise") or {}
    if a.get("insuficiente"):
        notas = {k: 0 for k in notas}           # até 7 linhas: o ENEM zera a redação
    total = sum(notas.values())
    comentarios = {k: str(v)[:600] for k, v in (comentarios or {}).items() if k in notas}
    quando = atual.get("quando") or dt.datetime.now().isoformat(timespec="minutes")
    registro = {"quando": quando, "tema": atual.get("tema", ""), "origem": atual.get("origem", ""),
                "notas": notas, "total": total, "dica": (dica or "")[:300]}
    historico = list(plugin.config.ler("historico", []) or [])[-49:] + [registro]
    arquivo = _escrever(registro, comentarios, atual)
    plugin.config.salvar(historico=historico, em_correcao=None)
    melhor = max(notas, key=notas.get)
    pior = min(notas, key=notas.get)
    plugin.mostrar(f"📝 Redação: {total}/1000 · " + " · ".join(f"{k.upper()} {v}" for k, v in notas.items()))
    extra = " (texto insuficiente: até 7 linhas a nota é zero)" if a.get("insuficiente") else ""
    return Resultado(True, f"Guardei: {total} de 1000{extra}. Melhor: {analise.NOMES[melhor]} "
                           f"({notas[melhor]}); pior: {analise.NOMES[pior]} ({notas[pior]}). "
                           f"Correção completa em {arquivo.name}.",
                     dados={"notas": notas, "total": total, "arquivo": str(arquivo)}, verificado=True)


def _escrever(reg: dict, comentarios: dict, atual: dict) -> Path:
    pasta = plugin.pasta / "correcoes"
    pasta.mkdir(parents=True, exist_ok=True)
    nome = reg["quando"].replace(":", "")[:15].replace("T", "_")
    arq = pasta / f"redacao_{nome}.md"
    linhas = [f"# Correção — {reg['total']}/1000", ""]
    if reg["tema"]:
        linhas += [f"**Tema:** {reg['tema']}", ""]
    for k, nota in reg["notas"].items():
        linhas += [f"## {k.upper()} — {analise.NOMES[k]}: {nota}/200", comentarios.get(k, ""), ""]
    if reg["dica"]:
        linhas += ["## Dica principal", reg["dica"], ""]
    linhas += ["## O que a análise automática viu"] + [f"- {p}" for p in analise.pistas(atual.get("analise") or analise.analisar(atual["texto"]))]
    linhas += ["", "## Texto", atual["texto"]]
    arq.write_text("\n".join(linhas), encoding="utf-8")
    return arq


@plugin.ferramenta(
    descricao="Histórico das notas de redação: últimas notas, média, se está melhorando e "
              "qual competência mais precisa de treino.",
    nome="minhas_notas_redacao")
def minhas_notas_redacao() -> Resultado:
    h = list(plugin.config.ler("historico", []) or [])
    if not h:
        return Resultado(True, "Ainda não tem nenhuma redação corrigida.", dados=[])
    ultimas = h[-5:]
    media = round(sum(r["total"] for r in h) / len(h))
    medias = {k: sum(r["notas"][k] for r in h[-5:]) / len(h[-5:]) for k in analise.COMPETENCIAS}
    fraca = min(medias, key=medias.get)
    texto = (f"{len(h)} redações, média {media}. Últimas: "
             + ", ".join(str(r["total"]) for r in ultimas) + ".")
    if len(h) >= 2:
        dif = h[-1]["total"] - h[-2]["total"]
        texto += (f" Subiu {dif} da penúltima para a última." if dif > 0 else
                  f" Caiu {-dif} da penúltima para a última." if dif < 0 else " Igual à penúltima.")
    texto += f" Mais precisa de treino: {analise.NOMES[fraca]} (média {round(medias[fraca])})."
    return Resultado(True, texto, dados=h[-10:], verificado=True)


@plugin.ferramenta(
    descricao="Tema de redação: o tema do ENEM de um ano (2010 em diante) ou, sem ano, sorteia "
              "um tema de anos anteriores ou de treino para praticar.",
    parametros={"ano": {"type": "integer", "description": "Ex.: 2019. Vazio = sorteia."},
                "tipo": {"type": "string", "enum": ["enem", "treino", ""],
                         "description": "Sem ano: 'enem' = de prova antiga; 'treino' = inédito."}},
    nome="tema_de_redacao")
def tema_de_redacao(ano: int | None = None, tipo: str = "") -> Resultado:
    if ano:
        tema = temas.ENEM.get(int(ano))
        if not tema:
            anos = f"{min(temas.ENEM)} a {max(temas.ENEM)}"
            return Resultado(False, f"Só sei os temas do ENEM de {anos}.")
        plugin.config.salvar(tema_treino=tema)
        return Resultado(True, f"Tema do ENEM {ano}: {tema}.", verificado=True)
    if tipo == "treino" or (tipo != "enem" and _sorte.random() < 0.5):
        tema, de_onde = _sorte.choice(temas.TREINO), "tema de treino (não caiu no ENEM)"
    else:
        a = _sorte.choice(list(temas.ENEM))
        tema, de_onde = temas.ENEM[a], f"ENEM {a}"
    plugin.config.salvar(tema_treino=tema)
    plugin.mostrar(f"📝 {tema}")
    return Resultado(True, f"{de_onde}: {tema}. São até 30 linhas, texto dissertativo-argumentativo "
                           "com proposta de intervenção no fim.", verificado=True)
