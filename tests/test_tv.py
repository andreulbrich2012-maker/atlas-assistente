"""Testes da TV Roku com um servidor HTTP falso fazendo papel da TV (nada vai para a TV real).

Roda com:  PYTHONPATH=. python -m pytest tests/test_tv.py
"""
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from tv import ferramentas as f      # noqa: E402
from tv import roku as r             # noqa: E402
from tv import titulos               # noqa: E402

GRAVADOS = Path(__file__).resolve().parent / "fixtures" / "tv"


def _sem_internet(texto):
    raise OSError("sem internet nos testes")


def _justwatch_gravado(monkeypatch, nome):
    """A API do JustWatch responde com uma resposta gravada de verdade (dez/2026)."""
    import json
    resposta = json.loads((GRAVADOS / f"justwatch_{nome}.json").read_text(encoding="utf-8"))
    buscas = []

    def pedir(texto):
        buscas.append(texto)
        return resposta
    monkeypatch.setattr(titulos, "_pedir_justwatch", pedir)
    return buscas

APPS = """<?xml version="1.0" encoding="UTF-8" ?>
<apps>
  <app id="12" type="appl" version="5.2">Netflix</app>
  <app id="837" type="appl" version="2.1">YouTube</app>
  <app id="13" type="appl" version="14.0">Prime Video</app>
  <app id="291097" type="appl" version="1.0">Disney Plus</app>
  <app id="81444" type="appl" version="3.0">Globoplay</app>
</apps>"""

INFO = """<?xml version="1.0" encoding="UTF-8" ?>
<device-info><vendor-name>AOC</vendor-name><is-tv>true</is-tv>
<friendly-device-name>TV de teste</friendly-device-name><power-mode>PowerOn</power-mode></device-info>"""

ATIVO = """<active-app><app id="12" type="appl" version="5.2">Netflix</app></active-app>"""
TOCADOR = """<player error="false" state="play"><plugin bandwidth="1" id="12" name="Netflix"/>
<position>61000 ms</position><duration>1200000 ms</duration></player>"""


class TVFalsa(BaseHTTPRequestHandler):
    pedidos = []
    recusar = False

    def log_message(self, *a):
        pass

    def _responder(self, corpo=b"", codigo=200):
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    # imitação do app aberto: Netflix toca sozinha; com oks_para_tocar > 0 (Prime, Disney) o
    # vídeo só começa depois desses OKs (o 1º escolhe o perfil, como na TV de verdade)
    app_ativo = "12"
    oks_para_tocar = 0
    oks = 0
    nomes = {"12": "Netflix", "13": "Prime Video", "291097": "Disney Plus", "837": "YouTube"}

    def do_GET(self):
        TVFalsa.pedidos.append(("GET", self.path))
        if TVFalsa.app_ativo == "12" and TVFalsa.oks_para_tocar == 0:
            ativo, tocador = ATIVO, TOCADOR
        else:
            ativo = (f'<active-app><app id="{TVFalsa.app_ativo}" type="appl">'
                     f'{TVFalsa.nomes.get(TVFalsa.app_ativo, "App")}</app></active-app>')
            estado = "play" if TVFalsa.oks >= TVFalsa.oks_para_tocar else "close"
            tocador = f'<player error="false" state="{estado}"></player>'
        corpo = {"/query/apps": APPS, "/query/device-info": INFO, "/query/active-app": ativo,
                 "/query/media-player": tocador}.get(self.path)
        self._responder(corpo.encode() if corpo else b"", 200 if corpo else 404)

    def do_POST(self):
        TVFalsa.pedidos.append(("POST", self.path))
        if self.path.startswith("/launch/"):
            TVFalsa.app_ativo = self.path.split("/")[2].split("?")[0]
            TVFalsa.oks = 0
        elif self.path == "/keypress/Select":
            TVFalsa.oks += 1
        self._responder(b"", 403 if TVFalsa.recusar else 200)


@pytest.fixture
def tv(tmp_path, monkeypatch):
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), TVFalsa)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    TVFalsa.pedidos = []
    TVFalsa.recusar = False
    TVFalsa.app_ativo, TVFalsa.oks_para_tocar, TVFalsa.oks = "12", 0, 0
    from config import ajustes
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(r, "descobrir", lambda *a, **k: [])       # nada de procurar na rede real
    monkeypatch.setattr(r, "ESPERA_ACORDAR", 0)
    monkeypatch.setattr(titulos, "_pedir_justwatch", _sem_internet)  # busca leve sem rede
    r.guardar_endereco(f"127.0.0.1:{servidor.server_port}")
    yield TVFalsa
    servidor.shutdown()
    servidor.server_close()


