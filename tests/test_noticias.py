"""Notícias do dia: busca (RSS falso), escolha (Haiku falso), o líquido e o ciclo dos cartões.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_noticias.py
Nada vai para a internet nem para a API: o RSS, as páginas, as fotos e o Haiku são falsos.
Tudo numa pasta temporária (ajustes.DADOS trocado): nunca toca no ~/.atlas de verdade.
"""
import json
import os
import time
from email.utils import format_datetime
from datetime import datetime, timezone
from types import SimpleNamespace as NS

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QEventLoop, QIODevice, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication

from config import ajustes

app = QApplication.instance() or QApplication([])


def esperar(ms: int):
    laco = QEventLoop()
    QTimer.singleShot(ms, laco.quit)
    laco.exec()


@pytest.fixture(autouse=True)
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(ajustes, "NOTICIAS_LOCAL", "Santos")
    monkeypatch.setattr(ajustes, "NOTICIAS_INTERESSES", ["Minecraft"])
    return tmp_path


# ====================================================================== RSS falso
def _data(horas_atras: float) -> str:
    return format_datetime(datetime.fromtimestamp(time.time() - horas_atras * 3600, timezone.utc))


def rss_google(itens) -> str:
    corpo = "".join(
        f"<item><title>{t} - {f}</title><link>https://news.google.com/rss/articles/CBM{i}?oc=5</link>"
        f"<pubDate>{_data(h)}</pubDate><description>&lt;a href=\"x\"&gt;{t}&lt;/a&gt;</description>"
        f"<source url=\"https://{f.lower()}.com\">{f}</source></item>"
        for i, (t, f, h) in enumerate(itens))
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>G</title>{corpo}</channel></rss>'


def rss_bing(itens) -> str:
    corpo = "".join(
        f"<item><title>{t}</title><link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;"
        f"url=https%3a%2f%2f{f}.com.br%2fnoticia{i}&amp;mkt=pt-br</link>"
        f"<description>{d}</description><pubDate>{_data(h)}</pubDate>"
        f"<News:Source>{f}</News:Source><News:Image>http://www.bing.com/th?id=OVF{i}&amp;pid=News"
        f"</News:Image></item>"
        for i, (t, f, h, d) in enumerate(itens))
    return ('<?xml version="1.0" encoding="utf-8" ?><rss version="2.0" '
            'xmlns:News="https://www.bing.com/news/search?q=x&amp;format=rss">'
            f"<channel><title>B</title>{corpo}</channel></rss>")


def png(w=320, h=200, cor=QColor(40, 120, 200)) -> bytes:
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(cor)
    dados = QByteArray()
    buf = QBuffer(dados)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(dados)


