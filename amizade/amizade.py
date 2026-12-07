"""Amizade do Atlas com o usuário, como um Tamagotchi.

Quanto mais o usuário conversa, conta coisas dele e faz coisas junto com o Atlas, mais a
amizade sobe (0 a 100). Dias inteiros sem falar com ele fazem a amizade cair um pouco.

TABELA DE PONTOS (ajuste aqui)
------------------------------
Ganhos (cada um com limite por dia, em pontos):
  primeira conversa do dia ..... +2   (uma vez por dia)
  cada conversa depois ......... +1   até +2 por dia
  fato novo guardado na memória  +1   até +2 por dia
  começar partida de xadrez .... +1   até +1 por dia
  terminar partida de xadrez ... +2   até +2 por dia  (abandonar não conta)
  fazer coisa junto ............ +1   até +2 por dia  (filme, música, "vou sair", chegada)
  dias seguidos conversando .... +1 a partir de 3 dias, +2 a partir de 7 (na 1ª conversa do dia)
  TETO de ganho por dia ........ +7   (dia bom normal: uns +4; Melhor amigo leva semanas)
Perdas (dia inteiro sem nenhum contato, contado de forma preguiçosa):
  1º dia -3, 2º dia -4, 3º dia -5 ... até -10 por dia. Nunca abaixo de 0.
Níveis: Conhecido 0 · Colega 15 · Amigo 35 · Parceiro 60 · Melhor amigo 85.

CPU: nada roda sozinho. A perda dos dias sem falar é calculada só quando chega um evento ou
quando alguém lê o estado (prompt, ilha, ferramenta), pela data do último contato; a coluna
descontado_ate garante que o mesmo dia nunca é descontado duas vezes.

Banco: <DADOS>/atlas.db (o mesmo do Atlas), tabelas
  amizade_eventos    (id, data, dia, tipo, pontos, quantidade, detalhe)
  amizade_estado     (chave, valor): pontos, ultimo_contato, ultima_conversa, descontado_ate, sequencia
  amizade_conquistas (chave, data)
  amizade_notas      (id, data, tipo, texto): avisos para o Haiku falar UMA vez (nível, conquista, saudade)

Uso no Atlas: amizade.ligar() no núcleo; os ganchos chamam amizade.avisar("conversa") etc.
Sem ligar() (por exemplo nos testes de outras partes) avisar() não faz nada.
"""
from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("atlas.amizade")

# ------------------------------------------------------------------ tabela de pontos
PONTOS = {
    "primeira_conversa": 2,
    "conversa": 1,
    "fato_novo": 1,
    "xadrez_comecou": 1,
    "xadrez_terminou": 2,
    "junto": 1,
}
LIMITE_DIA = {                 # pontos no máximo por dia, por tipo
    "primeira_conversa": 2,
    "conversa": 2,
    "fato_novo": 2,
    "xadrez_comecou": 1,
    "xadrez_terminou": 2,
    "junto": 2,
}
SEQUENCIA_BONUS = [(7, 2), (3, 1)]     # (dias seguidos a partir de, bônus)
TETO_DIA = 7                           # ganho total máximo num dia
PERDA_INICIAL = 3                      # 1º dia sem falar
PERDA_AUMENTO = 1                      # cada dia a mais perde isso a mais
PERDA_MAXIMA = 10                      # teto da perda por dia
MAXIMO = 100

NIVEIS = [(0, "Conhecido"), (15, "Colega"), (35, "Amigo"), (60, "Parceiro"), (85, "Melhor amigo")]

COMO_AGIR = {
    "Conhecido": "Vocês ainda estão se conhecendo. Seja educado, gentil e um pouco formal, sem "
                 "apelidos nem intimidade. Mostre interesse em saber mais dele.",
    "Colega": "Já existe alguma confiança. Pode ser mais solto e fazer uma piada leve de vez em quando.",
    "Amigo": "Vocês são amigos. Fale de igual para igual, com humor, e lembre de coisas que ele contou.",
    "Parceiro": "Vocês são parceiros. Seja brincalhão, provoque de leve, use o que sabe dele e "
                "crie piadas internas.",
    "Melhor amigo": "Vocês são melhores amigos. Fique bem à vontade, íntimo e brincalhão, com "
                    "piadas internas e lembranças do que fizeram juntos, sem perder o carinho.",
}

