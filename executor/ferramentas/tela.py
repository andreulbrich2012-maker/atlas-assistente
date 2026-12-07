"""Olhos e mãos do Atlas na tela, pela acessibilidade (AT-SPI) — sem print e sem mexer no mouse.

- ler_janela: lista curta (pouco token) dos botões, links, campos e textos com nome da janela
  em foco ou do app pedido, cada um com um id curto (e1, e2...).
- clicar_na_tela: acha o elemento pelo nome (ou id) e aciona a action da acessibilidade
  (click/press/activate). Antes, o cursor do Atlas (desenhado pela extensão do GNOME) voa até
  lá: CursorIr(x, y, clicar) -> duração em ms. O mouse do usuário nunca se mexe.
- digitar_na_tela: escreve num campo pela interface EditableText.

Quem fala com o AT-SPI é _atspi_ajudante.py, rodado com o python3 do sistema (o .venv não tem
gi). Campo de senha nunca é lido nem digitado.

Posição na tela: no Wayland o AT-SPI só dá coordenadas relativas à JANELA (CoordType.WINDOW).
A posição da janela vem da extensão (ListarJanelas). NÃO VERIFICADO: hoje a extensão ainda
não devolve x/y das janelas; aceitamos "x"/"y" soltos ou dentro de "retangulo"/"quadro"/
"frame"/"posicao" (o get_frame_rect do Mutter, sem a sombra do CSD). Sem isso, tenta as
coordenadas de TELA do AT-SPI (valem em app via XWayland, como o Electron do Claude); se nem
isso, o clique acontece igual, só sem a animação do cursor. Escala de tela (HiDPI) não foi testada.

Apps Electron/Chrome (o app do Claude, Discord...) só mostram a árvore quando abertos com a
acessibilidade deles ligada (--force-renderer-accessibility). Não ligamos nada do sistema aqui
(ScreenReaderEnabled abre o Orca falando): árvore vazia vira uma mensagem clara.
"""
import json
import logging
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas import _atspi_ajudante as _aj
from executor.ferramentas import janelas as _janelas
from executor.ferramentas._comum import normalizar
from plataforma import tela as plat_tela

log = logging.getLogger("atlas.tela")

AJUDANTE = Path(__file__).resolve().parent / "_atspi_ajudante.py"
TEMPO_AJUDANTE = 8.0
LIMITE = 120
ESPERA_CURSOR_MAX = 3.0      # segundos no máximo esperando a animação do cursor
VALIDADE_IDS = 180.0
MOSTRAR = 70                 # letras de cada nome na lista curta         # um "e12" da última leitura vale por 3 minutos

SEM_ARVORE_CLAUDE = ("O app do Claude não mostra os botões; abra o app do Claude de novo pelo "
                     "ícone para ativar.")
SEM_ARVORE_CHROMIUM = ("O {app} não mostra os botões para mim; ele precisa ser aberto com a "
                       "acessibilidade dele ligada.")
SEM_ATSPI = "Não consegui conversar com a acessibilidade do sistema."

NOMES_PAPEL = {
    "push button": "botão", "button": "botão", "toggle button": "botão-liga", "check box": "caixa",
    "radio button": "opção", "menu item": "menu", "check menu item": "menu", "radio menu item": "menu",
    "menu": "menu", "link": "link", "page tab": "aba", "combo box": "lista", "list item": "item",
    "tree item": "item", "table cell": "célula", "entry": "campo", "text": "campo",
    "search box": "busca", "spin button": "número", "slider": "barra", "switch": "chave",
    "label": "texto", "heading": "título", "static": "texto", "paragraph": "texto",
    "terminal": "terminal", "image": "imagem", "icon": "ícone", "tool bar button": "botão",
}

