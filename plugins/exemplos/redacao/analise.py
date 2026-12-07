# SPDX-License-Identifier: GPL-3.0-or-later
"""Leitura e análise local de uma redação (sem internet, sem IA).

A nota por competência é dada pelo Haiku com a rubrica abaixo; aqui só sai o que dá para medir
com segurança: tamanho (linhas estimadas, o ENEM zera com até 7 e aceita até 30), parágrafos,
conectivos, elementos da proposta de intervenção, repertório, palavras repetidas, frases
compridas demais e marcas de fala. Tudo vira "pistas" para a correção, nunca a nota.
"""
from __future__ import annotations

import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

PALAVRAS_POR_LINHA = 10        # folha do ENEM escrita à mão: ~9 a 11 palavras por linha
MAX_LINHAS = 30
MIN_LINHAS = 8                 # até 7 linhas = "texto insuficiente" (nota zero)
FRASE_LONGA = 50               # palavras

NIVEIS = (0, 40, 80, 120, 160, 200)

COMPETENCIAS = {
    "c1": "Domínio da escrita formal da língua portuguesa (gramática, ortografia, concordância, pontuação).",
    "c2": "Entender a proposta e desenvolver o tema com repertório de várias áreas, no formato "
          "dissertativo-argumentativo em prosa.",
    "c3": "Selecionar, relacionar, organizar e interpretar informações e argumentos em defesa de "
          "um ponto de vista (projeto de texto).",
    "c4": "Mecanismos linguísticos da argumentação: coesão, conectivos, retomadas sem repetir.",
    "c5": "Proposta de intervenção para o problema, respeitando os direitos humanos: agente, ação, "
          "modo/meio, finalidade e detalhamento.",
}
NOMES = {"c1": "Escrita formal", "c2": "Tema e repertório", "c3": "Argumentação",
         "c4": "Coesão", "c5": "Proposta de intervenção"}

CONECTIVOS = [
    "além disso", "ademais", "outrossim", "nesse sentido", "nesse contexto", "desse modo",
    "dessa forma", "dessa maneira", "assim", "portanto", "logo", "por conseguinte", "consequentemente",
    "entretanto", "contudo", "todavia", "no entanto", "porém", "embora", "apesar de", "ainda que",
    "visto que", "uma vez que", "já que", "porque", "pois", "haja vista", "em primeiro lugar",
    "em segundo lugar", "por fim", "por outro lado", "em suma", "em síntese", "diante disso",
    "sob esse viés", "sob essa ótica", "nessa perspectiva", "posto isso", "dado que",
    "à medida que", "de acordo com", "segundo", "conforme", "isto é", "ou seja", "a saber",
]
AGENTES = ["governo", "estado", "ministério", "ministerio", "escola", "escolas", "mídia", "midia",
           "ong", "ongs", "sociedade civil", "família", "familia", "congresso", "poder público",
           "poder legislativo", "prefeitura", "prefeituras", "empresas", "universidades",
           "secretaria", "secretarias", "iniciativa privada", "instituições", "instituicoes"]
ACAO = ["deve", "devem", "cabe", "é necessário que", "é preciso que", "é fundamental que",
        "é imprescindível", "precisa", "precisam", "deverá", "deverão", "urge que"]
MEIO = ["por meio de", "por meio da", "por meio do", "através de", "através da", "através do",
        "mediante", "por intermédio", "com o auxílio", "via "]
FINALIDADE = ["a fim de", "para que", "com o intuito de", "com o objetivo de", "com a finalidade",
              "com o propósito de", "de modo a", "de forma a"]
DETALHE = ["ou seja", "isto é", "a exemplo de", "como, por exemplo", "por exemplo", "o qual",
           "a qual", "os quais", "as quais", "que tem como"]
REPERTORIO = [r"\bsegundo\b", r"\bde acordo com\b", r"\bconforme\b", r"constitui[çc][ãa]o",
              r"\bfil[óo]sofo", r"\bsoci[óo]log", r"\bpensador", r"\bescritor", r"\blei\b",
              r"\bdados\b", r"\bpesquisa\b", r"\bibge\b", r"\bonu\b", r"\boms\b", r"\b1[89]\d\d\b",
              r"\b20[0-2]\d\b", r"\bobra\b", r"\blivro\b", r"\bfilme\b", r"\bs[ée]rie\b"]
