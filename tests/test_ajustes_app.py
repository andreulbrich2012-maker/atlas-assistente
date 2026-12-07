"""O Atlas como app do GNOME: ícone, .desktop, serviço app-com.atlas.Atlas e janela de ajustes.

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_ajustes_app.py
Nada aqui mexe no systemd de verdade nem em ~/.atlas: tudo em pasta temporária.
A janela vai para $ATLAS_IMAGENS/ajustes_*.png (padrão: <tmp>/atlas-ilha).
"""
import configparser
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QLabel

RAIZ = Path(__file__).resolve().parent.parent
UNIDADE = RAIZ / "config" / "systemd" / "app-com.atlas.Atlas.service"
IMAGENS = Path(os.environ.get("ATLAS_IMAGENS", Path(tempfile.gettempdir()) / "atlas-ilha"))
IMAGENS.mkdir(parents=True, exist_ok=True)

app = QApplication.instance() or QApplication([])

# Mesma regra do Resources 1.10 (lib/process_data/src/lib.rs, RE_CGROUP). Lá a regex tem (?U),
# que troca guloso por preguiçoso; aqui está escrita já com os quantificadores preguiçosos.
RE_CGROUP_RESOURCES = re.compile(
    r"/(?:app|background)\.slice/(?:app-|dbus-:)(?:(?P<launcher>[^-]+?)-)??"
    r"(?P<cgroup>[^-]+?)(?:-[0-9]+?|@[0-9]+?)??\.(?:scope|service)")


@pytest.fixture(autouse=True)
def pasta_temporaria(tmp_path, monkeypatch):
    from config import ajustes
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    yield tmp_path


def esperar(ms: int):
    laco = QEventLoop()
    QTimer.singleShot(ms, laco.quit)
    laco.exec()


# ----------------------------------------------------------------- Resources
def app_do_cgroup(linha: str):
    m = RE_CGROUP_RESOURCES.search(linha)
    return m.group("cgroup") if m else None


def test_resources_casa_o_servico_com_o_desktop():
    from hud.ajustes.servico import ID_APP, UNIDADE as NOME
    base = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
    assert app_do_cgroup(base + NOME) == ID_APP
    # o antigo não casava: o Atlas aparecia como processos soltos
    assert app_do_cgroup(base + "atlas.service") is None
    # a janela de ajustes aberta pelo GNOME também conta como Atlas
    assert app_do_cgroup(base + f"app-gnome-{ID_APP}-12345.scope") == ID_APP


# ----------------------------------------------------------------- .desktop e ícone
def test_desktop():
    from hud.ajustes import instalar
    texto = instalar.desktop("/home/fulano/Atlas")
    cp = configparser.ConfigParser(interpolation=None, strict=True)
    cp.optionxform = str
    cp.read_string(texto)
    e = cp["Desktop Entry"]
    assert e["Type"] == "Application" and e["Name"] == "Atlas"
    assert e["Exec"] == "/home/fulano/Atlas/atlas.sh ajustes"
    assert e["Icon"] == "atlas"
    assert e["StartupWMClass"] == "com.atlas.Atlas"
    assert "atlas" in e["Keywords"].split(";")
    # caminho com espaço vai entre aspas
    assert 'Exec="/home/fu lano/Atlas/atlas.sh" ajustes' in instalar.desktop("/home/fu lano/Atlas")