class Resposta:
    def __init__(self, corpo: bytes, tipo="text/html", url=""):
        self.corpo, self.status_code, self.url = corpo, 200, url
        self.headers = {"content-type": tipo}

    def iter_content(self, n):
        for i in range(0, len(self.corpo), n):
            yield self.corpo[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SessaoFalsa:
    """Responde por pedaço da URL; guarda o que foi pedido."""

    def __init__(self, rotas: dict):
        self.rotas, self.pedidos = rotas, []

    def get(self, url, **kw):
        self.pedidos.append(url)
        for chave, (corpo, tipo) in self.rotas.items():
            if chave in url:
                return Resposta(corpo if isinstance(corpo, bytes) else corpo.encode(), tipo, url)
        r = Resposta(b"", "text/html", url)
        r.status_code = 404
        return r


# ====================================================================== busca
def test_ler_rss_google_e_bing():
    from hud.noticias import busca
    g = busca.ler_rss(rss_google([("Anthropic lança Claude novo", "G1", 2)]))
    assert len(g) == 1 and g[0].titulo == "Anthropic lança Claude novo" and g[0].fonte == "G1"
    assert g[0].origem == "google" and g[0].link == "" and g[0].quando > 0
    b = busca.ler_rss(rss_bing([("Chuva forte em Santos", "jornallocal", 3, "Alerta da Defesa Civil")]),
                      "local")
    assert b[0].link == "https://jornallocal.com.br/noticia0"
    assert b[0].imagem_url.startswith("http://www.bing.com/th?id=OVF0")
    assert b[0].descricao == "Alerta da Defesa Civil" and b[0].tipo == "local"
    assert busca.ler_rss("isso não é xml") == []


def test_buscar_junta_tira_repetidas_e_velhas():
    from hud.noticias import busca
    sessao = SessaoFalsa({
        "news.google.com": (rss_google([("Minecraft ganha atualização gigante", "G1", 1),
                                         ("Notícia velha de tecnologia", "UOL", 80)]), "text/xml"),
        "bing.com/news/search?q=Minecraft": (rss_bing([
            ("Minecraft ganha atualização gigante!", "tecmundo", 2, "x")]), "text/xml"),
        "bing.com/news/search?q=Santos": (rss_bing([("Obra fecha a avenida da praia em Santos", "jornal", 5, "y")]),
                                       "text/xml"),
    })
    lista = busca.buscar(sessao)
    titulos = [n.titulo for n in lista]
    assert "Notícia velha de tecnologia" not in titulos                   # mais de 36 h
    assert sum("Minecraft" in t for t in titulos) == 1                     # repetida sai
    assert any(n.tipo == "local" and "avenida da praia" in n.titulo for n in lista)
    assert any("when%3A2d" in u or "when:2d" in u for u in sessao.pedidos)   # busca local no Google


def test_enriquecer_acha_link_foto_e_texto(pasta):
    from hud.noticias import busca
    pagina = ('<html><head><meta property="og:image" content="/fotos/capa.png">'
              '<meta property="og:description" content="Resumo da página"></head><body>'
              '<p>Menu</p><p>' + "A Anthropic anunciou hoje um modelo novo do Claude, mais rápido. " * 3
              + '</p><script>var x = "<p>não é texto</p>";</script></body></html>')
    sessao = SessaoFalsa({
        "bing.com/news/search": (rss_bing([("Anthropic lança Claude novo", "canaltech", 1, "d")]),
                                 "text/xml"),
        "canaltech.com.br/noticia0": (pagina, "text/html"),
        "/fotos/capa.png": (png(), "image/png"),
    })
    n = busca.ler_rss(rss_google([("Anthropic lança Claude novo", "G1", 2)]))[0]
    busca.enriquecer(n, sessao)
    assert n.link == "https://canaltech.com.br/noticia0"          # achou a página de verdade
    assert n.imagem and os.path.exists(n.imagem)
    assert QImage(n.imagem).width() == 320
    assert "Anthropic anunciou" in n.texto and "Menu" not in n.texto
    assert str(pasta) in n.imagem                                  # cache em DADOS/noticias


def test_enriquecer_sem_internet_nao_quebra():
    from hud.noticias import busca

    class SemRede:
        def get(self, *a, **k):
            raise OSError("sem rede")
    n = busca.ler_rss(rss_bing([("Algo", "site", 1, "d")]))[0]
    busca.enriquecer(n, SemRede())
    assert n.imagem == "" and n.texto == ""
    assert busca.buscar(SemRede()) == []


def test_cache_de_fotos_pequeno(pasta):
    from hud.noticias import busca
    p = busca.pasta_imagens()
    for i in range(busca.CACHE_MAX + 5):
        a = p / f"{i:03d}.jpg"
        a.write_bytes(b"x")
        os.utime(a, (time.time() - 1000 + i, time.time() - 1000 + i))
    velha = p / "velha.jpg"
    velha.write_bytes(b"x")
    os.utime(velha, (time.time() - 10 * 86400,) * 2)
    busca.limpar_cache()
    assert len(list(p.glob("*.jpg"))) == busca.CACHE_MAX and not velha.exists()


# ====================================================================== escolha (Haiku falso)
class HaikuFalso:
    def __init__(self, respostas):
        self.respostas, self.pedidos = list(respostas), []
        self.messages = self

    def create(self, **kw):
        self.pedidos.append(kw)
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return NS(content=[NS(type="text", text=r)],
                  usage=NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0, cache_creation=None))


def candidatas():
    from hud.noticias.busca import Noticia
    agora = time.time()
    return [Noticia("Promoção de fones na Black Friday", "UOL", quando=agora - 3600),
            Noticia("Anthropic lança Claude 6", "G1", quando=agora - 7200, descricao="modelo novo"),
            Noticia("Roblox muda regras para menores", "Tecmundo", quando=agora - 3600),
            Noticia("Nvidia anuncia placa nova", "Canaltech", quando=agora - 5000),
            Noticia("Festa na praia central", "Jornal", quando=agora - 3600, tipo="local"),
            Noticia("Alerta de ressaca em Santos", "Defesa Civil", quando=agora - 600,
                    tipo="local")]


