"""Ferramentas da TV Roku para o Haiku (todas LIVRE)."""
import logging
import re
import time

import requests

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import normalizar
from tv import roku as r
from tv import titulos

log = logging.getLogger("atlas.tv")

TEMPO = 15          # a primeira vez pode precisar procurar a TV na rede
# o Chrome do Atlas acha o título: com o navegador frio (gateway desligado por estar parado)
# leva uns 35 s. Com 15 s o executor desistia e a busca seguia sozinha por trás, e o pedido
# repetido brigava com ela ("Unknown ref").
TEMPOS = {"assistir_na_tv": 60}


def _rodar(acao, ok: str) -> Resultado:
    try:
        res = r.com_tv(acao)
    except r.Recusou:
        return Resultado(False, r.RECUSOU)
    except r.SemTV:
        return Resultado(False, r.SEM_TV)
    if isinstance(res, Resultado):
        return res
    return Resultado(True, ok)


def ligar_tv() -> Resultado:
    return _rodar(lambda tv: tv.apertar("PowerOn"), "Liguei a TV.")


def desligar_tv() -> Resultado:
    return _rodar(lambda tv: tv.apertar("PowerOff"), "Desliguei a TV.")


def abrir_app_tv(nome: str) -> Resultado:
    def acao(tv):
        app = tv.achar_app(nome)
        if app is None:
            return Resultado(False, f"Não achei o app {nome} na TV.")
        tv.abrir(app["id"])
        return Resultado(True, f"Abri o {app['nome']} na TV.", dados={"app": app["nome"]})
    return _rodar(acao, "")


def buscar_na_tv(texto: str, app: str = "") -> Resultado:
    def acao(tv):
        provedor = None
        if app:
            achado = tv.achar_app(app)
            provedor = achado["id"] if achado else None
        tv.buscar(texto, provedor)
        onde = " no app" if provedor else ""
        return Resultado(True, f"Busquei {texto} na TV{onde}. Escolhe o resultado com o controle "
                               "ou me pede para apertar os botões.")
    return _rodar(acao, "")


YOUTUBE = "837"


def _esperar_app(tv, ids: set, segundos: float = 9.0):
    """Espera um dos apps abrir na TV; devolve o app aberto ou None."""
    for _ in range(int(segundos)):
        time.sleep(1.0)
        try:
            app = tv.app_ativo()
        except r.SemTV:
            continue
        if app and app.get("id") in ids:
            return app
    return None


# app da Roku e como abrir direto pelo número do título (Netflix testado em 05/12/2026)
APPS_TV = {"netflix": "12", "disney": "291097", "prime": "13"}
ORDEM_STREAMINGS = ["netflix", "disney", "prime"]


def _numero(servico: str, url: str) -> str | None:
    return titulos.numero_do_link(servico, url)


def _tipo_midia(tipo: str) -> str:
    return "series" if normalizar(tipo) in ("serie", "anime", "desenho") else "movie"


TOCANDO = ("play", "buffer", "buffering", "open")


def _app_aberto(tv, app: str) -> bool:
    try:
        ativo = tv.app_ativo()
    except r.SemTV:
        return False
    return bool(ativo and ativo.get("id") == app)


def _esperar_tocar(tv, app: str, segundos: float) -> bool:
    for _ in range(int(segundos)):
        time.sleep(1.0)
        try:
            if _app_aberto(tv, app) and tv.tocador().get("estado") in TOCANDO:
                return True
        except r.SemTV:
            pass
    return False


def _abrir_na_tv(tv, servico: str, numero: str, tipo: str) -> str:
    """Abre o título direto no app da TV. Devolve "tocando", "abriu" (o app abriu mas o vídeo
    não começou) ou "nao" (nem o app abriu).

    Netflix começa sozinha. Prime Video (id amzn1.dv.gti...) e Disney+ abrem na página do
    título, às vezes antes na escolha de perfil: o OK do controle começa o vídeo. Testado na
    TV em 06/12/2026: o Prime começou no 2º OK (o 1º escolheu o perfil)."""
    app = APPS_TV[servico]
    params = {"contentId": numero, "mediaType": _tipo_midia(tipo)}
    tv.abrir(app, params)
    if _esperar_tocar(tv, app, 15 if servico == "netflix" else 6):
        return "tocando"
    if servico == "netflix" and _app_aberto(tv, app):
        # com a TV recém-ligada a Netflix abre na tela inicial e ignora o título (07/12/2026):
        # com o app já aberto, o mesmo pedido vai direto. OK aqui não: na tela inicial ele
        # tocaria outra coisa.
        log.info("Netflix abriu sem o título; mandando de novo.")
        tv.abrir(app, params)
        if _esperar_tocar(tv, app, 15):
            return "tocando"
    if servico != "netflix":
        for _ in range(3):
            if not _app_aberto(tv, app):
                break
            tv.apertar("Select")
            if _esperar_tocar(tv, app, 8):
                return "tocando"
    return "abriu" if _app_aberto(tv, app) else "nao"


