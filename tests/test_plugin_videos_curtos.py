"""Plugin Vídeos curtos (plugins/exemplos/videos_curtos): ffmpeg, ffprobe e transcrição de
mentira (nada pesado roda no teste)."""
import subprocess
from pathlib import Path

import pytest

from _ajuda_plugins_ij import desligar, ligar


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("videos_curtos", tmp_path, monkeypatch, config={"pasta": str(tmp_path / "saida")})
    a.abertos, a.cmds = [], []
    monkeypatch.setattr(a.m, "abrir", a.abertos.append)
    monkeypatch.setattr(a.m, "_pasta_xdg", lambda chave, padrao: tmp_path / chave.lower())
    monkeypatch.setattr(a.m.shutil, "which", lambda p: "/usr/bin/" + p)
    monkeypatch.setattr(a.m, "sondar", lambda arq: {"duracao": 42.0, "audio": True,
                                                    "largura": 1920, "altura": 1080})

    def rodar(cmd, cwd=None, tempo=1800):
        a.cmds.append((cmd, cwd))
        Path(cmd[-1]).write_bytes(b"video")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr(a.m, "rodar", rodar)
    videos = tmp_path / "videos"
    videos.mkdir()
    a.video = videos / "festa.mp4"
    a.video.write_bytes(b"original")
    yield a
    a.m.esperar(5)
    desligar(a)


def test_manifesto(amb):
    assert {"cortar_video", "video_vertical", "colocar_trilha", "legendar_video"} <= set(amb.ferramentas)
    assert all(amb.ferramentas[n].nivel == "avisa" for n in ("cortar_video", "legendar_video"))


@pytest.mark.parametrize("texto,esperado", [("1:05", 65), ("65", 65), ("1m5s", 65),
                                            ("1 minuto e 5", 65), ("0:00:30", 30), ("2,5", 2.5),
                                            ("", None), ("abc", None)])
def test_tempos(amb, texto, esperado):
    assert amb.m.segundos(texto) == esperado


def test_cortar_em_segundo_plano_e_avisa(amb, tmp_path):
    r = amb.rodar("cortar_video", inicio="0:10", fim="1:05")
    assert r.ok and "Comecei" in r.mensagem
    assert amb.m.esperar(5)
    cmd = amb.cmds[0][0]
    assert cmd[cmd.index("-ss") + 1] == "10.000" and cmd[cmd.index("-t") + 1] == "55.000"
    assert cmd[cmd.index("-i") + 1] == str(amb.video)
    assert cmd[-1] == str(tmp_path / "saida" / "festa_corte.mp4")
    assert amb.voz == ["O corte do vídeo ficou pronto."] and amb.abertos == [Path(cmd[-1])]
    assert amb.video.read_bytes() == b"original"            # a original não muda


def test_fim_antes_do_inicio(amb):
    r = amb.rodar("cortar_video", inicio="50", fim="10")
    assert not r.ok and amb.cmds == []


def test_vertical_usa_o_ultimo_feito(amb, tmp_path):
    amb.rodar("cortar_video", inicio="0", duracao="15")
    amb.m.esperar(5)
    amb.rodar("video_vertical")
    amb.m.esperar(5)
    cmd = amb.cmds[1][0]
    assert cmd[cmd.index("-i") + 1].endswith("festa_corte.mp4")
    assert "1080:1920" in cmd[cmd.index("-filter_complex") + 1]
    assert cmd[-1].endswith("festa_vertical.mp4")


def test_um_por_vez(amb, monkeypatch):
    import threading
    solta = threading.Event()
    antigo = amb.m.rodar

    def lento(cmd, cwd=None, tempo=1800):
        solta.wait(5)
        return antigo(cmd, cwd, tempo)
    monkeypatch.setattr(amb.m, "rodar", lento)
    assert amb.rodar("video_vertical").ok
    r = amb.rodar("cortar_video", inicio="1")
    assert not r.ok and "terminando" in r.mensagem
    solta.set()


def test_trilha_pega_a_ultima_musica_do_plugin_musica(amb, tmp_path):
    pasta_musica = amb.dados.parent / "musica_ia"
    pasta_musica.mkdir(parents=True)
    musica = tmp_path / "jingle.wav"
    musica.write_bytes(b"RIFF")
    (pasta_musica / "config.json").write_text(f'{{"ultima": "{musica}"}}')
    assert amb.rodar("colocar_trilha", volume=40).ok
    amb.m.esperar(5)
    cmd = amb.cmds[0][0]
    assert str(musica) in cmd and "volume=0.40" in cmd[cmd.index("-filter_complex") + 1]
    assert "-stream_loop" in cmd and "-shortest" in cmd


def test_trilha_sem_musica(amb):
    r = amb.rodar("colocar_trilha")
    assert not r.ok and "Música com IA" in r.mensagem


def test_legendar(amb, monkeypatch, tmp_path):
    monkeypatch.setattr(amb.m, "transcrever", lambda audio: [
        (0.0, 2.5, " Oi, gente!"), (2.5, 6.0, " Hoje eu vou mostrar como fazer um bolo de cenoura delicioso")])
    assert amb.rodar("legendar_video").ok
    assert amb.m.esperar(5)
    extrair, gravar = amb.cmds[0], amb.cmds[1]
    assert extrair[0][-1].endswith("audio.mp3") and "-vn" in extrair[0]
    vf = gravar[0][gravar[0].index("-vf") + 1]
    assert vf.startswith("subtitles=legenda.srt") and gravar[1] is not None
    srt = (tmp_path / "saida" / "festa_legenda.srt").read_text()
    assert "00:00:02,500 --> 00:00:06,000" in srt and "Oi, gente!" in srt
    assert "\n" in srt.split("-->")[2].split("\n", 1)[1].strip()     # frase longa em 2 linhas
    assert amb.voz == ["O vídeo legendado ficou pronto."]


def test_legendar_sem_internet(amb, monkeypatch):
    def caiu(audio):
        raise OSError("sem rede")
    monkeypatch.setattr(amb.m, "transcrever", caiu)
    amb.rodar("legendar_video")
    amb.m.esperar(5)
    assert amb.voz[0].startswith("Não consegui ouvir o vídeo")


def test_srt_e_segmentos(amb):
    segs = amb.m._segmentos({"segments": [{"start": 1, "end": 2, "text": "oi"}]})
    assert segs == [(1.0, 2.0, "oi")]
    assert amb.m.montar_srt([(0, 1.234, "a"), (1, 2, "  ")]).startswith("1\n00:00:00,000 --> 00:00:01,234\na")


def test_pela_fila_de_pesados(amb):
    assert amb.m.pesado(["ffmpeg", "-i", "x"])[:5] == ["flock", "/tmp/atlas-pesado.lock", "nice", "-n", "19"]


def test_erro_do_ffmpeg_sem_texto(amb):
    import subprocess
    erro = amb.m._erro_ffmpeg
    assert erro(subprocess.CompletedProcess([], 1, b"", b"  \n")) == "erro do ffmpeg"
    assert erro(subprocess.CompletedProcess([], 1, b"", None)) == "erro do ffmpeg"
    assert erro(subprocess.CompletedProcess([], 1, b"", b"aviso\nInvalid data\n")) == "Invalid data"
