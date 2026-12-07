"""Plugin Manutenção do PC: casa temporária, comandos de mentira (sem apt, sem rsync de verdade)."""
import shutil
import threading
from collections import namedtuple

import pytest

from tests._plugin_d import ligar, manifesto

Uso = namedtuple("Uso", "total used free")
GB = 1024 ** 3


@pytest.fixture
def amb(tmp_path, monkeypatch):
    casa = tmp_path / "casa"
    (casa / "Documentos").mkdir(parents=True)
    (casa / "Documentos" / "trabalho.txt").write_text("x" * 5000)
    (casa / ".cache" / "thumbnails" / "large").mkdir(parents=True)
    (casa / ".cache" / "thumbnails" / "large" / "a.png").write_bytes(b"0" * 60_000)
    (casa / ".cache" / "huggingface").mkdir()
    (casa / ".cache" / "huggingface" / "modelo.bin").write_bytes(b"1" * 1000)
    (casa / ".local" / "share" / "Trash" / "files").mkdir(parents=True)
    (casa / ".local" / "share" / "Trash" / "files" / "velho.txt").write_bytes(b"2" * 40_000)
    comandos, abertos = [], []
    estado = {"uso": Uso(100 * GB, 50 * GB, 50 * GB)}
    respostas = {
        "apt": (0, "Listando...\nbluez/resolute 5.85 amd64 [atualizável de: 5.84]\n"
                   "vim/resolute 9.1 amd64 [atualizável de: 9.0]\n"),
        "flatpak": (0, "org.gimp.GIMP\n"),
        "snap": (0, "Name Version Rev\nchromium 158 3610\n"),
        "gio": (1, ""),
    }

    def rodar(cmd, tempo=20):
        comandos.append(cmd)
        if "rsync" in cmd:
            origem, destino = cmd[-2], cmd[-1]
            shutil.copytree(origem, destino, dirs_exist_ok=True)
            return 0, ""
        if cmd[0] == "du":
            return 0, "".join(f"{i * 1000}\t{p}\n" for i, p in enumerate(cmd[3:], 1))
        return respostas.get(cmd[0], (1, ""))

    def antes(m):
        monkeypatch.setattr(m, "casa", lambda: casa)
        monkeypatch.setattr(m, "rodar", rodar)
        monkeypatch.setattr(m, "abrir", abertos.append)
        monkeypatch.setattr(m.shutil, "which", lambda n: f"/usr/bin/{n}" if n != "uv" else None)
        monkeypatch.setattr(m.shutil, "disk_usage", lambda p: estado["uso"])

    a = ligar("manutencao_pc", tmp_path, monkeypatch, antes=antes)
    a.casa, a.comandos, a.abertos, a.estado = casa, comandos, abertos, estado
    yield a
    a.desligar()


def test_manifesto_e_niveis(amb):
    manifesto("manutencao_pc")
    niveis = {n: f.nivel.value for n, f in amb.ferramentas.items()}
    assert niveis["limpar_espaco"] == "confirma" and niveis["fazer_backup"] == "confirma"
    assert "ver_temperatura" not in amb.ferramentas          # continua no núcleo


def test_espaco(amb):
    r = amb.rodar("espaco_em_disco")
    assert r.mensagem.startswith("Sobram 50,0 GB de 100,0 GB (50% livre).")
    r = amb.rodar("espaco_em_disco", detalhar=True)
    assert "O que mais ocupa:" in r.mensagem and len(r.dados["maiores"]) == 3


def test_limpar_nao_toca_nos_arquivos_dele(amb):
    r = amb.rodar("limpar_espaco")
    assert r.ok and "liberei 98 KB" in r.mensagem
    assert not list((amb.casa / ".local/share/Trash/files").iterdir())
    assert not list((amb.casa / ".cache/thumbnails").iterdir())
    assert (amb.casa / ".cache/huggingface/modelo.bin").exists()
    assert (amb.casa / "Documentos/trabalho.txt").exists()


def test_atualizacoes(amb):
    r = amb.rodar("ver_atualizacoes")
    assert r.mensagem.startswith("Tem 4 atualizações: 2 do sistema, 1 de apps Flatpak, 1 de apps Snap.")
    assert not amb.abertos
    amb.rodar("ver_atualizacoes", abrir_loja=True)
    assert amb.abertos == [["gnome-software", "--mode=updates"]]
    assert not any("sudo" in c for c in amb.comandos)


def test_backup(amb, tmp_path):
    assert "Falta escolher" in amb.rodar("fazer_backup").mensagem
    pendrive = tmp_path / "PENDRIVE"
    amb.configurar(destino_backup=str(pendrive))
    assert "conectado" in amb.rodar("fazer_backup").mensagem
    pendrive.mkdir()
    r = amb.rodar("fazer_backup")
    assert r.ok and r.mensagem.startswith("Comecei o backup da pasta Documentos")
    for t in threading.enumerate():
        if t.name == "atlas-backup":
            t.join(5)
    assert (pendrive / "Backup do Atlas" / "Documentos" / "trabalho.txt").exists()
    assert amb.voz[-1] == "Backup pronto: suas pastas estão copiadas."
    assert amb.rodar("fazer_backup", so_ver=True).mensagem.startswith("O último backup foi em")


def test_aviso_de_disco_cheio_uma_vez_por_dia(amb):
    assert amb.m.conferir_disco("2026-12-06") is False
    amb.estado["uso"] = Uso(100 * GB, 95 * GB, 5 * GB)
    assert amb.m.conferir_disco("2026-12-06") is True
    assert "quase cheio" in amb.voz[-1]
    assert amb.m.conferir_disco("2026-12-06") is False
    amb.configurar(avisar_disco_cheio=False)
    assert amb.m.conferir_disco("2026-12-07") is False


def test_uma_atualizacao_no_singular(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_contar_atualizacoes", lambda: {"sistema": 0, "flatpak": 1})
    assert amb.rodar("ver_atualizacoes").mensagem.startswith(
        "Tem 1 atualização: 1 de apps Flatpak.")
