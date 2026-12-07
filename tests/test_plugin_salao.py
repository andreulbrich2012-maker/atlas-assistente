"""Pacote Salão (plugins/exemplos/salao): serviços, agenda, livres, desmarcar, retornos, lembrete."""
import urllib.parse

import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("salao", tmp_path, monkeypatch, config={"nome_salao": "Studio Bela"})


@pytest.fixture
def navegador(amb, monkeypatch):
    abertos = []
    monkeypatch.setattr(amb.m.webbrowser, "open", lambda url: abertos.append(url) or True)
    return abertos


@pytest.fixture
def pronto(amb):
    amb.rodar("salao_servico", acao="cadastrar", nome="Corte feminino", duracao=60, preco=80, retorno_dias=30)
    amb.rodar("salao_servico", acao="cadastrar", nome="Escova", duracao=30, preco=45)
    return amb


def test_manifesto():
    info = manifesto("salao")
    assert info.para == ["salão de beleza", "estética"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"abre", "fecha", "dias_fechado", "passo"} <= {c["chave"] for c in info.configuracoes}


def test_servicos(amb):
    assert not amb.rodar("salao_servico", acao="cadastrar", nome="Manicure").ok     # sem duração
    r = amb.rodar("salao_servico", acao="cadastrar", nome="Corte", duracao=30, preco=50, retorno_dias=30)
    assert r.mensagem == "Cadastrei Corte: 30 minutos, R$ 50,00, retorno em 30 dias."
    r = amb.rodar("salao_servico", acao="cadastrar", nome="corte", preco=55)
    assert r.mensagem.startswith("Atualizei Corte: 30 minutos, R$ 55,00")
    assert "Corte R$ 55,00, 30 minutos" in amb.rodar("salao_servico", acao="ver").mensagem


def test_marcar_conflito_livres_e_expediente(pronto):
    amb = pronto
    r = amb.rodar("salao_marcar", cliente="Fernanda", servico="corte", data="amanhã", hora="15h")
    assert r.mensagem == "Marquei Corte feminino para Fernanda amanhã às 15h."
    r = amb.rodar("salao_marcar", cliente="Paula", servico="escova", data="08/12", hora="15:30")
    assert not r.ok and "Bate com Fernanda às 15h" in r.mensagem and "Livres amanhã: 9h" in r.mensagem
    r = amb.rodar("salao_marcar", cliente="Paula", servico="corte", data="amanhã", hora="18:30")
    assert not r.ok and "Fora do horário" in r.mensagem
    r = amb.rodar("salao_marcar", cliente="Paula", servico="corte", data="domingo", hora="10h")
    assert not r.ok and "não abre domingo" in r.mensagem
    assert not amb.rodar("salao_marcar", cliente="Paula", servico="luzes", data="amanhã", hora="10h").ok
    assert amb.rodar("salao_marcar", cliente="Paula", servico="escova", data="amanhã", hora="16h").ok
    r = amb.rodar("salao_agenda", data="amanhã", servico="corte")
    assert r.mensagem.startswith("Amanhã: 15h Fernanda, Corte feminino; 16h Paula, Escova.")
    assert "14:00" in r.dados["livres"] and "14:30" not in r.dados["livres"] and "15:00" not in r.dados["livres"]
    assert "16:00" not in r.dados["livres"] and "16:30" in r.dados["livres"]
    assert "Previsto: R$ 125,00" in r.mensagem


def test_livres_hoje_so_depois_de_agora(pronto):
    r = pronto.rodar("salao_agenda", data="hoje")
    assert r.dados["livres"][0] == "10:00" and r.dados["livres"][-1] == "18:30"
    pronto.m.plugin._contexto.configuracoes["dias_fechado"] = "domingo, segunda"
    assert "não abre segunda" in pronto.rodar("salao_agenda").mensagem


