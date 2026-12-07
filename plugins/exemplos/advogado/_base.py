# SPDX-License-Identifier: MIT
"""Peças comuns dos pacotes de trabalho (grupo H do catálogo): banco JSON local, datas
faladas, dinheiro, feriados nacionais e agenda com horários.

Cada plugin tem a SUA cópia deste arquivo (um plugin não depende de outro). Tudo fica na pasta
de dados do plugin, no PC: nada vai para a nuvem por aqui.
"""
from __future__ import annotations

import difflib
import json
import re
import threading
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]


def agora() -> datetime:
    """Hora local. Os testes trocam esta função."""
    return datetime.now()


def hoje() -> date:
    return agora().date()


# ------------------------------------------------------------------ texto

def normal(texto) -> str:
    """Minúsculas, sem acento e sem espaço sobrando: para comparar nomes falados."""
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


def achar(itens, texto, campo="nome"):
    """O item cujo `campo` mais parece com o texto falado (igual, começo, pedaço, parecido)."""
    alvo = normal(texto)
    if not alvo:
        return None
    nomes = [(normal(i.get(campo, "")), i) for i in itens]
    for teste in (lambda n: n == alvo, lambda n: n.startswith(alvo), lambda n: alvo in n,
                  lambda n: n and n in alvo):
        achados = [i for n, i in nomes if teste(n)]
        if achados:
            return achados[0]
    parecidos = difflib.get_close_matches(alvo, [n for n, _ in nomes], n=1, cutoff=0.75)
    if parecidos:
        return next(i for n, i in nomes if n == parecidos[0])
    return None


def lista_falada(partes, e="e") -> str:
    partes = [str(p) for p in partes if str(p)]
    if len(partes) <= 1:
        return "".join(partes)
    return ", ".join(partes[:-1]) + f" {e} " + partes[-1]


def reais(valor) -> str:
    """1234.5 -> 'R$ 1.234,50'."""
    v = float(valor or 0)
    sinal = "-" if v < 0 else ""
    inteiro, cent = f"{abs(v):,.2f}".split(".")
    return f"{sinal}R$ {inteiro.replace(',', '.')},{cent}"


def numero(valor, casas=1) -> str:
    """2.5 -> '2,5'; 3.0 -> '3'; 14.70 -> '14,7'."""
    v = round(float(valor), casas)
    if v == int(v):
        return f"{int(v):,}".replace(",", ".")
    texto = f"{v:,.{casas}f}".rstrip("0").rstrip(".")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


# ------------------------------------------------------------------ datas

def ler_data(texto, base: date | None = None) -> date | None:
    """'hoje', 'amanhã', 'depois de amanhã', 'sexta', '15/3', '15/03/2027', '2027-03-15',
    'daqui a 10 dias'. Dia da semana = o próximo (hoje não conta). None se não entendeu."""
    base = base or hoje()
    if isinstance(texto, date):
        return texto
    t = normal(texto)
    if not t:
        return None
    if t in ("hoje",):
        return base
    if t in ("amanha",):
        return base + timedelta(days=1)
    if t in ("depois de amanha",):
        return base + timedelta(days=2)
    if t == "ontem":
        return base - timedelta(days=1)
    m = re.fullmatch(r"(?:daqui a |em )?(\d+) (dia|dias|semana|semanas)", t)
    if m:
        n = int(m.group(1)) * (7 if m.group(2).startswith("semana") else 1)
        return base + timedelta(days=n)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.fullmatch(r"(?:dia )?(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?", t)
    if m:
        d, mes = int(m.group(1)), int(m.group(2))
        ano = m.group(3)
        try:
            if ano:
                a = int(ano)
                return date(a + 2000 if a < 100 else a, mes, d)
            cand = date(base.year, mes, d)
            return cand if cand >= base - timedelta(days=60) else date(base.year + 1, mes, d)
        except ValueError:
            return None
    m = re.fullmatch(r"(?:dia )?(\d{1,2}) de ([a-z]+)(?: de (\d{4}))?", t)
    if m:
        nomes = [normal(x) for x in MESES]
        if m.group(2) in nomes:
            mes = nomes.index(m.group(2)) + 1
            try:
                if m.group(3):
                    return date(int(m.group(3)), mes, int(m.group(1)))
                cand = date(base.year, mes, int(m.group(1)))
                return cand if cand >= base - timedelta(days=60) else date(base.year + 1, mes, int(m.group(1)))
            except ValueError:
                return None
    t2 = t.replace("-feira", "").replace(" feira", "").replace("proxima ", "").replace("proximo ", "")
    nomes = [normal(d) for d in DIAS]
    if t2 in nomes:
        falta = (nomes.index(t2) - base.weekday()) % 7 or 7
        return base + timedelta(days=falta)
    return None


