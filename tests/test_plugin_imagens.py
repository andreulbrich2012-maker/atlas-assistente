"""Plugin Imagens (plugins/exemplos/imagens), sem rede: respostas da Pollinations e da OpenAI
de mentira, ffmpeg de mentira."""
import base64
import json
import urllib.parse

import pytest

from _ajuda_plugins_ij import desligar, ligar

JPG = b"\xff\xd8\xff\xe0" + b"x" * 4000


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("imagens", tmp_path, monkeypatch, config={"pasta": str(tmp_path / "imgs")})
    a.abertos, a.urls = [], []
    monkeypatch.setattr(a.m, "abrir", a.abertos.append)

    def baixar(url, dados=None, cabecalhos=None, tempo=60.0):
        a.urls.append((url, dados, cabecalhos))
        if "pollinations" in url:
            return JPG, "image/jpeg"
        if "openai" in url:
            return json.dumps({"data": [{"b64_json": base64.b64encode(b"\x89PNG" + b"y" * 3000).decode()}]}).encode(), "application/json"
        raise AssertionError(url)
    monkeypatch.setattr(a.m, "baixar", baixar)
    yield a
    desligar(a)


def test_manifesto(amb):
    i = amb.info
    assert set(i.permissoes) == {"internet", "arquivos"} and i.exemplos and "todos" in i.para
    assert {c["chave"] for c in i.configuracoes} >= {"servico", "chave_openai", "formato", "abrir", "pasta"}
    assert {"criar_imagem", "editar_imagem"} <= set(amb.ferramentas)
    assert amb.ferramentas["criar_imagem"].nivel == "avisa"


def test_cria_pela_pollinations_e_salva(amb, tmp_path):
    r = amb.rodar("criar_imagem", descricao="a blue dragon flying over the beach", estilo="desenho")
    assert r.ok, r.mensagem
    arq = tmp_path / "imgs"
    salvos = list(arq.iterdir())
    assert len(salvos) == 1 and salvos[0].suffix == ".jpg" and "blue-dragon" in salvos[0].name
    assert salvos[0].read_bytes() == JPG
    url = urllib.parse.unquote(amb.urls[0][0])
    assert "blue dragon" in url and "nologo=true" in url and "no third-party logos" in url
    assert "width=1024" in url and "height=1024" in url
    assert amb.abertos == [salvos[0]] and amb.ilha[-1] == "🎨 Imagem pronta"


def test_formato_em_pe(amb):
    amb.rodar("criar_imagem", descricao="cat astronaut", formato="retrato")
    assert "width=768" in amb.urls[0][0] and "height=1344" in amb.urls[0][0]


@pytest.mark.parametrize("pedido", ["Pikachu eating pizza", "o Homem-Aranha na praia",
                                    "logo parecido com a Nike", "a castle like Hogwarts"])
def test_nao_desenha_personagem_ou_marca_de_outros(amb, pedido):
    r = amb.rodar("criar_imagem", descricao=pedido)
    assert not r.ok and "original" in r.mensagem and amb.urls == []


def test_nome_comum_nao_bloqueia(amb):
    assert amb.rodar("criar_imagem", descricao="a link chain and a mario-style mustache").ok


def test_sem_internet(amb, monkeypatch):
    def caiu(*a, **k):
        raise amb.m.SemInternet("x")
    monkeypatch.setattr(amb.m, "baixar", caiu)
    r = amb.rodar("criar_imagem", descricao="a tree")
    assert not r.ok and "sem internet" in r.mensagem


def test_openai_pede_chave_e_usa_o_cofre(amb):
    from plugins import segredos
    assert amb.car.salvar_config("imagens", {"servico": "openai"}).ok
    r = amb.rodar("criar_imagem", descricao="a tree")
    assert not r.ok and "chave da OpenAI" in r.mensagem
    segredos.guardar("imagens", "openai_imagens", "sk-teste")
    r = amb.rodar("criar_imagem", descricao="a tree", formato="paisagem")
    assert r.ok and r.dados["arquivo"].endswith(".png")
    url, corpo, cab = amb.urls[-1]
    assert "api.openai.com" in url and cab["Authorization"] == "Bearer sk-teste"
    assert json.loads(corpo)["size"] == "1536x1024"


def test_editar_faz_copia_pela_fila(amb, monkeypatch, tmp_path):
    amb.rodar("criar_imagem", descricao="a tree")
    feitos = []

    def rodar(cmd, tempo=120):
        feitos.append(cmd)
        from pathlib import Path
        Path(cmd[-1]).write_bytes(b"ok")
        import subprocess
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr(amb.m, "rodar", rodar)
    monkeypatch.setattr(amb.m.shutil, "which", lambda p: "/usr/bin/" + p)
    r = amb.rodar("editar_imagem", acao="preto_e_branco")
    assert r.ok and "preto e branco" in r.mensagem and "original" in r.mensagem
    assert "hue=s=0" in feitos[0] and feitos[0][-1].endswith("_preto_e_branco.jpg")
    assert len(list((tmp_path / "imgs").iterdir())) == 2            # original + cópia
    r = amb.rodar("editar_imagem", acao="girar_direita")             # em cima da última
    assert "_preto_e_branco_girar_direita" in feitos[1][-1]
    assert amb.m.pesado(["ffmpeg"])[:5] == ["flock", "/tmp/atlas-pesado.lock", "nice", "-n", "19"]


def test_editar_sem_imagem(amb, monkeypatch, tmp_path):
    monkeypatch.setattr(amb.m, "_pasta_xdg", lambda c, p: tmp_path / "vazia")
    monkeypatch.setattr(amb.m.shutil, "which", lambda p: "/usr/bin/" + p)
    r = amb.rodar("editar_imagem", acao="clarear")
    assert not r.ok and "Não achei" in r.mensagem


def test_editar_quando_a_fila_demora(amb, monkeypatch, tmp_path):
    import subprocess
    amb.rodar("criar_imagem", descricao="a tree")

    def demora(cmd, tempo=120):
        raise subprocess.TimeoutExpired(cmd, tempo)
    monkeypatch.setattr(amb.m, "rodar", demora)
    monkeypatch.setattr(amb.m.shutil, "which", lambda p: "/usr/bin/" + p)
    r = amb.rodar("editar_imagem", acao="clarear")
    assert not r.ok and "daqui a pouco" in r.mensagem
    assert len(list((tmp_path / "imgs").iterdir())) == 1            # nada pela metade