def test_haiku_escolhe_tres_e_a_local_importante(monkeypatch):
    from gastos import contador
    from hud.noticias import escolha
    contados = []
    monkeypatch.setattr(contador, "registrar_anthropic",
                        lambda r, modelo=None, onde="": contados.append(onde))
    c = candidatas()
    h = HaikuFalso(['{"tecnologia": [1, 2, 3], "local": 5}'])
    lista = escolha.escolher(c, h, vistas=["Coisa de ontem"])
    assert [n.titulo for n in lista] == ["Anthropic lança Claude 6", "Roblox muda regras para menores",
                                         "Nvidia anuncia placa nova", "Alerta de ressaca em Santos"]
    pedido = h.pedidos[0]
    assert "Santos" in pedido["system"] and "Minecraft" in pedido["system"]
    assert "Coisa de ontem" in pedido["system"]
    assert "LOCAIS:" in pedido["messages"][0]["content"]
    assert contados == ["notícias"]                        # o gasto foi contado


def test_haiku_sem_local_e_ids_invalidos():
    from hud.noticias import escolha
    c = candidatas()
    h = HaikuFalso(['Claro! {"tecnologia": [2, 99, 4, 1], "local": null}'])
    lista = escolha.escolher(c, h)
    # 99 não existe e 4 é local: ficam as de tecnologia válidas, sem local
    assert [n.titulo for n in lista] == ["Roblox muda regras para menores", "Anthropic lança Claude 6"]


def test_resumir_com_haiku_falso():
    from hud.noticias import escolha
    lista = candidatas()[1:3]
    lista[0].texto = "A Anthropic lançou o Claude 6 hoje."
    h = HaikuFalso([json.dumps([
        {"n": 0, "manchete": "Claude 6 chegou", "curto": "A Anthropic lançou o Claude 6.",
         "longo": "A Anthropic lançou o Claude 6. Ele é mais rápido."},
        {"n": 1, "manchete": "Roblox muda regras", "curto": "O Roblox mudou as regras.",
         "longo": "O Roblox mudou as regras para menores."}], ensure_ascii=False)])
    escolha.resumir(lista, h)
    assert lista[0].manchete == "Claude 6 chegou" and lista[1].curto == "O Roblox mudou as regras."
    assert "A Anthropic lançou o Claude 6 hoje." in h.pedidos[0]["messages"][0]["content"]


def test_plano_b_sem_api():
    from hud.noticias import escolha
    c = candidatas()
    h = HaikuFalso([RuntimeError("sem crédito"), RuntimeError("sem crédito")])
    lista = escolha.escolher(c, h)
    assert len(lista) == 3 and all(n.tipo == "tecnologia" for n in lista)
    assert lista[0].titulo in ("Anthropic lança Claude 6", "Roblox muda regras para menores")
    assert "Promoção" not in " ".join(n.titulo for n in lista)
    escolha.resumir(lista, h)
    assert all(n.curto and n.manchete and n.longo for n in lista)


def test_preparar_guarda_e_reusa(pasta):
    from hud.noticias import escolha
    chamadas = {"buscar": 0, "enriquecer": 0}

    def buscar(_s=None):
        chamadas["buscar"] += 1
        return candidatas()

    def enriquecer(lista, _s=None):
        chamadas["enriquecer"] += 1
        for n in lista:
            n.texto = "texto"
        return lista
    h = HaikuFalso(['{"tecnologia": [1, 2, 3], "local": null}',
                    '[{"n": 0, "manchete": "M", "curto": "Uma frase.", "longo": "Mais. Muito mais."}]'])
    lista = escolha.preparar(h, buscar=buscar, enriquecer=enriquecer)
    assert len(lista) == 3 and lista[0].curto == "Uma frase."
    salvo = json.loads((pasta / "noticias" / "ultimas.json").read_text())
    assert len(salvo["noticias"]) == 3 and "Anthropic lança Claude 6" in salvo["vistas"]
    de_novo = escolha.preparar(HaikuFalso([]), buscar=buscar, enriquecer=enriquecer)
    assert [n.titulo for n in de_novo] == [n.titulo for n in lista]
    assert chamadas == {"buscar": 1, "enriquecer": 1}      # reusou: nem buscou de novo


# ====================================================================== o líquido
def _cena(n=3):
    from hud.ilha import rosto
    from hud.noticias import liquido as L
    face = QRectF(400, 10, 59, 48)
    corpo = L.corpo_da_ilha(face, rosto.parametros("neutro"))
    cartoes = [QRectF(100 + i * 320, 110, 300, 286) for i in range(n)]
    return L, L.Cena(corpo, cartoes)