# Ferramentas do executor que contam como "fazer coisa junto". As que não existirem são
# simplesmente ignoradas. O xadrez fica de fora: ele avisa sozinho (começou/terminou).
FERRAMENTAS_JUNTO = {
    "vou_sair", "assistir_na_tv", "youtube_na_tv", "buscar_na_tv", "assistir",
    "vamos_conversar", "vamos_estudar",
}

# (chave, nome falado, estatística, alvo, como conseguir) — feita quando estatística >= alvo
CONQUISTAS_INFO = [
    ("primeira_conversa", "Primeira conversa", "conversas", 1, "Conversar com o Atlas"),
    ("primeira_vez_junto", "Primeira vez fazendo algo juntos", "juntos", 1,
     "Ver um filme, ouvir música ou estudar com ele"),
    ("primeira_partida", "Primeira partida de xadrez", "partidas", 1, "Começar uma partida de xadrez"),
    ("primeira_vitoria", "Primeira vitória no xadrez", "vitorias", 1, "Ganhar dele no xadrez"),
    ("tres_dias", "Três dias seguidos", "sequencia", 3, "Conversar 3 dias seguidos"),
    ("sete_dias", "Sete dias seguidos", "sequencia", 7, "Conversar 7 dias seguidos"),
    ("dez_fatos", "Dez coisas sobre você", "fatos", 10, "Contar 10 coisas sobre você"),
    ("dez_juntos", "Dez vezes juntos", "juntos", 10, "Fazer 10 coisas juntos"),
    ("dez_partidas", "Dez partidas terminadas", "terminadas", 10, "Terminar 10 partidas de xadrez"),
    ("amigos", "Viramos amigos", "pontos", 35, "Chegar ao nível Amigo"),
    ("trinta_dias", "Trinta dias seguidos", "sequencia", 30, "Conversar 30 dias seguidos"),
    ("trinta_fatos", "Trinta coisas sobre você", "fatos", 30, "Contar 30 coisas sobre você"),
    ("cinquenta_conversas", "Cinquenta conversas", "conversas", 50, "Conversar 50 vezes"),
    ("parceiros", "Parceiros", "pontos", 60, "Chegar ao nível Parceiro"),
    ("cem_conversas", "Cem conversas", "conversas", 100, "Conversar 100 vezes"),
    ("melhores_amigos", "Melhores amigos", "pontos", 85, "Chegar ao nível Melhor amigo"),
]
CONQUISTAS = [(c, n, (lambda e, k=k, a=a: e[k] >= a)) for c, n, k, a, _ in CONQUISTAS_INFO]
NOME_CONQUISTA = {c: n for c, n, _ in CONQUISTAS}

# O que dá ponto, explicado para a tela da amizade: (tipo, texto)
COMO_GANHAR = [
    ("primeira_conversa", "Primeira conversa do dia"),
    ("conversa", "Conversar mais vezes"),
    ("fato_novo", "Me contar coisas sobre você"),
    ("junto", "Fazer algo junto (filme, música, estudo, sair)"),
    ("xadrez_comecou", "Começar uma partida de xadrez"),
    ("xadrez_terminou", "Terminar a partida (sem abandonar)"),
]

NOMES_TIPO = {
    "primeira_conversa": "primeira conversa do dia", "conversa": "conversa",
    "fato_novo": "coisa nova sobre você", "xadrez_comecou": "partida de xadrez",
    "xadrez_terminou": "partida terminada", "junto": "fizemos algo juntos",
    "sequencia": "dias seguidos", "saudade": "dias sem conversar",
}


