# SPDX-License-Identifier: MIT
"""Pacote Jornalista e escritor: pautas, entrevistas, revisão objetiva de texto e meta de escrita.

- Pautas: título, fontes, prazo e andamento (ideia, apurando, escrevendo, revisão, entregue,
  publicada, caiu). Ficam em jornalista.json, na pasta do plugin.
- Entrevistas: o Atlas NÃO transcreve áudio (não há modelo de transcrição no PC). O plugin
  guarda a transcrição ou as notas que vierem em texto (falado, colado ou de um .txt/.md),
  ligadas à pauta, na pasta entrevistas/.
- Revisão: só contas objetivas (palavras, caracteres, tempo de leitura, frases longas,
  palavras repetidas perto, advérbios em -mente, espaços duplos). O estilo é do autor.
- Meta diária de palavras com progresso e sequência de dias.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta
from pathlib import Path

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "jornalista.json",
                {"pautas": [], "escrita": {}, "meta": 0, "seq": 0})

STATUS = ["ideia", "apurando", "escrevendo", "revisão", "entregue", "publicada", "caiu"]
FECHADAS = ("entregue", "publicada", "caiu")
AUDIO = {".mp3", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".flac", ".wma", ".amr", ".3gp",
         ".mp4", ".webm", ".mkv", ".mov"}
TEXTO = {".txt", ".md", ".markdown", ".text"}
MAX_ARQUIVO = 2_000_000

PALAVRA = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ]+(?:[-'’][0-9A-Za-zÀ-ÖØ-öø-ÿ]+)*")
NAO_ADVERBIOS = {"mente", "semente", "sementes", "demente", "dementes", "clemente", "inclemente",
                 "veemente", "veementes", "dormente", "dormentes", "fremente", "mentes"}
COMUNS = set("""para como mais pelo pela pelos pelas este esta estes estas isso isto esse essa
esses essas aquele aquela aquilo sobre entre quando onde tambem muito muita muitos muitas
ainda mesmo mesma seus suas dele dela deles delas eles elas foram sera pode podem nosso nossa
porque depois antes cada outro outra outros outras todos todas tudo nada apenas assim desde
sendo esta estao tinha havia seja sido fazer feito qual quais quem nunca sempre agora entao
numa num uma umas uns dos das nas nos com sem que""".split())


# ------------------------------------------------------------------ pautas

def _achar_pauta(pautas, texto):
    return b.achar(pautas, texto, "titulo")


def _fontes(texto) -> list[str]:
    if isinstance(texto, list):
        partes = texto
    else:
        partes = re.split(r",|;|\s+e\s+", str(texto or ""))
    return [p.strip() for p in partes if str(p).strip()]


@plugin.ferramenta(
    descricao=("Cria ou atualiza uma pauta de reportagem, artigo ou capítulo: título, fontes a "
               "ouvir, prazo e andamento (ideia, apurando, escrevendo, revisão, entregue, "
               "publicada, caiu). Se a pauta já existe, muda só o que foi dito e junta as fontes novas."),
    parametros={
        "titulo": {"type": "string"},
        "fontes": {"type": "string", "description": "Fontes separadas por vírgula: Defesa Civil, prefeito, morador."},
        "prazo": {"type": "string", "description": "'sexta', '15/12', 'amanhã'."},
        "hora": {"type": "string", "description": "Hora do fechamento, se tiver."},
        "status": {"type": "string", "enum": STATUS},
        "notas": {"type": "string", "description": "Ângulo, gancho, dados a checar."},
    },
    obrigatorios=["titulo"], nivel="avisa")
def jornalista_pauta(titulo: str, fontes: str = "", prazo: str = "", hora: str = "",
                     status: str = "", notas: str = "") -> Resultado:
    titulo = titulo.strip()
    if not titulo:
        return Resultado(False, "Qual o título da pauta?")
    dia = None
    if prazo.strip():
        dia = b.ler_data(prazo)
        if not dia:
            return Resultado(False, "Não entendi o prazo. Diga, por exemplo, sexta ou 15 de dezembro.")
    h = b.ler_hora(hora) if hora.strip() else None
    if status and status not in STATUS:
        return Resultado(False, "O andamento pode ser " + b.lista_falada(STATUS, "ou") + ".")
    with banco.mudar() as d:
        p = next((x for x in d["pautas"] if b.normal(x["titulo"]) == b.normal(titulo)), None)
        nova = p is None
        if nova:
            p = {"id": banco.novo_id(d), "titulo": titulo, "fontes": [], "prazo": "", "hora": "",
                 "status": "ideia", "notas": "", "entrevistas": [],
                 "criada": b.hoje().isoformat()}
            d["pautas"].append(p)
        for f in _fontes(fontes):
            if b.normal(f) not in [b.normal(x) for x in p["fontes"]]:
                p["fontes"].append(f)
        if dia:
            p["prazo"] = dia.isoformat()
        if h:
            p["hora"] = h
        if status:
            p["status"] = status
        if notas.strip():
            p["notas"] = (p["notas"] + "\n" if p["notas"] else "") + notas.strip()
        pauta = dict(p)
    msg = f"{'Pauta criada' if nova else 'Pauta atualizada'}: {pauta['titulo']}, {pauta['status']}"
    if pauta["prazo"]:
        msg += f", prazo {b.data_falada(date.fromisoformat(pauta['prazo']))}"
        if pauta["hora"]:
            msg += f" às {b.hora_falada(pauta['hora'])}"
    if pauta["fontes"]:
        msg += f". Fontes: {b.lista_falada(pauta['fontes'])}"
    plugin.mostrar(f"📰 {pauta['titulo']} · {pauta['status']}")
    return Resultado(True, msg + ".", dados=pauta)


@plugin.ferramenta(
    descricao=("Lista as pautas abertas por prazo, com as atrasadas primeiro, ou mostra uma pauta "
               "(fontes, notas e entrevistas guardadas). Pode filtrar por andamento."),
    parametros={"pauta": {"type": "string", "description": "Título de uma pauta, para ver os detalhes."},
                "status": {"type": "string", "enum": STATUS},
                "incluir_fechadas": {"type": "boolean"}})
def jornalista_pautas(pauta: str = "", status: str = "", incluir_fechadas: bool = False) -> Resultado:
    d = banco.ler()
    hj = b.hoje()
    if pauta.strip():
        p = _achar_pauta(d["pautas"], pauta)
        if not p:
            return Resultado(False, f"Não achei a pauta {pauta}.")
        msg = f"{p['titulo']}: {p['status']}"
        if p["prazo"]:
            msg += f", prazo {b.data_falada(date.fromisoformat(p['prazo']))}"
        msg += ". Fontes: " + (b.lista_falada(p["fontes"]) if p["fontes"] else "nenhuma ainda") + "."
        if p["entrevistas"]:
            msg += f" {len(p['entrevistas'])} entrevista(s) guardada(s): " + \
                   b.lista_falada([e["entrevistado"] for e in p["entrevistas"]]) + "."
        if p["notas"]:
            msg += f" Notas: {p['notas'][:200]}"
        return Resultado(True, msg, dados=p)
    itens = [p for p in d["pautas"]
             if (incluir_fechadas or p["status"] not in FECHADAS or status in FECHADAS)
             and (not status or p["status"] == status)]
    if not itens:
        return Resultado(True, "Nenhuma pauta " + (status if status else "aberta") + ".", dados=[])
    itens.sort(key=lambda p: (p["prazo"] or "9999", p["hora"] or ""))
    atrasadas = [p for p in itens if p["prazo"] and p["prazo"] < hj.isoformat()
                 and p["status"] not in FECHADAS]
    partes = []
    for p in itens[:6]:
        t = f"{p['titulo']} ({p['status']}"
        if p["prazo"]:
            venc = date.fromisoformat(p["prazo"])
            t += (", ATRASADA desde " if p in atrasadas else ", ") + b.data_falada(venc)
        partes.append(t + ")")
    msg = "; ".join(partes) + "."
    if len(itens) > 6:
        msg += f" E mais {len(itens) - 6}."
    if atrasadas:
        msg = f"{len(atrasadas)} atrasada{'s' if len(atrasadas) > 1 else ''}. " + msg
    return Resultado(True, msg, dados=itens)


# ------------------------------------------------------------------ entrevistas

def _ler_arquivo(caminho: str) -> tuple[str | None, str]:
    """(texto, erro)."""
    p = Path(str(caminho).strip().strip('"')).expanduser()
    if not p.is_absolute():
        for base in (Path.home(), Path.home() / "Documentos", Path.home() / "Documents"):
            if (base / p).exists():
                p = base / p
                break
    if p.suffix.lower() in AUDIO:
        return None, "audio"
    if not p.exists() or not p.is_file():
        return None, f"Não achei o arquivo {p.name}."
    if p.suffix.lower() not in TEXTO:
        return None, "Leio só arquivos de texto, .txt ou .md. Salve o texto nesse formato."
    if p.stat().st_size > MAX_ARQUIVO:
        return None, "Esse arquivo é grande demais para eu ler de uma vez."
    try:
        return p.read_text(encoding="utf-8"), ""
    except UnicodeDecodeError:
        return p.read_text(encoding="latin-1"), ""


SEM_TRANSCRICAO = ("Não consigo transcrever áudio: não tenho um modelo de transcrição aqui no PC. "
                   "Dá para transcrever no gravador do celular ou num serviço de transcrição, ou "
                   "ouvir e me ditar os trechos. Quando tiver o texto, me passe ou diga o arquivo "
                   ".txt, que eu guardo ligado à pauta.")


@plugin.ferramenta(
    descricao=("Guarda a transcrição ou as notas de uma entrevista, em texto, ligadas a uma pauta "
               "(o texto falado/colado ou um arquivo .txt/.md). NÃO transcreve áudio: se vier "
               "arquivo de áudio, explica como conseguir o texto. Nunca invente falas."),
    parametros={"pauta": {"type": "string"},
                "entrevistado": {"type": "string", "description": "Nome ou cargo de quem falou."},
                "texto": {"type": "string", "description": "A transcrição ou as notas, como vieram."},
                "arquivo": {"type": "string", "description": "Caminho de um .txt ou .md com a transcrição."}},
    obrigatorios=["pauta", "entrevistado"], nivel="avisa")
def jornalista_entrevista_guardar(pauta: str, entrevistado: str, texto: str = "",
                                  arquivo: str = "") -> Resultado:
    if arquivo.strip():
        lido, erro = _ler_arquivo(arquivo)
        if erro == "audio":
            return Resultado(False, SEM_TRANSCRICAO)
        if erro:
            return Resultado(False, erro)
        texto = lido
    if not texto.strip():
        return Resultado(False, "Me passe o texto da entrevista ou o arquivo .txt com ele.")
    entrevistado = entrevistado.strip() or "entrevistado"
    with banco.mudar() as d:
        p = _achar_pauta(d["pautas"], pauta)
        criada = p is None
        if criada:
            p = {"id": banco.novo_id(d), "titulo": pauta.strip(), "fontes": [], "prazo": "",
                 "hora": "", "status": "apurando", "notas": "", "entrevistas": [],
                 "criada": b.hoje().isoformat()}
            d["pautas"].append(p)
        cabecalho = (f"# Entrevista: {entrevistado}\n\nPauta: {p['titulo']}\n"
                     f"Guardada em: {b.data_curta(b.hoje())} {b.agora().strftime('%H:%M')}\n\n")
        destino = b.salvar_texto(plugin.pasta / "entrevistas", f"{p['titulo']} {entrevistado}",
                                 cabecalho + texto.strip() + "\n")
        p["entrevistas"].append({"entrevistado": entrevistado, "arquivo": str(destino),
                                 "data": b.hoje().isoformat()})
        if b.normal(entrevistado) not in [b.normal(x) for x in p["fontes"]]:
            p["fontes"].append(entrevistado)
        titulo = p["titulo"]
    n = len(PALAVRA.findall(texto))
    plugin.mostrar(f"🎙️ {destino}")
    msg = f"Guardei a entrevista de {entrevistado}, {b.numero(n)} palavras, na pauta {titulo}."
    if criada:
        msg += " Criei essa pauta agora."
    return Resultado(True, msg, dados={"arquivo": str(destino), "palavras": n})


# ------------------------------------------------------------------ revisão

def analisar(texto: str, limite_frase: int = 35, ppm: int = 200, janela: int = 10) -> dict:
    palavras = PALAVRA.findall(texto)
    n = len(palavras)
    frases = [f.strip() for f in re.split(r"(?<=[.!?…])[\"”’»)]*\s+|\n\s*\n", texto) if f.strip()]
    longas = []
    for f in frases:
        k = len(PALAVRA.findall(f))
        if k > limite_frase:
            longas.append({"inicio": " ".join(f.split()[:6]), "palavras": k})
    normais = [b.normal(p) for p in palavras]
    ultimo: dict[str, int] = {}
    repetidas: dict[str, int] = {}
    for idx, w in enumerate(normais):
        if len(w) >= 4 and w not in COMUNS and not w.isdigit():
            if w in ultimo and idx - ultimo[w] <= janela:
                repetidas[w] = repetidas.get(w, 1) + 1
            ultimo[w] = idx
    adverbios = [p for p, w in zip(palavras, normais)
                 if w.endswith("mente") and len(w) >= 7 and w not in NAO_ADVERBIOS]
    espacos = len(re.findall(r"(?<=\S) {2,}(?=\S)", texto))
    minutos = n / ppm if ppm else 0
    return {
        "palavras": n,
        "caracteres": len(texto),
        "caracteres_sem_espaco": len(re.sub(r"\s", "", texto)),
        "frases": len(frases),
        "minutos_leitura": round(minutos, 1),
        "frases_longas": longas,
        "repetidas": sorted(repetidas.items(), key=lambda x: -x[1]),
        "adverbios_mente": adverbios,
        "excesso_adverbios": n > 0 and len(adverbios) >= 3 and len(adverbios) / n > 0.01,
        "espacos_duplos": espacos,
    }


def _tempo_falado(minutos: float) -> str:
    if minutos < 1:
        return "menos de 1 minuto de leitura"
    m = math.ceil(minutos)
    return f"cerca de {m} minuto{'s' if m > 1 else ''} de leitura"


@plugin.ferramenta(
    descricao=("Revisão OBJETIVA de um texto (matéria, artigo, capítulo): conta palavras, "
               "caracteres e tempo de leitura e aponta frases longas, palavras repetidas perto, "
               "excesso de advérbios em -mente e espaços duplos. Recebe o texto ou um arquivo "
               ".txt/.md. Não reescreve o texto."),
    parametros={"texto": {"type": "string"},
                "arquivo": {"type": "string", "description": "Caminho de um .txt ou .md."}})
def jornalista_revisar(texto: str = "", arquivo: str = "") -> Resultado:
    if arquivo.strip():
        lido, erro = _ler_arquivo(arquivo)
        if erro == "audio":
            return Resultado(False, "Isso é áudio. Reviso só texto, .txt ou .md.")
        if erro:
            return Resultado(False, erro)
        texto = lido
    if not texto.strip():
        return Resultado(False, "Me passe o texto ou o arquivo .txt para revisar.")
    limite = int(plugin.configuracao("frase_longa", 35) or 35)
    ppm = int(plugin.configuracao("leitura_ppm", 200) or 200)
    a = analisar(texto, limite, ppm)
    partes = [f"{b.numero(a['palavras'])} palavras, {b.numero(a['caracteres'])} caracteres com "
              f"espaços, {_tempo_falado(a['minutos_leitura'])}"]
    longas = a["frases_longas"]
    if longas:
        maior = max(longas, key=lambda x: x["palavras"])
        partes.append(f"{len(longas)} frase{'s' if len(longas) > 1 else ''} com mais de {limite} "
                      f"palavras; a maior tem {maior['palavras']} e começa com \"{maior['inicio']}\"")
    else:
        partes.append(f"nenhuma frase com mais de {limite} palavras")
    if a["repetidas"]:
        partes.append("repetidas perto: " + b.lista_falada(
            [f"{w} ({k} vezes)" for w, k in a["repetidas"][:3]]))
    adv = len(a["adverbios_mente"])
    if adv:
        partes.append(f"{adv} advérbio{'s' if adv > 1 else ''} em -mente"
                      + (", é bastante" if a["excesso_adverbios"] else ""))
    if a["espacos_duplos"]:
        partes.append(f"{a['espacos_duplos']} espaço{'s' if a['espacos_duplos'] > 1 else ''} duplo{'s' if a['espacos_duplos'] > 1 else ''}")
    msg = ". ".join(p[0].upper() + p[1:] for p in partes) + "."
    plugin.mostrar(f"📝 {a['palavras']} palavras · {len(longas)} frases longas · {adv} -mente")
    return Resultado(True, msg, dados=a)


# ------------------------------------------------------------------ meta de escrita

def _meta(d) -> int:
    return int(d.get("meta") or plugin.configuracao("meta_diaria", 1000) or 1000)


@plugin.ferramenta(
    descricao=("Meta diária de escrita: soma as palavras que escreveu hoje, corrige o total do "
               "dia, muda a meta ou só mostra o progresso e a sequência de dias batendo a meta."),
    parametros={"palavras": {"type": "integer", "minimum": 1, "maximum": 100000,
                             "description": "Palavras escritas agora, para somar ao dia."},
                "total_hoje": {"type": "integer", "minimum": 0, "maximum": 100000,
                               "description": "Corrige o total de hoje."},
                "nova_meta": {"type": "integer", "minimum": 50, "maximum": 50000}})
def jornalista_meta(palavras: int = 0, total_hoje: int | None = None,
                    nova_meta: int = 0) -> Resultado:
    hj = b.hoje()
    with banco.mudar() as d:
        if nova_meta:
            d["meta"] = int(nova_meta)
        if total_hoje is not None:
            d["escrita"][hj.isoformat()] = int(total_hoje)
        if palavras:
            d["escrita"][hj.isoformat()] = int(d["escrita"].get(hj.isoformat(), 0)) + int(palavras)
        meta = _meta(d)
        feito = int(d["escrita"].get(hj.isoformat(), 0))
        seguidos, dia = 0, hj if feito >= meta else hj - timedelta(days=1)
        while int(d["escrita"].get(dia.isoformat(), 0)) >= meta:
            seguidos += 1
            dia -= timedelta(days=1)
    pct = round(100 * feito / meta) if meta else 0
    msg = f"Hoje: {b.numero(feito)} de {b.numero(meta)} palavras, {pct}%."
    if feito >= meta:
        msg += " Meta batida!"
    else:
        msg += f" Faltam {b.numero(meta - feito)}."
    if seguidos > 1:
        msg += f" {seguidos} dias seguidos na meta."
    plugin.mostrar(f"✍️ {feito}/{meta} palavras")
    return Resultado(True, msg, dados={"hoje": feito, "meta": meta, "porcento": pct,
                                       "seguidos": seguidos})