def test_linha_do_tempo_do_liquido():
    L, cena = _cena()
    campo = L.Campo(1200, 460)
    import numpy as np

    def dentro(q, x, y):
        D, _, _ = campo.calcular(cena, q)
        i, j = int(y / campo.res), int(x / campo.res)
        return D[i, j - 4:j + 5].min() < 0
    # começo: só a gota puxada, nenhum cartão
    q0 = L.formas(cena, "sair", 0.2)
    assert q0.cartoes == [] and q0.corpo == 1.0
    # meio: o fio caindo liga o bonequinho à fileira
    q1 = L.formas(cena, "sair", 1.0)
    meio_x = (cena.corpo.cx + cena.pouso_x) / 2
    assert dentro(q1, meio_x, (cena.corpo.cy + cena.borda) / 2)
    # fim: cartões no tamanho certo, sem fio e sem corpo no campo
    q2 = L.formas(cena, "sair", L.DURACAO_SAIR)
    assert q2.corpo == 0.0 and len(q2.cartoes) == 3
    for (r, revela, _), final in zip(q2.cartoes, cena.cartoes):
        assert revela == pytest.approx(1.0)
        assert abs(r.width() - final.width()) < 1 and abs(r.height() - final.height()) < 1
    assert not dentro(q2, meio_x, (cena.corpo.cy + cena.borda) / 2 + 5)
    # parado = o fim do sair; destaque sobe o cartão
    qp = L.formas(cena, "parado", 0, [0, 1, 0], [0.5, 0, 0.5])
    assert qp.cartoes[1][0].top() < cena.cartoes[1].top() and qp.cartoes[0][2] == 0.5
    # voltar: no fim nada sobra fora do bonequinho
    qv = L.formas(cena, "voltar", L.DURACAO_VOLTAR)
    assert qv.formas == []
    D, _, caixa = campo.calcular(cena, L.formas(cena, "voltar", 0.3))
    assert caixa is not None and (D < 0).sum() > 0
    assert not np.isnan(D).any()


def test_pintar_quadros_nao_quebra():
    L, cena = _cena(4)
    campo = L.Campo(1400, 460)
    img = QImage(1400, 460, QImage.Format_ARGB32_Premultiplied)
    for fase, ts in (("sair", (0.1, 0.5, 0.9, 1.3, 1.7, 2.2)), ("voltar", (0.2, 0.6, 0.9, 1.2))):
        for t in ts:
            img.fill(0)
            p = QPainter(img)
            campo.desenhar(p, cena, L.formas(cena, fase, t))
            p.end()
    # o leite pintado é branco por dentro e tem borda
    img.fill(0)
    p = QPainter(img)
    campo.desenhar(p, cena, L.formas(cena, "parado", 0))
    p.end()
    c = QColor(img.pixel(int(cena.cartoes[0].center().x()), int(cena.cartoes[0].center().y())))
    assert c.alpha() == 255 and c.red() > 235 and c.blue() > 235
    fora = QColor.fromRgba(img.pixel(5, 5))
    assert fora.alpha() == 0


def test_montar_cabe_na_tela_e_inverte_embaixo():
    from hud.noticias.janela import montar
    tela = QRect(0, 0, 1280, 720)
    face = QRectF(10, 12, 59, 48)              # ilha no canto de cima à esquerda
    janela, cartoes, sentido, escala = montar(face, QRectF(0, 12, 340, 50), tela, 4)
    assert sentido == 1 and escala < 1
    assert all(tela.contains(c.toAlignedRect()) for c in cartoes)
    assert all(c.top() > 62 for c in cartoes)
    face2 = QRectF(700, 650, 59, 48)           # ilha embaixo: cartões em cima
    _, cartoes2, sentido2, _ = montar(face2, QRectF(690, 650, 340, 50), tela, 3)
    assert sentido2 == -1 and all(c.bottom() < 650 for c in cartoes2)


# ====================================================================== ciclo dos cartões
def noticias_prontas(n=3):
    from hud.noticias.busca import Noticia
    return [Noticia(f"Notícia {i}", f"Fonte{i}", manchete=f"Manchete {i}", curto=f"Resumo curto {i}.",
                    longo=f"Primeira frase da {i}. Segunda frase da {i}.", quando=time.time() - 3600)
            for i in range(n)]


