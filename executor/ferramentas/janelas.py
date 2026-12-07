"""Janelas e apps do PC: ver o que está aberto, focar, minimizar, tela cheia, mover, fechar.

No Wayland, nada de fora do GNOME (xdotool, wmctrl, o Qt do Atlas) enxerga as janelas dos
outros apps. Quem faz isso é a nossa extensão do GNOME (config/gnome-extensao/atlas-ilha@atlas),
que publica no D-Bus da sessão com.atlas.Ilha /com/atlas/Ilha os métodos ListarJanelas,
Focar, Minimizar, Restaurar, TelaCheia, Maximizar, MoverParaMonitor, Fechar, MinimizarTudo
e RestaurarTudo (o id de cada janela é texto). Aqui só conversamos com ela (QtDBus, chamada
bloqueante curta: as ferramentas rodam numa thread do executor).

A janela é escolhida pelo nome falado: nome do app ("o chrome"), apelido em português
("o navegador", "o vídeo") ou palavras do título ("o vídeo do youtube").
"""
import json
import logging
import time
from pathlib import Path
from typing import Optional

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas import apps as _apps
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.janelas")

SERVICO = "com.atlas.Ilha"
OBJETO = "/com/atlas/Ilha"
ENDERECO: Optional[str] = None      # testes: endereço de um barramento privado; None = sessão
ARQUIVO_ANTES: Optional[Path] = None    # onde fica a lista do "vou sair" (None = <DADOS>/janelas_antes.json)
ESPERA_MS = 3000

SEM_EXTENSAO = "Preciso que você saia e entre de novo na sessão para eu enxergar as janelas."
MINIMO = 0.6

# palavras que não ajudam a achar a janela ("o vídeo DO youtube", "a janela DO chrome")
VAZIAS = {"o", "a", "os", "as", "do", "da", "dos", "das", "de", "no", "na", "nos", "nas", "em",
          "um", "uma", "janela", "aba", "app", "aplicativo", "programa", "que", "ta", "esta",
          "aberto", "aberta", "esse", "essa", "este", "esta", "aquele", "aquela", "com", "e"}

# apelidos que valem para janelas (além dos de apps.py): falado -> palavras no app/título
APELIDOS_JANELA = {
    "video": ["youtube", "netflix", "twitch", "prime video", "disney", "vlc", "mpv", "videos", "totem"],
    "filme": ["netflix", "prime video", "disney", "vlc", "mpv", "videos"],
    "serie": ["netflix", "prime video", "disney"],
    "musica": ["spotify", "youtube music", "rhythmbox"],
    "jogo": ["steam", "minecraft", "roblox", "lutris", "heroic"],
    "terminal": ["terminal", "console", "ptyxis", "kgx"],
    "codigo": ["code", "visual studio code", "cursor", "zed"],
    "conversa": ["discord", "whatsapp", "telegram"],
}


class ExtensaoAusente(Exception):
    """A extensão do GNOME não está no ar (ou é a versão antiga, sem as janelas)."""


# ------------------------------------------------------------------ D-Bus
_ERROS_SEM_EXTENSAO = {
    "org.freedesktop.DBus.Error.ServiceUnknown",
    "org.freedesktop.DBus.Error.NameHasNoOwner",
    "org.freedesktop.DBus.Error.UnknownMethod",
    "org.freedesktop.DBus.Error.UnknownObject",
    "org.freedesktop.DBus.Error.UnknownInterface",
}


def _conexao():
    from PySide6.QtDBus import QDBusConnection
    if ENDERECO:
        return QDBusConnection.connectToBus(ENDERECO, f"atlas-janelas-{abs(hash(ENDERECO))}")
    return QDBusConnection.sessionBus()


def chamar(metodo: str, *argumentos):
    """Chama um método da extensão e devolve o primeiro valor da resposta."""
    from PySide6.QtDBus import QDBus, QDBusMessage
    con = _conexao()
    if not con.isConnected():
        raise ExtensaoAusente("sem barramento")
    msg = QDBusMessage.createMethodCall(SERVICO, OBJETO, SERVICO, metodo)
    msg.setArguments(list(argumentos))
    resp = con.call(msg, QDBus.Block, ESPERA_MS)
    if resp.type() == QDBusMessage.ErrorMessage:
        if resp.errorName() in _ERROS_SEM_EXTENSAO:
            raise ExtensaoAusente(resp.errorName())
        raise RuntimeError(f"{metodo}: {resp.errorName()} {resp.errorMessage()}")
    valores = resp.arguments()
    return valores[0] if valores else None