ORALIDADE = [r"\btipo assim\b", r"\bn[ée]\b", r"\ba[íi]\b", r"\ba gente\b", r"\bt[áa]\b",
             r"\bpra\b", r"\bpro\b", r"\bvc\b", r"\bbeleza\b", r"\bmuito top\b", r"\bpq\b"]
PRIMEIRA_PESSOA = [r"\beu acho\b", r"\beu penso\b", r"\bna minha opini[ãa]o\b", r"\bpara mim\b",
                   r"\beu acredito\b"]
COMUNS = set("""a o as os um uma uns umas de da do das dos em na no nas nos por para pela pelo
pelas pelos com sem e ou que se não nao é ser são sao foi como mais mas muito muita muitos
muitas ao aos à às sua seu suas seus esse essa isso este esta isto aquele aquela também
tambem já ja quando onde porque pois há ha tem têm sobre entre até ate assim forma modo ainda
nesse nessa neste nesta desse dessa deste desta brasil sociedade lhe lhes eles elas ele ela
pode podem""".split())


# ---------------------------------------------------------------- ler arquivo

def ler_arquivo(caminho: Path) -> str:
    """.txt, .md, .docx ou .odt (os dois últimos sem biblioteca: são zip com XML)."""
    caminho = Path(caminho).expanduser()
    suf = caminho.suffix.lower()
    if suf in (".txt", ".md", ""):
        return caminho.read_text(encoding="utf-8", errors="replace")
    if suf == ".docx":
        with zipfile.ZipFile(caminho) as z:
            xml = z.read("word/document.xml")
        raiz = ElementTree.fromstring(xml)
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        pars = ["".join(t.text or "" for t in p.iter(w + "t")) for p in raiz.iter(w + "p")]
        return "\n".join(pars)
    if suf == ".odt":
        with zipfile.ZipFile(caminho) as z:
            xml = z.read("content.xml")
        raiz = ElementTree.fromstring(xml)
        t = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
        return "\n".join("".join(p.itertext()) for p in raiz.iter(t + "p"))
    raise ValueError("Só leio .txt, .md, .docx e .odt.")


EXTENSOES = (".txt", ".md", ".docx", ".odt")


def achar_recente(pastas: list, dias: int = 30, agora: float | None = None) -> Path | None:
    """O arquivo mais novo com "reda" no nome nessas pastas (até 2 níveis), dos últimos dias."""
    import time
    agora = agora or time.time()
    melhor = None
    for pasta in pastas:
        pasta = Path(pasta).expanduser()
        if not pasta.is_dir():
            continue
        for arq in list(pasta.glob("*")) + list(pasta.glob("*/*")):
            if arq.suffix.lower() in EXTENSOES and "reda" in arq.name.lower() and arq.is_file():
                m = arq.stat().st_mtime
                if agora - m <= dias * 86400 and (melhor is None or m > melhor[0]):
                    melhor = (m, arq)
    return melhor[1] if melhor else None


# ---------------------------------------------------------------- análise

def _achados(texto: str, lista: list) -> list:
    return [x for x in lista if re.search(r"(?<!\w)" + re.escape(x) + r"(?!\w)", texto)]


def _regex(texto: str, padroes: list) -> list:
    return [m.group(0) for p in padroes for m in re.finditer(p, texto)]


def separar_titulo(texto: str) -> tuple[str, str]:
    """Primeira linha curta, sem ponto final = título (o ENEM não exige título)."""
    texto = texto.strip()
    primeira, _, resto = texto.partition("\n")
    primeira = primeira.strip()
    if resto.strip() and len(primeira.split()) <= 12 and not primeira.endswith((".", "!", "?", ",", ";")):
        return primeira, resto.strip()
    return "", texto


