# SPDX-License-Identifier: GPL-3.0-or-later
"""Dados da Agenda do Atlas, no mesmo banco dos alarmes (~/.atlas/atlas.db).

Cada compromisso é um evento tipo "compromisso" da tabela eventos (tempo/banco.py): assim o
agendador do núcleo cuida do horário, da repetição e do aviso antes (tempo/aviso_agenda.py),
e a ilha, o resumo da manhã e o celular já enxergam tudo. O que a tabela eventos não tem fica
ao lado, na tabela agenda_extra (a tabela dos alarmes não muda):

  evento_id   id do evento
  duracao     segundos (0 = sem duração)
  lugar       como se fala, com preposição: "no shopping", "na escola"
  origem      "atlas" (marcado aqui) ou "ics" (veio da agenda de fora, só leitura)
  id_externo  UID do .ics (para atualizar e tirar o que sumiu de lá)
"""
from __future__ import annotations

import sqlite3
import threading

from tempo import banco

_TRAVA = threading.RLock()


def _conectar() -> sqlite3.Connection:
    con = sqlite3.connect(banco.caminho(), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS agenda_extra (
        evento_id INTEGER PRIMARY KEY,
        duracao REAL NOT NULL DEFAULT 0,
        lugar TEXT NOT NULL DEFAULT '',
        origem TEXT NOT NULL DEFAULT 'atlas',
        id_externo TEXT NOT NULL DEFAULT '')""")
    con.execute("CREATE INDEX IF NOT EXISTS agenda_extra_externo ON agenda_extra (origem, id_externo)")
    return con


def extra(evento_id: int) -> dict:
    with _TRAVA:
        con = _conectar()
        try:
            l = con.execute("SELECT * FROM agenda_extra WHERE evento_id=?", (int(evento_id),)).fetchone()
        finally:
            con.close()
    return dict(l) if l else {"evento_id": int(evento_id), "duracao": 0.0, "lugar": "",
                              "origem": "atlas", "id_externo": ""}


def guardar_extra(evento_id: int, **campos) -> dict:
    atual = extra(evento_id)
    atual.update({k: v for k, v in campos.items() if k in ("duracao", "lugar", "origem", "id_externo")})
    with _TRAVA:
        con = _conectar()
        try:
            with con:
                con.execute("INSERT OR REPLACE INTO agenda_extra (evento_id, duracao, lugar, origem,"
                            " id_externo) VALUES (?,?,?,?,?)",
                            (int(evento_id), float(atual["duracao"] or 0), str(atual["lugar"] or ""),
                             str(atual["origem"] or "atlas"), str(atual["id_externo"] or "")))
        finally:
            con.close()
    return atual


def compromissos(desde: float | None = None, ate: float | None = None) -> list[dict]:
    """Compromissos pendentes (com os extras juntos), em ordem de horário."""
    evs = [e for e in banco.pendentes(desde=desde, ate=ate) if e["tipo"] == "compromisso"]
    if not evs:
        return []
    with _TRAVA:
        con = _conectar()
        try:
            marcas = ",".join("?" * len(evs))
            extras = {l["evento_id"]: dict(l) for l in con.execute(
                f"SELECT * FROM agenda_extra WHERE evento_id IN ({marcas})", [e["id"] for e in evs])}
        finally:
            con.close()
    saida = []
    for e in evs:
        x = extras.get(e["id"], {})
        saida.append({**e, "duracao_min": round(float(x.get("duracao") or 0) / 60),
                      "lugar": x.get("lugar") or "", "origem": x.get("origem") or "atlas",
                      "id_externo": x.get("id_externo") or ""})
    return saida


def externos(origem: str = "ics") -> dict:
    """{id_externo: compromisso pendente} dos que vieram de fora."""
    return {c["id_externo"]: c for c in compromissos() if c["origem"] == origem and c["id_externo"]}