def listar() -> list:
    return json.loads(chamar("ListarJanelas") or "[]")


def monitores() -> list:
    """Monitores ordenados da esquerda para a direita: [{indice, x, ...}]."""
    try:
        estado = json.loads(chamar("Estado") or "{}")
    except (ValueError, TypeError):
        return []
    return sorted(estado.get("monitores", []), key=lambda m: (m.get("x", 0), m.get("y", 0)))


def _lado(indice: int, mons: list) -> str:
    if len(mons) < 2:
        return ""
    posicao = [m["indice"] for m in mons].index(indice) if indice in [m["indice"] for m in mons] else -1
    if posicao == 0:
        return "esquerdo"
    if posicao == len(mons) - 1:
        return "direito"
    return "do meio" if posicao > 0 else ""


# ------------------------------------------------------------------ escolher pelo nome
def _limpar_pedido(pedido: str) -> str:
    p = normalizar(pedido)
    for artigo in ("a janela do ", "a janela da ", "janela do ", "janela da ", "o ", "a ", "os ", "as "):
        if p.startswith(artigo):
            p = p[len(artigo):]
    return p


def _nome_app(j: dict) -> str:
    return j.get("app") or j.get("classe") or j.get("titulo") or "janela"


def _nomes(j: dict) -> set:
    nomes = {normalizar(j.get("app", "")), normalizar(j.get("classe", ""))}
    app_id = (j.get("app_id") or "").removesuffix(".desktop")
    if app_id and not app_id.startswith("window:"):
        nomes.add(normalizar(app_id.split(".")[-1]))
        nomes.add(normalizar(app_id))
    return {n for n in nomes if n}


def _palavras(texto: str) -> list:
    return [p for p in normalizar(texto).split() if p not in VAZIAS]


def _nota_texto(cand: str, j: dict) -> float:
    nota = _apps._parecido(cand, _nomes(j))
    titulo = normalizar(j.get("titulo", ""))
    if titulo and f" {cand} " in f" {titulo} ":
        nota = max(nota, 0.85)
    palavras = _palavras(cand)
    if palavras:
        alvo = (titulo + " " + " ".join(_nomes(j))).split()
        achadas = sum(1 for p in palavras
                      if any(a == p or (len(p) >= 4 and a.startswith(p)) for a in alvo))
        if achadas:
            nota = max(nota, 0.55 + 0.35 * achadas / len(palavras))
    return nota


def nota_janela(pedido: str, j: dict) -> float:
    p = _limpar_pedido(pedido)
    if not p:
        return 0.0
    candidatos = [p]
    for apelidos in (APELIDOS_JANELA, _apps.APELIDOS):
        for chave in (p, *[x for x in _palavras(p)]):
            candidatos += apelidos.get(chave, [])
    melhor = 0.0
    for i, cand in enumerate(dict.fromkeys(candidatos)):
        melhor = max(melhor, _nota_texto(cand, j) - (0.03 if i else 0.0))
    return melhor


def escolher(pedido: str, janelas: list, preferir=None) -> Optional[dict]:
    """A janela que mais parece com o pedido (None se nenhuma passa do mínimo).
    preferir(j) -> bool desempata a favor de quem já está no estado certo
    (ex.: restaurar prefere a minimizada). A lista vem da mais recente para a mais antiga."""
    notas = [(nota_janela(pedido, j), -i, j) for i, j in enumerate(janelas)]
    notas = [n for n in notas if n[0] >= MINIMO]
    if not notas:
        return None
    topo = max(n[0] for n in notas)
    perto = [n for n in notas if n[0] >= topo - 0.05]
    if preferir is not None and any(preferir(n[2]) for n in perto):
        perto = [n for n in perto if preferir(n[2])]
    return max(perto, key=lambda n: (n[0], n[1]))[2]


def _alvo(nome: Optional[str], preferir=None):
    """(janela, None) ou (None, Resultado de erro). Sem nome = a janela em foco."""
    janelas = listar()
    if not janelas:
        return None, Resultado(False, "Não tem nenhuma janela aberta.")
    if not nome or not normalizar(nome) or normalizar(nome) in ("essa", "esta", "essa janela", "esta janela"):
        foco = next((j for j in janelas if j.get("em_foco")), None)
        if foco is None:
            foco = next((j for j in janelas if not j.get("minimizada")), None)
        if foco is None:
            return None, Resultado(False, "Não tem nenhuma janela na frente agora.")
        return foco, None
    j = escolher(nome, janelas, preferir)
    if j is None:
        return None, Resultado(False, f"Não achei nenhuma janela de {nome} aberta.")
    return j, None