def test_desktop_valido_e_instalado(tmp_path):
    from hud.ajustes import instalar
    casa = tmp_path / "casa"
    arqs = instalar.instalar(casa, pasta=RAIZ)
    desktop = casa / ".local/share/applications/com.atlas.Atlas.desktop"
    svg = casa / ".local/share/icons/hicolor/scalable/apps/atlas.svg"
    assert desktop in arqs and svg in arqs
    assert svg.read_bytes() == (RAIZ / "config/app/atlas.svg").read_bytes()
    if shutil.which("desktop-file-validate"):
        r = subprocess.run(["desktop-file-validate", str(desktop)], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


def test_icone_svg():
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from hud.ajustes import icone
    r = QSvgRenderer(str(icone.SVG))
    assert r.isValid()
    img = QImage(128, 128, QImage.Format_ARGB32)
    img.fill(QColor(255, 0, 255))
    p = QPainter(img)
    r.render(p)
    p.end()
    centro = img.pixelColor(64, 40)                    # testa da gotinha: branca
    assert centro.red() > 220 and centro.green() > 220 and centro.blue() > 220
    canto = img.pixelColor(3, 3)                       # sem fundo: o canto fica transparente
    assert canto == QColor(255, 0, 255)
    img.save(str(IMAGENS / "ajustes_icone.png"))
    # dá para gerar de novo pelo código do rosto
    assert "<svg" in icone.gerar_svg()


# ----------------------------------------------------------------- systemd
def test_unidade_systemd():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read_string(UNIDADE.read_text())
    assert cp["Service"]["Restart"] == "on-failure"
    assert cp["Service"]["ExecStart"] == "%h/Atlas/atlas.sh"
    assert cp["Install"]["WantedBy"] == "graphical-session.target"
    assert cp["Install"]["Alias"] == "atlas.service"
    assert "KillMode" not in cp["Service"]          # padrão control-group: filhos no mesmo cgroup


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="sem systemd-analyze")
def test_unidade_systemd_analyze(tmp_path):
    # o instalar troca %h/Atlas pela pasta real; aqui aponta para este repositório
    alvo = tmp_path / UNIDADE.name
    alvo.write_text(UNIDADE.read_text().replace("%h/Atlas", str(RAIZ)))
    r = subprocess.run(["systemd-analyze", "--user", "verify", str(alvo)],
                       capture_output=True, text=True, timeout=60)
    erros = [l for l in (r.stdout + r.stderr).splitlines() if alvo.name in l or "atlas" in l.lower()]
    assert r.returncode == 0, "\n".join(erros) or r.stderr