# botões que fazem coisa sem volta: o Atlas não clica sozinho, pede para o usuário
ARRISCADOS = {"excluir", "apagar", "deletar", "delete", "remover", "remove", "enviar", "send",
              "comprar", "buy", "pagar", "pay", "desinstalar", "uninstall", "formatar",
              "esvaziar", "publicar", "postar", "transferir", "confirmar compra", "finalizar compra"}

_ultima = {"quando": 0.0, "janela": None, "itens": {}}


class ErroTela(Exception):
    """Não deu para ler/agir; a mensagem já é a frase para o usuário."""


# ------------------------------------------------------------------ conversa com o ajudante
def ajudante(pedido: dict, tempo: float = TEMPO_AJUDANTE) -> dict:
    """Roda o ajudante da acessibilidade (AT-SPI no Linux, UI Automation no Windows) e
    devolve a resposta JSON."""
    argv, pasta = plat_tela.comando_ajudante()
    try:
        proc = subprocess.run(argv, input=json.dumps(pedido, ensure_ascii=False),
                              capture_output=True, text=True, encoding="utf-8", timeout=tempo,
                              cwd=pasta)
    except FileNotFoundError:
        return {"ok": False, "erro": "sem_atspi", "mensagem": "sem o python do ajudante"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "erro": "demorou", "mensagem": "a acessibilidade demorou demais"}
    linhas = [l for l in proc.stdout.splitlines() if l.strip()]
    try:
        return json.loads(linhas[-1])
    except (IndexError, ValueError):
        log.warning("Ajudante AT-SPI respondeu estranho: %r %r", proc.stdout[-300:], proc.stderr[-300:])
        return {"ok": False, "erro": "resposta", "mensagem": "resposta estranha"}


# ------------------------------------------------------------------ janela e posição
def _janelas_extensao() -> list:
    try:
        return _janelas.listar()
    except Exception:      # noqa: BLE001 — sem extensão: o AT-SPI escolhe sozinho
        return []


def _janela_extensao(app: Optional[str], lista: list) -> Optional[dict]:
    if not lista:
        return None
    if app and normalizar(app):
        return _janelas.escolher(app, lista)
    return next((j for j in lista if j.get("em_foco")), None)


def posicao_janela(j: Optional[dict]) -> Optional[tuple]:
    """(x, y) do canto da janela na tela, se a extensão contou. Senão None."""
    if not j:
        return None
    for chave in ("retangulo", "quadro", "frame", "posicao", "rect"):
        r = j.get(chave)
        if isinstance(r, dict) and isinstance(r.get("x"), (int, float)) and isinstance(r.get("y"), (int, float)):
            return int(r["x"]), int(r["y"])
    if isinstance(j.get("x"), (int, float)) and isinstance(j.get("y"), (int, float)):
        return int(j["x"]), int(j["y"])
    return None


