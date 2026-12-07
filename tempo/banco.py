"""Banco dos eventos de tempo (timers, alarmes, lembretes e agenda) em <DADOS>/atlas.db.

Tabela eventos:
  id        número
  tipo      timer | alarme | lembrete | compromisso
  quando    instante do próximo disparo, em segundos desde 1970 (UTC) — fácil de comparar
  texto     nome do timer, assunto do lembrete...
  repetir   dias da semana "0,1,2,3,4" (0 = segunda, como no Python) ou "" (não repete)
  criado    instante em que foi criado
  estado    ativo | disparado | cancelado | adiado (soneca: pendente de novo)
  duracao   segundos do timer (para falar "timer de dez minutos"); 0 nos outros
  disparado_em  último instante em que tocou (para a soneca saber "o último que tocou")

Seguro entre threads: uma trava e uma conexão curta por operação. Quem quiser saber que
algo mudou (o Agendador) se inscreve em ao_mudar e é acordado na hora.
"""
import sqlite3
import threading
import time
from pathlib import Path

TIPOS = ("timer", "alarme", "lembrete", "compromisso")
PENDENTES = ("ativo", "adiado")
COLUNAS = ("id", "tipo", "quando", "texto", "repetir", "criado", "estado", "duracao", "disparado_em")

_TRAVA = threading.RLock()
_pasta: Path | None = None
_ouvintes: list = []


def definir_pasta(pasta) -> None:
    """Troca a pasta de dados (os testes usam uma pasta temporária)."""
    global _pasta
    _pasta = Path(pasta)


def caminho() -> Path:
    global _pasta
    if _pasta is None:
        from config import ajustes          # só aqui: os testes não precisam do config
        _pasta = ajustes.DADOS
    _pasta.mkdir(parents=True, exist_ok=True)
    return _pasta / "atlas.db"


def ao_mudar(funcao) -> None:
    """Inscreve uma função sem argumentos chamada sempre que um evento muda."""
    if funcao not in _ouvintes:
        _ouvintes.append(funcao)


def sair_de_ao_mudar(funcao) -> None:
    if funcao in _ouvintes:
        _ouvintes.remove(funcao)


def _avisar():
    for f in list(_ouvintes):
        try:
            f()
        except Exception:
            pass


def _conectar() -> sqlite3.Connection:
    con = sqlite3.connect(caminho(), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS eventos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tipo TEXT NOT NULL CHECK (tipo IN ('timer','alarme','lembrete','compromisso')),
        quando REAL NOT NULL,
        texto TEXT NOT NULL DEFAULT '',
        repetir TEXT NOT NULL DEFAULT '',
        criado REAL NOT NULL,
        estado TEXT NOT NULL DEFAULT 'ativo'
            CHECK (estado IN ('ativo','disparado','cancelado','adiado')),
        duracao REAL NOT NULL DEFAULT 0,
        disparado_em REAL)""")
    con.execute("CREATE INDEX IF NOT EXISTS eventos_pendentes ON eventos (estado, quando)")
    return con


def _dict(linha) -> dict | None:
    return dict(linha) if linha is not None else None


def criar(tipo: str, quando: float, texto: str = "", repetir: str = "",
          duracao: float = 0, estado: str = "ativo") -> dict:
    if tipo not in TIPOS:
        raise ValueError(f"tipo desconhecido: {tipo}")
    with _TRAVA:
        con = _conectar()
        try:
            with con:
                cur = con.execute(
                    "INSERT INTO eventos (tipo, quando, texto, repetir, criado, estado, duracao)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (tipo, float(quando), texto or "", repetir or "", time.time(), estado, float(duracao)))
            evento = _dict(con.execute("SELECT * FROM eventos WHERE id=?", (cur.lastrowid,)).fetchone())
        finally:
            con.close()
    _avisar()
    return evento


def pegar(id_: int) -> dict | None:
    with _TRAVA:
        con = _conectar()
        try:
            return _dict(con.execute("SELECT * FROM eventos WHERE id=?", (int(id_),)).fetchone())
        finally:
            con.close()


def atualizar(id_: int, **campos) -> dict | None:
    campos = {k: v for k, v in campos.items() if k in COLUNAS and k != "id"}
    if not campos:
        return pegar(id_)
    with _TRAVA:
        con = _conectar()
        try:
            with con:
                sets = ", ".join(f"{k}=?" for k in campos)
                con.execute(f"UPDATE eventos SET {sets} WHERE id=?", (*campos.values(), int(id_)))
            evento = _dict(con.execute("SELECT * FROM eventos WHERE id=?", (int(id_),)).fetchone())
        finally:
            con.close()
    _avisar()
    return evento


def pendentes(ate: float | None = None, desde: float | None = None) -> list[dict]:
    """Eventos ativos/adiados em ordem de horário (opcionalmente só entre desde e ate)."""
    sql = "SELECT * FROM eventos WHERE estado IN ('ativo','adiado')"
    args = []
    if desde is not None:
        sql += " AND quando >= ?"
        args.append(desde)
    if ate is not None:
        sql += " AND quando <= ?"
        args.append(ate)
    sql += " ORDER BY quando, id"
    with _TRAVA:
        con = _conectar()
        try:
            return [dict(l) for l in con.execute(sql, args)]
        finally:
            con.close()


def proximo() -> dict | None:
    with _TRAVA:
        con = _conectar()
        try:
            return _dict(con.execute(
                "SELECT * FROM eventos WHERE estado IN ('ativo','adiado') ORDER BY quando, id LIMIT 1"
            ).fetchone())
        finally:
            con.close()


def ultimo_disparado() -> dict | None:
    """O último evento que tocou de verdade (não os perdidos com o PC desligado)."""
    with _TRAVA:
        con = _conectar()
        try:
            return _dict(con.execute(
                "SELECT * FROM eventos WHERE disparado_em IS NOT NULL"
                " ORDER BY disparado_em DESC, id DESC LIMIT 1").fetchone())
        finally:
            con.close()


def cancelar_todos() -> int:
    with _TRAVA:
        con = _conectar()
        try:
            with con:
                n = con.execute("UPDATE eventos SET estado='cancelado'"
                                " WHERE estado IN ('ativo','adiado')").rowcount
        finally:
            con.close()
    _avisar()
    return n