def posts(tv):
    return [urllib.parse.unquote(p) for m, p in tv.pedidos if m == "POST"]


def test_ligar_desligar(tv):
    assert f.ligar_tv().ok and f.desligar_tv().ok
    assert posts(tv) == ["/keypress/PowerOn", "/keypress/PowerOff"]


def test_abrir_app_com_nome_aproximado(tv):
    for falado, ident in [("netflix", "12"), ("prime", "13"), ("disney", "291097"),
                          ("globoplay", "81444"), ("Youtube", "837"), ("disnei", "291097")]:
        tv.pedidos = []
        res = f.abrir_app_tv(falado)
        assert res.ok, falado
        assert posts(tv) == [f"/launch/{ident}"], falado
    assert not f.abrir_app_tv("crunchyroll").ok


def test_buscar(tv):
    assert f.buscar_na_tv("Homem de Ferro").ok
    assert posts(tv) == ["/search/browse?keyword=Homem+de+Ferro"]
    tv.pedidos = []
    assert f.buscar_na_tv("Naruto", app="netflix").ok
    caminho = posts(tv)[0]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(caminho).query)
    assert q == {"keyword": ["Naruto"], "provider-id": ["12"], "launch": ["true"]}


def test_botoes(tv):
    assert f.apertar_botao_tv("voltar").ok
    assert f.apertar_botao_tv("Down", vezes=2).ok
    assert f.apertar_botao_tv("ok").ok
    assert posts(tv) == ["/keypress/Back", "/keypress/Down", "/keypress/Down", "/keypress/Select"]
    assert not f.apertar_botao_tv("teletransporte").ok


def test_digitar_e_volume(tv):
    assert f.digitar_na_tv("Oi é").ok
    assert posts(tv) == ["/keypress/Lit_O", "/keypress/Lit_i", "/keypress/Lit_ ", "/keypress/Lit_é"]
    tv.pedidos = []
    assert f.volume_tv("subir", vezes=2).ok and f.volume_tv("mudo").ok
    assert posts(tv) == ["/keypress/VolumeUp", "/keypress/VolumeUp", "/keypress/VolumeMute"]


def test_o_que_ta_passando(tv):
    res = f.o_que_ta_passando()
    assert res.ok and "Netflix" in res.mensagem and "tocando" in res.mensagem
    assert res.dados["position"] == 61.0


def test_tv_recusou(tv):
    tv.recusar = True
    res = f.ligar_tv()
    assert not res.ok and "permissivo" in res.mensagem


def test_tv_desligada(tmp_path, monkeypatch):
    from config import ajustes
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(r, "descobrir", lambda *a, **k: [])
    res = f.ligar_tv()                                   # sem tv.json e sem TV na rede
    assert not res.ok and "Controle por apps móveis" in res.mensagem
    r.guardar_endereco("127.0.0.1:1")                    # porta fechada: TV não responde
    res = f.abrir_app_tv("netflix")
    assert not res.ok and "Liga a TV" in res.mensagem


def test_configurar_tv(tv, tmp_path):
    porta = r.endereco_guardado().split(":")[1]
    (tmp_path / "tv.json").unlink()
    assert not f.configurar_tv("8.8.8.8").ok
    res = f.configurar_tv(f"127.0.0.1:{porta}")
    assert res.ok and "TV de teste" in res.mensagem
    assert r.endereco_guardado() == f"127.0.0.1:{porta}"


def test_varrer_lan_acha_a_tv(tv):
    """A varredura testa a porta e confirma com /query/device-info."""
    porta = int(r.endereco_guardado().split(":")[1])
    achadas = r.varrer_lan(["127.0.0.200"], porta=porta, tempo=0.2)
    assert achadas == [f"127.0.0.1:{porta}"]


def test_ip_mudou_procura_de_novo(tv, monkeypatch):
    bom = r.endereco_guardado()
    r.guardar_endereco("127.0.0.1:1")
    monkeypatch.setattr(r, "descobrir", lambda *a, **k: [bom])
    assert f.ligar_tv().ok
    assert r.endereco_guardado() == bom


def _query(caminho):
    return urllib.parse.parse_qs(urllib.parse.urlparse(caminho).query)


def _navegador_falso(monkeypatch, respostas):
    from executor.ferramentas import navegador as nav
    pedidos = []
    monkeypatch.setattr(nav, "garantir", lambda *a, **k: {})
    monkeypatch.setattr(nav, "ir", lambda url: {})

    def tentar(servico, titulo, alternativo, tocar=True):
        pedidos.append((servico, titulo, tocar))
        return respostas.get(servico, {"estado": "nada"})
    monkeypatch.setattr(nav, "_tentar", tentar)
    return pedidos