def centro_na_tela(item: dict, pos_janela: Optional[tuple]) -> Optional[tuple]:
    if pos_janela is None or not item.get("w") or not item.get("h"):
        return None
    return (pos_janela[0] + int(item["x"]) + int(item["w"]) // 2,
            pos_janela[1] + int(item["y"]) + int(item["h"]) // 2)


def eh_chromium(janela_atspi: dict) -> bool:
    return normalizar(janela_atspi.get("toolkit", "")) in ("chromium", "chrome", "electron") or \
        normalizar(janela_atspi.get("app", "")) in ("claude desktop", "discord", "google chrome",
                                                     "chromium", "slack", "code")


def mensagem_vazia(janela_atspi: dict) -> str:
    app = janela_atspi.get("app") or "app"
    if normalizar(app) == "claude desktop":
        return SEM_ARVORE_CLAUDE
    if eh_chromium(janela_atspi):
        return SEM_ARVORE_CHROMIUM.format(app=app)
    return f"Não achei nada com nome na janela do {app}."


# ------------------------------------------------------------------ ler
def ler(app: Optional[str] = None, limite: int = LIMITE) -> dict:
    """Lê a janela. Devolve {"janela", "itens", "pos", "cortado"} ou levanta ErroTela."""
    lista = _janelas_extensao()
    j_ext = _janela_extensao(app, lista)
    pedido = {"cmd": "ler", "app": app, "limite": limite,
              "titulo": (j_ext or {}).get("titulo"), "app_ext": (j_ext or {}).get("app")}
    resp = ajudante(pedido)
    if not resp.get("ok"):
        if resp.get("erro") == "sem_atspi":
            raise ErroTela(SEM_ATSPI)
        if resp.get("erro") == "sem_janela":
            raise ErroTela(f"Não achei a janela {'do ' + app if app else 'da frente'} na acessibilidade.")
        raise ErroTela("Não consegui ler a janela.")
    jan = resp["janela"]
    itens = resp.get("itens") or []
    for i, it in enumerate(itens, 1):
        it["id"] = f"e{i}"
    if not itens:
        raise ErroTela(mensagem_vazia(jan))
    leitura = {"janela": jan, "itens": itens, "pos": posicao_janela(j_ext),
               "cortado": bool(resp.get("cortado"))}
    _ultima.update(quando=time.time(), janela=jan, itens={it["id"]: it for it in itens})
    return leitura


def texto_curto(leitura: dict) -> str:
    """'Janela X (app). 3 itens:\\ne1 botão Fechar\\ne2 campo Busca' — curto para o Haiku."""
    jan = leitura["janela"]
    titulo = jan.get("titulo") or jan.get("app") or "janela"
    linhas = [f"Janela {titulo} ({jan.get('app')}). {len(leitura['itens'])} itens"
              f"{' (cortei o resto)' if leitura.get('cortado') else ''}:"]
    for it in leitura["itens"]:
        papel = NOMES_PAPEL.get(it["p"], it["p"])
        marca = ("*" if it.get("f") else "") + (" (ligado)" if it.get("k") else "")
        nome = it["n"] if len(it["n"]) <= MOSTRAR else it["n"][:MOSTRAR - 3].rstrip() + "..."
        linhas.append(f"{it['id']} {papel} {nome}{marca}")
    return "\n".join(linhas)


def ler_janela(app: str = "") -> Resultado:
    try:
        leitura = ler(app or None)
    except ErroTela as e:
        return Resultado(False, str(e))
    return Resultado(True, texto_curto(leitura), dados={"janela": leitura["janela"],
                     "itens": len(leitura["itens"])}, verificado=True)


# ------------------------------------------------------------------ achar pelo nome
def achar(nome: str, itens: list, so=None) -> Optional[dict]:
    """Exato (sem acento/maiúscula), depois começa com, depois contém, depois todas as palavras.
    so(item) -> bool filtra (ex.: só clicáveis). Na dúvida fica o primeiro da tela."""
    alvo = normalizar(nome)
    if not alvo:
        return None
    candidatos = [it for it in itens if so is None or so(it)]
    normal = [(normalizar(it["n"]), it) for it in candidatos]
    for teste in (lambda n: n == alvo,
                  lambda n: n.startswith(alvo + " "),
                  lambda n: f" {alvo} " in f" {n} ",
                  lambda n: alvo in n):
        achados = [it for n, it in normal if n and teste(n)]
        if achados:
            return min(achados, key=lambda it: len(it["n"]))
    palavras = alvo.split()
    if len(palavras) > 1:
        achados = [it for n, it in normal if all(p in n.split() for p in palavras)]
        if achados:
            return min(achados, key=lambda it: len(it["n"]))
    return None


def _do_id(nome: str, leitura: dict) -> Optional[dict]:
    """'e12' da leitura anterior -> o mesmo elemento (pelo caminho e nome) na leitura nova."""
    if not re.fullmatch(r"e\d+", (nome or "").strip().lower()):
        return None
    if time.time() - _ultima["quando"] > VALIDADE_IDS:
        return None
    antigo = _ultima["itens"].get(nome.strip().lower())
    if not antigo:
        return None
    return next((it for it in leitura["itens"] if it["c"] == antigo["c"] and it["n"] == antigo["n"]),
                None)


def arriscado(nome: str) -> bool:
    n = f" {normalizar(nome)} "
    return any(f" {normalizar(p)} " in n for p in ARRISCADOS)


# ------------------------------------------------------------------ cursor do Atlas
def animar_cursor(x: int, y: int, clicar: bool = True) -> float:
    """Pede para a extensão voar com o cursor do Atlas até (x, y). Devolve os segundos da
    animação (0 se a extensão não tem o CursorIr: aí o clique acontece sem animação)."""
    try:
        ms = _janelas.chamar("CursorIr", int(x), int(y), bool(clicar))
    except Exception as e:      # noqa: BLE001 — sem extensão ou versão sem o método
        log.info("Sem cursor do Atlas (%s); clico sem animação", e)
        return 0.0
    try:
        return max(0.0, min(float(ms or 0) / 1000.0, ESPERA_CURSOR_MAX))
    except (TypeError, ValueError):
        return 0.0


def ponto_pela_tela(item: dict, leitura: dict) -> Optional[tuple]:
    """Sem a posição da janela pela extensão: pergunta ao AT-SPI as coordenadas de TELA.
    Só confia quando elas diferem das da janela (no Wayland nativo o GTK4 devolve 0,0 ou o
    mesmo que WINDOW; em app via XWayland, como o Electron, vêm as de verdade)."""
    resp = ajudante({"cmd": "posicao", "alvo": leitura["janela"], "c": item["c"], "n": item["n"]},
                    tempo=4.0)
    if not resp.get("ok") or not resp.get("w") or not resp.get("h"):
        return None
    if (resp["x"], resp["y"]) == (0, 0) and (item["x"], item["y"]) != (0, 0):
        return None
    if (resp["x"], resp["y"]) == (item["x"], item["y"]) and leitura["janela"].get("toolkit", "").lower() == "gtk":
        return None
    return resp["x"] + resp["w"] // 2, resp["y"] + resp["h"] // 2


def _voar_ate(item: dict, leitura: dict, clicar: bool = True):
    ponto = centro_na_tela(item, leitura.get("pos"))
    if ponto is None:
        ponto = ponto_pela_tela(item, leitura)
    if ponto is None:
        return
    espera = animar_cursor(ponto[0], ponto[1], clicar)
    if espera:
        time.sleep(espera)


# ------------------------------------------------------------------ clicar
def clicar(nome: str, app: Optional[str] = None, permitir_arriscado: bool = False,
           leitura: Optional[dict] = None) -> dict:
    """Clica e devolve {"ok", "mensagem", "elemento"}. Usado pela ferramenta e por outros
    módulos (claude_sessoes). Não levanta erro."""
    try:
        leitura = leitura or ler(app)
    except ErroTela as e:
        return {"ok": False, "mensagem": str(e), "motivo": "leitura"}
    item = _do_id(nome, leitura) or achar(nome, leitura["itens"], so=lambda it: it["a"]) \
        or achar(nome, leitura["itens"], so=lambda it: it["p"] not in ("label", "static", "heading", "paragraph"))
    if item is None:
        return {"ok": False, "mensagem": f"Não achei '{nome}' na janela do {leitura['janela'].get('app')}.",
                "motivo": "nao_achei"}
    if not permitir_arriscado and arriscado(item["n"]):
        return {"ok": False, "motivo": "arriscado",
                "mensagem": f"O botão '{item['n']}' faz uma coisa sem volta; prefiro que você clique."}
    _voar_ate(item, leitura, clicar=True)
    resp = ajudante({"cmd": "acionar", "alvo": leitura["janela"], "c": item["c"], "n": item["n"]})
    if not resp.get("ok"):
        return {"ok": False, "mensagem": resp.get("mensagem") or "Não consegui clicar.",
                "motivo": resp.get("erro"), "elemento": item}
    return {"ok": True, "mensagem": f"Cliquei em {item['n']}.", "elemento": item}


def clicar_na_tela(nome: str, app: str = "") -> Resultado:
    r = clicar(nome, app or None)
    return Resultado(r["ok"], r["mensagem"],
                     dados={"elemento": (r.get("elemento") or {}).get("n")})


# ------------------------------------------------------------------ digitar
def digitar_na_tela(nome_campo: str = "", texto: str = "", app: str = "",
                    acrescentar: bool = False) -> Resultado:
    """acrescentar=True (ditar): escreve no cursor do campo, sem trocar o que estava lá."""
    try:
        leitura = ler(app or None)
    except ErroTela as e:
        return Resultado(False, str(e))
    campos = [it for it in leitura["itens"] if it.get("e") and not _aj.eh_senha(it["p"])]
    if not campos:
        return Resultado(False, "Não achei nenhum campo para escrever nessa janela.")
    if nome_campo and normalizar(nome_campo):
        item = _do_id(nome_campo, leitura) or achar(nome_campo, campos)
    else:
        item = next((c for c in campos if c.get("f")), campos[0] if len(campos) == 1 else None)
    if item is None or not item.get("e"):
        return Resultado(False, f"Não achei o campo '{nome_campo}'." if nome_campo
                         else "Tem mais de um campo; diga qual.")
    _voar_ate(item, leitura, clicar=True)
    resp = ajudante({"cmd": "digitar", "alvo": leitura["janela"], "c": item["c"], "n": item["n"],
                     "texto": texto, "acrescentar": bool(acrescentar)})
    if not resp.get("ok"):
        return Resultado(False, resp.get("mensagem") or "Não consegui escrever.")
    return Resultado(True, f"Escrevi no campo {item['n']}.", dados={"campo": item["n"]},
                     verificado=bool(resp.get("conferido")))


# ------------------------------------------------------------------ ferramentas
APP = {"type": "string", "description": "app ou janela como foi falado (ex.: 'terminal', "
                                        "'claude'). Vazio = a janela em foco."}

FERRAMENTAS = [
    Ferramenta(
        nome="ler_janela",
        descricao="Lê os botões, links, campos e textos com nome de uma janela (sem print), cada "
                  "um com um id curto (e1, e2...). Use antes de clicar quando não souber o nome "
                  "exato do botão. * marca o que está em foco; (ligado) o que está marcado.",
        parametros={"type": "object", "properties": {"app": APP}, "required": []},
        nivel=Nivel.LIVRE, funcao=ler_janela, tempo_maximo=10, tags=["tela"]),
    Ferramenta(
        nome="clicar_na_tela",
        descricao="Clica num botão, link, aba ou item de uma janela pelo nome (ou pelo id do "
                  "ler_janela, ex.: 'e12'). O mouse do usuário não se mexe. Botões de apagar, "
                  "enviar ou pagar ficam para o usuário.",
        parametros={"type": "object", "properties": {
            "nome": {"type": "string", "description": "nome do botão como aparece na tela, ou id 'e12'"},
            "app": APP}, "required": ["nome"]},
        nivel=Nivel.AVISA, funcao=clicar_na_tela, tempo_maximo=20, tags=["tela"]),
    Ferramenta(
        nome="digitar_na_tela",
        descricao="Escreve um texto num campo de uma janela (troca o que estava lá). Nunca em "
                  "campo de senha. Não aperta Enter nem envia.",
        parametros={"type": "object", "properties": {
            "nome_campo": {"type": "string", "description": "nome do campo (vazio = o campo em foco)"},
            "texto": {"type": "string"},
            "app": APP}, "required": ["texto"]},
        nivel=Nivel.AVISA, funcao=digitar_na_tela, tempo_maximo=20, tags=["tela"]),
]
