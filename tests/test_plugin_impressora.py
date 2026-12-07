"""Plugin oficial "impressora": lp/lpstat/scanimage falsos (saídas reais do CUPS e SANE)."""
import subprocess
from pathlib import Path

import pytest

from aparelhos_comum import ambiente, modulo

LPSTAT_PT = """impressora HP_DeskJet_2700 está inativa.  ativada desde sáb 06 dez 2026 10:00:00
impressora PDF está desabilitada desde sáb 06 dez 2026 09:00:00 -
destino padrão de sistema: HP_DeskJet_2700
"""
LPSTAT_EN = "printer Epson_L3250 is idle.  enabled since Sat Dec  6 10:00:00 2026\n" \
            "system default destination: Epson_L3250\n"
SCANNERS = ("device `v4l:/dev/video0' is a Noname USB Composite Device: DV20 USB  virtual device\n"
            "device `airscan:e0:HP DeskJet 2700' is a eSCL HP DeskJet 2700 ip=10.0.0.30\n")


class CUPS:
    def __init__(self):
        self.comandos = []

    def run(self, args, **k):
        self.comandos.append(args)
        saida, codigo = "", 0
        if args[:3] == ["lpstat", "-p", "-d"]:
            saida = LPSTAT_PT
        elif args[:2] == ["lpstat", "-o"]:
            saida = "HP_DeskJet_2700-12 usuario 1024 sáb 06 dez 2026\n"
        elif args[0] == "scanimage" and "-L" in args:
            saida = SCANNERS
        elif args[0] == "scanimage":
            Path(args[args.index("-o") + 1]).write_bytes(b"%PDF-1.4 falso")
        return subprocess.CompletedProcess(args, codigo, saida, "")


@pytest.fixture
def amb(tmp_path, monkeypatch):
    c = CUPS()
    monkeypatch.setattr(subprocess, "run", c.run)
    a = ambiente("impressora", tmp_path, monkeypatch,
                 config={"pasta_escaneados": str(tmp_path / "escaneados")})
    a.cups = c
    yield a
    a.fechar()


def test_ler_impressoras_pt_e_en(amb):
    from plataforma.linux.dispositivos import ler_impressoras as ler      # formato do lpstat
    assert ler(LPSTAT_PT) == ([{"nome": "HP_DeskJet_2700", "pronta": True},
                               {"nome": "PDF", "pronta": False}], "HP_DeskJet_2700")
    assert ler(LPSTAT_EN) == ([{"nome": "Epson_L3250", "pronta": True}], "Epson_L3250")
    assert ler("lpstat: Nenhuma destinação foi adicionada.") == ([], "")


def test_webcam_nao_e_scanner(amb):
    from plataforma.linux.dispositivos import ler_scanners
    assert ler_scanners(SCANNERS) == ["airscan:e0:HP DeskJet 2700"]


def test_imprimir_arquivo(amb, tmp_path):
    pdf = tmp_path / "trabalho.pdf"
    pdf.write_bytes(b"%PDF")
    r = amb.usar("imprimir_arquivo", arquivo=str(pdf), copias=2)
    assert r.ok and "2 cópias" in r.mensagem, r.mensagem
    assert ["lp", "-d", "HP_DeskJet_2700", "-n", "2", "--", str(pdf)] in amb.cups.comandos
    assert not amb.usar("imprimir_arquivo", arquivo=str(tmp_path / "nao_existe.pdf")).ok


def test_imprimir_tela_nao_guarda_o_print(amb, monkeypatch):
    from executor.ferramentas import janelas
    tirados = []

    def chamar(metodo, caminho):
        Path(caminho).write_bytes(b"png")
        tirados.append(Path(caminho))
        return True
    monkeypatch.setattr(janelas, "chamar", chamar)
    r = amb.usar("imprimir_tela")
    assert r.ok, r.mensagem
    assert any(c[0] == "lp" and c[-1] == str(tirados[0]) for c in amb.cups.comandos)
    assert not tirados[0].exists()


def test_status_e_sem_impressora(amb, monkeypatch):
    r = amb.usar("impressora_status")
    assert r.mensagem == "A impressora HP_DeskJet_2700 está pronta, com 1 na fila."
    monkeypatch.setattr(subprocess, "run", lambda a, **k: subprocess.CompletedProcess(
        a, 1, "lpstat: Nenhuma destinação foi adicionada.\n", ""))
    r = amb.usar("imprimir_tela")
    assert not r.ok and "Impressoras" in r.mensagem


def test_escanear_pdf(amb, tmp_path):
    r = amb.usar("escanear", nome="Boletim")
    assert r.ok, r.mensagem
    arq = tmp_path / "escaneados" / "Boletim.pdf"
    assert arq.is_file()
    cmd = next(c for c in amb.cups.comandos if c[0] == "scanimage" and "-o" in c)
    assert "airscan:e0:HP DeskJet 2700" in cmd and "--format=pdf" in cmd and "--resolution=300" in cmd


def test_escanear_com_o_mesmo_nome_nao_apaga_o_anterior(amb, tmp_path):
    pasta = tmp_path / "escaneados"
    pasta.mkdir()
    (pasta / "Boletim.pdf").write_bytes(b"o escaneado de ontem")
    r = amb.usar("escanear", nome="Boletim")
    assert r.ok and "Boletim (2).pdf" in r.mensagem
    assert (pasta / "Boletim.pdf").read_bytes() == b"o escaneado de ontem"


def test_conversao_que_falha_nao_imprime_pdf_velho(amb, tmp_path, monkeypatch):
    doc = tmp_path / "trabalho.docx"
    doc.write_bytes(b"docx")
    velho = amb.plugin.pasta / "imprimir" / "trabalho.pdf"
    velho.parent.mkdir(parents=True, exist_ok=True)
    velho.write_bytes(b"%PDF velho")
    r = amb.usar("imprimir_arquivo", arquivo=str(doc))   # o soffice falso não cria o PDF
    assert not r.ok and "preparar" in r.mensagem
    assert not any(c[0] == "lp" for c in amb.cups.comandos)