def _abrir_codigo(servico: str, numero: str, tipo: str) -> str | Resultado:
    """Abre o título pelo código na TV ("tocando"/"abriu"/"nao"), ou Resultado sem TV."""
    try:
        return r.com_tv(lambda tv: _abrir_na_tv(tv, servico, numero, tipo))
    except r.Recusou:
        return Resultado(False, r.RECUSOU)
    except r.SemTV:
        return Resultado(False, r.SEM_TV)


def _nome_servico(servico: str) -> str:
    return {"netflix": "Netflix", "disney": "Disney+", "prime": "Prime Video"}.get(servico, servico)


def _frase(estado: str, servico: str, numero: str, nome: str) -> Resultado:
    onde = _nome_servico(servico)
    dados = {"servico": servico, "numero": numero, "estado": estado}
    if estado == "tocando":
        return Resultado(True, f"Coloquei {nome} na {onde} da TV.", dados=dados)
    if estado == "abriu" and servico == "disney":
        return Resultado(False, f"Abri {nome} na Disney+, mas não começou: parece que falta "
                                "entrar na sua conta da Disney+ na TV.", dados=dados)
    if estado == "abriu" and servico == "netflix":
        return Resultado(False, f"A Netflix abriu, mas {nome} não começou. Se pedir de novo, "
                                "eu tento outra vez.", dados=dados)
    if estado == "abriu":
        return Resultado(True, f"Abri {nome} na {onde} da TV; se não começar, aperta OK no "
                               "controle.", dados=dados)
    return Resultado(False, f"A TV não abriu a {onde}.", dados=dados)


def _juntar(nomes: list) -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


def assistir_na_tv(titulo: str, tipo: str = "", temporada: int = 0, app: str = "",
                   titulo_original: str = "") -> Resultado:
    """Acha EM QUAL dos streamings do usuário o título está e a TV abre direto nele.
    Ordem: o código guardado de vezes anteriores -> busca leve (JustWatch: diz de uma vez em
    quais streamings do Brasil ele está) -> Chrome do Atlas, só se o JustWatch não conhecer o
    título ou estiver fora do ar. O que abrir fica guardado."""
    titulo = (titulo or "").strip()
    if not titulo:
        return Resultado(False, "Faltou dizer o que assistir.")
    pedido = normalizar(app)
    ordem = [s for s in ORDEM_STREAMINGS if not pedido or s in pedido
             or (s == "prime" and "amazon" in pedido)] or ORDEM_STREAMINGS
    pedidos = [titulo] + ([titulo_original] if titulo_original else [])

    # 1. já achou antes: abre direto
    falhou = None
    guardado = titulos.lembrar(titulo, ordem) or (
        titulos.lembrar(titulo_original, ordem) if titulo_original else None)
    if guardado:
        nome = guardado.get("nome") or titulo
        estado = _abrir_codigo(guardado["servico"], guardado["numero"], tipo or guardado.get("tipo", ""))
        if isinstance(estado, Resultado):
            return estado
        if estado != "nao":
            titulos.guardar(pedidos, guardado["servico"], guardado["numero"],
                            guardado.get("tipo", tipo), nome)
            return _frase(estado, guardado["servico"], guardado["numero"], nome)
        log.info("assistir_na_tv: código guardado de %s não abriu; procurando de novo.", titulo)
        titulos.esquecer(guardado["servico"], guardado["numero"])
        falhou = (guardado["servico"], guardado["numero"])

    # 2. busca leve: em qual streaming está, sem Chrome
    leve = titulos.buscar_leve(titulo, tipo, titulo_original, ordem)
    if leve["estado"] == "duvida":
        a, b = leve["opcoes"]
        return Resultado(False, f"Achei {a} e {b}. Qual dos dois?", dados={"opcoes": leve["opcoes"]})
    if leve["estado"] == "fora":
        if leve.get("meus"):            # o usuário pediu um app e o título está em outro dele
            outros = _juntar([_nome_servico(m) for m in leve["meus"]])
            pedidos_ = _juntar([_nome_servico(o) for o in ordem])
            return Resultado(False, f"{leve['nome']} não está na {pedidos_}; está na {outros}.",
                             dados=leve)
        if leve.get("onde"):
            return Resultado(False, f"{leve['nome']} está só na {_juntar(leve['onde'])}, que você "
                                    "não tem.", dados=leve)
        if leve.get("alugar"):
            return Resultado(False, f"{leve['nome']} não está em nenhum streaming seu; só dá "
                                    "para alugar ou comprar.", dados=leve)
        return Resultado(False, f"{leve['nome']} não está em nenhum streaming no Brasil agora.",
                         dados=leve)
    if leve["estado"] == "achou" and (leve["servico"], leve["numero"]) != falhou:
        estado = _abrir_codigo(leve["servico"], leve["numero"], tipo or leve["tipo"])
        if isinstance(estado, Resultado):
            return estado
        if estado != "nao":
            titulos.guardar(pedidos, leve["servico"], leve["numero"], tipo or leve["tipo"], leve["nome"])
        return _frase(estado, leve["servico"], leve["numero"], leve["nome"])

    # 3. Chrome do Atlas (lento): só quando o JustWatch não conhece o título ou caiu
    from executor.ferramentas import navegador as nav
    for tentativa in (1, 2):
        try:
            return _procurar_e_abrir(nav, titulo, tipo, titulo_original, ordem)
        except Exception as e:
            if tentativa == 1 and "Unknown ref" in str(e):
                log.info("assistir_na_tv: a página mudou no meio; tentando de novo.")
                continue
            log.warning("assistir_na_tv: navegador falhou: %s", e)
            return Resultado(False, "O Chrome do Atlas não respondeu para eu procurar o título.")