def test_scripts_de_instalacao_sintaxe():
    for script in ("instalar.sh", "config/aplicar_app.sh", "atlas.sh"):
        r = subprocess.run(["bash", "-n", str(RAIZ / script)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    assert os.access(RAIZ / "config/aplicar_app.sh", os.X_OK)
    instalar = (RAIZ / "instalar.sh").read_text()
    assert "aplicar_app.sh" in instalar and "config/systemd/atlas.service" not in instalar


# ----------------------------------------------------------------- serviço (sem systemd)
def test_resumo_do_servico(tmp_path):
    from hud.ajustes import servico
    props = servico.interpretar_show(
        "LoadState=loaded\nActiveState=active\nSubState=running\nUnitFileState=enabled\n"
        "MemoryCurrent=395313152\nCPUUsageNSec=29909000000\n")
    log = tmp_path / "atlas.log"
    log.write_text("10:00:00 INFO atlas: estado: dormindo → ouvindo\n"
                   "10:00:05 INFO atlas: estado: falando → dormindo\nlixo\n")
    r = servico.resumo(props, servico.estado_dentro(log))
    assert r["ligado"] and r["com_o_pc"] and r["dentro"] == "dormindo"
    assert r["texto"] == "Ligado · dormindo"
    assert r["memoria"] == "377 MB" and r["cpu"] == "30 s"
    desligado = servico.resumo({"LoadState": "loaded", "ActiveState": "inactive",
                                "MemoryCurrent": "[not set]", "UnitFileState": "disabled"}, "ouvindo")
    assert desligado["texto"] == "Desligado" and desligado["memoria"] == "—"
    assert not desligado["com_o_pc"] and desligado["dentro"] is None
    assert servico.estado_dentro(tmp_path / "nao_existe.log") is None
    assert servico.comando("reiniciar", "x.service") == ["systemctl", "--user", "restart", "x.service"]
    assert servico.comando("sem_o_pc", "x.service")[2] == "disable"
    with pytest.raises(ValueError):
        servico.comando("apagar_tudo", "x.service")


# ----------------------------------------------------------------- janela
def test_janela(pasta_temporaria):
    import json
    from hud.ajustes.janela import JanelaAjustes
    estado = {"ligado": True, "ativo": "active", "texto": "Ligado · dormindo", "dentro": "dormindo",
              "com_o_pc": True, "memoria": "377 MB", "cpu": "30 s", "unidade": "atlas.service"}
    rodados = []
    j = JanelaAjustes(ler_estado=lambda: dict(estado), rodar=rodados.append)
    j.show()
    esperar(200)
    assert j.rotulo_estado.text() == "Ligado · dormindo"
    assert "377 MB" in j.rotulo_gasto.text()
    assert j.botoes["ligar"].isHidden() and not j.botoes["desligar"].isHidden()
    assert j.com_o_pc.isChecked() and j.rosto.modelo.nome == "dormindo"
    j.grab().save(str(IMAGENS / "ajustes_ligado.png"))

    j.botoes["reiniciar"].click()
    assert rodados[-1] == ["systemctl", "--user", "restart", "atlas.service"]
    j.com_o_pc.setChecked(False)
    assert rodados[-1] == ["systemctl", "--user", "disable", "atlas.service"]

    # preferências e ilha: salvam nos mesmos arquivos da central e pedem reiniciar
    assert j.aviso.isHidden()
    j.palavra.setChecked(False)
    j.orbe.setChecked(True)
    j.caixas["musica"].setChecked(False)
    j.desloc.setValue(50)
    prefs = json.loads((pasta_temporaria / "preferencias.json").read_text())
    assert prefs == {"palavra_ativacao": False, "orbe": "conversa"}
    cfg = json.loads((pasta_temporaria / "ilha.json").read_text())
    assert cfg["mostrar"]["musica"] is False and cfg["deslocamento"] == 50
    assert not j.aviso.isHidden()

    estado.update(ligado=False, ativo="inactive", texto="Desligado", dentro=None, memoria="—")
    j.atualizar()
    assert not j.botoes["ligar"].isHidden() and j.botoes["desligar"].isHidden()
    assert j.rosto.modelo.nome == "triste"
    esperar(900)
    j.grab().save(str(IMAGENS / "ajustes_desligado.png"))
    j.close()


def test_janela_nao_mostra_o_env(pasta_temporaria, monkeypatch):
    from PySide6.QtWidgets import QAbstractButton, QLabel
    from hud.ajustes.janela import JanelaAjustes
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-segredo-de-teste")
    j = JanelaAjustes(ler_estado=lambda: {"ligado": False, "ativo": "inactive", "texto": "Desligado",
                                          "dentro": None, "com_o_pc": False, "memoria": "—",
                                          "cpu": "—"}, rodar=lambda c: None)
    textos = [w.text() for w in j.findChildren(QLabel)] + \
             [w.text() for w in j.findChildren(QAbstractButton)]
    assert not any("segredo" in t or "API_KEY" in t for t in textos)
    j.close()


def _janela_ligada():
    from hud.ajustes.janela import JanelaAjustes
    estado = {"ligado": True, "ativo": "active", "texto": "Ligado · dormindo", "dentro": "dormindo",
              "com_o_pc": True, "memoria": "377 MB", "cpu": "30 s", "unidade": "atlas.service"}
    return JanelaAjustes(ler_estado=lambda: dict(estado), rodar=lambda c: None)


def test_aba_lateral_troca_de_pagina(pasta_temporaria):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from hud.ajustes.janela import PAGINAS
    j = _janela_ligada()
    j.show()
    esperar(50)
    assert j.pagina_atual == "inicio" and j.titulo_pagina.text() == "Início"
    nomes = [c for c, _ in PAGINAS]
    lat = j.lateral
    y = nomes.index("memoria") * lat.ALTURA_ITEM + lat.ALTURA_ITEM / 2
    lat.mousePressEvent(QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(60, y), QPointF(60, y),
                                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert j.pagina_atual == "memoria"
    assert j.pilha.currentWidget() is j.paginas["memoria"]
    esperar(500)                                       # o destaque deslizou até o item
    assert abs(lat._y - y + lat.ALTURA_ITEM / 2) < 1
    j.ir_para("gastos")
    assert j.titulo_pagina.text() == "Gastos"
    j.close()


def _plugin_falso(tmp_path, nome, permissoes="[]", extra=""):
    pasta = tmp_path / "plugins" / nome
    pasta.mkdir(parents=True)
    (pasta / "plugin.toml").write_text(
        f'nome = "{nome}"\nversao = "0.1"\nautor = "Teste"\ndescricao = "Faz {nome}. Detalhe."\n'
        f'permissoes = {permissoes}\nentrada = "principal:plugin"\n'
        f'exemplos = ["faz {nome} agora"]\n{extra}')
    (pasta / "principal.py").write_text("from atlas_sdk import Plugin\nplugin = Plugin()\n")


def test_plugins_ligam_pelo_app_e_pedem_permissao(pasta_temporaria, monkeypatch, tmp_path):
    import json
    _plugin_falso(tmp_path, "livre")
    _plugin_falso(tmp_path, "espiao", '["tela"]')
    j = _janela_ligada()
    j.ir_para("plugins", animar=False)
    assert {"livre", "espiao"} <= set(j.cartoes_plugin)

    def salvos():
        arq = pasta_temporaria / "preferencias.json"
        return json.loads(arq.read_text()).get("plugins", {}) if arq.exists() else {}

    j.cartoes_plugin["livre"].interruptor.setChecked(True)     # não pede nada: liga direto
    assert salvos()["livre"]["ligado"] is True
    c = j.cartoes_plugin["espiao"]
    c.interruptor.setChecked(True)                             # pede a tela: pergunta antes
    assert not c.confirma.isHidden() and "espiao" not in salvos()
    c.cancelar.click()
    assert not c.interruptor.isChecked() and "espiao" not in salvos()
    c.interruptor.setChecked(True)
    c.permitir.click()
    assert salvos()["espiao"] == {"ligado": True, "permissoes": ["tela"]}
    j.cartoes_plugin["livre"].interruptor.setChecked(False)
    assert salvos()["livre"]["ligado"] is False
    j.grab().save(str(IMAGENS / "ajustes_plugins.png"))
    j.close()


def test_plugin_mostra_se_esta_funcionando_e_o_que_falar(pasta_temporaria, tmp_path):
    import json
    _plugin_falso(tmp_path, "livre")
    j = _janela_ligada()
    j.ir_para("plugins", animar=False)
    c = j.cartoes_plugin["livre"]
    assert c.status.isHidden()                                 # desligado: nada
    assert not c.botao_configurar.isVisibleTo(c)               # desligado: sem "Configurar"
    c.abrir_fechar()                                           # clicar abre a janela dele
    assert any("faz livre agora" in w.text() for w in c.janela.findChildren(QLabel))
    c.janela.grab().save(str(IMAGENS / "ajustes_janela_plugin.png"))
    c.janela.close()
    c.interruptor.setChecked(True)
    esperar(10)
    assert c.botao_configurar.isVisibleTo(c)                   # ligado: botão "Configurar"
    assert c.status.text() == "Ligando…"
    (pasta_temporaria / "plugins_estado.json").write_text(json.dumps(
        {"quando": 1, "plugins": {"livre": {"estado": "ligado", "erro": "", "ferramentas": []}}}))
    j.atualizar()
    assert c.status.text() == "✓ Funcionando"
    j.grab().save(str(IMAGENS / "ajustes_plugin_funcionando.png"))
    j.close()


def test_plugins_pesquisa_filtros_e_obrigatorios_fora_da_lista(pasta_temporaria, tmp_path):
    _plugin_falso(tmp_path, "musica_falsa")
    _plugin_falso(tmp_path, "advogado_falso", extra='para = ["advogado"]\n')
    _plugin_falso(tmp_path, "sem_toml_ainda")
    (tmp_path / "plugins" / "sem_toml_ainda" / "plugin.toml").unlink()   # sendo feito
    j = _janela_ligada()
    j.ir_para("plugins", animar=False)
    nomes = set(j.cartoes_plugin)
    assert {"musica_falsa", "advogado_falso"} <= nomes
    assert "sem_toml_ainda" not in nomes                       # pasta incompleta não aparece
    assert "clima" not in nomes and "clima" in j.botoes_essenciais   # obrigatório: só na caixa dos essenciais (no topo)
    j.plugins_busca.setText("advogado")
    assert j.cartoes_plugin["musica_falsa"].isHidden()
    assert not j.cartoes_plugin["advogado_falso"].isHidden()
    j.plugins_busca.setText("")
    trabalho = next(b for b in j.plugins_chips.buttons() if b.chave == "trabalho")
    trabalho.click()
    assert not j.cartoes_plugin["advogado_falso"].isHidden()
    assert j.cartoes_plugin["musica_falsa"].isHidden()
    ligados = next(b for b in j.plugins_chips.buttons() if b.chave == "ligados")
    ligados.click()
    assert all(c.isHidden() for c in j.cartoes_plugin.values())
    j.cartoes_plugin["musica_falsa"].interruptor.setChecked(True)
    esperar(10)
    assert not j.cartoes_plugin["musica_falsa"].isHidden()
    j.close()


def test_versao_nova_aparece_com_botao_atualizar(pasta_temporaria, monkeypatch):
    from config import atualizacao
    j = _janela_ligada()
    j.atualizar()
    assert j.faixa_versao.isHidden()                         # sem versão nova: nada
    monkeypatch.setattr(atualizacao, "pode_atualizar", lambda: True)
    monkeypatch.setattr(atualizacao, "versao_atual", lambda: "0.1.1")
    monkeypatch.setattr(atualizacao, "nova_disponivel", lambda: {"versao": "0.2.0", "deb": "x"})
    j.atualizar()
    assert not j.faixa_versao.isHidden() and "0.2.0" in j.texto_versao.text()
    j._resultado_atualizacao = (False, "A instalação foi cancelada.")
    j.atualizar()
    assert "cancelada" in j.texto_versao.text() and j.botao_atualizar.isEnabled()
    j.close()


def test_plano_mostra_so_a_porcentagem(pasta_temporaria, monkeypatch):
    from config import plano, primeiro_uso
    j = _janela_ligada()
    j.atualizar()
    assert j.cartao_plano.isHidden() and not j.cartao_dolares.isHidden()   # modo chaves
    monkeypatch.setattr(primeiro_uso, "cerebro", lambda: "plano")
    monkeypatch.setattr(plano, "token", lambda: "")                         # sem perguntar à rede
    monkeypatch.setattr(plano, "ler", lambda: {"plano": "3x", "porcento": 83,
                                               "renova_em_dias": 12})
    j.atualizar()
    assert not j.cartao_plano.isHidden() and j.cartao_dolares.isHidden()
    assert j.uso_plano.text() == "Uso do mês: 83%" and j.barra_plano.value() == 83
    assert "Entre na sua conta" in j.detalhe_plano.text()
    monkeypatch.setattr(plano, "token", lambda: "atl_x")
    j._plano_buscado = 9e12                                                 # não busca agora
    j.atualizar()
    assert "3×" in j.detalhe_plano.text() and "80%" in j.detalhe_plano.text()
    assert "US$" not in j.detalhe_plano.text() and "crédito" not in j.detalhe_plano.text()
    j.close()