def test_assistir_na_tv_acha_no_chrome_e_abre_direto(tv, monkeypatch):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    pedidos = _navegador_falso(monkeypatch, {"netflix": {
        "estado": "achou", "titulo": "Stranger Things",
        "url": "https://www.netflix.com/title/80057281"}})
    res = f.assistir_na_tv("Stranger Things", tipo="serie")
    assert res.ok and "Netflix" in res.mensagem, res.mensagem
    assert pedidos == [("netflix", "Stranger Things", False)]
    caminho = posts(tv)[0]
    assert caminho.startswith("/launch/12")
    assert _query(caminho) == {"contentId": ["80057281"], "mediaType": ["series"]}


def test_assistir_na_tv_vai_para_o_proximo_e_pede_login(tv, monkeypatch):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    pedidos = _navegador_falso(monkeypatch, {"netflix": {"estado": "login"},
                                             "disney": {"estado": "login"},
                                             "prime": {"estado": "login"}})
    res = f.assistir_na_tv("Moana 2", tipo="filme")
    assert not res.ok and "Chrome do Atlas" in res.mensagem
    assert [p[0] for p in pedidos] == ["netflix", "disney", "prime"]
    assert not posts(tv)                                  # nada foi para a TV
    pedidos = _navegador_falso(monkeypatch, {})
    f.assistir_na_tv("The Boys", app="Amazon Prime")
    assert [p[0] for p in pedidos] == ["prime"]


def test_youtube_na_tv(tv, monkeypatch):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    monkeypatch.setattr(f, "_video_do_youtube", lambda busca: "abcdefghijk")
    global ATIVO
    antes = ATIVO
    try:
        ATIVO = '<active-app><app id="837" type="appl">YouTube</app></active-app>'
        res = f.youtube_na_tv("trailer de Divertida Mente 2")
    finally:
        ATIVO = antes
    assert res.ok
    caminho = posts(tv)[0]
    assert caminho.startswith("/launch/837") and _query(caminho)["contentId"] == ["abcdefghijk"]


# ---------------------------------------------------------------- busca leve + caderninho
def test_busca_leve_escolhe_o_titulo_e_o_numero_hd(monkeypatch):
    # Stranger Things: a oferta SD da Netflix tem um número velho; vale o da HD
    for nome, titulo, numero in [("naruto_shippuden", "Naruto Shippuden", "80000603"),
                                 ("stranger_things", "Stranger Things", "80057281")]:
        _justwatch_gravado(monkeypatch, nome)
        achou = titulos.buscar_leve(titulo, "serie", "", ["netflix", "disney", "prime"])
        assert achou["estado"] == "achou", achou
        assert (achou["servico"], achou["numero"], achou["nome"]) == ("netflix", numero, titulo)


def test_busca_leve_ignora_canal_dentro_do_prime(monkeypatch):
    _justwatch_gravado(monkeypatch, "naruto_shippuden")
    # no Prime o Naruto só está no canal Crunchyroll (pago à parte): não conta
    assert titulos.buscar_leve("Naruto Shippuden", "anime", "", ["prime"])["estado"] == "fora"


def test_busca_leve_sem_internet_nao_quebra(monkeypatch):
    monkeypatch.setattr(titulos, "_pedir_justwatch", _sem_internet)
    assert titulos.buscar_leve("Naruto", "anime", "", ["netflix"]) == {"estado": "nada"}


def test_assistir_na_tv_sem_chrome_e_guarda_o_codigo(tv, monkeypatch, tmp_path):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    buscas = _justwatch_gravado(monkeypatch, "naruto_shippuden")
    chrome = _navegador_falso(monkeypatch, {})
    res = f.assistir_na_tv("Naruto Shippuden", tipo="anime", titulo_original="Naruto: Shippuden")
    assert res.ok and "Naruto Shippuden" in res.mensagem and "Netflix" in res.mensagem, res.mensagem
    assert chrome == [] and buscas == ["Naruto Shippuden"]
    caminho = posts(tv)[0]
    assert caminho.startswith("/launch/12")
    assert _query(caminho) == {"contentId": ["80000603"], "mediaType": ["series"]}
    guardado = titulos._ler(tmp_path)
    assert guardado["naruto shippuden"]["numero"] == "80000603"
    assert guardado[titulos._chave("Naruto: Shippuden")]["servico"] == "netflix"

    # a segunda vez nem pesquisa: abre direto pelo código guardado
    tv.pedidos = []
    monkeypatch.setattr(titulos, "_pedir_justwatch", lambda t: pytest.fail("pesquisou de novo"))
    res = f.assistir_na_tv("naruto shippuden", tipo="anime")
    assert res.ok, res.mensagem
    assert _query(posts(tv)[0])["contentId"] == ["80000603"]
    assert chrome == []