def ler_hora(texto) -> str | None:
    """'14h', '14h30', '14:30', '9', 'meio-dia' -> 'HH:MM'."""
    t = normal(texto).replace(" ", "")
    if t in ("meiodia", "meio-dia"):
        return "12:00"
    m = re.fullmatch(r"(\d{1,2})(?:[h:](\d{2})?)?(?:h|min)?", t)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


def hora_falada(hhmm: str) -> str:
    h, m = hhmm.split(":")
    return f"{int(h)}h" + (m if m != "00" else "")


def data_curta(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def data_falada(d: date, base: date | None = None) -> str:
    """'hoje', 'amanhã', 'sexta (12/12)', 'segunda, 05/01/2027'."""
    base = base or hoje()
    if d == base:
        return "hoje"
    if d == base + timedelta(days=1):
        return "amanhã"
    if d == base - timedelta(days=1):
        return "ontem"
    if 0 < (d - base).days < 7:
        return f"{DIAS[d.weekday()]} ({d.day:02d}/{d.month:02d})"
    return f"{DIAS[d.weekday()]}, {data_curta(d)}"


# ------------------------------------------------------------------ feriados

def pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def feriados_nacionais(ano: int, moveis_facultativos=False) -> dict[date, str]:
    """Feriados nacionais (Lei 662/1949, 6.802/1980, 14.759/2023 e Sexta-feira Santa).
    moveis_facultativos=True junta Carnaval (segunda e terça) e Corpus Christi, que não são
    feriado nacional por lei mas fecham bancos, repartições e quase todos os fóruns."""
    p = pascoa(ano)
    f = {
        date(ano, 1, 1): "Confraternização Universal",
        p - timedelta(days=2): "Sexta-feira Santa",
        date(ano, 4, 21): "Tiradentes",
        date(ano, 5, 1): "Dia do Trabalho",
        date(ano, 9, 7): "Independência",
        date(ano, 10, 12): "Nossa Senhora Aparecida",
        date(ano, 11, 2): "Finados",
        date(ano, 11, 15): "Proclamação da República",
        date(ano, 12, 25): "Natal",
    }
    if ano >= 2024:
        f[date(ano, 11, 20)] = "Dia da Consciência Negra"
    if moveis_facultativos:
        f[p - timedelta(days=48)] = "Carnaval (segunda)"
        f[p - timedelta(days=47)] = "Carnaval (terça)"
        f[p + timedelta(days=60)] = "Corpus Christi"
    return f


def ler_feriados_extras(texto: str, ano: int) -> dict[date, str]:
    """'25/01, 09/07, 20/11/2027' (configuração de feriados locais) -> {data: 'feriado local'}."""
    extras = {}
    for pedaco in re.split(r"[,;\s]+", str(texto or "")):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", pedaco.strip())
        if not m:
            continue
        try:
            d = date(int(m.group(3) or ano), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        if d.year == ano:
            extras[d] = "feriado local"
    return extras


def dia_util(d: date, feriados: dict) -> bool:
    return d.weekday() < 5 and d not in feriados


def somar_dias_uteis(inicio: date, n: int, feriados_do_ano) -> date:
    """Soma n dias úteis depois de `inicio` (o próprio início não conta).
    feriados_do_ano(ano) -> dict de feriados daquele ano."""
    cache: dict[int, dict] = {}

    def fer(d):
        if d.year not in cache:
            cache[d.year] = feriados_do_ano(d.year)
        return cache[d.year]

    d, contados = inicio, 0
    while contados < n:
        d += timedelta(days=1)
        if dia_util(d, fer(d)):
            contados += 1
    return d


def proximo_dia_util(d: date, feriados_do_ano, para_tras=False) -> date:
    passo = timedelta(days=-1 if para_tras else 1)
    while not dia_util(d, feriados_do_ano(d.year)):
        d += passo
    return d


# ------------------------------------------------------------------ banco local

class Banco:
    """Um arquivo JSON na pasta de dados do plugin, com trava e gravação atômica.

    banco = Banco(lambda: plugin.pasta / "clientes.json", {"clientes": [], "seq": 0})
    with banco.mudar() as d: d["clientes"].append(...)
    """

    def __init__(self, arquivo, vazio: dict):
        self._arquivo = arquivo
        self._vazio = vazio
        self._trava = threading.RLock()

    @property
    def caminho(self) -> Path:
        return Path(self._arquivo())

    def ler(self) -> dict:
        with self._trava:
            try:
                d = json.loads(self.caminho.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    return {**json.loads(json.dumps(self._vazio)), **d}
            except Exception:
                pass
            return json.loads(json.dumps(self._vazio))

    def gravar(self, dados: dict):
        with self._trava:
            destino = self.caminho
            destino.parent.mkdir(parents=True, exist_ok=True)
            tmp = destino.with_suffix(".tmp")
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(destino)

    def mudar(self):
        banco = self

        class _Ctx:
            def __enter__(self):
                banco._trava.acquire()
                self.d = banco.ler()
                return self.d

            def __exit__(self, tipo, *_):
                try:
                    if tipo is None:
                        banco.gravar(self.d)
                finally:
                    banco._trava.release()
                return False
        return _Ctx()

    def novo_id(self, d: dict, chave="seq") -> int:
        d[chave] = int(d.get(chave, 0)) + 1
        return d[chave]


def salvar_texto(pasta: Path, nome: str, texto: str, extensao=".md") -> Path:
    """Salva um documento na pasta do plugin com nome seguro e sem sobrescrever."""
    base = re.sub(r"[^a-z0-9]+", "-", normal(nome)).strip("-")[:60] or "documento"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{base}{extensao}"
    n = 2
    while destino.exists():
        destino = pasta / f"{base}-{n}{extensao}"
        n += 1
    destino.write_text(texto, encoding="utf-8")
    return destino


# ------------------------------------------------------------------ agenda com horário

def minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def hhmm(minutos_do_dia: int) -> str:
    return f"{minutos_do_dia // 60:02d}:{minutos_do_dia % 60:02d}"


def conflito(itens, dia: str, hora: str, duracao: int, ignorar_id=None):
    """O primeiro item do mesmo dia que bate no horário (itens com data, hora, duracao)."""
    ini, fim = minutos(hora), minutos(hora) + duracao
    for i in itens:
        if i.get("data") != dia or i.get("id") == ignorar_id or i.get("cancelado"):
            continue
        a = minutos(i["hora"])
        b = a + int(i.get("duracao", 30))
        if ini < b and a < fim:
            return i
    return None


def horarios_livres(itens, dia: str, abre: str, fecha: str, duracao: int, passo=None,
                    depois_de: str | None = None):
    """Horários HH:MM em que cabe um atendimento de `duracao` minutos."""
    passo = passo or duracao
    livres = []
    t = minutos(abre)
    if depois_de:
        t = max(t, -(-minutos(depois_de) // passo) * passo)
    while t + duracao <= minutos(fecha):
        if not conflito(itens, dia, hhmm(t), duracao):
            livres.append(hhmm(t))
        t += passo
    return livres