def _procurar_e_abrir(nav, titulo, tipo, titulo_original, ordem) -> Resultado:
    sem_login, achado = [], None
    nav.garantir()
    for servico in ordem:
        res = nav._tentar(servico, titulo, titulo_original, tocar=False)
        nome = nav.SERVICOS[servico]["nome"]
        if res["estado"] == "achou":
            achado = (servico, res)
            break
        if res["estado"] == "duvida":
            a, b = res["opcoes"]
            return Resultado(False, f"Na {nome} achei {a} e {b}. Qual dos dois?",
                             dados={"opcoes": res["opcoes"]})
        if res["estado"] == "login":
            sem_login.append(nome)
    try:
        nav.ir("about:blank")          # o site não fica tocando prévia no PC
    except Exception:
        pass
    if not achado:
        if sem_login and len(sem_login) == len(ordem):
            return Resultado(False, f"Entra {' e '.join(sem_login)} no Chrome do Atlas uma vez "
                                    "que eu passo a achar os filmes.", dados={"sem_login": sem_login})
        extra = f" (falta entrar {' e '.join(sem_login)} no Chrome do Atlas)" if sem_login else ""
        return Resultado(False, f"Não achei {titulo} nos seus streamings{extra}.")
    servico, res = achado
    numero = _numero(servico, res["url"])
    nome = nav.SERVICOS[servico]["nome"]

    def acao(tv):
        estado = _abrir_na_tv(tv, servico, numero, tipo) if numero else "nao"
        if estado != "nao":
            titulos.guardar([titulo] + ([titulo_original] if titulo_original else []),
                            servico, numero, tipo, res["titulo"])
            return _frase(estado, servico, numero, res["titulo"])
        tv.abrir(APPS_TV[servico])
        return Resultado(False, f"Achei {res['titulo']} na {nome}, mas a TV não abriu direto; "
                                f"abri a {nome} lá.", dados={"servico": servico, "numero": numero})
    return _rodar(acao, "")


def _video_do_youtube(busca: str) -> str | None:
    resp = requests.get("https://www.youtube.com/results", params={"search_query": busca},
                        headers={"Accept-Language": "pt-BR"}, timeout=8)
    achados = re.findall(r'"videoId":"([\w-]{11})"', resp.text)
    return achados[0] if achados else None