def test_codigo_guardado_que_nao_abre_e_apagado(tv, monkeypatch, tmp_path):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    titulos.guardar(["Naruto Shippuden"], "netflix", "111", "serie", "Naruto Shippuden")
    abertos = []
    original = f._abrir_na_tv

    def abrir(tv_, servico, numero, tipo):
        abertos.append(numero)
        return "nao" if numero == "111" else original(tv_, servico, numero, tipo)
    monkeypatch.setattr(f, "_abrir_na_tv", abrir)
    _justwatch_gravado(monkeypatch, "naruto_shippuden")
    chrome = _navegador_falso(monkeypatch, {})
    res = f.assistir_na_tv("Naruto Shippuden", tipo="anime")
    assert res.ok, res.mensagem
    assert abertos == ["111", "80000603"] and chrome == []
    assert titulos._ler(tmp_path)["naruto shippuden"]["numero"] == "80000603"


def test_netflix_abre_sem_o_titulo_manda_de_novo(tv, monkeypatch):
    """TV recém-ligada (07/12/2026): a Netflix abriu na tela inicial e ignorou o título."""
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    titulos.guardar(["Naruto Shippuden"], "netflix", "80000603", "serie", "Naruto Shippuden")
    tentativas = []
    monkeypatch.setattr(f, "_esperar_tocar", lambda tv_, app, s: tentativas.append(app) or
                        len(tentativas) >= 2)
    res = f.assistir_na_tv("Naruto Shippuden", tipo="anime")
    assert res.ok and res.mensagem.startswith("Coloquei"), res.mensagem
    assert [p for p in posts(tv) if p.startswith("/launch/12")].__len__() == 2
    assert "/keypress/Select" not in posts(tv)         # OK na tela inicial tocaria outra coisa


def test_netflix_que_nao_comeca_nao_diz_pronto(tv, monkeypatch):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    titulos.guardar(["Naruto Shippuden"], "netflix", "80000603", "serie", "Naruto Shippuden")
    monkeypatch.setattr(f, "_esperar_tocar", lambda *a: False)
    res = f.assistir_na_tv("Naruto Shippuden", tipo="anime")
    assert not res.ok and "não começou" in res.mensagem, res.mensagem


def test_busca_leve_nao_acha_cai_no_chrome_e_guarda(tv, monkeypatch, tmp_path):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    chrome = _navegador_falso(monkeypatch, {"netflix": {
        "estado": "achou", "titulo": "Stranger Things",
        "url": "https://www.netflix.com/title/80057281"}})
    res = f.assistir_na_tv("Stranger Things", tipo="serie")     # JustWatch "sem internet"
    assert res.ok and len(chrome) == 1
    assert titulos.lembrar("stranger things", ["netflix"])["numero"] == "80057281"


# ---------------------------------------------------------------- Prime, Disney e "onde está"
def test_prime_aperta_ok_ate_tocar(tv, monkeypatch):
    """Na TV de verdade (06/12/2026) o Prime abre na página do título pelo id amzn1.dv.gti e
    só começa depois de OKs (o primeiro escolhe o perfil)."""
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    tv.oks_para_tocar = 2
    _justwatch_gravado(monkeypatch, "the_boys")
    chrome = _navegador_falso(monkeypatch, {})
    res = f.assistir_na_tv("The Boys", tipo="serie")
    assert res.ok and res.mensagem == "Coloquei The Boys na Prime Video da TV.", res.mensagem
    lancado = posts(tv)[0]
    assert lancado.startswith("/launch/13")
    assert _query(lancado)["contentId"][0].startswith("amzn1.dv.gti.")
    assert posts(tv).count("/keypress/Select") == 2 and chrome == []


def test_disney_sem_login_avisa_curto(tv, monkeypatch, tmp_path):
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    tv.oks_para_tocar = 99                         # tela de entrar na conta: nunca toca
    _justwatch_gravado(monkeypatch, "moana_2")
    chrome = _navegador_falso(monkeypatch, {})
    res = f.assistir_na_tv("Moana 2", tipo="filme")
    assert not res.ok and "falta entrar na sua conta da Disney+" in res.mensagem, res.mensagem
    assert posts(tv)[0].startswith("/launch/291097") and chrome == []
    assert posts(tv).count("/keypress/Select") == 3        # nunca mais que 3 OKs
    assert titulos._ler(tmp_path)["moana 2"]["servico"] == "disney"   # o código está certo