def _sem_extensao(funcao):
    """Transforma a falta da extensão numa resposta curta."""
    def embrulho(**kwargs):
        try:
            return funcao(**kwargs)
        except ExtensaoAusente:
            return Resultado(False, SEM_EXTENSAO)
    embrulho.__name__ = funcao.__name__
    embrulho.__doc__ = funcao.__doc__
    return embrulho


def _dados(j: dict) -> dict:
    return {"id": j["id"], "app": _nome_app(j), "titulo": j.get("titulo", "")}


# ------------------------------------------------------------------ ver
def _rotulo(j: dict, repetidos: set) -> str:
    nome = _nome_app(j)
    titulo = (j.get("titulo") or "").strip()
    # mostra o título quando ajuda: navegador com vídeo, duas janelas do mesmo app...
    if titulo and normalizar(titulo) != normalizar(nome) and (
            nome in repetidos or len(titulo) <= 60):
        curto = titulo
        for sep in (" — ", " - "):
            if curto.endswith(sep + nome):
                curto = curto[: -len(sep + nome)]
        if len(curto) > 45:
            curto = curto[:42].rstrip() + "..."
        if normalizar(curto) != normalizar(nome):
            return f"{nome} ({curto})"
    return nome


def _resumo(janelas: list, mons: list) -> str:
    if not janelas:
        return "Não tem nenhuma janela aberta."
    contagem = {}
    for j in janelas:
        contagem[_nome_app(j)] = contagem.get(_nome_app(j), 0) + 1
    repetidos = {n for n, c in contagem.items() if c > 1}
    visiveis = [j for j in janelas if not j.get("minimizada")]
    minimizadas = [j for j in janelas if j.get("minimizada")]
    total = len(janelas)
    partes = [f"{total} janela{'s' if total > 1 else ''} aberta{'s' if total > 1 else ''}."]

    def frase(j):
        f = _rotulo(j, repetidos)
        if j.get("tela_cheia"):
            f += " em tela cheia"
        elif j.get("maximizada"):
            f += " maximizada"
        if j.get("em_foco"):
            f += ", em foco"
        return f

    if len(mons) >= 2:
        for m in mons:
            aqui = [frase(j) for j in visiveis if j.get("monitor") == m["indice"]]
            if aqui:
                partes.append(f"No monitor {_lado(m['indice'], mons)}: {'; '.join(aqui)}.")
        sobra = [frase(j) for j in visiveis if j.get("monitor") not in [m["indice"] for m in mons]]
        if sobra:
            partes.append(f"Na tela: {'; '.join(sobra)}.")
    elif visiveis:
        partes.append(f"Na tela: {'; '.join(frase(j) for j in visiveis)}.")
    if minimizadas:
        partes.append(f"Minimizadas: {'; '.join(_rotulo(j, repetidos) for j in minimizadas)}.")
    return " ".join(partes)


@_sem_extensao
def listar_janelas() -> Resultado:
    janelas = listar()
    mons = monitores()
    for j in janelas:
        j["lado"] = _lado(j.get("monitor", -1), mons)
    return Resultado(True, _resumo(janelas, mons), dados=janelas, verificado=True)


# ------------------------------------------------------------------ mexer
def _feito(ok, j, frase: str, **extra) -> Resultado:
    if not ok:
        return Resultado(False, f"Não consegui mexer no {_nome_app(j)}.")
    return Resultado(True, frase, dados=_dados(j), **extra)


@_sem_extensao
def focar_janela(nome: str) -> Resultado:
    j, erro = _alvo(nome)
    if erro:
        return erro
    return _feito(chamar("Focar", j["id"]), j, f"Trouxe o {_nome_app(j)} para a frente.")


@_sem_extensao
def minimizar_janela(nome: str = "") -> Resultado:
    j, erro = _alvo(nome, preferir=lambda x: not x.get("minimizada"))
    if erro:
        return erro
    if j.get("minimizada"):
        return Resultado(True, f"O {_nome_app(j)} já estava minimizado.", dados=_dados(j))
    return _feito(chamar("Minimizar", j["id"]), j, f"Minimizei o {_nome_app(j)}.",
                  desfazer=lambda: _sem_extensao(_restaurar_id)(id_=j["id"]))