def nivel_de(pontos: float) -> str:
    nome = NIVEIS[0][1]
    for minimo, n in NIVEIS:
        if pontos >= minimo:
            nome = n
    return nome


def proximo_nivel(pontos: float) -> Optional[tuple]:
    """(nome, pontos que faltam) ou None no último nível."""
    for minimo, n in NIVEIS:
        if pontos < minimo:
            return n, int(minimo - pontos)
    return None


def perda_do_dia(k: int) -> int:
    """Quanto se perde no k-ésimo dia seguido sem falar (k = 1, 2, 3...)."""
    return min(PERDA_INICIAL + (k - 1) * PERDA_AUMENTO, PERDA_MAXIMA)


def _dia(agora: float) -> dt.date:
    return dt.date.fromtimestamp(agora)


def _data(agora: float) -> str:
    return dt.datetime.fromtimestamp(agora).strftime("%Y-%m-%d %H:%M:%S")


class Amizade:
    def __init__(self, banco: Optional[Path] = None, relogio: Callable[[], float] = time.time):
        """banco: caminho do .db (padrão <DADOS>/atlas.db, lido na hora); relogio: o 'agora'."""
        self._banco = Path(banco) if banco else None
        self.relogio = relogio
        self._trava = threading.RLock()
        self.ouvintes: list = []        # funções (ganho: dict) chamadas quando ganha pontos

    # ------------------------------------------------------------ banco
    def caminho(self) -> Path:
        if self._banco is not None:
            return self._banco
        from config import ajustes
        return Path(ajustes.DADOS) / "atlas.db"

    def _conectar(self) -> sqlite3.Connection:
        caminho = self.caminho()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(caminho, timeout=10)
        con.row_factory = sqlite3.Row
        con.executescript("""
            CREATE TABLE IF NOT EXISTS amizade_eventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data TEXT NOT NULL, dia TEXT NOT NULL, tipo TEXT NOT NULL,
                pontos INTEGER NOT NULL DEFAULT 0, quantidade INTEGER NOT NULL DEFAULT 1,
                detalhe TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS amizade_eventos_dia ON amizade_eventos (dia, tipo);
            CREATE TABLE IF NOT EXISTS amizade_estado (chave TEXT PRIMARY KEY, valor TEXT);
            CREATE TABLE IF NOT EXISTS amizade_conquistas (chave TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS amizade_notas (
                id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL,
                tipo TEXT NOT NULL, texto TEXT NOT NULL);
        """)
        return con

    @staticmethod
    def _ler(con, chave, padrao=None):
        linha = con.execute("SELECT valor FROM amizade_estado WHERE chave=?", (chave,)).fetchone()
        return linha["valor"] if linha and linha["valor"] is not None else padrao

    @staticmethod
    def _gravar(con, chave, valor):
        con.execute("INSERT INTO amizade_estado (chave, valor) VALUES (?, ?) "
                    "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave, str(valor)))

    def _pontos(self, con) -> int:
        return int(float(self._ler(con, "pontos", 0)))

    @staticmethod
    def _evento(con, agora, tipo, pontos, quantidade=1, detalhe=""):
        con.execute("INSERT INTO amizade_eventos (data, dia, tipo, pontos, quantidade, detalhe)"
                    " VALUES (?,?,?,?,?,?)",
                    (_data(agora), _dia(agora).isoformat(), tipo, int(pontos), int(quantidade), detalhe))

    @staticmethod
    def _nota(con, agora, tipo, texto, substituir=False):
        if substituir:
            con.execute("DELETE FROM amizade_notas WHERE tipo=?", (tipo,))
        con.execute("INSERT INTO amizade_notas (data, tipo, texto) VALUES (?,?,?)",
                    (_data(agora), tipo, texto))

    # ------------------------------------------------------------ tempo (preguiçoso)
    def _passar_tempo(self, con, agora: float):
        """Desconta os dias inteiros sem contato que ainda não foram descontados."""
        ultimo = self._ler(con, "ultimo_contato")
        if not ultimo:
            return
        ultimo = dt.date.fromisoformat(ultimo)
        hoje = _dia(agora)
        ontem = hoje - dt.timedelta(days=1)
        descontado = self._ler(con, "descontado_ate")
        inicio = ultimo + dt.timedelta(days=1)
        if descontado:
            inicio = max(inicio, dt.date.fromisoformat(descontado) + dt.timedelta(days=1))
        if inicio > ontem:
            return
        perda, dias = 0, 0
        d = inicio
        while d <= ontem:
            perda += perda_do_dia((d - ultimo).days)
            dias += 1
            d += dt.timedelta(days=1)
        pontos = self._pontos(con)
        perda_real = min(perda, pontos)
        self._gravar(con, "pontos", pontos - perda_real)
        self._gravar(con, "descontado_ate", ontem.isoformat())
        self._gravar(con, "sequencia", 0)
        sem_falar = (ontem - ultimo).days
        self._evento(con, agora, "saudade", -perda_real, dias,
                     f"{sem_falar} dia{'s' if sem_falar > 1 else ''} sem conversar")
        if sem_falar >= 3:
            texto = (f"O usuário ficou {sem_falar} dias sem falar com você e a amizade caiu um pouco. "
                     "Mostre uma vez, de leve e com humor, que ficou um pouco chateado e com saudade. "
                     "Depois siga normal, sem cobrar.")
        else:
            texto = (f"O usuário ficou {sem_falar} dia{'s' if sem_falar > 1 else ''} sem falar com você. "
                     "Diga uma vez, de leve, que sentiu falta dele, e siga a conversa sem cobrar.")
        self._nota(con, agora, "saudade", texto, substituir=True)

    def _ganho_hoje(self, con, hoje: dt.date, tipo: Optional[str] = None) -> int:
        sql = "SELECT COALESCE(SUM(pontos), 0) FROM amizade_eventos WHERE dia=? AND pontos > 0"
        args = [hoje.isoformat()]
        if tipo:
            sql += " AND tipo=?"
            args.append(tipo)
        return int(con.execute(sql, args).fetchone()[0])

    # ------------------------------------------------------------ eventos
    def registrar(self, tipo: str, quantidade: int = 1, detalhe: str = "",
                  agora: Optional[float] = None) -> dict:
        """Registra algo que o usuário fez. Devolve {pontos, nivel, subiu, conquistas}."""
        if tipo not in PONTOS or tipo == "primeira_conversa":
            raise ValueError(f"tipo de amizade desconhecido: {tipo}")
        quantidade = max(1, int(quantidade))
        agora = self.relogio() if agora is None else agora
        hoje = _dia(agora)
        with self._trava:
            con = self._conectar()
            try:
                with con:
                    self._passar_tempo(con, agora)
                    antes = self._pontos(con)
                    nivel_antes = nivel_de(antes)
                    sobra = max(0, TETO_DIA - self._ganho_hoje(con, hoje))
                    ganho = 0

                    def ganhar(t, valor, qtd=1, det=""):
                        nonlocal sobra, ganho
                        limite = LIMITE_DIA.get(t)
                        if limite is not None:
                            valor = min(valor, max(0, limite - self._ganho_hoje(con, hoje, t)))
                        valor = max(0, min(valor, sobra))
                        sobra -= valor
                        ganho += valor
                        self._evento(con, agora, t, valor, qtd, det)

                    tipo_real = tipo
                    if tipo == "conversa" and self._ler(con, "ultima_conversa") != hoje.isoformat():
                        ultima = self._ler(con, "ultima_conversa")
                        ontem = (hoje - dt.timedelta(days=1)).isoformat()
                        seq = int(self._ler(con, "sequencia", 0)) + 1 if ultima == ontem else 1
                        self._gravar(con, "sequencia", seq)
                        self._gravar(con, "ultima_conversa", hoje.isoformat())
                        tipo_real = "primeira_conversa"
                        ganhar("primeira_conversa", PONTOS["primeira_conversa"], det=detalhe)
                        bonus = next((b for minimo, b in SEQUENCIA_BONUS if seq >= minimo), 0)
                        if bonus:
                            ganhar("sequencia", bonus, det=f"{seq} dias seguidos")
                    if tipo_real == tipo:
                        ganhar(tipo, PONTOS[tipo] * quantidade, quantidade, detalhe)

                    depois = min(MAXIMO, antes + ganho)
                    self._gravar(con, "pontos", depois)
                    self._gravar(con, "ultimo_contato", hoje.isoformat())
                    nivel_depois = nivel_de(depois)
                    subiu = nivel_depois if NIVEIS_ORDEM[nivel_depois] > NIVEIS_ORDEM[nivel_antes] else None
                    if subiu:
                        self._nota(con, agora, "nivel",
                                   f"Vocês acabaram de subir para o nível {subiu}! Comente isso numa "
                                   "frase curta, com alegria ([muito_feliz]), e siga a conversa.",
                                   substituir=True)
                    novas = self._conquistar(con, agora)
            finally:
                con.close()
        resultado = {"pontos": depois - antes, "total": depois, "nivel": nivel_depois,
                     "subiu": subiu, "conquistas": novas, "tipo": tipo}
        if resultado["pontos"] or subiu or novas:
            for ouvinte in list(self.ouvintes):
                try:
                    ouvinte(resultado)
                except Exception:
                    log.exception("Ouvinte da amizade falhou")
        return resultado

    def _estatisticas(self, con) -> dict:
        def soma(*tipos, detalhe=None):
            sql = (f"SELECT COALESCE(SUM(quantidade), 0) FROM amizade_eventos WHERE tipo IN "
                   f"({','.join('?' * len(tipos))})")
            args = list(tipos)
            if detalhe is not None:
                sql += " AND detalhe=?"
                args.append(detalhe)
            return int(con.execute(sql, args).fetchone()[0])
        return {
            "conversas": soma("conversa", "primeira_conversa"),
            "fatos": soma("fato_novo"),
            "partidas": soma("xadrez_comecou"),
            "terminadas": soma("xadrez_terminou"),
            "vitorias": soma("xadrez_terminou", detalhe="vitória"),
            "juntos": soma("junto"),
            "sequencia": int(self._ler(con, "sequencia", 0)),
            "pontos": self._pontos(con),
        }

    def _conquistar(self, con, agora) -> list:
        """Guarda as conquistas novas (cada uma uma vez só) e devolve os nomes."""
        ja = {l["chave"] for l in con.execute("SELECT chave FROM amizade_conquistas")}
        est = self._estatisticas(con)
        novas = []
        for chave, nome, teste in CONQUISTAS:
            if chave not in ja and teste(est):
                con.execute("INSERT INTO amizade_conquistas (chave, data) VALUES (?, ?)",
                            (chave, _data(agora)))
                novas.append(nome)
        if novas:
            self._nota(con, agora, "conquista",
                       f"Conquista nova na amizade: {', '.join(novas)}. Comente numa frase curta, "
                       "com alegria, e siga a conversa.")
        return novas

    # ------------------------------------------------------------ leitura
    def estado(self, agora: Optional[float] = None, ultimos: int = 8) -> dict:
        agora = self.relogio() if agora is None else agora
        hoje = _dia(agora)
        with self._trava:
            con = self._conectar()
            try:
                with con:
                    self._passar_tempo(con, agora)
                pontos = self._pontos(con)
                ultimo = self._ler(con, "ultimo_contato")
                sem_falar = max(0, (hoje - dt.date.fromisoformat(ultimo)).days - 1) if ultimo else 0
                ultima_conversa = self._ler(con, "ultima_conversa")
                seq = int(self._ler(con, "sequencia", 0))
                if not ultima_conversa or (hoje - dt.date.fromisoformat(ultima_conversa)).days > 1:
                    seq = 0
                conquistas = [(l["chave"], NOME_CONQUISTA.get(l["chave"], l["chave"]), l["data"])
                              for l in con.execute("SELECT * FROM amizade_conquistas ORDER BY data, chave")]
                eventos = [dict(l) for l in con.execute(
                    "SELECT * FROM amizade_eventos WHERE pontos != 0 ORDER BY id DESC LIMIT ?", (ultimos,))]
                est = self._estatisticas(con)
                hoje_tipo = {t: self._ganho_hoje(con, hoje, t) for t in LIMITE_DIA}
                hoje_total = self._ganho_hoje(con, hoje)
            finally:
                con.close()
        feitas = {c: d for c, _n, d in conquistas}
        est_seq = dict(est, sequencia=max(seq, est["sequencia"]))
        todas = [{"chave": c, "nome": n, "como": como, "feita": c in feitas,
                  "data": feitas.get(c), "atual": min(int(est_seq.get(k, 0)), alvo), "alvo": alvo}
                 for c, n, k, alvo, como in CONQUISTAS_INFO]
        hoje_lista = [{"tipo": t, "nome": nome, "ganho": hoje_tipo.get(t, 0),
                       "limite": LIMITE_DIA[t], "vale": PONTOS[t]} for t, nome in COMO_GANHAR]
        prox = proximo_nivel(pontos)
        return {
            "pontos": pontos, "nivel": nivel_de(pontos),
            "proximo": prox[0] if prox else None, "faltam": prox[1] if prox else 0,
            "sequencia": seq, "dias_sem_falar": sem_falar,
            "humor": humor_de_fundo(pontos, sem_falar),
            "conquistas": conquistas, "ultimos": eventos, "estatisticas": est,
            "todas_conquistas": todas, "hoje": hoje_lista, "hoje_total": hoje_total,
            "teto_dia": TETO_DIA, "niveis": [(m, n) for m, n in NIVEIS],
        }

    def contexto(self, agora: Optional[float] = None) -> str:
        """Texto para o prompt do sistema. Os avisos (nível, conquista, saudade) saem uma vez só."""
        e = self.estado(self.relogio() if agora is None else agora, ultimos=0)
        texto = self._texto_fixo(e, pontos=True)
        notas = self.avisos()
        return texto + ("\nAvisos (fale disso só agora, uma vez): " + notas if notas else "")

    def contexto_fixo(self, agora: Optional[float] = None) -> str:
        """Igual ao contexto, sem os pontos nem os avisos: só muda quando muda o nível, o
        humor ou a sequência de dias. Fica nas instruções sem estragar o cache da API."""
        e = self.estado(self.relogio() if agora is None else agora, ultimos=0)
        return self._texto_fixo(e, pontos=False)

    def avisos(self) -> str:
        """Os avisos de uma vez só (subiu de nível, conquista, saudade), já consumidos."""
        with self._trava:
            con = self._conectar()
            try:
                with con:
                    notas = [l["texto"] for l in con.execute("SELECT * FROM amizade_notas ORDER BY id")]
                    con.execute("DELETE FROM amizade_notas")
            finally:
                con.close()
        return " ".join(notas)

    def _texto_fixo(self, e: dict, pontos: bool) -> str:
        linhas = ["## Sua amizade com o usuário",
                  f"Nível: {e['nivel']}" + (f" ({e['pontos']} de 100)." if pontos else ".")
                  + (f" Vocês conversam há {e['sequencia']} dias seguidos." if e["sequencia"] >= 2 else ""),
                  "Como agir: " + COMO_AGIR[e["nivel"]],
                  "Humor de fundo: " + FRASE_HUMOR[e["humor"]],
                  "Só fale da amizade ou dos pontos se ele perguntar ou se houver aviso abaixo."]
        return "\n".join(linhas)

    def resumo_falado(self, agora: Optional[float] = None) -> str:
        """Frase curta para a ferramenta como_esta_nossa_amizade."""
        e = self.estado(agora, ultimos=0)
        partes = [f"Somos {e['nivel'].lower()}s, com {e['pontos']} de 100 pontos de amizade."
                  if e["nivel"] != "Melhor amigo" else
                  f"Somos melhores amigos, com {e['pontos']} de 100 pontos de amizade."]
        if e["proximo"]:
            partes.append(f"Faltam {e['faltam']} para {e['proximo']}.")
        if e["sequencia"] >= 2:
            partes.append(f"Estamos há {e['sequencia']} dias seguidos conversando.")
        if e["dias_sem_falar"]:
            partes.append(f"Você ficou {e['dias_sem_falar']} dia{'s' if e['dias_sem_falar'] > 1 else ''} sem falar comigo.")
        return " ".join(partes)


NIVEIS_ORDEM = {nome: i for i, (_m, nome) in enumerate(NIVEIS)}

FRASE_HUMOR = {
    "chateado": "um pouco chateado e com saudade, porque ele sumiu uns dias.",
    "saudade": "com saudade, porque ele passou um tempo sem aparecer.",
    "muito_feliz": "muito feliz com a amizade de vocês.",
    "feliz": "feliz e à vontade com ele.",
    "neutro": "tranquilo, ainda conhecendo ele.",
}


def humor_de_fundo(pontos: int, dias_sem_falar: int) -> str:
    if dias_sem_falar >= 3:
        return "chateado"
    if dias_sem_falar >= 1:
        return "saudade"
    if pontos >= 85:
        return "muito_feliz"
    if pontos >= 35:
        return "feliz"
    return "neutro"


def texto_para_ilha(ganho: dict) -> tuple:
    """(texto curto, festa?) para a ilha mostrar depois de um ganho."""
    if ganho.get("subiu"):
        return f"Agora somos: {ganho['subiu']}!", True
    if ganho.get("conquistas"):
        return f"Conquista: {ganho['conquistas'][0]}", True
    if ganho.get("pontos", 0) > 0:
        return f"+{ganho['pontos']} amizade", False
    return "", False


# ------------------------------------------------------------------ instância do Atlas
_atual: Optional[Amizade] = None


def ligar(banco: Optional[Path] = None) -> Amizade:
    """Cria a amizade do Atlas (o núcleo chama ao ligar)."""
    global _atual
    _atual = Amizade(banco)
    return _atual


def desligar():
    global _atual
    _atual = None


def atual() -> Optional[Amizade]:
    return _atual


def avisar(tipo: str, quantidade: int = 1, detalhe: str = "") -> Optional[dict]:
    """Gancho seguro: registra se a amizade está ligada; nunca derruba quem chamou."""
    if _atual is None:
        return None
    try:
        return _atual.registrar(tipo, quantidade, detalhe)
    except Exception:
        log.exception("Amizade: não consegui registrar %s", tipo)
        return None


def contexto() -> str:
    if _atual is None:
        return ""
    try:
        return _atual.contexto()
    except Exception:
        log.exception("Amizade: contexto falhou")
        return ""


def contexto_fixo() -> str:
    if _atual is None:
        return ""
    try:
        return _atual.contexto_fixo()
    except Exception:
        log.exception("Amizade: contexto falhou")
        return ""


def avisos() -> str:
    if _atual is None:
        return ""
    try:
        notas = _atual.avisos()
    except Exception:
        log.exception("Amizade: avisos falharam")
        return ""
    return "Aviso da amizade (fale disso só agora, uma vez): " + notas if notas else ""


def ao_executar(nome: str, argumentos: dict, resultado) -> None:
    """Ouvinte do Registro.ao_executar: ações feitas junto contam pontos."""
    if nome in FERRAMENTAS_JUNTO and getattr(resultado, "ok", False):
        avisar("junto", detalhe=nome)