def test_desmarcar_confirma(pronto):
    amb = pronto
    assert amb.car.registro.ferramentas["salao_desmarcar"].nivel == "confirma"
    amb.rodar("salao_marcar", cliente="Fernanda", servico="escova", data="amanhã", hora="10h")
    r = amb.rodar("salao_desmarcar", cliente="fernanda")
    assert r.mensagem == "Desmarquei Escova de Fernanda amanhã às 10h."
    assert "10:00" in amb.rodar("salao_agenda", data="amanhã").dados["livres"]
    assert not amb.rodar("salao_desmarcar", cliente="fernanda").ok


def test_retornos(pronto):
    amb = pronto
    with amb.m.banco.mudar() as d:
        d["agenda"] += [
            {"id": 90, "cliente": "Ana", "servico": "Corte feminino", "data": "2026-11-10", "hora": "10:00",
             "duracao": 60, "preco": 80, "retorno_dias": 30},       # volta 10/12
            {"id": 91, "cliente": "Bia", "servico": "Corte feminino", "data": "2026-10-20", "hora": "10:00",
             "duracao": 60, "preco": 80, "retorno_dias": 30},       # volta 19/11 (passou)
            {"id": 92, "cliente": "Carla", "servico": "Corte feminino", "data": "2026-11-09", "hora": "10:00",
             "duracao": 60, "preco": 80, "retorno_dias": 30},       # já marcou de novo
            {"id": 93, "cliente": "Duda", "servico": "Escova", "data": "2026-11-01", "hora": "10:00",
             "duracao": 30, "preco": 45, "retorno_dias": 0}]
    amb.rodar("salao_marcar", cliente="Carla", servico="escova", data="09/12", hora="11h")
    r = amb.rodar("salao_retornos", dias=7)
    assert r.mensagem == ("Para voltar: Bia (Corte feminino, já passou, era quinta, 19/11/2026); "
                          "Ana (Corte feminino, quinta (10/12)).")


def test_lembrete_abre_whatsapp_sem_enviar(pronto, navegador):
    amb = pronto
    assert amb.car.registro.ferramentas["salao_lembrete"].nivel == "confirma"
    assert not amb.rodar("salao_cliente", nome="Fernanda", telefone="1234").ok
    r = amb.rodar("salao_cliente", nome="Fernanda Lima", telefone="(41) 99876-5432", observacao="alergia a amônia")
    assert "só neste computador" in r.mensagem
    assert not amb.rodar("salao_lembrete", cliente="Fernanda").ok        # sem horário marcado
    amb.rodar("salao_marcar", cliente="Fernanda", servico="corte", data="amanhã", hora="15h")
    r = amb.rodar("salao_lembrete", cliente="fernanda")
    assert r.ok and "é só conferir e enviar" in r.mensagem
    assert navegador == [r.dados["url"]] and r.dados["url"].startswith("https://wa.me/5541998765432?text=")
    texto = urllib.parse.unquote(r.dados["url"].split("text=")[1])
    assert texto == ("Oi, Fernanda! Passando para lembrar do seu horário de Corte feminino amanhã às 15h. "
                     "Posso confirmar? Studio Bela")
    r = amb.rodar("salao_lembrete", cliente="Fernanda", mensagem="Oi! Hoje temos promoção de escova.")
    assert r.dados["texto"] == "Oi! Hoje temos promoção de escova."
    amb.rodar("salao_cliente", nome="Bia")
    assert "WhatsApp" in amb.rodar("salao_lembrete", cliente="Bia").mensagem
    assert len(navegador) == 2


def test_nao_marca_hora_de_hoje_que_ja_passou(pronto):              # agora: segunda 10h
    r = pronto.rodar("salao_marcar", cliente="Fernanda", servico="corte", data="hoje", hora="9h")
    assert not r.ok and r.mensagem == "Esse horário já passou."
    assert pronto.rodar("salao_marcar", cliente="Fernanda", servico="corte", data="hoje", hora="14h").ok