class Voz:
    """O núcleo falso: guarda o que mandaram falar; o teste decide quando a fala acaba."""

    def __init__(self):
        self.falas, self.fins, self.cortes = [], [], 0

    def falar(self, frases, fim):
        self.falas.append(list(frases))
        self.fins.append(fim)

    def interromper(self):
        self.cortes += 1


_vivos = []


@pytest.fixture(autouse=True)
def fechar_controles():
    yield
    while _vivos:
        c = _vivos.pop()
        c._espera.stop()
        t = c._thread
        if t is not None:
            t.join(2)
        c._fechar_janela()
    esperar(5)


def _controle(voz, preparar=None):
    from hud.noticias.controle import ControleNoticias
    c = ControleNoticias(preparar=preparar or (lambda: noticias_prontas()), falar=voz.falar,
                         interromper=voz.interromper, popup=False)
    _vivos.append(c)
    return c


def _formar(c):
    """Pula a animação de sair (o relógio da janela vai para o fim)."""
    j = c.janela
    j.t0 -= 10
    j._tique()
    esperar(5)


def _clicar(j, ponto: QPointF):
    ev = QMouseEvent(QMouseEvent.MouseButtonPress, ponto, j.mapToGlobal(ponto), Qt.LeftButton,
                     Qt.LeftButton, Qt.NoModifier)
    j.mousePressEvent(ev)
    esperar(5)


def test_ciclo_aparece_fala_espera_e_some():
    voz = Voz()
    c = _controle(voz)
    c.espera_s = 0.15
    c.mostrar(noticias_prontas())
    esperar(5)
    assert c.estado == "aparecendo" and c.janela is not None and c.janela.isVisible()
    assert voz.falas == []                              # só fala depois de formar
    _formar(c)
    assert c.estado == "lendo"
    assert voz.falas == [["Resumo curto 0.", "Resumo curto 1.", "Resumo curto 2."]]
    assert c.janela.alvo == 0                           # o primeiro já em destaque
    c.frase_comecou("Resumo curto 1.")
    esperar(5)
    assert c.janela.alvo == 1                           # o destaque segue a voz
    c.frase_comecou("Resumo curto 2.")
    esperar(5)
    assert c.janela.alvo == 2
    voz.fins[0]()                                       # acabou de falar tudo
    esperar(5)
    assert c.estado == "esperando" and c.janela.alvo is None
    esperar(250)                                        # passaram os "10 s"
    assert c.estado == "sumindo" and c.janela.fase == "voltar"
    c.janela.t0 -= 10
    c.janela._tique()
    esperar(5)
    assert c.estado == "fechado" and c.janela is None
    assert len(voz.falas) == 1                          # nenhuma fala além dos resumos


def test_clique_no_cartao_fala_o_resumo_maior():
    voz = Voz()
    c = _controle(voz)
    c.mostrar(noticias_prontas())
    esperar(5)
    _formar(c)
    j = c.janela
    _clicar(j, j.cena.cartoes[2].center())
    assert voz.cortes == 1                              # cortou os resumos curtos
    assert voz.falas[-1] == ["Primeira frase da 2.", "Segunda frase da 2."]
    assert j.alvo == 2 and c.estado == "lendo"
    voz.fins[0]()                                       # o fim da fala cortada não vale
    esperar(5)
    assert c.estado == "lendo" and not c._espera.isActive()
    voz.fins[1]()
    esperar(5)
    assert c.estado == "esperando" and c._espera.isActive()
    assert c._espera.interval() == 10000                # os 10 s de verdade
    _clicar(j, j.cena.cartoes[0].center())              # clicar de novo reinicia
    assert not c._espera.isActive() and voz.falas[-1][0] == "Primeira frase da 0."
    c.frase_comecou("Segunda frase da 0.")
    esperar(5)
    assert j.alvo == 0


def test_clique_fora_some_na_hora():
    voz = Voz()
    c = _controle(voz)
    c.mostrar(noticias_prontas())
    esperar(5)
    _formar(c)
    j = c.janela
    _clicar(j, QPointF(2, 2))                           # fora dos cartões
    assert c.estado == "sumindo" and j.fase == "voltar" and voz.cortes == 1
    _clicar(j, QPointF(2, 2))                           # clicar de novo não faz nada
    assert voz.cortes == 1
    j.t0 -= 10
    j._tique()
    esperar(5)
    assert c.estado == "fechado"


