"""Plugin oficial "redacao": correção no modelo do ENEM (análise local + nota por competência)."""
import zipfile
from pathlib import Path

import pytest

from ambiente_plugins_estudante import Ambiente

REDACAO = """O desafio do lixo eletrônico

Segundo a ONU, o Brasil é um dos países que mais produzem lixo eletrônico no mundo. Nesse
sentido, o descarte incorreto de celulares e computadores contamina o solo e a água, o que
mostra que o problema ainda não recebe a atenção necessária da sociedade brasileira atual.

Em primeiro lugar, a falta de informação contribui para o problema. De acordo com pesquisas
recentes, poucas pessoas sabem onde descartar pilhas e aparelhos velhos, de modo que eles vão
parar no lixo comum. Além disso, as empresas raramente oferecem pontos de coleta acessíveis.

Por outro lado, a legislação existe, mas é pouco fiscalizada. A Política Nacional de Resíduos
Sólidos, lei de 2010, prevê a logística reversa; contudo, sem fiscalização, a lei não sai do
papel e os fabricantes não assumem a responsabilidade pelo que produzem e vendem no país.

Portanto, o Ministério do Meio Ambiente deve ampliar os pontos de coleta, por meio de
parcerias com as prefeituras e as empresas, a fim de facilitar o descarte correto, ou seja,
tornar a reciclagem um hábito simples para toda a população brasileira nos próximos anos.
"""


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = Ambiente("redacao", tmp_path, monkeypatch)
    yield a
    a.fechar()


@pytest.fixture
def analise(amb):
    import sys
    from plugins import carregador as mod
    return sys.modules[f"{mod._pacote('redacao')}.analise"]


def test_manifesto(amb):
    assert amb.resultado_ligar.ok, amb.resultado_ligar.mensagem
    i = amb.info
    assert i.oficial and not i.obrigatorio and i.para == ["estudante"]
    assert i.permissoes == ["arquivos"]
    assert set(i.ferramentas) == {"corrigir_redacao", "guardar_correcao", "minhas_notas_redacao",
                                  "tema_de_redacao"}


def test_analise_local(analise):
    a = analise.analisar(REDACAO)
    assert a["titulo"] == "O desafio do lixo eletrônico"
    assert a["paragrafos"] == 4 and not a["insuficiente"] and not a["passou_do_limite"]
    assert {"além disso", "portanto", "contudo", "nesse sentido"} <= set(a["conectivos"])
    assert a["elementos_proposta"] == 5
    assert a["proposta"]["agente"] and a["proposta"]["meio"] and a["proposta"]["finalidade"]
    assert "segundo" in a["repertorio"] and "2010" in a["repertorio"]
    assert not a["oralidade"] and not a["primeira_pessoa"]
    curta = analise.analisar("Eu acho que tipo assim a gente precisa cuidar, né. " * 3)
    assert curta["insuficiente"] and curta["primeira_pessoa"] and curta["oralidade"]
    assert any("ZERO" in p for p in analise.pistas(curta))


def test_niveis(analise):
    assert [analise.nivel(v) for v in (0, 30, 150, 199, 250, "x")] == [0, 40, 160, 200, 200, 0]


def test_corrigir_e_guardar(amb):
    r = amb.usar("corrigir_redacao", texto=REDACAO, tema="Lixo eletrônico no Brasil")
    assert r.ok and "RUBRICA" in r.mensagem and "C5" in r.mensagem and "lixo eletrônico" in r.mensagem
    assert "guardar_correcao" in r.mensagem
    r = amb.usar("guardar_correcao", c1=160, c2=150, c3=120, c4=200, c5=170,
                 comentarios={"c1": "Poucos desvios.", "c5": "Proposta completa."},
                 dica="Aprofunde o segundo argumento.")
    assert r.ok and "800 de 1000" in r.mensagem and "Coesão (200)" in r.mensagem
    arq = Path(r.dados["arquivo"])
    md = arq.read_text(encoding="utf-8")
    assert "## C5 — Proposta de intervenção: 160/200" in md and "Proposta completa." in md
    assert "Lixo eletrônico no Brasil" in md and "Aprofunde" in md
    assert not amb.usar("guardar_correcao", c1=0, c2=0, c3=0, c4=0, c5=0).ok   # já guardou
    r = amb.usar("minhas_notas_redacao")
    assert "1 redações, média 800" in r.mensagem and "Argumentação" in r.mensagem


def test_texto_insuficiente_zera(amb):
    amb.usar("corrigir_redacao", texto="A educação é importante para o Brasil e para todos. " * 4)
    r = amb.usar("guardar_correcao", c1=120, c2=120, c3=120, c4=120, c5=120)
    assert "0 de 1000" in r.mensagem and "insuficiente" in r.mensagem


def _docx(caminho: Path, paragrafos):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    corpo = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafos)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>{corpo}</w:body></w:document>'
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("word/document.xml", xml)


def test_acha_o_arquivo_mais_novo(amb, tmp_path):
    pasta = tmp_path / "Redacoes"
    pasta.mkdir()
    (pasta / "lista.txt").write_text("nada a ver", encoding="utf-8")
    _docx(pasta / "redacao_lixo.docx", REDACAO.split("\n\n"))
    amb.configurar(pasta=str(pasta))
    r = amb.usar("corrigir_redacao")
    assert r.ok and "redacao_lixo.docx" in r.mensagem and "Ministério do Meio Ambiente" in r.mensagem
    amb.configurar(pasta=str(tmp_path / "vazia"))
    r = amb.usar("corrigir_redacao")
    assert not r.ok and "Não achei" in r.mensagem
    assert not amb.usar("corrigir_redacao", arquivo=str(pasta / "nao_existe.txt")).ok


def test_temas(amb):
    r = amb.usar("tema_de_redacao", ano=2019)
    assert r.mensagem == "Tema do ENEM 2019: Democratização do acesso ao cinema no Brasil."
    assert not amb.usar("tema_de_redacao", ano=1990).ok
    amb.modulo._sorte.seed(1)
    r = amb.usar("tema_de_redacao", tipo="treino")
    assert "não caiu no ENEM" in r.mensagem
    # o tema sorteado vai junto para a próxima correção
    amb.usar("corrigir_redacao", texto=REDACAO)
    assert amb.plugin.config.ler("em_correcao")["tema"] in r.mensagem


def test_arquivo_corrompido_ou_que_nao_existe(amb, tmp_path):
    (tmp_path / "quebrada.docx").write_bytes(b"isto nao e um zip")
    r = amb.usar("corrigir_redacao", arquivo=str(tmp_path / "quebrada.docx"))
    assert not r.ok and r.mensagem == "Não consegui ler quebrada.docx: o arquivo está corrompido."
    with zipfile.ZipFile(tmp_path / "xml_ruim.odt", "w") as z:
        z.writestr("content.xml", "<office:document")
    r = amb.usar("corrigir_redacao", arquivo=str(tmp_path / "xml_ruim.odt"))
    assert not r.ok and "corrompido" in r.mensagem
    r = amb.usar("corrigir_redacao", arquivo=str(tmp_path / "sumiu.txt"))
    assert not r.ok and r.mensagem == "Não achei o arquivo sumiu.txt."
