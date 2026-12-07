"""Testes do holograma (holograma/imagem.py e holograma/ponte.py). Sem rede de verdade."""
import json

import pytest
from PySide6.QtWidgets import QApplication

from holograma import imagem, ponte
from hud.ilha import rosto

app = QApplication.instance() or QApplication([])


def _q(nome="feliz"):
    q = dict(rosto.parametros(nome))
    q.update(fase=0.0, fala=0.0, escuta=0.0, agito=0.0)
    return q


def test_aneis_do_centro_ate_a_borda():
    r = imagem.raios()
    assert len(r) == 36 and r[-1] == pytest.approx(1.0) and 0.1 < r[0] < 0.12


@pytest.mark.parametrize("colunas", [100, 200])
def test_quadro_polar_tem_o_tamanho_certo_e_mostra_o_rosto(colunas):
    q = imagem.polar(_q(), colunas)
    assert len(q) == colunas * 36 * 3
    claros = sum(1 for i in range(0, len(q), 3) if q[i] + q[i + 1] + q[i + 2] > 600)
    escuros = sum(1 for i in range(0, len(q), 3) if q[i] + q[i + 1] + q[i + 2] < 120)
    assert claros > colunas * 36 * 0.5          # a bolha branca enche o disco
    assert escuros > colunas * 2                # olhos e boca


def test_pedacos_cabem_num_pacote_e_cobrem_todas_as_colunas():
    q = imagem.polar(_q(), 200)
    ps = imagem.pedacos(q, 7, 200)
    assert all(len(p) <= 1472 for p in ps)
    cols = set()
    for p in ps:
        assert p[:2] == b"AQ" and int.from_bytes(p[2:4], "little") == 7
        c, n = int.from_bytes(p[4:6], "little"), p[6]
        assert len(p) == 7 + n * 108
        cols.update(range(c, c + n))
    assert cols == set(range(200))


class Relogio:
    t = 100.0

    def __call__(self):
        return self.t


def test_aviso_acha_o_holograma_e_ignora_o_resto():
    rel = Relogio()
    p = ponte.Ponte(relogio=rel)
    assert not p.aviso(b'{"atlas":"outro"}', "1.2.3.4") and not p.aviso(b"lixo", "1.2.3.4")
    assert p.aviso(json.dumps({"atlas": "holograma", "colunas": 100}).encode(), "10.0.0.9")
    assert p.presente() and p.endereco == ("10.0.0.9", ponte.PORTA) and p.colunas == 100
    rel.t += ponte.SUMIU + 1
    assert not p.presente()


def test_manda_o_quadro_inteiro():
    p = ponte.Ponte(relogio=Relogio())
    p.aviso(b'{"atlas":"holograma","colunas":100}', "10.0.0.2")
    enviados = []
    p._envio = type("S", (), {"sendto": lambda self, d, e: enviados.append((d, e))})()
    n = p.mandar_quadro(_q())
    assert n == len(enviados) == 8 and all(e == ("10.0.0.2", ponte.PORTA) for _, e in enviados)
    assert sum(d[6] for d, _ in enviados) == 100


def test_sem_holograma_nao_marca_para_mandar():
    p = ponte.Ponte(relogio=Relogio())
    p.mudou(_q())
    assert not p._sujo.is_set()