def test_titulo_so_em_outro_streaming(tv, monkeypatch):
    _justwatch_gravado(monkeypatch, "the_last_of_us")
    chrome = _navegador_falso(monkeypatch, {})
    res = f.assistir_na_tv("The Last of Us", tipo="serie")
    assert not res.ok and res.mensagem == "The Last of Us está só na HBO Max, que você não tem."
    assert chrome == [] and not posts(tv)


def test_pediu_um_app_e_esta_em_outro_dele(tv, monkeypatch):
    _justwatch_gravado(monkeypatch, "the_boys")
    chrome = _navegador_falso(monkeypatch, {})
    res = f.assistir_na_tv("The Boys", tipo="serie", app="Netflix")
    assert res.mensagem == "The Boys não está na Netflix; está na Prime Video."
    assert chrome == [] and not posts(tv)


def test_escolhe_o_streaming_que_tem(monkeypatch):
    """Naruto Shippuden está na Netflix e na Disney+ (e no Crunchyroll dentro do Prime, que é
    outra assinatura): vale a ordem dos streamings do usuário."""
    _justwatch_gravado(monkeypatch, "naruto_shippuden")
    assert titulos.buscar_leve("Naruto Shippuden", "anime", "", ["disney", "netflix"])["servico"] == "disney"
    fora = titulos.buscar_leve("Naruto Shippuden", "anime", "", ["prime"])
    assert fora["estado"] == "fora" and "Crunchyroll" in fora["onde"]


def test_pausar_tv_confere_e_nao_despausa(tv, monkeypatch):
    """07/12/2026: "pausa a TV" pausava o PC (controlar_midia); e o Play alterna."""
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    tv.app_ativo, tv.oks_para_tocar = "13", 1          # Prime aberto, sem vídeo tocando ainda
    tv.oks = 1                                         # ... agora tocando
    estados = iter(["play", "pause"])
    monkeypatch.setattr(r.Roku, "tocador", lambda self: {"estado": next(estados)})
    res = f.pausar_tv("pausar")
    assert res.ok and res.mensagem == "Pausei a TV.", res.mensagem
    assert posts(tv) == ["/keypress/Play"]
    tv.pedidos.clear()
    monkeypatch.setattr(r.Roku, "tocador", lambda self: {"estado": "pause"})
    assert f.pausar_tv("pausar").ok and posts(tv) == []      # já pausado: não aperta


def test_pausa_olha_o_pc_e_a_tv(tv, monkeypatch):
    """"Pausa" sem dizer onde: pausa o que está tocando, no PC, na TV ou nos dois."""
    from executor.ferramentas import midia
    monkeypatch.setattr(f.time, "sleep", lambda s: None)
    pc = []
    monkeypatch.setattr(midia, "controlar", lambda acao: pc.append(acao) or
                        midia.Resultado(True, "ok"))
    estados = {"tv": "play"}

    def tocador(self):
        e = estados["tv"]
        if e == "play" and "/keypress/Play" in posts(tv):
            e = "pause"
        return {"estado": e}
    monkeypatch.setattr(r.Roku, "tocador", tocador)

    monkeypatch.setattr(midia, "_estado_pc", lambda: "pausado")        # só a TV tocando
    res = midia.pausar_ou_continuar("pausar")
    assert res.ok and res.mensagem == "Pausei a TV." and pc == [], res.mensagem

    tv.pedidos.clear()
    monkeypatch.setattr(midia, "_estado_pc", lambda: "tocando")        # os dois tocando
    res = midia.pausar_ou_continuar("pausar")
    assert res.ok and res.mensagem == "Pausei a TV e o PC." and pc == ["pausar"], res.mensagem

    estados["tv"] = "pause"                                            # os dois pausados
    monkeypatch.setattr(midia, "_estado_pc", lambda: "pausado")
    res = midia.pausar_ou_continuar("continuar")
    assert not res.ok and "PC ou na TV" in res.mensagem

    pc.clear()
    res = midia.pausar_ou_continuar("pausar", onde="pc")               # ele disse onde
    assert pc == ["pausar"]


def test_tv_em_descanso_tenta_de_novo(tv, monkeypatch):
    """O 1º pedido só acorda a TV; o 2º funciona (antes o usuário tinha que dizer "tenta de novo")."""
    monkeypatch.setattr(r.time, "sleep", lambda s: None)
    vezes = []

    def acao(roku):
        vezes.append(1)
        if len(vezes) == 1:
            raise r.SemTV("dormindo")
        return "ok"
    assert r.com_tv(acao) == "ok" and len(vezes) == 2
