"""Plugin Fotos: fotos de mentira (JPEG com EXIF feito à mão) numa casa temporária."""
import os
import struct
import time

import pytest

from tests._plugin_d import ligar, manifesto


def jpeg_com_exif(caminho, data_txt, extra=b""):
    """JPEG mínimo com EXIF: IFD0 -> ExifIFD -> DateTimeOriginal (little endian)."""
    valor = data_txt.encode() + b"\x00"                 # 20 bytes
    # TIFF: cabeçalho(8) + IFD0 (2 + 12 + 4 = 18) em 8 -> ExifIFD em 26 (2 + 12 + 4) -> data em 44
    tiff = b"II*\x00" + struct.pack("<I", 8)
    tiff += struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, 26) + b"\x00" * 4
    tiff += struct.pack("<H", 1) + struct.pack("<HHII", 0x9003, 2, len(valor), 44) + b"\x00" * 4
    tiff += valor
    app1 = b"Exif\x00\x00" + tiff
    dados = b"\xff\xd8" + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + extra + b"\xff\xd9"
    caminho.write_bytes(dados)


@pytest.fixture
def amb(tmp_path, monkeypatch):
    casa = tmp_path / "casa"
    img = casa / "Imagens"
    (img / "Praia 2025").mkdir(parents=True)
    jpeg_com_exif(img / "Praia 2025" / "DSC001.jpg", "2025:12:28 10:00:00", b"a")
    jpeg_com_exif(img / "Praia 2025" / "DSC002.jpg", "2025:12:29 11:00:00", b"b")
    jpeg_com_exif(img / "aniversario.jpg", "2026:03:10 20:00:00", b"c")
    (img / "IMG_20260704_101010.png").write_bytes(b"png falso")
    copia = img / "copia do aniversario.jpg"
    copia.write_bytes((img / "aniversario.jpg").read_bytes())
    antigo = time.time() - 86400 * 30
    os.utime(img / "aniversario.jpg", (antigo, antigo))
    abertos, lixo = [], []

    def antes(m):
        monkeypatch.setattr(m, "casa", lambda: casa)
        monkeypatch.setattr(m, "abrir", abertos.append)
        monkeypatch.setattr(m, "lixeira", lambda f: lixo.append(f) or f.unlink() or True)

    a = ligar("fotos", tmp_path, monkeypatch, antes=antes)
    a.img, a.abertos, a.lixo = img, abertos, lixo
    yield a
    a.desligar()


def test_manifesto_e_niveis(amb):
    assert manifesto("fotos").permissoes == ["arquivos"]
    niveis = {n: f.nivel.value for n, f in amb.ferramentas.items()}
    assert niveis["organizar_fotos"] == "confirma" and niveis["apagar_repetidas"] == "confirma"


def test_exif_e_data_no_nome(amb):
    from datetime import date
    assert amb.m.data_exif(amb.img / "Praia 2025" / "DSC001.jpg") == date(2025, 12, 28)
    assert amb.m.data_da_foto(amb.img / "IMG_20260704_101010.png") == date(2026, 7, 4)


def test_achar_por_pasta_e_por_data(amb):
    r = amb.rodar("achar_fotos", termos="fotos da praia")
    assert r.mensagem == "Achei 2 fotos. Abri para você ver."
    pasta = amb.abertos[-1]
    assert pasta.endswith("achadas") and len(os.listdir(pasta)) == 2
    r = amb.rodar("achar_fotos", desde="2025-12-01", ate="2025-12-31")
    assert r.mensagem.startswith("Achei 2 fotos")
    r = amb.rodar("achar_fotos", desde="2026-07-01", ate="2026-07-31")
    assert r.mensagem.startswith("Achei 1 foto") and amb.abertos[-1].endswith(".png")
    assert "Não achei" in amb.rodar("achar_fotos", termos="natal").mensagem


def test_organizar_por_ano_e_mes(amb):
    r = amb.rodar("planejar_organizacao")
    assert r.mensagem.startswith("3 fotos soltas em Imagens iriam para 2 pastas")
    r = amb.rodar("organizar_fotos")
    assert r.ok and "Organizei 3 fotos" in r.mensagem
    assert (amb.img / "2026" / "03 março" / "aniversario.jpg").exists()
    assert (amb.img / "2026" / "07 julho" / "IMG_20260704_101010.png").exists()
    assert (amb.img / "Praia 2025" / "DSC001.jpg").exists()      # subpasta fica como estava
    assert "já está organizado" in amb.rodar("planejar_organizacao").mensagem


def test_repetidas_vao_para_a_lixeira_e_fica_a_mais_antiga(amb):
    r = amb.rodar("achar_repetidas")
    assert r.mensagem.startswith("1 cópias repetidas") or r.mensagem.startswith("1 cópia")
    assert not amb.lixo
    r = amb.rodar("apagar_repetidas")
    assert r.ok and [f.name for f in amb.lixo] == ["copia do aniversario.jpg"]
    assert (amb.img / "aniversario.jpg").exists()
    assert amb.rodar("achar_repetidas").mensagem == "Não tem foto repetida."


def test_pasta_extra_dentro_de_imagens_e_atalho_nao_viram_repetidas(amb):
    """A mesma foto vista duas vezes (pasta extra dentro de Imagens, atalho) não é cópia:
    antes, apagar_repetidas mandava a ÚNICA foto para a lixeira."""
    amb.lixo.clear()
    (amb.img / "copia do aniversario.jpg").unlink()
    (amb.img / "atalho.jpg").symlink_to(amb.img / "Praia 2025" / "DSC001.jpg")
    (amb.img / "quebrado.jpg").symlink_to(amb.img / "nao existe.jpg")
    amb.configurar(pastas=str(amb.img / "Praia 2025"))
    assert amb.rodar("achar_repetidas").mensagem == "Não tem foto repetida."
    amb.rodar("apagar_repetidas")
    assert not amb.lixo and (amb.img / "Praia 2025" / "DSC001.jpg").exists()
    r = amb.rodar("achar_fotos", termos="dsc001", mostrar=False)
    assert r.mensagem.startswith("Achei 1 foto.")
