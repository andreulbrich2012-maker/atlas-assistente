"""Plugin oficial Controle dos pais (plugins/exemplos/controle_pais), sem rede e sem mexer na
tela de verdade: tela_em_uso e travar_tela são trocados no teste."""
import sys
from datetime import datetime
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"
NOME = "controle_pais"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "Lia", "cidade": ""})
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    r = car.ligar(NOME, aceitar_permissoes=True)
    assert r.ok, (r.mensagem, car.plugins[NOME].erro)
    m = sys.modules[f"atlas_plugins_{NOME}.principal"]

    class A:
        pass
    a = A()
    a.agora = datetime(2026, 12, 7, 15, 0)                   # segunda-feira, 15h
    monkeypatch.setattr(m, "_agora", lambda: a.agora)
    monkeypatch.setattr(m, "tela_em_uso", lambda: True)
    a.travas = []
    monkeypatch.setattr(m, "travar_tela", lambda: a.travas.append(1) or True)
    a.car, a.m, a.ilha, a.voz = car, m, ilha, voz
    a.rodar = lambda _f, **kw: car.registro.ferramentas[_f].funcao(**kw)
    a.config = lambda **kw: m.plugin._mudar_configuracoes({**m.plugin.configuracoes, **kw})
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def test_manifesto_desligado_com_para():
    info = mod.ler_manifesto(EXEMPLOS / NOME, oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio and "pais" in info.para and info.exemplos
    assert info.permissoes == ["controlar_pc"]
    tipos = {c["chave"]: c["tipo"] for c in info.configuracoes}
    assert tipos["inicio"] == "hora" and tipos["ao_acabar"] == "escolha"


def test_conta_minutos_avisa_antes_e_no_fim(amb):
    amb.config(limite_semana=12, aviso_antes=10)
    for _ in range(2):
        amb.m.contar_minuto()
    assert amb.voz == ["Faltam 10 minutos de tela hoje."]
    for _ in range(10):
        amb.m.contar_minuto()
    assert amb.voz[-1] == "Acabou o tempo de tela de hoje." and len(amb.voz) == 2
    assert amb.travas == []                                  # padrão: só avisa
    r = amb.rodar("tempo_de_tela")
    assert "12 minutos" in r.mensagem and "acabou" in r.mensagem


def test_bloqueia_quando_escolhido_e_fora_do_horario(amb):
    amb.config(ao_acabar="bloquear", fim="21:30")
    amb.agora = datetime(2026, 12, 7, 22, 0)
    amb.m.contar_minuto()
    amb.m.contar_minuto()
    assert len(amb.travas) == 2                              # trava de novo a cada minuto
    assert len(amb.voz) == 1 and "não é horário" in amb.voz[0]
    assert amb.m._uso()["2026-12-07"]["fora"] == 2


def test_tela_parada_nao_conta(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "tela_em_uso", lambda: False)
    amb.m.contar_minuto()
    assert amb.m.usado(amb.agora.date()) == 0


def test_fim_de_semana_tem_outro_limite(amb):
    amb.config(limite_semana=60, limite_fim_semana=0)
    assert amb.m.restante(datetime(2026, 12, 7).date()) == 60
    assert amb.m.restante(datetime(2026, 12, 12).date()) is None        # sábado sem limite


def test_pin_trava_configuracoes_e_libera_tempo(amb):
    assert not amb.rodar("liberar_mais_tempo", minutos=30, pin="1234").ok   # sem PIN criado
    assert amb.rodar("definir_pin_dos_pais", pin_novo="12 34").ok
    pin = (amb.m.plugin.pasta / "pin.json").read_text()
    assert "1234" not in pin                                 # só o hash
    amb.config(limite_semana=999)                            # criança mudou no app
    assert amb.m.cfg()["limite_semana"] == 120 and "travado" in amb.voz[-1]
    assert not amb.rodar("destravar_controle_dos_pais", pin="0000").ok
    assert amb.rodar("destravar_controle_dos_pais", pin="1234").ok
    amb.config(limite_semana=90)
    assert amb.m.cfg()["limite_semana"] == 90
    r = amb.rodar("liberar_mais_tempo", minutos=30, pin="1234")
    assert r.ok and amb.m.restante(amb.agora.date()) == 120
    assert not amb.rodar("definir_pin_dos_pais", pin_novo="5555", pin_atual="9").ok


def test_pin_errado_demais_espera(amb):
    amb.rodar("definir_pin_dos_pais", pin_novo="1234")
    for _ in range(5):
        amb.rodar("liberar_mais_tempo", minutos=10, pin="1111")
    r = amb.rodar("liberar_mais_tempo", minutos=10, pin="1234")
    assert not r.ok and "Tente de novo" in r.mensagem


def test_sites_sem_root_gera_passo_a_passo(amb):
    assert "Nenhum" in amb.rodar("sites_proibidos").mensagem
    amb.config(sites_bloqueados="https://www.TikTok.com/foo, roblox.com, lixo")
    amb.rodar("definir_pin_dos_pais", pin_novo="1234")
    assert amb.rodar("mudar_site_proibido", site="youtube.com", proibir=True, pin="1234").ok
    assert amb.rodar("mudar_site_proibido", site="roblox.com", proibir=False, pin="1234").ok
    r = amb.rodar("sites_proibidos")
    assert r.dados["sites"] == ["tiktok.com", "youtube.com"]
    hosts = Path(r.dados["arquivo"]).read_text()
    assert "0.0.0.0 tiktok.com" in hosts and "roblox" not in hosts
    assert "administrador" in r.mensagem


def test_relatorio(amb):
    amb.config(limite_semana=1)
    for _ in range(3):
        amb.m.contar_minuto()
    r = amb.rodar("relatorio_tempo_de_tela", dias=7)
    assert r.ok and "Passou do limite em 1 dia" in r.mensagem
    assert (amb.m.plugin.pasta / "relatorio.txt").exists()


def test_filtro_do_prompt(amb):
    assert "burlar" in amb.car.filtrar("prompt", "base")