def youtube_na_tv(busca: str) -> Resultado:
    try:
        video = _video_do_youtube(busca)
    except requests.RequestException:
        video = None

    def acao(tv):
        if not video:
            tv.abrir(YOUTUBE)
            return Resultado(False, f"Não achei {busca} no YouTube; abri o YouTube na TV.")
        tv.abrir(YOUTUBE, {"contentId": video, "contentID": video, "mediaType": "movie"})
        if _esperar_app(tv, {YOUTUBE}, 6.0):
            return Resultado(True, f"Coloquei {busca} no YouTube da TV.", dados={"video": video})
        return Resultado(False, "Mandei o vídeo, mas a TV não abriu o YouTube.")
    return _rodar(acao, "")


def pausar_tv(acao: str = "pausar") -> Resultado:
    """Pausa ou continua o que passa na TV, conferindo o estado: o Play do controle alterna,
    então apertar às cegas podia despausar o que já estava pausado."""
    pausar = normalizar(acao or "pausar") not in ("continuar", "despausar", "tocar", "play")

    def fazer(tv):
        estado = (tv.tocador() or {}).get("estado")
        tocando = estado in TOCANDO
        if estado not in TOCANDO and estado != "pause":
            # alguns apps não contam o estado para a TV: aí só dá para apertar o Play
            tv.apertar("Play")
            return Resultado(True, "Apertei o pausar da TV." if pausar else "Apertei o play da TV.")
        if tocando == pausar:
            tv.apertar("Play")
            time.sleep(1.0)
            estado = (tv.tocador() or {}).get("estado")
            if (estado in TOCANDO) == pausar:
                return Resultado(False, "Apertei, mas a TV não " + ("pausou." if pausar
                                                                    else "voltou a tocar."))
        return Resultado(True, "Pausei a TV." if pausar else "Continuei na TV.")
    return _rodar(fazer, "")


def apertar_botao_tv(botao: str, vezes: int = 1) -> Resultado:
    chave = r.BOTOES.get(normalizar(botao).replace(" ", "")) or r.BOTOES.get(normalizar(botao))
    if chave is None:
        valores = {v.lower(): v for v in r.BOTOES.values()}
        chave = valores.get(botao.strip().lower())
    if chave is None:
        return Resultado(False, f"Não conheço o botão {botao}.")
    vezes = max(1, min(int(vezes or 1), 20))

    def acao(tv):
        for _ in range(vezes):
            tv.apertar(chave)
    return _rodar(acao, "Apertei." if vezes == 1 else f"Apertei {vezes} vezes.")


def digitar_na_tv(texto: str) -> Resultado:
    return _rodar(lambda tv: tv.digitar(texto[:100]), "Digitei na TV.")


def volume_tv(acao: str, vezes: int = 3) -> Resultado:
    chave = {"subir": "VolumeUp", "baixar": "VolumeDown", "mudo": "VolumeMute"}[acao]
    vezes = 1 if acao == "mudo" else max(1, min(int(vezes or 3), 30))

    def fazer(tv):
        for _ in range(vezes):
            tv.apertar(chave)
    textos = {"subir": "Aumentei o volume da TV.", "baixar": "Abaixei o volume da TV.",
              "mudo": "Liguei ou desliguei o mudo da TV."}
    return _rodar(fazer, textos[acao])


def o_que_ta_passando() -> Resultado:
    def acao(tv):
        app = tv.app_ativo()
        if app is None or app.get("tipo") == "home" or not app.get("nome") \
                or normalizar(app["nome"]) == "roku":
            return Resultado(True, "A TV está na tela inicial.", dados={"app": None})
        dados = {"app": app["nome"]}
        try:
            dados.update(tv.tocador())
        except r.SemTV:
            pass
        estado = {"play": "tocando", "pause": "pausado", "buffering": "carregando"}.get(
            dados.get("estado"), "")
        frase = f"Está no {app['nome']}" + (f", {estado}" if estado else "") + "."
        return Resultado(True, frase, dados=dados)
    return _rodar(acao, "")


