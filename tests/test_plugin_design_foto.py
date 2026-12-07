"""Pacote Design e foto (plugins/exemplos/design_foto): paleta, contraste, tamanhos, fotos."""
import os
import struct
from datetime import datetime

import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("design_foto", tmp_path, monkeypatch)


def tiff(data_txt: str, e="<") -> bytes:
    """Bloco TIFF mínimo: IFD0 -> Exif IFD -> DateTimeOriginal."""
    cab = (b"II*\0" if e == "<" else b"MM\0*") + struct.pack(e + "I", 8)
    ifd0 = struct.pack(e + "H", 1) + struct.pack(e + "HHII", 0x8769, 4, 1, 26) + struct.pack(e + "I", 0)
    valor = data_txt.encode() + b"\0"
    exif = struct.pack(e + "H", 1) + struct.pack(e + "HHII", 0x9003, 2, len(valor), 44) + struct.pack(e + "I", 0)
    return cab + ifd0 + exif + valor


def jpeg(data_txt: str, e="<", extra=b"") -> bytes:
    app1 = b"Exif\0\0" + tiff(data_txt, e)
    return (b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 4) + b"JF" +
            b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xda\0\x02" + extra)


def test_manifesto():
    info = manifesto("design_foto")
    assert info.para == ["designer", "fotógrafo"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == ["arquivos"]


def test_paleta(amb):
    r = amb.rodar("designer_paleta", cor="#FF0000")
    assert r.ok and r.dados["complementar"] == ["#FF0000", "#00FFFF"]
    assert r.dados["triade"] == ["#FF0000", "#00FF00", "#0000FF"]
    assert r.dados["analoga"] == ["#FF0080", "#FF0000", "#FF8000"]
    assert len(r.dados["monocromatica"]) == 5 and "#FF0000" in r.dados["monocromatica"]
    r = amb.rodar("designer_paleta", cor="azul marinho", tipo="complementar")
    assert list(r.dados) == ["complementar"] and r.dados["complementar"][0] == "#000080"
    assert amb.rodar("designer_paleta", cor="f00").dados["complementar"][1] == "#00FFFF"
    assert not amb.rodar("designer_paleta", cor="cor de burro quando foge").ok
    # "cinza escuro" tem que ser mais escuro que "cinza" (o darkgray do CSS é mais claro)
    escuro = amb.rodar("designer_paleta", cor="cinza escuro", tipo="complementar").dados["complementar"][0]
    assert int(escuro[1:3], 16) < 0x80


def test_contraste(amb):
    r = amb.rodar("designer_contraste", texto="preto", fundo="branco")
    assert r.dados["razao"] == 21 and "21 para 1" in r.mensagem and "AAA" in r.mensagem
    r = amb.rodar("designer_contraste", texto="#777777", fundo="#FFFFFF")       # 4,47
    assert r.dados["aa_grande"] and not r.dados["aa_normal"]
    assert "4,47 para 1" in r.mensagem and "texto grande" in r.mensagem
    r = amb.rodar("designer_contraste", texto="branco", fundo="laranja")
    assert not r.dados["aa_grande"] and "Não passa" in r.mensagem
    assert not amb.rodar("designer_contraste", texto="xyz", fundo="branco").ok


def test_tamanhos(amb):
    r = amb.rodar("designer_tamanho_rede", formato="instagram_stories_reels")
    assert "1080 por 1920" in r.mensagem
    r = amb.rodar("designer_tamanho_rede", formato="youtube")
    assert "Thumbnail do YouTube (16:9): 1280 por 720" in r.mensagem and "confira" in r.mensagem
    assert len(amb.rodar("designer_tamanho_rede").dados) == len(amb.m.TAMANHOS)
    assert not amb.rodar("designer_tamanho_rede", formato="orkut").ok


def test_exif_a_mao(amb, tmp_path):
    a = tmp_path / "a.jpg"
    a.write_bytes(jpeg("2025:03:15 10:20:30"))
    assert amb.m.data_exif(a) == datetime(2025, 3, 15, 10, 20, 30)
    m = tmp_path / "m.jpg"
    m.write_bytes(jpeg("2024:11:02 08:00:00", e=">"))
    assert amb.m.data_exif(m) == datetime(2024, 11, 2, 8, 0)
    raw = tmp_path / "r.dng"
    raw.write_bytes(tiff("2023:01:05 12:00:00"))
    assert amb.m.data_exif(raw) == datetime(2023, 1, 5, 12, 0)
    lixo = tmp_path / "x.jpg"
    lixo.write_bytes(b"\xff\xd8\xff\xdb\x00\x04ab")
    assert amb.m.data_exif(lixo) is None


def test_organizar_simula_e_move(amb, tmp_path):
    fotos = tmp_path / "fotos"
    fotos.mkdir()
    (fotos / "a.jpg").write_bytes(jpeg("2025:03:15 10:20:30"))
    (fotos / "b.jpg").write_bytes(jpeg("2025:03:20 10:20:30", extra=b"b"))
    (fotos / "c.png").write_bytes(b"png")
    os.utime(fotos / "c.png", (datetime(2024, 7, 1).timestamp(),) * 2)
    (fotos / "nota.txt").write_text("não é foto")
    (fotos / "2025" / "03").mkdir(parents=True)
    (fotos / "2025" / "03" / "a.jpg").write_bytes(b"ja estava")

    r = amb.rodar("fotografo_organizar_simular", pasta=str(fotos))
    assert r.ok and r.dados["fotos"] == 3 and r.dados["sem_exif"] == 1
    assert "julho de 2024: 1; março de 2025: 2" in r.mensagem
    assert (fotos / "a.jpg").exists()                                   # simular não mexe

    assert amb.car.registro.ferramentas["fotografo_organizar_mover"].nivel == "confirma"
    r = amb.rodar("fotografo_organizar_mover", pasta=str(fotos))
    assert r.dados["movidas"] == 3
    assert (fotos / "2025" / "03" / "a-2.jpg").exists() and (fotos / "2025" / "03" / "b.jpg").exists()
    assert (fotos / "2024" / "07" / "c.png").exists() and (fotos / "nota.txt").exists()
    assert (fotos / "2025" / "03" / "a.jpg").read_bytes() == b"ja estava"


def test_pasta_inexistente(amb, tmp_path):
    assert not amb.rodar("fotografo_organizar_simular", pasta=str(tmp_path / "nada")).ok
    assert not amb.rodar("fotografo_duplicadas", pasta=str(tmp_path / "nada")).ok


def test_duplicadas(amb, tmp_path):
    fotos = tmp_path / "f"
    (fotos / "sub").mkdir(parents=True)
    (fotos / "a.jpg").write_bytes(b"x" * 1000)
    (fotos / "sub" / "copia.jpg").write_bytes(b"x" * 1000)
    (fotos / "c.jpg").write_bytes(b"y" * 1000)                           # mesmo tamanho, outra
    (fotos / "d.txt").write_bytes(b"x" * 1000)                           # não é foto
    r = amb.rodar("fotografo_duplicadas", pasta=str(fotos))
    assert r.ok and len(r.dados["grupos"]) == 1 and len(r.dados["grupos"][0]) == 2
    assert "1 foto repetida" in r.mensagem and "não apaguei" in r.mensagem
    assert (fotos / "a.jpg").exists() and (fotos / "sub" / "copia.jpg").exists()
    assert "sub/copia.jpg" in open(r.dados["relatorio"], encoding="utf-8").read()
    (fotos / "sub" / "copia.jpg").unlink()
    assert "Nenhuma" in amb.rodar("fotografo_duplicadas", pasta=str(fotos)).mensagem
