"""Pacote Jornalista e escritor (plugins/exemplos/jornalista): pautas, entrevistas, revisão, meta."""
from pathlib import Path

import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("jornalista", tmp_path, monkeypatch)


def test_manifesto():
    info = manifesto("jornalista")
    assert info.para == ["jornalista", "escritor"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == ["arquivos"]
    assert {"meta_diaria", "frase_longa", "leitura_ppm"} <= {c["chave"] for c in info.configuracoes}


def test_pauta_criar_atualizar_listar(amb):
    r = amb.rodar("jornalista_pauta", titulo="Enchentes no litoral", fontes="Defesa Civil, prefeitura",
                  prazo="sexta", hora="18h")
    assert r.ok and "Pauta criada" in r.mensagem and "sexta (11/12) às 18h" in r.mensagem
    r = amb.rodar("jornalista_pauta", titulo="enchentes no litoral", fontes="prefeitura e moradores",
                  status="apurando")
    assert "atualizada" in r.mensagem and r.dados["fontes"] == ["Defesa Civil", "prefeitura", "moradores"]
    amb.rodar("jornalista_pauta", titulo="Orçamento da câmara", prazo="04/12")   # atrasada
    amb.rodar("jornalista_pauta", titulo="Perfil do maestro", status="publicada")
    r = amb.rodar("jornalista_pautas")
    assert r.mensagem.startswith("1 atrasada.") and "ATRASADA desde" in r.mensagem
    assert [p["titulo"] for p in r.dados] == ["Orçamento da câmara", "Enchentes no litoral"]
    assert len(amb.rodar("jornalista_pautas", status="publicada").dados) == 1
    r = amb.rodar("jornalista_pautas", pauta="enchentes")
    assert "Defesa Civil" in r.mensagem and "apurando" in r.mensagem
    assert not amb.rodar("jornalista_pauta", titulo="X", prazo="quando der").ok
    assert not amb.rodar("jornalista_pautas", pauta="nada parecido aqui").ok


def test_entrevista_texto_arquivo_e_audio(amb, tmp_path):
    amb.rodar("jornalista_pauta", titulo="Enchentes no litoral")
    r = amb.rodar("jornalista_entrevista_guardar", pauta="enchentes", entrevistado="Secretário Paulo",
                  texto="Choveu 200 mm em dois dias. A prioridade é abrigar as famílias.")
    assert r.ok and "Secretário Paulo" in r.mensagem and r.dados["palavras"] == 12
    salvo = Path(r.dados["arquivo"]).read_text(encoding="utf-8")
    assert "Pauta: Enchentes no litoral" in salvo and "abrigar as famílias" in salvo
    arq = tmp_path / "moradora.txt"
    arq.write_text("Perdi tudo na enchente.", encoding="utf-8")
    r = amb.rodar("jornalista_entrevista_guardar", pauta="enchentes", entrevistado="Dona Maria",
                  arquivo=str(arq))
    assert r.ok
    p = amb.rodar("jornalista_pautas", pauta="enchentes").dados
    assert len(p["entrevistas"]) == 2 and "Dona Maria" in p["fontes"]
    audio = tmp_path / "entrevista.m4a"
    audio.write_bytes(b"\0\0")
    r = amb.rodar("jornalista_entrevista_guardar", pauta="enchentes", entrevistado="X", arquivo=str(audio))
    assert not r.ok and "Não consigo transcrever" in r.mensagem
    assert not amb.rodar("jornalista_entrevista_guardar", pauta="enchentes", entrevistado="X").ok
    r = amb.rodar("jornalista_entrevista_guardar", pauta="Pauta nova", entrevistado="Y", texto="oi")
    assert "Criei essa pauta" in r.mensagem


def test_analisar_contas(amb):
    longa = " ".join(f"p{i}" for i in range(40)) + "."
    texto = ("O projeto começou cedo.  O projeto atrasou. Realmente, rapidamente e "
             "certamente a semente brotou. " + longa)
    a = amb.m.analisar(texto, limite_frase=35, ppm=200)
    assert a["palavras"] == 14 + 40
    assert a["espacos_duplos"] == 1
    assert [l["palavras"] for l in a["frases_longas"]] == [40]
    assert ("projeto", 2) in a["repetidas"]
    assert [x.lower() for x in a["adverbios_mente"]] == ["realmente", "rapidamente", "certamente"]
    assert a["excesso_adverbios"]
    assert a["caracteres"] == len(texto)


def test_revisar_ferramenta(amb, tmp_path):
    arq = tmp_path / "materia.md"
    arq.write_text("Uma frase curta.  Outra frase curta e clara.", encoding="utf-8")
    r = amb.rodar("jornalista_revisar", arquivo=str(arq))
    assert r.ok and "8 palavras" in r.mensagem and "menos de 1 minuto" in r.mensagem
    assert "1 espaço duplo" in r.mensagem and "Nenhuma frase com mais de 35" in r.mensagem
    r = amb.rodar("jornalista_revisar", texto=" ".join(["texto"] * 500))
    assert "cerca de 3 minutos" in r.mensagem
    assert not amb.rodar("jornalista_revisar").ok
    assert not amb.rodar("jornalista_revisar", arquivo=str(tmp_path / "nao_existe.txt")).ok
    (tmp_path / "doc.pdf").write_bytes(b"%PDF")
    assert "só arquivos de texto" in amb.rodar("jornalista_revisar", arquivo=str(tmp_path / "doc.pdf")).mensagem


def test_meta_diaria(amb):
    r = amb.rodar("jornalista_meta", palavras=400)
    assert "400 de 1.000" in r.mensagem and "Faltam 600" in r.mensagem
    r = amb.rodar("jornalista_meta", palavras=700)
    assert "Meta batida" in r.mensagem and r.dados["hoje"] == 1100
    with amb.m.banco.mudar() as d:
        d["escrita"]["2026-12-06"] = 1200
        d["escrita"]["2026-12-05"] = 1000
    assert amb.rodar("jornalista_meta").dados["seguidos"] == 3
    r = amb.rodar("jornalista_meta", nova_meta=2000, total_hoje=500)
    assert r.dados == {"hoje": 500, "meta": 2000, "porcento": 25, "seguidos": 0}