def _restaurar_id(id_: str) -> Resultado:
    ok = chamar("Restaurar", id_)
    return Resultado(bool(ok), "Voltei a janela." if ok else "Essa janela não existe mais.")


@_sem_extensao
def restaurar_janela(nome: str) -> Resultado:
    j, erro = _alvo(nome, preferir=lambda x: x.get("minimizada"))
    if erro:
        return erro
    return _feito(chamar("Restaurar", j["id"]), j, f"Voltei o {_nome_app(j)} para a tela.")


@_sem_extensao
def tela_cheia(nome: str = "", liga: Optional[bool] = None) -> Resultado:
    j, erro = _alvo(nome)
    if erro:
        return erro
    if liga is None:
        liga = not j.get("tela_cheia")
    if bool(j.get("tela_cheia")) == liga and not j.get("minimizada"):
        estado = "já está em tela cheia" if liga else "já não estava em tela cheia"
        return Resultado(True, f"O {_nome_app(j)} {estado}.", dados=_dados(j))
    ok = chamar("TelaCheia", j["id"], bool(liga))
    frase = f"Deixei o {_nome_app(j)} em tela cheia." if liga else f"Tirei o {_nome_app(j)} da tela cheia."
    return _feito(ok, j, frase,
                  desfazer=lambda: _sem_extensao(_tela_cheia_id)(id_=j["id"], liga=not liga))


def _tela_cheia_id(id_: str, liga: bool) -> Resultado:
    ok = chamar("TelaCheia", id_, bool(liga))
    return Resultado(bool(ok), "Desfeito." if ok else "Essa janela não existe mais.")


@_sem_extensao
def maximizar_janela(nome: str = "", liga: Optional[bool] = None) -> Resultado:
    j, erro = _alvo(nome)
    if erro:
        return erro
    if liga is None:
        liga = not j.get("maximizada")
    ok = chamar("Maximizar", j["id"], bool(liga))
    frase = f"Maximizei o {_nome_app(j)}." if liga else f"Diminuí o {_nome_app(j)}."
    return _feito(ok, j, frase)


@_sem_extensao
def mover_janela_monitor(lado: str, nome: str = "") -> Resultado:
    j, erro = _alvo(nome)
    if erro:
        return erro
    mons = monitores()
    if len(mons) < 2:
        return Resultado(False, "Só tem um monitor ligado.")
    indices = [m["indice"] for m in mons]
    if lado == "esquerdo":
        destino = indices[0]
    elif lado == "direito":
        destino = indices[-1]
    else:       # "outro": o vizinho (com dois monitores, o que não é o atual)
        atual = j.get("monitor", indices[0])
        destino = indices[(indices.index(atual) + 1) % len(indices)] if atual in indices else indices[0]
    if j.get("monitor") == destino:
        return Resultado(True, f"O {_nome_app(j)} já está no monitor {_lado(destino, mons)}.",
                         dados=_dados(j))
    origem = j.get("monitor")
    ok = chamar("MoverParaMonitor", j["id"], int(destino))
    desfazer = None
    if isinstance(origem, int) and origem >= 0:
        desfazer = lambda: _sem_extensao(_mover_id)(id_=j["id"], monitor=origem)   # noqa: E731
    return _feito(ok, j, f"Passei o {_nome_app(j)} para o monitor {_lado(destino, mons)}.",
                  desfazer=desfazer)


def _mover_id(id_: str, monitor: int) -> Resultado:
    ok = chamar("MoverParaMonitor", id_, int(monitor))
    return Resultado(bool(ok), "Voltei a janela." if ok else "Essa janela não existe mais.")


@_sem_extensao
def fechar_janela(nome: str = "") -> Resultado:
    j, erro = _alvo(nome)
    if erro:
        return erro
    ok = chamar("Fechar", j["id"])
    app = j.get("app")
    desfazer = (lambda: _apps.abrir_app(app)) if app else None
    return _feito(ok, j, f"Pedi para o {_nome_app(j)} fechar. Se ele perguntar se quer salvar, "
                         f"é só responder na tela.", desfazer=desfazer)


def _verificar_fechada(resultado: Resultado, **_) -> bool:
    id_ = (resultado.dados or {}).get("id")
    for _ in range(6):
        try:
            if all(j["id"] != id_ for j in listar()):
                return True
        except Exception:      # noqa: BLE001
            return False
        time.sleep(0.25)
    return False        # o app pode estar perguntando "salvar?" — não é erro