def test_clique_fora_enquanto_forma_volta_depois():
    voz = Voz()
    c = _controle(voz)
    c.mostrar(noticias_prontas())
    esperar(5)
    j = c.janela
    _clicar(j, QPointF(2, 2))
    assert j.fase == "sair" and j._voltar_pendente
    j.t0 -= 10
    j._tique()
    esperar(5)
    assert j.fase == "voltar"


def test_esc_e_contexto_para_o_haiku():
    voz = Voz()
    c = _controle(voz)
    assert c.contexto() == ""
    c.mostrar(noticias_prontas())
    esperar(5)
    assert "Manchete 1" in c.contexto() and "Segunda frase da 2." in c.contexto()
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    _formar(c)
    c.janela.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    esperar(5)
    assert c.estado == "sumindo"


def test_janela_pinta_cartoes_com_foto_e_sem_foto(tmp_path):
    from hud.noticias.janela import JanelaNoticias
    lista = noticias_prontas(2)
    foto = tmp_path / "f.jpg"
    QImage.fromData(png()).save(str(foto))
    lista[0].imagem = str(foto)
    lista[1].tipo = "local"
    j = JanelaNoticias(lista, ilha=None, tela=QRect(0, 0, 1280, 720), popup=False)
    j.fase, j.t_fixo = "parado", 0
    img = QImage(j.width(), j.height(), QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    j.pintar(p)
    p.end()
    r = j.cena.cartoes[0]
    meio_foto = j._ret_foto(r).center()
    c = QColor(img.pixel(int(meio_foto.x()), int(meio_foto.y())))
    assert abs(c.red() - 40) < 12 and abs(c.blue() - 200) < 12       # a foto azul está lá
    j.deleteLater()


def test_preparar_em_segundo_plano_e_mostrar_quando_pronto():
    voz = Voz()
    pronto = {"ok": False}

    def preparar():
        time.sleep(0.15)
        pronto["ok"] = True
        return noticias_prontas()
    c = _controle(voz, preparar)
    c.preparar()
    c.mostrar_quando_pronto()                           # a chegada acabou antes da busca
    assert c.estado == "fechado"
    for _ in range(60):
        esperar(10)
        if c.estado != "fechado":
            break
    assert pronto["ok"] and c.estado == "aparecendo"
    c.sumir()


# ====================================================================== ferramenta e ganchos
def test_ferramenta_ver_noticias():
    from hud.noticias import ferramentas
    voz = Voz()
    c = _controle(voz)
    res = ferramentas.ver_noticias()
    assert res.ok and "Não diga" in res.mensagem
    esperar(10)
    assert c.estado == "aparecendo"
    res2 = ferramentas.ver_noticias()
    assert res2.ok and "já estão na tela" in res2.mensagem
    c2 = _controle(Voz(), lambda: [])
    res3 = ferramentas.ver_noticias()
    assert not res3.ok and c2.estado == "fechado"


def test_registro_e_instrucoes_conhecem_a_ferramenta(tmp_path):
    from cerebro import ferramentas_haiku
    from executor.registro import Registro
    r = Registro(pasta_dados=tmp_path, modulos=["hud.noticias.ferramentas"])
    assert "ver_noticias" in r.ferramentas
    assert "ver_noticias" in ferramentas_haiku.INSTRUCOES
    from executor import registro
    # quem registra agora é o plugin oficial "noticias" (sem ferramenta em dobro)
    assert "hud.noticias.ferramentas" not in registro.MODULOS


def test_chegada_da_noite_busca_antes_e_mostra_no_fim(monkeypatch):
    from hud.chegada.controle import ControleChegada
    c = ControleChegada(duracao=1)
    c.mudo = True
    eventos = []
    c.ao_acordar = lambda: eventos.append("buscar")
    c.ao_fim_acordar = lambda: eventos.append("mostrar")
    monkeypatch.setattr(c, "chegar", lambda dados=None: setattr(c, "estado", "chegando") or True)
    c.estado = "noite"
    assert c.acordar_da_noite()
    assert eventos == ["buscar"]
    c._fim_da_animacao()
    assert eventos == ["buscar", "mostrar"] and c.estado == "em_casa"
    # chegada normal (palmas do "vou sair") não mostra notícias
    c.estado = "chegando"
    c._fim_da_animacao()
    assert eventos == ["buscar", "mostrar"]
    # Home no meio da animação da noite: sem notícias
    c.estado = "noite"
    c.acordar_da_noite()
    c.voltar("tecla")
    c.estado = "chegando"
    c._fim_da_animacao()
    assert eventos == ["buscar", "mostrar", "buscar"]
