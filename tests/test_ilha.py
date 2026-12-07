"""Testes da ilha, do bonequinho e da central (Qt offscreen: nada aparece na tela).

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_ilha.py
As imagens para conferir vão para $ATLAS_IMAGENS (padrão: <tmp>/atlas-ilha):
  expressoes.png             todas as expressões lado a lado (grande)
  expressoes_real.png        as mesmas no tamanho da ilha (~40 px)
  transicao.png              10 quadros de triste → bravo (a gota ondulando)
  transicao_feliz.png        10 quadros de neutro → muito feliz
  ilha_*.png       a ilha com textos longos, música e timer
  central_*.png    cada aba da central com dados de teste
  ilha_formato_<pilula|quadrada|carinha>_<100|160>.png   os 3 formatos em 2 tamanhos
  ilha_formatos.png          os 6 juntos; ilha_formato_trocando.png = meio da troca
  ilha_canto_baixo_dir.png   depois de arrastada para o canto
  central_trabalhos.png, central_ajustes_formato.png, central_amizade_visual.png
Tudo usa uma pasta temporária: os dados reais em ~/.atlas não são tocados.
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QEventLoop, QObject, QRectF, Qt, QTimer, Slot, ClassInfo
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

IMAGENS = Path(os.environ.get("ATLAS_IMAGENS", Path(tempfile.gettempdir()) / "atlas-ilha"))
IMAGENS.mkdir(parents=True, exist_ok=True)

app = QApplication.instance() or QApplication([])


def esperar(ms: int):
    """Roda o laço do Qt por ms milissegundos."""
    laco = QEventLoop()
    QTimer.singleShot(ms, laco.quit)
    laco.exec()


@pytest.fixture(autouse=True)
def pasta_temporaria(tmp_path, monkeypatch):
    from config import ajustes
    from tempo import banco
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(ajustes, "CLAUDE_TRABALHOS", tmp_path / "Atlas-trabalhos", raising=False)
    banco.definir_pasta(tmp_path)
    yield tmp_path
    banco.definir_pasta(tmp_path)          # não deixa nada apontando para ~/.atlas


def mouse(ilha, tipo: str, x: float, y: float):
    """Evento de mouse na ilha; (x, y) GLOBAIS (o arrasto usa a posição na tela)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    g = QPointF(x, y)
    local = g - QPointF(ilha.geometry().topLeft())
    if tipo == "apertar":
        ev = QMouseEvent(QMouseEvent.MouseButtonPress, local, g, Qt.LeftButton, Qt.LeftButton,
                         Qt.NoModifier)
        ilha.mousePressEvent(ev)
    elif tipo == "mover":
        ev = QMouseEvent(QMouseEvent.MouseMove, local, g, Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        ilha.mouseMoveEvent(ev)
    else:
        ev = QMouseEvent(QMouseEvent.MouseButtonRelease, local, g, Qt.LeftButton, Qt.NoButton,
                         Qt.NoModifier)
        ilha.mouseReleaseEvent(ev)


def nova_ilha(**kw):
    from hud.ilha.janela import Ilha
    kw.setdefault("musica", False)
    kw.setdefault("tela_cheia", False)
    kw.setdefault("ler_temperatura", lambda: 50.0)
    return Ilha(**kw)


# ----------------------------------------------------------------- bonequinho
def test_folha_de_expressoes():
    from hud.ilha import rosto
    nomes = rosto.NOMES
    col, lado = 5, 220
    lin = (len(nomes) + col - 1) // col
    img = QImage(col * lado, lin * lado, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    fonte = QFont()
    fonte.setPixelSize(15)
    p.setFont(fonte)
    for i, nome in enumerate(nomes):
        x, y = (i % col) * lado, (i // col) * lado
        rosto.desenhar(p, QRectF(x + 10, y + 10, lado - 20, lado - 50), rosto.parametros(nome))
        p.setPen(QColor(170, 170, 170))
        p.drawText(QRectF(x, y + lado - 38, lado, 30), Qt.AlignCenter, nome.replace("_", " "))
    p.end()
    assert img.save(str(IMAGENS / "expressoes.png"))

    # cada expressão sozinha: tem corpo branco e traços pretos, e são todas diferentes
    vistos = set()
    for nome in nomes:
        q = QImage(140, 124, QImage.Format_RGB32)
        q.fill(QColor(0, 0, 0))
        pp = QPainter(q)
        rosto.desenhar(pp, QRectF(0, 0, 140, 124), rosto.parametros(nome))
        pp.end()
        brancos = sum(1 for x in range(0, 140, 3) for y in range(0, 124, 3)
                      if QColor(q.pixel(x, y)).lightness() > 200)
        assert brancos > 300, nome
        vistos.add(bytes(q.constBits()))
    assert len(vistos) == len(nomes)


def _tira(de, para, arquivo, n=10, lado=160):
    from hud.ilha import rosto
    img = QImage(n * lado, 170, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    for i in range(n):
        rosto.desenhar(p, QRectF(i * lado + 5, 10, lado - 10, 150),
                       rosto.quadro_transicao(de, para, i / (n - 1)))
    p.end()
    assert img.save(str(IMAGENS / arquivo))


def test_folha_tamanho_real():
    from hud.ilha import rosto
    nomes = rosto.NOMES
    img = QImage(len(nomes) * 64, 56, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    for i, nome in enumerate(nomes):
        rosto.desenhar(p, QRectF(i * 64 + 2, 4, 59, 48), rosto.parametros(nome))   # ilha de 50 px
    p.end()
    assert img.save(str(IMAGENS / "expressoes_real.png"))


def test_transicao_fluida_triste_para_bravo():
    from hud.ilha import rosto
    _tira("triste", "bravo", "transicao.png")
    _tira("neutro", "muito_feliz", "transicao_feliz.png")

    # sem corte seco: passos pequenos, termina exatamente no alvo e passa um pouco do ponto
    a, b = rosto.parametros("triste"), rosto.parametros("bravo")
    anterior = rosto.misturar(a, b, 0.0)
    passou = False
    for k in range(1, 61):
        q = rosto.misturar(a, b, k / 60)
        assert abs(q["s_incl"] - anterior["s_incl"]) < 0.25
        if q["s_incl"] > b["s_incl"] + 0.01:
            passou = True               # o "exagero" de gelatina
        anterior = q
    assert passou
    assert rosto.misturar(a, b, 1.0)["s_incl"] == pytest.approx(b["s_incl"])
    assert rosto.balanco(0.0) == 0 and rosto.balanco(1.0) == 0
    assert max(abs(rosto.balanco(k / 50)) for k in range(51)) > 0.2

    # traços boiando: mola sem tranco, sobrancelha chega depois do olho, tudo assenta no alvo
    assert rosto.mola(0) == 0 and rosto.mola(1) == 1
    assert max(rosto.mola(k / 100) for k in range(101)) > 1.05
    anterior = rosto.misturar_boiando(a, b, 0.0)
    assert anterior == a
    for k in range(1, 61):
        q = rosto.misturar_boiando(a, b, k / 60 * rosto.FIM_TRACOS)
        assert abs(q["s_incl"] - anterior["s_incl"]) < 0.25
        anterior = q
    assert anterior["s_incl"] == pytest.approx(b["s_incl"])
    q = rosto.misturar_boiando(a, b, 0.1)
    assert abs(q["oe"] - a["oe"]) > 0 and q["s_incl"] == pytest.approx(a["s_incl"], abs=0.02)

    # o líquido: ondas que nascem do zero, mexem a borda e se acalmam até sumir
    def borda(p):
        sx, sy, dy, ondas = rosto.deformacao(rosto.quadro_transicao("triste", "bravo", p))
        return max(abs(rosto._raio(k / 30 * 6.283, ondas) - 1) for k in range(30)) + abs(sx - 1)
    assert borda(0.0) == 0 and borda(1.0) == 0
    assert max(borda(k / 40) for k in range(41)) > 0.05
    assert borda(0.97) < 0.005


def test_modelo_anima_so_na_transicao():
    from hud.ilha.rosto import ModeloRosto
    m = ModeloRosto(piscar=False)
    m.definir("feliz")
    assert m.animando
    esperar(1100)                               # ondas de ~850 ms
    assert not m.animando                       # parou sozinho
    q = m.quadros
    esperar(400)
    assert m.quadros == q                       # parado = nenhum quadro
    assert m.atual["b_curva"] == pytest.approx(0.9)
    m.falando(True)
    m.volume(0.8)
    esperar(150)                                # a boca abre suavemente em poucos quadros
    assert m.quadro()["fala"] > 0.3
    m.falando(False)
    esperar(600)                                # e fecha suavemente
    assert m.quadro()["fala"] == 0
    q = m.quadros
    esperar(300)
    assert m.quadros == q                       # boca fechada: parou de animar


def test_dormindo_nao_pisca():
    from hud.ilha.rosto import ModeloRosto
    m = ModeloRosto()
    m.definir("dormindo", imediato=True)
    assert not m._piscador.isActive()
    m.definir("neutro", imediato=True)
    assert m._piscador.isActive()
    assert 3000 <= m._piscador.interval() <= 7000


# ----------------------------------------------------------------- ilha
def test_ilha_textos_longos_musica_e_timer():
    from tempo import banco
    ilha = nova_ilha()
    try:
        ilha._ao_estado("falando")
        ilha._ao_fala("Essa é uma frase bem comprida que o Atlas está falando agora mesmo, "
                      "só para ver se o texto é cortado direitinho com reticências no fim")
        esperar(600)
        assert ilha._grande and ilha.width() > 340
        assert ilha.grab().save(str(IMAGENS / "ilha_falando.png"))

        ilha._ao_estado("dormindo")
        ilha._destaque_ate = 0
        ilha._ao_musica({"status": "Playing", "player": "spotify", "artista": "Queen",
                         "titulo": "Bohemian Rhapsody — versão ao vivo bem longa de 1986 em Wembley"})
        banco.criar("timer", time.time() + 272, "pizza", duracao=300)
        esperar(700)
        assert ilha._proximo is not None and ilha._tique.isActive()
        principal, secundario, _ = ilha.conteudo()
        assert "Bohemian Rhapsody" in principal and secundario == "Queen"
        assert ilha.grab().save(str(IMAGENS / "ilha_musica_timer.png"))

        ilha._ao_acao("Pausei · 21:52")
        assert ilha.conteudo()[0] == "Pausei · 21:52"
        esperar(600)
        assert ilha.grab().save(str(IMAGENS / "ilha_acao.png"))

        banco.cancelar_todos()
        esperar(50)
        assert ilha._proximo is None and not ilha._tique.isActive()
    finally:
        ilha.fechar()


def test_ilha_estados_e_humor():
    ilha = nova_ilha()
    try:
        assert ilha.expressao() == "dormindo"
        ilha.estado("ouvindo")                     # pelo sinal, como de outra thread
        esperar(20)
        assert ilha.expressao() == "ouvindo" and ilha.conteudo()[0] == "Ouvindo…"
        ilha.estado("erro")
        esperar(20)
        assert ilha.expressao() == "confuso"
        ilha.humor("feliz")
        esperar(20)
        assert ilha.expressao() == "feliz"
        ilha._humor = ("", 0)
        ilha.estado("dormindo")
        esperar(20)
        assert ilha.expressao() == "neutro"         # acabou de conversar: acordado
        ilha._dormiu_em = 0
        ilha._quente = True
        assert ilha.expressao() == "cansado"
        ilha._quente = False
        assert ilha.expressao() == "dormindo"
        # temperatura acima de 80 °C vira cara de calor
        ilha._ler_temperatura = lambda: 86.0
        ilha._medir_temperatura()
        assert ilha.modelo.nome == "cansado"
    finally:
        ilha.fechar()


def test_ilha_modo_ultron_fica_vermelha_e_seria():
    ilha = nova_ilha()
    try:
        ilha.tema("vermelho")                      # pelo sinal, como de outra thread
        ilha.estado("ouvindo")
        esperar(20)
        assert ilha._tema == "vermelho" and ilha.expressao() == "serio"
        img = ilha.grab().toImage()
        assert not img.isNull()
        ilha.tema("")
        esperar(20)
        assert ilha.expressao() == "ouvindo"
    finally:
        ilha.fechar()


def test_ilha_mostra_ganho_de_amizade():
    ilha = nova_ilha()
    try:
        ilha._ao_estado("dormindo")
        ilha._ao_amizade("+1 amizade", False)
        assert ilha.conteudo()[0] == "+1 amizade"
        assert not ilha._grande                       # ganho simples não faz a ilha crescer
        ilha._ao_estado("ouvindo")
        assert ilha.conteudo()[:2] == ("Ouvindo…", "+1 amizade")
        ilha._ao_amizade("Agora somos: Amigo!", True)
        assert ilha.expressao() == "muito_feliz"
        ilha._amizade = ("+1 amizade", time.time() - 1)   # passou o tempo: some
        assert ilha.conteudo()[1] == ""
        ilha._ao_estado("dormindo")
        ilha._humor = ("", 0.0)
        ilha._destaque_ate = 0.0
        ilha._atualizar()
    finally:
        ilha.fechar()


def test_ilha_alarme_tocando_e_botao_parar():
    ilha = nova_ilha()
    parou = []
    ilha.parar_alarme.connect(lambda: parou.append(1))

    def clicar():
        mouse(ilha, "apertar", 5, 5)
        mouse(ilha, "soltar", 5, 5)
    try:
        ilha._ao_alarme("Timer do macarrão", False)
        assert ilha.conteudo()[:2] == ("⏰  Timer do macarrão", "clique aqui para parar")
        assert ilha._grande
        clicar()
        assert parou == [1] and ilha.central is None     # o clique para; não abre a central
        ilha._ao_alarme("Hora de acordar", True)
        assert ilha.conteudo()[1] == "bata 3 palmas para parar"
        clicar()
        assert parou == [1] and ilha.central is None     # despertador: clique não para
        ilha._ao_alarme("", False)
        assert "⏰" not in ilha.conteudo()[0]
        ilha._destaque_ate = 0.0
        ilha._atualizar()
    finally:
        ilha.fechar()


def test_ilha_respeita_o_que_mostrar():
    from hud.ilha import dados
    cfg = dados.ler_config()
    cfg["mostrar"]["estado"] = False
    ilha = nova_ilha(config=cfg)
    try:
        ilha._ao_estado("pensando")
        assert ilha.conteudo()[0] != "Pensando…"
    finally:
        ilha.fechar()


def test_ferramenta_mostrar_humor(pasta_temporaria):
    from executor.registro import Registro
    reg = Registro(pasta_dados=pasta_temporaria, modulos=["hud.ilha.ferramentas"])
    assert "mostrar_humor" in reg.ferramentas
    assert reg.executar("mostrar_humor", {"humor": "feliz"}).ok is False   # sem ilha ainda
    ilha = nova_ilha()
    vistos = []
    reg.ao_executar.append(lambda n, a, r: vistos.append(n))
    try:
        res = reg.executar("mostrar_humor", {"humor": "envergonhado"})
        assert res.ok
        esperar(30)
        assert ilha.expressao() == "envergonhado"
        assert vistos == ["mostrar_humor"]
        assert reg.executar("mostrar_humor", {"humor": "inventado"}).ok is False
    finally:
        ilha.fechar()


def test_textos_das_acoes():
    from hud.ilha import dados
    assert dados.texto_acao("controlar_midia", {"acao": "pausar"}, "Pausado.").startswith("Pausei · ")
    assert dados.texto_acao("mudar_volume", {}, "Volume em 40 por cento. Mais algo.").startswith(
        "Volume em 40 por cento · ")
    assert dados.texto_acao("mostrar_humor", {}, "x") == ""
    assert dados.texto_acao("abrir_app", {}, "Falhou.", ok=False) == ""
    assert dados.contagem(272) == "4:32" and dados.contagem(3725) == "1:02:05"


def test_musica_interpreta_playerctl():
    from hud.ilha.janela import Musica
    m = Musica(programa="programa-que-nao-existe")
    vistos = []
    m.mudou.connect(vistos.append)
    m.interpretar("Playing\tspotify\tQueen\tBohemian Rhapsody")
    m.interpretar("Playing\tspotify\tQueen\tBohemian Rhapsody")       # repetido: não avisa de novo
    m.interpretar("")                                               # player sumiu
    assert vistos == [{"status": "Playing", "player": "spotify", "artista": "Queen",
                       "titulo": "Bohemian Rhapsody"}, None]


def test_preferencias(pasta_temporaria):
    from config import preferencias
    assert preferencias.ler() == {"palavra_ativacao": True, "orbe": "nunca"}
    preferencias.salvar(palavra_ativacao=False, orbe="conversa", lixo=1)
    assert json.loads((pasta_temporaria / "preferencias.json").read_text())["orbe"] == "conversa"
    assert preferencias.ler() == {"palavra_ativacao": False, "orbe": "conversa"}
    (pasta_temporaria / "preferencias.json").write_text("{quebrado")
    assert preferencias.ler()["orbe"] == "nunca"


# ----------------------------------------------------------------- tela cheia (D-Bus falso)
class _Tela:
    def __init__(self, nome, x, y=0):
        self._n, self._x, self._y = nome, x, y

    def name(self):
        return self._n

    def geometry(self):
        from PySide6.QtCore import QRect
        return QRect(self._x, self._y, 1920, 1080)


def test_telas_livres():
    from hud.ilha.janela import telas_livres
    t1, t2 = _Tela("HDMI-1", 0), _Tela("HDMI-2", 1920)
    mon = lambda a, b: {"primario": 1, "monitores": [
        {"indice": 0, "x": 0, "y": 0, "tela_cheia": a}, {"indice": 1, "x": 1920, "y": 0, "tela_cheia": b}]}
    assert telas_livres([t1, t2], None) == [t1, t2]
    assert telas_livres([t1, t2], mon(False, True)) == [t1]
    assert telas_livres([t1, t2], mon(True, False)) == [t2]
    assert telas_livres([t1, t2], mon(True, True)) == []
    # geometria diferente (escala): casa pela ordem
    escalado = {"monitores": [{"x": 0, "y": 0, "tela_cheia": True}, {"x": 3840, "y": 0, "tela_cheia": False}]}
    assert telas_livres([t2, t1], escalado) == [t2]


@ClassInfo({"D-Bus Interface": "com.atlas.Ilha"})
class _ExtensaoFalsa(QObject):
    def __init__(self):
        super().__init__()
        self.json = json.dumps({"primario": 0, "monitores": []})

    @Slot(result=str)
    def Estado(self):
        return self.json


@pytest.mark.skipif(shutil.which("dbus-daemon") is None, reason="sem dbus-daemon")
def test_ilha_foge_da_tela_cheia_com_dbus_falso():
    from PySide6.QtDBus import QDBusConnection, QDBusMessage
    from PySide6.QtGui import QGuiApplication
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--print-address", "--nofork"],
                              stdout=subprocess.PIPE, text=True)
    ilha = None
    try:
        endereco = daemon.stdout.readline().strip()
        servidor = QDBusConnection.connectToBus(endereco, "extensao-falsa")
        cliente = QDBusConnection.connectToBus(endereco, "ilha-teste")
        assert servidor.isConnected() and cliente.isConnected()

        tela = QGuiApplication.primaryScreen().geometry()

        def estado(cheia):
            return json.dumps({"primario": 0, "monitores": [
                {"indice": 0, "x": tela.x(), "y": tela.y(), "largura": tela.width(),
                 "altura": tela.height(), "tela_cheia": cheia}]})

        # a ilha liga ANTES da extensão: fica no monitor preferido, sem quebrar
        ilha = nova_ilha(tela_cheia=True, barramento=cliente)
        esperar(200)
        assert ilha.isVisible() and ilha.tela_cheia.estado is None

        falsa = _ExtensaoFalsa()
        falsa.json = estado(False)
        assert servidor.registerObject("/com/atlas/Ilha", falsa, QDBusConnection.ExportAllSlots)
        assert servidor.registerService("com.atlas.Ilha")
        esperar(400)
        assert ilha.tela_cheia.estado is not None          # perguntou sozinho quando apareceu
        assert ilha.isVisible()

        def sinal(texto):
            m = QDBusMessage.createSignal("/com/atlas/Ilha", "com.atlas.Ilha", "Mudou")
            m.setArguments([texto])
            assert servidor.send(m)

        sinal(estado(True))                                # vídeo em tela cheia no único monitor
        esperar(700)
        assert not ilha.isVisible() and ilha.modelo.pausado
        sinal(estado(False))                               # acabou a tela cheia: volta
        esperar(800)
        assert ilha.isVisible() and ilha._alpha == pytest.approx(1.0)
        assert ilha.geometry().y() == tela.y() + 36

        # o aviso de volta se PERDE (o caso das telas pretas do Sair/Dormir): escondida, ela
        # mesma pergunta de tempos em tempos e volta sozinha
        import hud.ilha.janela as ij
        ilha._conferir_volta.setInterval(150)
        falsa.json = estado(True)
        sinal(estado(True))
        esperar(700)
        assert not ilha.isVisible() and ilha._conferir_volta.isActive()
        falsa.json = estado(False)                         # mudou, mas sem sinal nenhum
        esperar(900)
        assert ilha.isVisible() and ilha._alpha == pytest.approx(1.0)
        assert not ilha._conferir_volta.isActive()         # visível: para de perguntar
        assert ij.CONFERIR_VOLTA_MS == 3000

        servidor.unregisterService("com.atlas.Ilha")       # extensão desligada: segue normal
        esperar(300)
        assert ilha.tela_cheia.estado is None and ilha.isVisible()
    finally:
        if ilha is not None:
            ilha.fechar()
        daemon.terminate()
        daemon.wait(5)


# ----------------------------------------------------------------- central
def _dados_de_teste(pasta):
    from executor.contrato import Ferramenta, Nivel, Resultado
    from executor.registro import Registro
    from memoria import memoria
    from tempo import banco
    raiz = memoria.raiz()
    (raiz / "perfil.md").write_text(
        "# Perfil da Ana\n\n- Ana tem 15 anos. (2026-11-01)\n- Gosta de xadrez e de futebol. (2026-11-02)\n"
        "- Estuda de manhã. (2026-11-03)\n", encoding="utf-8")
    (raiz / "pessoas" / "bruno.md").write_text("# Bruno, amigo da escola\n\n- Joga Minecraft. (2026-11-05)\n",
                                               encoding="utf-8")
    agora = time.time()
    banco.criar("timer", agora + 272, "pizza", duracao=300)
    banco.criar("alarme", agora + 9 * 3600, "acordar", repetir="0,1,2,3,4")
    banco.criar("lembrete", agora + 26 * 3600, "levar o livro de história")
    reg = Registro(pasta_dados=pasta, modulos=[], ferramentas=[
        Ferramenta("controlar_midia", "teste", {"type": "object", "properties": {"acao": {"type": "string"}}},
                   Nivel.LIVRE, lambda acao: Resultado(True, "Pausado.")),
        Ferramenta("abrir_app", "teste", {"type": "object", "properties": {}}, Nivel.LIVRE,
                   lambda: Resultado(False, "Não achei esse programa.")),
        Ferramenta("mudar_volume", "teste", {"type": "object", "properties": {}}, Nivel.LIVRE,
                   lambda: Resultado(True, "Volume em quarenta por cento.")),
    ])
    reg.executar("controlar_midia", {"acao": "pausar"})
    reg.executar("abrir_app", {})
    reg.executar("mudar_volume", {})
    from amizade.amizade import Amizade
    a = Amizade(pasta / "atlas.db")
    a.registrar("conversa", agora=agora - 86400)
    a.registrar("conversa")
    a.registrar("xadrez_comecou")


def test_central_cada_aba(pasta_temporaria):
    from hud.ilha import dados
    from hud.ilha.central import ABAS
    _dados_de_teste(pasta_temporaria)
    ilha = nova_ilha()
    try:
        ilha._ao_musica({"status": "Playing", "player": "spotify", "artista": "Queen",
                         "titulo": "Bohemian Rhapsody"})
        ilha.alternar_central()
        central = ilha.central
        assert central is not None
        esperar(400)
        for i, nome in enumerate(ABAS):
            pagina = central.pagina(i)
            esperar(50)
            assert central.grab().save(str(IMAGENS / f"central_{i + 1}_{nome.lower()}.png"))
            assert pagina is not None

        inicio = central.paginas[0]
        assert "Bohemian Rhapsody" in inicio.musica_titulo.text()
        assert inicio.acoes[0].text().startswith("Volume em quarenta por cento")
        assert "Pausei" in inicio.acoes[1].text()

        agenda = central.paginas[2]
        assert len(agenda.eventos) == 3
        agenda.cancelar(agenda.eventos[0]["id"])
        assert len(agenda.eventos) == 2

        amizade_aba = central.paginas[ABAS.index("Amizade")]
        assert amizade_aba.estado["pontos"] > 0
        assert "Primeira conversa" in amizade_aba.conquistas.text()
        assert amizade_aba.ultimos

        historico = central.paginas[ABAS.index("Histórico")]
        assert historico.tabela.rowCount() == 3

        # memória: editar e apagar uma linha
        linhas = dados.linhas_memoria("perfil.md")
        i = next(k for k, l in enumerate(linhas) if "xadrez" in l)
        assert dados.editar_linha_memoria("perfil.md", i, linhas[i], "Gosta de xadrez e de rock.")
        assert any("rock" in l for l in dados.linhas_memoria("perfil.md"))
        assert not dados.editar_linha_memoria("perfil.md", i, linhas[i], "x")   # linha já mudou
        linhas = dados.linhas_memoria("perfil.md")
        i = next(k for k, l in enumerate(linhas) if "manhã" in l)
        assert dados.apagar_linha_memoria("perfil.md", i, linhas[i])
        assert not any("manhã" in l for l in dados.linhas_memoria("perfil.md"))
        assert dados.adicionar_memoria("pessoas/bruno.md", "Torce para o Palmeiras.")
        assert dados.editar_linha_memoria("../fora.md", 0, "", "x") is False
        assert "pessoas/bruno.md" in dados.arquivos_memoria()

        # ajustes: salva ilha.json e preferencias.json e avisa o núcleo
        ajustes_aba = central.paginas[ABAS.index("Ajustes")]
        recebidas = []
        ilha.preferencias_mudaram.connect(recebidas.append)
        ajustes_aba.caixas["musica"].setChecked(False)
        ajustes_aba.desloc.setValue(40)
        ajustes_aba.palavra.setChecked(False)
        ajustes_aba.orbe.setChecked(True)
        cfg = json.loads((pasta_temporaria / "ilha.json").read_text())
        assert cfg["mostrar"]["musica"] is False and cfg["deslocamento"] == 40
        prefs = json.loads((pasta_temporaria / "preferencias.json").read_text())
        assert prefs == {"palavra_ativacao": False, "orbe": "conversa"}
        assert recebidas[-1]["orbe"] == "conversa"
        esperar(500)
        assert ilha.geometry().y() == ilha.screen().geometry().y() + 40

        central.close()                                   # fechar destrói a central
        esperar(50)
        assert ilha.central is None
    finally:
        ilha.fechar()


# ----------------------------------------------------------------- CPU
def _ticks():
    campos = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()
    return int(campos[11]) + int(campos[12])          # utime + stime


def test_cpu_parada_quase_zero():
    ilha = nova_ilha()
    try:
        esperar(1000)                                     # deixa a ilha assentar
        quadros = ilha.modelo.quadros
        antes = _ticks()
        t0 = time.monotonic()
        esperar(5000)
        gasto = _ticks() - antes
        segundos = time.monotonic() - t0
        hz = os.sysconf("SC_CLK_TCK")
        porcento = 100.0 * gasto / hz / segundos
        print(f"\nCPU da ilha parada: {gasto} ticks em {segundos:.1f} s = {porcento:.2f}%")
        from hud.ilha import rosto
        # dormindo só respira e solta zZz, a 20 fps (nada de 30 fps nem piscar)
        assert ilha.modelo.quadros - quadros <= segundos * 1000 / rosto.SONO_MS + 3
        # o contador de quadros acima é a prova; isto só pega exageros (com o PC ocupado por
        # outros testes a mesma ilha chega a ~5%, sozinha fica em ~2%)
        assert porcento < 8.0
    finally:
        ilha.fechar()


# ----------------------------------------------------------------- lugar: arrastar, ímã, nunca fora
def test_geometria_cantos_crescem_para_dentro():
    from PySide6.QtCore import QRect
    from hud.ilha.janela import encaixar, posicao_livre, ret_na_tela, tamanho
    g = QRect(1920, 0, 1920, 1080)                          # segundo monitor
    w, h = tamanho("pilula", 1.0, False)
    W, H = tamanho("pilula", 1.0, True)
    assert (w, h) == (340, 50) and (W, H) == (430, 56)
    topo, _ = ret_na_tela(g, {"lugar": "topo"}, w, h, 36)
    assert topo.y() == 36 and topo.center().x() == pytest.approx(g.center().x() + 0.5, abs=1)
    for lugar in ("baixo_dir", "baixo_esq", "topo_dir", "topo_esq", "baixo"):
        n, (hx, vy) = ret_na_tela(g, {"lugar": lugar}, w, h, 36)
        gr, _ = ret_na_tela(g, {"lugar": lugar}, W, H, 36)
        if vy > 0:                                           # embaixo: cresce para cima
            assert gr.bottom() == pytest.approx(n.bottom()) and gr.top() < n.top()
        else:
            assert gr.top() == pytest.approx(n.top())
        if hx > 0:                                           # à direita: cresce para a esquerda
            assert gr.right() == pytest.approx(n.right()) and gr.left() < n.left()
        elif hx < 0:
            assert gr.left() == pytest.approx(n.left())
        for r in (n, gr):                                    # sempre dentro da tela
            assert g.x() <= r.left() and r.right() <= g.x() + g.width()
            assert g.y() <= r.top() and r.bottom() <= g.y() + g.height()

    # livre: lembra a borda presa; nunca sai da tela, mesmo gigante e no cantinho
    for fx, fy in ((0.0, 0.0), (0.999, 0.999), (0.5, 0.7), (0.1, 0.9)):
        for formato, s in (("pilula", 2.0), ("quadrada", 2.0), ("carinha", 0.6)):
            ww, hh = tamanho(formato, s, True)
            r, _ = ret_na_tela(g, {"lugar": "livre", "x": fx, "y": fy}, ww, hh, 36)
            assert g.x() <= r.left() and r.right() <= g.x() + g.width()
            assert g.y() <= r.top() and r.bottom() <= g.y() + g.height()
    from PySide6.QtCore import QRectF
    solto = QRectF(1920 + 700, 500, 340, 50)
    pos = posicao_livre(g, solto)
    de_volta, _ = ret_na_tela(g, pos, 340, 50, 36)
    assert de_volta.x() == pytest.approx(solto.x(), abs=1) and de_volta.y() == pytest.approx(solto.y(), abs=1)

    # ímã: perto de um canto encaixa; no meio do nada fica livre; rente à borda gruda nela
    assert encaixar(g, QRectF(1920 + 1500, 960, 340, 50)) == {"lugar": "baixo_dir"}
    assert encaixar(g, QRectF(1920 + 60, 70, 340, 50)) == {"lugar": "topo_esq"}
    assert encaixar(g, QRectF(1920 + 760, 60, 340, 50)) == {"lugar": "topo"}
    assert encaixar(g, QRectF(1920 + 700, 500, 340, 50))["lugar"] == "livre"
    rente = encaixar(g, QRectF(1920 + 20, 500, 340, 50))
    r, _ = ret_na_tela(g, rente, 340, 50, 36)
    assert rente["lugar"] == "livre" and r.left() == pytest.approx(1920 + 14, abs=1)


def test_ilha_arrasto_e_clique_nao_se_confundem(pasta_temporaria):
    from PySide6.QtGui import QGuiApplication
    tela = QGuiApplication.primaryScreen().geometry()
    ilha = nova_ilha()
    try:
        esperar(50)
        g = ilha.geometry()
        assert g.y() == tela.y() + 36                       # padrão: topo no meio

        # clique simples (aperta e solta no mesmo lugar): abre a central, não mexe a ilha
        mouse(ilha, "apertar", g.center().x(), g.center().y())
        mouse(ilha, "soltar", g.center().x() + 2, g.center().y())
        assert ilha.central is not None and ilha.geometry() == g
        assert not (pasta_temporaria / "ilha.json").exists()
        ilha.central.close()
        esperar(400)
        assert ilha.central is None

        # arrasto até o canto de baixo à direita: não abre a central; encaixa e salva
        x0, y0 = g.center().x(), g.center().y()
        mouse(ilha, "apertar", x0, y0)
        for k in range(1, 11):
            mouse(ilha, "mover", x0 + (tela.right() - 60 - x0) * k / 10, y0 + (tela.bottom() - 40 - y0) * k / 10)
            r = ilha.geometry()
            assert tela.contains(r)                          # nunca sai da tela, nem arrastando
        mouse(ilha, "soltar", tela.right() - 60, tela.bottom() - 40)
        assert ilha.central is None
        esperar(400)
        r = ilha.geometry()
        assert r.right() == tela.right() - 14 + 1 or abs(r.right() - (tela.right() - 13)) <= 2
        assert abs(r.bottom() - (tela.bottom() - 13)) <= 2
        cfg = json.loads((pasta_temporaria / "ilha.json").read_text())
        assert cfg["posicoes"][ilha._tela.name()] == {"lugar": "baixo_dir"}
        assert ilha.grab().save(str(IMAGENS / "ilha_canto_baixo_dir.png"))

        # crescer no canto de baixo: abre para cima e para a esquerda, sem sair da tela
        ilha._ao_fala("uma frase qualquer")
        ilha._ao_estado("falando")
        esperar(600)
        r2 = ilha.geometry()
        assert r2.width() > r.width() and r2.top() < r.top()
        assert abs(r2.bottom() - r.bottom()) <= 1 and abs(r2.right() - r.right()) <= 1
        assert tela.contains(r2)

        # a central abre PARA CIMA quando a ilha está embaixo
        ilha._ao_estado("dormindo")
        ilha._destaque_ate = 0
        ilha._atualizar()
        esperar(500)
        ilha.alternar_central()
        esperar(400)
        assert ilha.central.geometry().bottom() < ilha.geometry().top()
        ilha.central.close()
        esperar(400)

        # arrasto para fora da tela: fica dentro; soltar no meio: fica livre onde soltou
        g = ilha.geometry()
        mouse(ilha, "apertar", g.center().x(), g.center().y())
        mouse(ilha, "mover", -900, -900)
        assert tela.contains(ilha.geometry())
        mouse(ilha, "mover", tela.center().x() + 30, tela.center().y() + 60)
        solto = ilha.geometry()
        mouse(ilha, "soltar", tela.center().x() + 30, tela.center().y() + 60)
        esperar(400)
        assert ilha.posicao(ilha._tela)["lugar"] == "livre"
        assert abs(ilha.geometry().x() - solto.x()) <= 2 and abs(ilha.geometry().y() - solto.y()) <= 2

        # clique longo (segurou 0,4 s sem mexer) pega a ilha: soltar não abre a central
        g = ilha.geometry()
        mouse(ilha, "apertar", g.center().x(), g.center().y())
        esperar(520)
        assert ilha._segurou and ilha._arrastando
        mouse(ilha, "soltar", g.center().x(), g.center().y())
        assert ilha.central is None and not ilha._arrastando
    finally:
        ilha.fechar()

    # persistência: uma ilha nova volta para o mesmo lugar
    salvo = json.loads((pasta_temporaria / "ilha.json").read_text())
    ilha = nova_ilha()
    try:
        esperar(50)
        assert ilha.posicao(ilha._tela) == salvo["posicoes"][ilha._tela.name()]
        assert abs(ilha.geometry().x() - g.x()) <= 2 and abs(ilha.geometry().y() - g.y()) <= 2
    finally:
        ilha.fechar()


def test_ilha_json_posicoes_quebradas_viram_padrao(pasta_temporaria):
    from hud.ilha import dados
    (pasta_temporaria / "ilha.json").write_text(json.dumps({
        "formato": "triangulo", "escala": 9, "posicoes": {"A": {"lugar": "lua"},
                                                          "B": {"lugar": "livre", "x": 3, "y": -1},
                                                          "C": {"lugar": "baixo_dir"}}}))
    cfg = dados.ler_config()
    assert cfg["formato"] == "pilula" and cfg["escala"] == 2.0
    assert cfg["posicoes"] == {"B": {"lugar": "livre", "x": 1.0, "y": 0.0}, "C": {"lugar": "baixo_dir"}}


# ----------------------------------------------------------------- formatos e tamanho
def _desktop(ilha, arquivo):
    """A ilha sobre um 'papel de parede' cinza-azulado (a carinha não tem caixa)."""
    pix = ilha.grab()
    img = QImage(pix.width() + 40, pix.height() + 40, QImage.Format_RGB32)
    img.fill(QColor(58, 72, 92))
    p = QPainter(img)
    p.drawPixmap(20, 20, pix)
    p.end()
    assert img.save(str(IMAGENS / arquivo))
    return img


def test_formatos_e_escala(pasta_temporaria):
    from hud.ilha.janela import TAMANHOS
    from tempo import banco
    ilha = nova_ilha()
    try:
        ilha._ao_estado("ouvindo")
        ilha._ao_musica({"status": "Playing", "player": "spotify", "artista": "Queen",
                         "titulo": "Bohemian Rhapsody — versão ao vivo de 1986"})
        banco.criar("timer", time.time() + 272, "pizza", duracao=300)
        ilha._ao_estado("dormindo")
        ilha._destaque_ate = 0
        ilha._atualizar()
        esperar(500)
        imagens = []
        for formato in ("pilula", "quadrada", "carinha"):
            for escala in (1.0, 1.6):
                ilha.mudar_formato(formato, escala)          # pelo sinal, como a voz
                esperar(30)
                assert ilha._morph is not None or (formato, escala) == ("pilula", 1.0)
                esperar(600)
                assert ilha._morph is None                    # a animação acabou
                w, h = TAMANHOS[formato][0]
                assert abs(ilha.width() - round(w * escala)) <= 1
                assert abs(ilha.height() - round(h * escala)) <= 1
                imagens.append(_desktop(ilha, f"ilha_formato_{formato}_{round(escala * 100)}.png"))
        cfg = json.loads((pasta_temporaria / "ilha.json").read_text())
        assert cfg["formato"] == "carinha" and cfg["escala"] == 1.6

        # folha com os 6 juntos
        largura = max(i.width() for i in imagens) * 2
        altura = sum(max(imagens[k].height(), imagens[k + 1].height()) for k in range(0, 6, 2))
        folha = QImage(largura, altura, QImage.Format_RGB32)
        folha.fill(QColor(58, 72, 92))
        p = QPainter(folha)
        y = 0
        for k in range(0, 6, 2):
            p.drawImage(0, y, imagens[k])
            p.drawImage(largura // 2, y, imagens[k + 1])
            y += max(imagens[k].height(), imagens[k + 1].height())
        p.end()
        assert folha.save(str(IMAGENS / "ilha_formatos.png"))

        # a carinha deixa o clique passar em volta do rosto (máscara)
        assert not ilha.mask().isEmpty()
        assert not ilha.mask().contains(ilha.rect().topLeft())

        # meio da troca: caixa e rosto entre um e outro (quadro salvo para ver)
        ilha.mudar_formato("pilula", 1.0)
        esperar(200)
        assert ilha._morph is not None and 0 < ilha._v < 1
        _desktop(ilha, "ilha_formato_trocando.png")
        esperar(500)
        assert ilha.mask().isEmpty()

        # Ctrl + rodinha: muda o tamanho de 10 em 10%, salva depois, respeita 60%..200%
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent

        def roda(passos, ctrl=True):
            ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 120 * passos),
                             Qt.NoButton, Qt.ControlModifier if ctrl else Qt.NoModifier,
                             Qt.NoScrollPhase, False)
            ilha.wheelEvent(ev)
        roda(2)
        assert ilha.escala == pytest.approx(1.2)
        roda(1, ctrl=False)
        assert ilha.escala == pytest.approx(1.2)               # sem Ctrl não mexe
        roda(-30)
        assert ilha.escala == pytest.approx(0.6)
        esperar(800)
        assert json.loads((pasta_temporaria / "ilha.json").read_text())["escala"] == 0.6
        ilha.mudar_formato("pilula", 1.0)
        esperar(500)
        banco.cancelar_todos()
    finally:
        ilha.fechar()


def test_ferramentas_mover_e_formato(pasta_temporaria):
    from PySide6.QtGui import QGuiApplication
    from executor.registro import Registro
    reg = Registro(pasta_dados=pasta_temporaria, modulos=["hud.ilha.ferramentas"])
    assert {"mover_ilha", "formato_ilha"} <= set(reg.ferramentas)
    assert reg.executar("mover_ilha", {"lugar": "em cima"}).ok is False        # sem ilha
    tela = QGuiApplication.primaryScreen().geometry()
    ilha = nova_ilha()
    try:
        res = reg.executar("mover_ilha", {"lugar": "canto de baixo à direita"})
        assert res.ok and "baixo" in res.mensagem
        esperar(600)
        assert ilha.posicao(ilha._tela) == {"lugar": "baixo_dir"}
        assert abs(ilha.geometry().bottom() - (tela.bottom() - 13)) <= 2
        assert reg.executar("mover_ilha", {"lugar": "no lugar da lua"}).ok is False
        assert reg.executar("mover_ilha", {"lugar": "em cima no meio"}).ok
        esperar(600)
        assert ilha.geometry().y() == tela.y() + 36

        res = reg.executar("formato_ilha", {"formato": "carinha", "tamanho": "150%"})
        assert res.ok and "carinha" in res.mensagem and "150" in res.mensagem
        esperar(30)
        assert ilha.formato == "carinha" and ilha.escala == 1.5
        assert reg.executar("formato_ilha", {"formato": "mesmo", "tamanho": "maior"}).ok
        esperar(30)
        assert ilha.escala == pytest.approx(1.7)
        assert reg.executar("formato_ilha", {"formato": "mesmo", "tamanho": "banana"}).ok is False
        assert reg.executar("formato_ilha", {"formato": "estrela"}).ok is False    # fora do enum
        assert reg.executar("formato_ilha", {"formato": "pilula", "tamanho": "normal"}).ok
        esperar(600)
        cfg = json.loads((pasta_temporaria / "ilha.json").read_text())
        assert cfg["formato"] == "pilula" and cfg["escala"] == 1.0
    finally:
        ilha.fechar()


def test_central_ajustes_de_formato(pasta_temporaria):
    from hud.ilha.central import ABAS
    ilha = nova_ilha()
    try:
        ilha.alternar_central()
        aba = ilha.central.pagina(ABAS.index("Ajustes"))
        aba.formatos["quadrada"].click()
        assert ilha.formato == "quadrada" and aba.formatos["quadrada"].isChecked()
        assert not aba.formatos["pilula"].isChecked()
        aba.tamanho.setValue(140)
        assert ilha.escala == 1.4 and aba.tamanho_txt.text() == "140%"
        aba.lugar.setCurrentIndex(aba.lugar.findData("topo_dir"))
        esperar(500)
        cfg = json.loads((pasta_temporaria / "ilha.json").read_text())
        assert cfg["formato"] == "quadrada" and cfg["escala"] == 1.4
        assert cfg["posicoes"][ilha._tela.name()] == {"lugar": "topo_dir"}
        aba.transparente.setChecked(False)
        assert json.loads((pasta_temporaria / "ilha.json").read_text())["transparente_mouse"] is False
        assert ilha.central.grab().save(str(IMAGENS / "central_ajustes_formato.png"))
        ilha.central.close()
    finally:
        ilha.fechar()


# ----------------------------------------------------------------- aba Trabalhos
def _trabalhos_falsos(pasta):
    raiz = pasta / "Atlas-trabalhos"
    hist = raiz / "2026-12-01-trabalho-de-historia-sobre-a-revolucao-francesa"
    cien = raiz / "2026-12-04-apresentacao-de-ciencias-sobre-vulcoes"
    site = raiz / "2026-11-20-site-do-bruno"
    proj = pasta / "projetos" / "jogo"
    for d in (hist, cien, site, proj):
        d.mkdir(parents=True)
    (hist / "rascunho.docx").write_bytes(b"x")
    os.utime(hist / "rascunho.docx", (time.time() - 3600, time.time() - 3600))
    (hist / "Revolucao_Francesa.pdf").write_bytes(b"%PDF")
    (hist / ".atlas-claude-1234.jsonl").write_text("{}")
    (cien / "slides").mkdir()
    (cien / "slides" / "Vulcoes.pptx").write_bytes(b"x")
    registro = [
        {"id": "11111111-1111-1111-1111-111111111111", "titulo": "Trabalho de história sobre a Revolução Francesa",
         "tarefa": "trabalho de história do 9º ano, PDF de 3 páginas", "pasta": str(hist),
         "log": str(hist / ".atlas-claude-1234.jsonl"), "pid": 999999, "inicio": time.time() - 7200,
         "fim": time.time() - 3500, "estado": "terminou", "escolar": True,
         "resumo": "Fiz o PDF de 3 páginas com capa, introdução e fontes."},
        {"id": "22222222-2222-2222-2222-222222222222", "titulo": "Apresentação de ciências sobre vulcões",
         "tarefa": "apresentação de ciências sobre vulcões com 8 slides", "pasta": str(cien),
         "log": str(cien / ".log"), "pid": os.getpid(), "inicio": time.time() - 120,
         "estado": "rodando", "escolar": True},
        {"id": "33333333-3333-3333-3333-333333333333", "titulo": "Menu do jogo",
         "tarefa": "arrumar o menu do jogo", "pasta": str(proj), "log": str(proj / ".log"),
         "pid": 999998, "inicio": time.time() - 90000, "fim": time.time() - 86000,
         "estado": "travou", "escolar": False, "resumo": "Parei no meio.",
         "precisa": "dizer qual cor usar no botão"},
    ]
    (pasta / "claude_tarefas.json").write_text(json.dumps(registro))
    return hist, cien, site, proj


def test_trabalhos_dados(pasta_temporaria):
    from hud.ilha import dados
    hist, cien, site, proj = _trabalhos_falsos(pasta_temporaria)
    itens = dados.trabalhos()
    por = {Path(i["pasta"]).name: i for i in itens}
    assert set(por) == {hist.name, cien.name, site.name, "jogo"}
    assert itens[0]["pasta"] == str(cien)                   # mais novo primeiro
    assert por[hist.name]["estado"] == "pronto" and por[hist.name]["grupo"] == "Escola · História"
    assert por[hist.name]["principal"].endswith("Revolucao_Francesa.pdf")     # o mais recente
    assert por[cien.name]["estado"] == "fazendo" and por[cien.name]["grupo"] == "Escola · Ciências"
    assert por[cien.name]["principal"].endswith("Vulcoes.pptx")               # dentro de subpasta
    assert "vulcões" in por[cien.name]["resumo"]
    assert por[site.name]["estado"] == "pasta" and por[site.name]["titulo"] == "Site do bruno"
    assert por[site.name]["principal"] == "" and por[site.name]["tarefa"] is None
    assert por["jogo"]["estado"] == "esperando" and por["jogo"]["grupo"] == "Projetos"
    grupos = [g for g, _ in dados.agrupar_trabalhos(itens)]
    assert grupos[:2] == ["Escola · Ciências", "Escola · História"] and grupos[-1] == "Outros"
    assert dados.trabalhos(raiz=pasta_temporaria / "nao-existe", registro=[]) == []


def test_aba_trabalhos(pasta_temporaria, monkeypatch):
    from executor.ferramentas import claude_trabalhos as ct
    from hud.ilha.central import ABAS, AbaTrabalhos
    hist, cien, site, proj = _trabalhos_falsos(pasta_temporaria)
    abertos, continuados, pedidos = [], [], []
    monkeypatch.setattr(AbaTrabalhos, "abrir", staticmethod(lambda c: abertos.append(c) or True))
    monkeypatch.setattr(ct, "continuar", lambda t, m: continuados.append((t["id"], m)) or
                        {"ok": True, "mensagem": f"Mandei para a tarefa {t['titulo']}; te aviso quando terminar."})
    monkeypatch.setattr(ct, "pedir", lambda tarefa, pasta=None, titulo=None, escolar=None:
                        pedidos.append((tarefa, pasta)) or {"ok": True, "mensagem": "Abri uma sessão."})
    monkeypatch.setattr(ct, "ligar_vigia", lambda *a, **k: None)
    ilha = nova_ilha()
    try:
        ilha.alternar_central()
        central = ilha.central
        assert ABAS[-1] == "Trabalhos"
        aba = central.pagina(len(ABAS) - 1)
        esperar(100)
        assert central.grab().save(str(IMAGENS / "central_trabalhos.png"))
        assert "4 trabalhos" in aba.resumo.text() and "1 fazendo" in aba.resumo.text()

        c = aba.cartoes[str(hist)]
        c.botao_pasta.click()
        c.botao_arquivo.click()
        assert abertos == [str(hist), str(hist / "Revolucao_Francesa.pdf")]
        assert not aba.cartoes[str(site)].botao_arquivo.isEnabled()    # sem PDF/pptx/docx
        assert not aba.cartoes[str(cien)].botao_mudar.isEnabled()      # ainda fazendo

        c.botao_mudar.click()
        assert c.campo.isVisible() or not central.isVisible()
        c.campo.setText("  coloca mais uma página sobre Napoleão ")
        c.mandar()
        assert continuados == [("11111111-1111-1111-1111-111111111111",
                                "coloca mais uma página sobre Napoleão")]
        assert "Mandei" in c.aviso.text() and "fazendo" in c.estado.text()

        s = aba.cartoes[str(site)]                       # pasta sem tarefa: sessão nova nela
        s.campo.setText("muda a cor do fundo para azul")
        s.mandar()
        assert pedidos and pedidos[0][1] == str(site) and "azul" in pedidos[0][0]
        s.campo.setText("   ")
        s.mandar()
        assert "Escreva" in s.aviso.text() and len(pedidos) == 1
        central.close()
    finally:
        ilha.fechar()


# ----------------------------------------------------------------- amizade: visual da gotinha
def test_amizade_visual_acessorios(pasta_temporaria):
    from config import preferencias
    from hud.ilha.central import ABAS, acessorios_da_amizade, previa_gotinha
    lista = acessorios_da_amizade({"pontos": 20, "conquistas": [("primeira_conversa", "x", "d")]})
    por = {a["chave"]: a for a in lista}
    assert list(por) == ["lacinho", "bone", "cachecol", "oculos", "cartola", "capinha", "coroinha"]
    assert por["lacinho"]["liberado"] and por["bone"]["liberado"]
    assert not por["oculos"]["liberado"] and por["oculos"]["falta"] == "nível Amigo"
    assert not por["cartola"]["liberado"] and por["cartola"]["falta"] == "Primeira vitória no xadrez"
    assert not previa_gotinha("cartola", 52).isNull()
    assert preferencias.extra("acessorio") == "auto"

    _dados_de_teste(pasta_temporaria)                     # amizade com primeira conversa
    ilha = nova_ilha()
    try:
        ilha.alternar_central()
        aba = ilha.central.pagina(ABAS.index("Amizade"))
        assert aba.botoes_acessorio["auto"].isChecked()
        assert aba.botoes_acessorio["lacinho"].isEnabled()
        assert not aba.botoes_acessorio["coroinha"].isEnabled()
        aba.botoes_acessorio["lacinho"].click()
        assert preferencias.extra("acessorio") == "lacinho" and aba.nome_visual.text() == "Lacinho"
        aba.escolher_acessorio("coroinha")                # bloqueado: não muda
        assert preferencias.extra("acessorio") == "lacinho"
        assert preferencias.ler() == {"palavra_ativacao": True, "orbe": "nunca"}   # resto intacto
        aba.rolagem.ensureWidgetVisible(aba.cartao_visual, 0, 0)
        aba.rolagem.verticalScrollBar().setValue(aba.rolagem.verticalScrollBar().maximum())
        esperar(50)
        assert ilha.central.grab().save(str(IMAGENS / "central_amizade_visual.png"))
        aba.escolher_acessorio("auto")
        assert json.loads((pasta_temporaria / "preferencias.json").read_text())["acessorio"] == "auto"
        ilha.central.close()
    finally:
        ilha.fechar()


def test_ilha_nao_foge_da_tela_preta_do_atlas():
    """'Vou sair'/'vou dormir': a tela preta é do próprio Atlas, então a ilha fica à vista."""
    from hud.chegada.janelas import TelaPreta
    from hud.ilha.janela import _tela_preta_do_atlas
    antes = TelaPreta.abertas
    try:
        TelaPreta.abertas = 0
        assert not _tela_preta_do_atlas()
        TelaPreta.abertas = 2
        assert _tela_preta_do_atlas()
    finally:
        TelaPreta.abertas = antes


# ----------------------------------------------------------------- quando ela aparece
def test_aparece_sempre_conversa_e_so_icone():
    from hud.ilha import dados
    cfg = json.loads(json.dumps(dados.PADRAO))
    assert cfg["aparece"] == "sempre"
    ilha = nova_ilha(config=cfg)
    try:
        esperar(50)
        assert ilha.tela_destino() is not None and ilha.icone is None      # sempre: à vista
        ilha.mudar_aparece("conversa")
        assert ilha.tela_destino() is None                                  # dormindo: some
        ilha.estado("ouvindo")
        esperar(50)
        assert ilha.tela_destino() is not None                              # chamou: aparece
        ilha.estado("dormindo")
        esperar(50)
        assert ilha.tela_destino() is None
        ilha._ao_alarme("Acordar", False)
        assert ilha.tela_destino() is not None                              # alarme tocando
        ilha._ao_alarme("", False)
        ilha.mudar_aparece("icone")
        assert ilha.tela_destino() is None and ilha.icone is not None
        assert not ilha.icone.isVisible()                                   # dormindo: sem ícone
        for estado in ("ouvindo", "pensando", "falando"):
            ilha.estado(estado)
            esperar(30)
            assert ilha.tela_destino() is None and ilha.icone.isVisible(), estado
            assert ilha.icone.estado == estado
            ilha.icone.grab()                                                # desenha sem erro
        ilha.estado("dormindo")
        esperar(30)
        assert not ilha.icone.isVisible()
        ilha.mudar_aparece("sempre")
        assert ilha.icone is None and ilha.tela_destino() is not None
    finally:
        ilha.fechar()


def test_aparece_invalido_vira_sempre(tmp_path, monkeypatch):
    from hud.ilha import dados
    monkeypatch.setattr(dados, "pasta", lambda: tmp_path)
    (tmp_path / "ilha.json").write_text('{"aparece": "talvez"}')
    assert dados.ler_config()["aparece"] == "sempre"
    (tmp_path / "ilha.json").write_text('{"aparece": "icone"}')
    assert dados.ler_config()["aparece"] == "icone"