# ------------------------------------------------------------------ tudo de uma vez
def _arquivo_antes() -> Path:
    if ARQUIVO_ANTES is not None:
        return Path(ARQUIVO_ANTES)
    from config import ajustes
    return Path(ajustes.DADOS) / "janelas_antes.json"


def guardar_e_minimizar(poupar=None) -> list:
    """Guarda quais janelas estavam na tela e minimiza todas (menos as que poupar(j) for
    verdade). Devolve as que minimizou. Levanta ExtensaoAusente se a extensão não estiver no ar."""
    janelas = listar()
    if poupar is None:
        ids = json.loads(chamar("MinimizarTudo") or "[]")
    else:
        ids = [j["id"] for j in janelas
               if not j.get("minimizada") and not poupar(j) and chamar("Minimizar", j["id"])]
    guardadas = [_dados(j) for j in janelas if j["id"] in ids]
    if guardadas:      # se já estava tudo minimizado, mantém a lista anterior
        arq = _arquivo_antes()
        try:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps({"quando": time.time(), "janelas": guardadas},
                                      ensure_ascii=False))
        except OSError:
            log.exception("Não consegui guardar a lista de janelas")
    return guardadas


@_sem_extensao
def minimizar_tudo() -> Resultado:
    guardadas = guardar_e_minimizar()
    if not guardadas:
        return Resultado(True, "Já estava tudo minimizado.", verificado=True)
    n = len(guardadas)
    return Resultado(True, f"Minimizei {n} janela{'s' if n > 1 else ''}. A área de trabalho está limpa.",
                     dados=guardadas, desfazer=lambda: restaurar_janelas_de_antes())


@_sem_extensao
def restaurar_janelas_de_antes() -> Resultado:
    try:
        guardado = json.loads(_arquivo_antes().read_text())
    except (OSError, ValueError):
        return Resultado(False, "Não tenho guardado nenhuma lista de janelas.")
    ids = [j["id"] for j in guardado.get("janelas", [])]
    if not ids:
        return Resultado(False, "Não tenho guardado nenhuma lista de janelas.")
    n = int(chamar("RestaurarTudo", ids) or 0)
    if n == 0:
        return Resultado(False, "As janelas de antes já foram fechadas.")
    nomes = list(dict.fromkeys(j["app"] for j in guardado["janelas"]))
    return Resultado(True, f"Voltei {n} janela{'s' if n > 1 else ''}: {', '.join(nomes[:5])}.",
                     dados=guardado["janelas"])


# ------------------------------------------------------------------ apps instalados
GRUPOS = [   # (nome falado, categorias do .desktop)
    ("jogos", {"Game"}),
    ("internet", {"Network", "WebBrowser", "Email", "Chat", "InstantMessaging"}),
    ("música e vídeo", {"AudioVideo", "Audio", "Video", "Music", "Player"}),
    ("imagem e desenho", {"Graphics", "Photography", "2DGraphics", "3DGraphics"}),
    ("escritório", {"Office", "WordProcessor", "Spreadsheet", "Presentation"}),
    ("programação", {"Development", "IDE", "TextEditor"}),
    ("sistema", {"System", "Settings", "Utility", "Accessories", "Monitor", "FileManager"}),
]
POR_GRUPO = 6


def _grupo(app: dict) -> str:
    cats = set(_apps._ler_desktop(Path(app["arquivo"])).get("Categories", "").split(";"))
    for nome, chaves in GRUPOS:
        if cats & chaves:
            return nome
    return "outros"


def listar_apps_instalados(tipo: str = "") -> Resultado:
    instalados = _apps.listar_apps()
    if not instalados:
        return Resultado(False, "Não achei nenhum app instalado.")
    grupos = {}
    for app in sorted(instalados, key=lambda a: normalizar(a["nome"])):
        grupos.setdefault(_grupo(app), []).append(app["nome"])
    if tipo:
        alvo = normalizar(tipo)
        nome = next((g for g in grupos if alvo and (alvo in normalizar(g) or normalizar(g) in alvo)), None)
        if nome is None:
            return Resultado(False, f"Não tenho apps do tipo {tipo}.")
        nomes = grupos[nome]
        return Resultado(True, f"{nome.capitalize()} ({len(nomes)}): {', '.join(nomes)}.",
                         dados={nome: nomes}, verificado=True)
    ordem = [g for g, _ in GRUPOS] + ["outros"]
    partes = [f"Tem {len(instalados)} apps instalados."]
    for g in ordem:
        nomes = grupos.get(g)
        if not nomes:
            continue
        resto = len(nomes) - POR_GRUPO
        lista = ", ".join(nomes[:POR_GRUPO]) + (f" e mais {resto}" if resto > 0 else "")
        partes.append(f"{g.capitalize()}: {lista}.")
    return Resultado(True, " ".join(partes), dados=grupos, verificado=True)