def configurar_tv(ip: str) -> Resultado:
    import ipaddress
    try:
        if not ipaddress.ip_address(ip.strip().split(":")[0]).is_private:
            raise ValueError
    except ValueError:
        return Resultado(False, "Isso não é um IP da rede de casa.")
    tv = r.Roku(ip)
    try:
        info = tv.info()
    except r.Recusou:
        return Resultado(False, r.RECUSOU)
    except r.SemTV:
        return Resultado(False, r.SEM_TV)
    r.guardar_endereco(tv.endereco)
    nome = info.get("friendly-device-name") or info.get("model-name") or "a TV"
    return Resultado(True, f"Pronto, achei {nome} e guardei.", verificado=True)


_SEM = {"type": "object", "properties": {}, "required": []}
_VEZES = {"type": "integer", "minimum": 1, "maximum": 30}


def _f(nome, descricao, funcao, propriedades=None, obrigatorios=()):
    return Ferramenta(
        nome=nome, descricao=descricao,
        parametros={"type": "object", "properties": propriedades or {},
                    "required": list(obrigatorios)},
        nivel=Nivel.LIVRE, funcao=funcao, tempo_maximo=TEMPOS.get(nome, TEMPO), tags=["tv"])


FERRAMENTAS = [
    _f("ligar_tv", "Liga a TV Roku da sala/quarto do usuário.", ligar_tv),
    _f("desligar_tv", "Desliga a TV Roku.", desligar_tv),
    _f("abrir_app_tv", "Abre um app ou uma entrada na TV Roku: Netflix, YouTube, Prime Video, "
                       "Disney, a entrada HDMI do Nintendo Switch ('nintendo', 'videogame'), "
                       "TV ao vivo...", abrir_app_tv,
       {"nome": {"type": "string", "description": "Nome do app, como o usuário falou."}}, ["nome"]),
    _f("assistir_na_tv", "PADRÃO para filme, série, anime ou desenho: abre direto na TV, no "
                         "streaming que tiver (Netflix, Disney ou Prime): a TV abre direto no título certo "
                         "(guarda os que já achou; às vezes leva uns segundos). Não diga que vai demorar. "
                         "Corrija o título que a transcrição errou e use o nome oficial em "
                         "português do Brasil. Só passe 'app' se o usuário disser onde. Se ele pedir de "
                         "novo o mesmo título, é porque não começou: chame de novo, nunca "
                         "responda que já está.",
       assistir_na_tv,
       {"titulo": {"type": "string"},
        "titulo_original": {"type": "string", "description": "Nome original, se souber."},
        "tipo": {"type": "string", "enum": ["filme", "serie", "anime", "desenho", ""]},
        "temporada": {"type": "integer", "minimum": 0},
        "app": {"type": "string", "description": "Netflix, Disney ou Prime (opcional)."}},
       ["titulo"]),
    _f("youtube_na_tv", "PADRÃO para vídeo do YouTube: acha o vídeo e toca na TV.",
       youtube_na_tv, {"busca": {"type": "string", "description": "O que procurar."}},
       ["busca"]),
    _f("buscar_na_tv", "Busca um filme, série ou anime na TV Roku (ex.: 'Homem de Ferro', "
                       "'Naruto'). Se o usuário disser em qual app, passe em 'app'. Abrir um "
                       "episódio exato nem sempre dá.", buscar_na_tv,
       {"texto": {"type": "string"},
        "app": {"type": "string", "description": "App onde procurar (opcional)."}}, ["texto"]),
    _f("apertar_botao_tv", "Aperta um botão do controle da TV Roku. Home, Back (voltar), "
                           "Select (ok), Up, Down, Left, Right, Play (play/pause), Fwd (adiantar), Rev (voltar um pouco), "
                           "Info, Backspace, Search.", apertar_botao_tv,
       {"botao": {"type": "string"}, "vezes": _VEZES}, ["botao"]),
    _f("digitar_na_tv", "Digita um texto no campo aberto na TV Roku (busca, login).",
       digitar_na_tv, {"texto": {"type": "string"}}, ["texto"]),
    _f("volume_tv", "Sobe, abaixa ou deixa no mudo o volume da TV Roku.", volume_tv,
       {"acao": {"type": "string", "enum": ["subir", "baixar", "mudo"]}, "vezes": _VEZES},
       ["acao"]),
    _f("o_que_ta_passando", "Diz qual app está aberto na TV Roku e se está tocando.",
       o_que_ta_passando),
    _f("configurar_tv", "Guarda o IP da TV Roku quando o usuário disser qual é "
                        "(ex.: 10.0.0.20).", configurar_tv,
       {"ip": {"type": "string"}}, ["ip"]),
]