def analisar(texto: str) -> dict:
    titulo, corpo = separar_titulo(texto)
    baixo = re.sub(r"\s+", " ", corpo.lower())          # a margem quebra "nesse\nsentido"
    palavras = re.findall(r"[a-záàâãéêíóôõúüç]+(?:-[a-záàâãéêíóôõúüç]+)*", baixo)
    # com linha em branco entre parágrafos, quebra de linha simples é só a margem do texto
    separador = r"\n\s*\n" if re.search(r"\n\s*\n", corpo) else r"\n"
    paragrafos = [p for p in re.split(separador, corpo) if len(p.split()) >= 5]
    frases = [f for f in re.split(r"(?<=[.!?])\s+", corpo) if f.strip()]
    longas = [f.strip()[:80] + "…" for f in frases if len(f.split()) > FRASE_LONGA]
    linhas = round(len(palavras) / PALAVRAS_POR_LINHA)
    conta = Counter(p for p in palavras if p not in COMUNS and len(p) > 3)
    repetidas = [(p, n) for p, n in conta.most_common(6) if n >= 4]
    ultimo = re.sub(r"\s+", " ", paragrafos[-1].lower()) if paragrafos else ""
    proposta = {
        "agente": _achados(ultimo, AGENTES),
        "acao": _achados(ultimo, ACAO),
        "meio": _achados(ultimo, MEIO),
        "finalidade": _achados(ultimo, FINALIDADE),
        "detalhamento": _achados(ultimo, DETALHE),
    }
    return {
        "titulo": titulo,
        "palavras": len(palavras),
        "linhas_estimadas": linhas,
        "paragrafos": len(paragrafos),
        "frases_longas": longas[:3],
        "conectivos": sorted(set(_achados(baixo, CONECTIVOS))),
        "proposta": proposta,
        "elementos_proposta": sum(1 for v in proposta.values() if v),
        "repertorio": sorted(set(_regex(baixo, REPERTORIO)))[:8],
        "repetidas": repetidas,
        "oralidade": sorted(set(_regex(baixo, ORALIDADE))),
        "primeira_pessoa": sorted(set(_regex(baixo, PRIMEIRA_PESSOA))),
        "insuficiente": linhas < MIN_LINHAS,
        "passou_do_limite": linhas > MAX_LINHAS,
    }


def pistas(a: dict) -> list:
    """Frases curtas com o que a análise local achou (entram na correção)."""
    p = [f"{a['palavras']} palavras (~{a['linhas_estimadas']} linhas na folha), {a['paragrafos']} parágrafos."]
    if a["insuficiente"]:
        p.append(f"Texto curto demais: até {MIN_LINHAS - 1} linhas o ENEM dá nota ZERO (texto insuficiente).")
    if a["passou_do_limite"]:
        p.append(f"Passa de {MAX_LINHAS} linhas: no ENEM o que passar não é lido.")
    if a["paragrafos"] and a["paragrafos"] < 4:
        p.append("Menos de 4 parágrafos: o normal é introdução, 2 de desenvolvimento e conclusão.")
    p.append(f"Conectivos: {', '.join(a['conectivos']) or 'quase nenhum'}.")
    falta = [k for k, v in a["proposta"].items() if not v]
    p.append(f"Proposta (último parágrafo): {a['elementos_proposta']} de 5 elementos"
             + (f"; não achei: {', '.join(falta)}." if falta else "."))
    if a["repertorio"]:
        p.append(f"Pistas de repertório: {', '.join(a['repertorio'])}.")
    else:
        p.append("Não achei repertório (citação, lei, dado, obra, fato histórico).")
    if a["repetidas"]:
        p.append("Palavras muito repetidas: " + ", ".join(f"{w} ({n}x)" for w, n in a["repetidas"]) + ".")
    if a["frases_longas"]:
        p.append(f"{len(a['frases_longas'])} frase(s) com mais de {FRASE_LONGA} palavras.")
    if a["oralidade"]:
        p.append(f"Marcas de fala (evitar): {', '.join(a['oralidade'])}.")
    if a["primeira_pessoa"]:
        p.append(f"Primeira pessoa (evitar no ENEM): {', '.join(a['primeira_pessoa'])}.")
    return p


def nivel(valor) -> int:
    """Arredonda para o nível do ENEM mais perto (0, 40, ..., 200)."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return 0
    return min(NIVEIS, key=lambda n: abs(n - v))