# ------------------------------------------------------------------ ferramentas
NOME_JANELA = {"type": "string",
               "description": "app ou parte do título como foi falado (ex.: 'chrome', 'o vídeo do "
                              "youtube'). Vazio = a janela em foco."}
LIGA = {"type": "boolean", "description": "true liga, false desliga; sem ele, alterna"}
SEM_PARAMETROS = {"type": "object", "properties": {}, "required": []}

FERRAMENTAS = [
    Ferramenta(
        nome="listar_janelas",
        descricao="Diz quais janelas estão abertas no PC: em qual monitor, em tela cheia, "
                  "maximizadas, minimizadas e qual está em foco.",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=listar_janelas,
        tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="focar_janela",
        descricao="Traz uma janela aberta para a frente (e tira do minimizado). Ex.: 'vai pro Discord'.",
        parametros={"type": "object", "properties": {"nome": NOME_JANELA}, "required": ["nome"]},
        nivel=Nivel.LIVRE, funcao=focar_janela, tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="minimizar_janela",
        descricao="Minimiza uma janela (sem nome: a que está em foco).",
        parametros={"type": "object", "properties": {"nome": NOME_JANELA}, "required": []},
        nivel=Nivel.LIVRE, funcao=minimizar_janela, tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="restaurar_janela",
        descricao="Volta para a tela uma janela minimizada.",
        parametros={"type": "object", "properties": {"nome": NOME_JANELA}, "required": ["nome"]},
        nivel=Nivel.LIVRE, funcao=restaurar_janela, tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="tela_cheia",
        descricao="Põe ou tira uma janela da tela cheia (sem nome: a que está em foco).",
        parametros={"type": "object", "properties": {"nome": NOME_JANELA, "liga": LIGA},
                    "required": []},
        nivel=Nivel.LIVRE, funcao=tela_cheia, tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="maximizar_janela",
        descricao="Maximiza ou desmaximiza uma janela (sem nome: a que está em foco).",
        parametros={"type": "object", "properties": {"nome": NOME_JANELA, "liga": LIGA},
                    "required": []},
        nivel=Nivel.LIVRE, funcao=maximizar_janela, tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="mover_janela_monitor",
        descricao="Passa uma janela para o monitor da esquerda, da direita ou para o outro "
                  "(sem nome: a que está em foco).",
        parametros={"type": "object", "properties": {
            "lado": {"type": "string", "enum": ["esquerdo", "direito", "outro"]},
            "nome": NOME_JANELA}, "required": ["lado"]},
        nivel=Nivel.LIVRE, funcao=mover_janela_monitor, tempo_maximo=5, tags=["janelas"]),
    Ferramenta(
        nome="minimizar_tudo",
        descricao="Minimiza todas as janelas e deixa a área de trabalho limpa (guarda quais "
                  "eram para voltar depois).",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=minimizar_tudo,
        tempo_maximo=6, tags=["janelas"]),
    Ferramenta(
        nome="restaurar_janelas_de_antes",
        descricao="Volta as janelas que estavam abertas antes do 'vou sair' ou do 'minimiza tudo'.",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=restaurar_janelas_de_antes,
        tempo_maximo=6, tags=["janelas"]),
    Ferramenta(
        nome="fechar_janela",
        descricao="Fecha uma janela, como clicar no X (sem nome: a que está em foco). O app pode "
                  "perguntar se quer salvar.",
        parametros={"type": "object", "properties": {"nome": NOME_JANELA}, "required": []},
        nivel=Nivel.AVISA, funcao=fechar_janela, verificar=_verificar_fechada,
        tempo_maximo=8, tags=["janelas"]),
    Ferramenta(
        nome="listar_apps_instalados",
        descricao="Diz quais apps estão instalados no PC, por tipo (jogos, internet, música e "
                  "vídeo, imagem e desenho, escritório, programação, sistema, outros).",
        parametros={"type": "object", "properties": {
            "tipo": {"type": "string", "description": "só um tipo (ex.: 'jogos'); vazio = resumo"}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=listar_apps_instalados, tempo_maximo=6, tags=["apps"]),
]
