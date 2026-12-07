"""Dados da ilha sem nada de Qt: ilha.json, frases das ações, auditoria e temperatura.

<DADOS>/ilha.json:
  mostrar       {"estado": bool, "acoes": bool, "musica": bool, "timers": bool}
  monitor       nome do monitor preferido ("" = o principal)
  deslocamento  pixels do topo da tela até a ilha (no XWayland a barra do GNOME não é descontada)
  fugir_tela_cheia  sai do monitor com app em tela cheia (precisa da extensão do GNOME)
  formato       "pilula" (reta, a de sempre), "quadrada" (mais alta, texto em 2 linhas) ou
                "carinha" (rostinho grande em cima, legenda pequena embaixo)
  escala        tamanho, de 0.6 a 2.0 (1.0 = normal); fonte e rosto crescem juntos
  posicoes      {"<monitor>": {"lugar": "topo"|"topo_esq"|"topo_dir"|"baixo"|"baixo_esq"|
                 "baixo_dir"|"livre", "x": 0..1, "y": 0..1}}; x/y só no "livre" (fração da
                tela onde fica a borda de referência; ver posicao_livre)
  transparente_mouse  fica translúcida enquanto o mouse está em cima dela
"""
import json
import logging
import re
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("atlas.ilha")

PADRAO = {
    "mostrar": {"estado": True, "acoes": True, "musica": True, "timers": True},
    "monitor": "",
    "deslocamento": 36,
    "fugir_tela_cheia": True,
    "formato": "pilula",
    "escala": 1.0,
    "posicoes": {},
    "transparente_mouse": True,
    "aparece": "sempre",
}

# quando a ilha aparece: sempre (padrão) | só quando conversa | nunca (só um ícone no canto)
APARECE = ("sempre", "conversa", "icone")
NOMES_APARECE = {"sempre": "Sempre (recomendado)", "conversa": "Quando falo com ele",
                 "icone": "Só um ícone no canto"}

FORMATOS = ("pilula", "quadrada", "carinha")
NOMES_FORMATO = {"pilula": "Pílula", "quadrada": "Quadradinha", "carinha": "Carinha"}
LUGARES = ("topo", "topo_esq", "topo_dir", "baixo", "baixo_esq", "baixo_dir", "livre")
NOMES_LUGAR = {"topo": "em cima, no meio", "topo_esq": "no canto de cima à esquerda",
               "topo_dir": "no canto de cima à direita", "baixo": "embaixo, no meio",
               "baixo_esq": "no canto de baixo à esquerda",
               "baixo_dir": "no canto de baixo à direita", "livre": "onde você soltou"}
ESCALA_MIN, ESCALA_MAX = 0.6, 2.0

# ferramentas que não viram "última ação" na ilha
IGNORAR = {"mostrar_humor", "o_que_esta_tocando", "ver_hora_data", "ver_uso_pc",
           "ver_temperatura", "listar_eventos", "desfazer_ultima"}

FRASES_MIDIA = {"tocar": "Dei play", "pausar": "Pausei", "alternar": "Play/pause",
                "proxima": "Pulei para a próxima", "anterior": "Voltei uma"}


def pasta() -> Path:
    from config import ajustes
    return Path(ajustes.DADOS)


def ler_config() -> dict:
    cfg = json.loads(json.dumps(PADRAO))
    try:
        dados = json.loads((pasta() / "ilha.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return cfg
    except Exception:
        log.warning("ilha.json ilegível; usando os padrões")
        return cfg
    if isinstance(dados, dict):
        if isinstance(dados.get("mostrar"), dict):
            for k in cfg["mostrar"]:
                if isinstance(dados["mostrar"].get(k), bool):
                    cfg["mostrar"][k] = dados["mostrar"][k]
        if isinstance(dados.get("monitor"), str):
            cfg["monitor"] = dados["monitor"]
        if isinstance(dados.get("deslocamento"), (int, float)):
            cfg["deslocamento"] = int(max(0, min(300, dados["deslocamento"])))
        if isinstance(dados.get("fugir_tela_cheia"), bool):
            cfg["fugir_tela_cheia"] = dados["fugir_tela_cheia"]
        if dados.get("aparece") in APARECE:
            cfg["aparece"] = dados["aparece"]
        if dados.get("formato") in FORMATOS:
            cfg["formato"] = dados["formato"]
        if isinstance(dados.get("escala"), (int, float)) and not isinstance(dados["escala"], bool):
            cfg["escala"] = limitar_escala(dados["escala"])
        if isinstance(dados.get("transparente_mouse"), bool):
            cfg["transparente_mouse"] = dados["transparente_mouse"]
        if isinstance(dados.get("posicoes"), dict):
            for monitor, pos in dados["posicoes"].items():
                pos = limpar_posicao(pos)
                if isinstance(monitor, str) and pos:
                    cfg["posicoes"][monitor] = pos
    return cfg


def limitar_escala(v: float) -> float:
    return round(max(ESCALA_MIN, min(ESCALA_MAX, float(v))), 2)


def limpar_posicao(pos) -> dict | None:
    """{"lugar", "x"?, "y"?} válido ou None."""
    if not isinstance(pos, dict) or pos.get("lugar") not in LUGARES:
        return None
    if pos["lugar"] != "livre":
        return {"lugar": pos["lugar"]}
    x, y = pos.get("x"), pos.get("y")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y)):
        return None
    return {"lugar": "livre", "x": round(max(0.0, min(1.0, x)), 4),
            "y": round(max(0.0, min(1.0, y)), 4)}


def lugar_de_texto(texto: str) -> str | None:
    """'canto de baixo à direita' -> 'baixo_dir'; 'em cima' -> 'topo'. None = não entendi."""
    from executor.ferramentas._comum import normalizar
    t = f" {normalizar(texto)} "
    if t.strip() in LUGARES:
        return t.strip()
    baixo = any(f" {p} " in t for p in ("baixo", "embaixo", "inferior", "rodape", "chao"))
    cima = any(f" {p} " in t for p in ("cima", "topo", "superior", "alto", "teto"))
    direita = any(f" {p} " in t for p in ("direita", "direito", "dir"))
    esquerda = any(f" {p} " in t for p in ("esquerda", "esquerdo", "esq"))
    meio = any(f" {p} " in t for p in ("meio", "centro", "central", "normal", "padrao", "lugar de sempre"))
    if not (baixo or cima or direita or esquerda or meio):
        return None
    lado = "_dir" if direita and not esquerda else "_esq" if esquerda and not direita else ""
    return ("baixo" if baixo and not cima else "topo") + lado


def formato_de_texto(texto: str) -> str | None:
    from executor.ferramentas._comum import normalizar
    t = normalizar(texto)
    if t in FORMATOS:
        return t
    if any(p in t for p in ("quadrad", "retangul", "caixa", "alta", "cartao")):
        return "quadrada"
    if any(p in t for p in ("carinha", "rosto", "cara", "boneco", "gotinha", "bichinho")):
        return "carinha"
    if any(p in t for p in ("pilula", "reta", "barra", "comprida", "normal", "padrao", "ilha")):
        return "pilula"
    return None


def escala_de_texto(texto, atual: float = 1.0) -> float | None:
    """'150', '150%', 1.5, 'maior', 'menor', 'normal' -> escala (0.6..2.0). None = não entendi."""
    if isinstance(texto, (int, float)) and not isinstance(texto, bool):
        v = float(texto)
        return limitar_escala(v / 100 if v > 3 else v)
    from executor.ferramentas._comum import normalizar
    t = normalizar(str(texto or ""))
    m = re.search(r"\d+(?:[.,]\d+)?", str(texto or ""))
    if m:
        v = float(m.group(0).replace(",", "."))
        return limitar_escala(v / 100 if v > 3 else v)
    if any(p in t for p in ("muito maior", "bem maior", "enorme", "gigante", "maxim")):
        return limitar_escala(atual + 0.5) if "maxim" not in t else ESCALA_MAX
    if any(p in t for p in ("muito menor", "bem menor", "minuscul", "minim")):
        return limitar_escala(atual - 0.3) if "minim" not in t else ESCALA_MIN
    if any(p in t for p in ("maior", "aumenta", "grande", "cresce")):
        return limitar_escala(atual + 0.2)
    if any(p in t for p in ("menor", "diminui", "pequen", "encolhe")):
        return limitar_escala(atual - 0.2)
    if any(p in t for p in ("normal", "padrao", "medio", "original")):
        return 1.0
    return None


def salvar_config(cfg: dict) -> None:
    destino = pasta() / "ilha.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(destino)


# ---------------------------------------------------------------- ações
def primeira_frase(texto: str, limite: int = 60) -> str:
    texto = (texto or "").strip()
    m = re.match(r"(.+?[.!?])(\s|$)", texto)
    frase = (m.group(1) if m else texto).rstrip(".")
    return frase[:limite].rstrip()


def texto_acao(ferramenta: str, argumentos: dict | None, mensagem: str, ok: bool = True,
               quando: float | None = None) -> str:
    """Frase curta para a ilha: 'Pausei · 21:52'. Vazia se não vale mostrar."""
    if ferramenta in IGNORAR or not ok:
        return ""
    argumentos = argumentos or {}
    if ferramenta == "controlar_midia" and argumentos.get("acao") in FRASES_MIDIA:
        frase = FRASES_MIDIA[argumentos["acao"]]
    elif ferramenta == "vou_sair":
        frase = "Apaguei a tela"
    else:
        frase = primeira_frase(mensagem)
    if not frase:
        return ""
    hora = time.strftime("%H:%M", time.localtime(quando or time.time()))
    return f"{frase} · {hora}"


def auditoria(limite: int = 50, banco: Path | None = None) -> list:
    """Últimas linhas da auditoria do executor (mais nova primeiro)."""
    banco = banco or pasta() / "atlas.db"
    if not banco.exists():
        return []
    try:
        con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True, timeout=2)
        con.row_factory = sqlite3.Row
        try:
            linhas = con.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT ?", (limite,))
            return [dict(l) for l in linhas]
        finally:
            con.close()
    except sqlite3.Error:
        return []


def _epoca(quando: str) -> float | None:
    try:
        return time.mktime(time.strptime(quando, "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError):
        return None


def ultimas_acoes(quantas: int = 3) -> list:
    """[(texto, epoca)] das últimas ações que deram certo, para a ilha e a central."""
    out = []
    for linha in auditoria(40):
        try:
            args = json.loads(linha.get("argumentos") or "{}")
        except ValueError:
            args = {}
        quando = _epoca(linha.get("quando"))
        texto = texto_acao(linha["ferramenta"], args, linha.get("mensagem") or "",
                           bool(linha.get("ok")), quando)
        if texto:
            out.append((texto, quando or 0.0))
            if len(out) >= quantas:
                break
    return out


# ---------------------------------------------------------------- PC
def temperatura(base: Path = Path("/sys/class/thermal")) -> float | None:
    """Graus do processador (x86_pkg_temp) ou da zona mais quente; None se não der."""
    try:
        from executor.ferramentas.sistema import ler_temperaturas
        temps = ler_temperaturas(base)
    except Exception:
        return None
    if not temps:
        return None
    return temps.get("x86_pkg_temp") or max(temps.values())


def texto_musica(m: dict | None) -> str:
    if not m or not m.get("titulo"):
        return ""
    return m["titulo"] + (f" — {m['artista']}" if m.get("artista") else "")


def contagem(segundos: float) -> str:
    s = max(0, int(round(segundos)))
    h, resto = divmod(s, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------------------------------------------------------------- memória (central)
def arquivos_memoria() -> list:
    """['perfil.md', 'pessoas/lucas.md', ...] — só o que a central pode mostrar e editar."""
    from memoria import memoria
    raiz = memoria.raiz()
    out = ["perfil.md"]
    for pasta_ok in memoria.PASTAS_OK:
        out += [f"{pasta_ok}/{p.name}" for p in sorted((raiz / pasta_ok).glob("*.md"))]
    return out


def linhas_memoria(rel: str) -> list:
    from memoria import memoria
    p = memoria.caminho_seguro(rel)
    if p is None or not p.exists():
        return []
    return p.read_text(encoding="utf-8").rstrip("\n").split("\n")


def _reescrever(rel: str, indice: int, antigo: str, novo: str | None) -> bool:
    """Troca (novo=texto) ou apaga (novo=None) a linha `indice`, só se ela ainda for `antigo`."""
    import datetime as dt
    from memoria import memoria
    p = memoria.caminho_seguro(rel)
    if p is None or not p.exists():
        return False
    with memoria.TRAVA:
        linhas = p.read_text(encoding="utf-8").rstrip("\n").split("\n")
        if not (0 <= indice < len(linhas)) or linhas[indice] != antigo:
            return False                   # o arquivo mudou enquanto a central estava aberta
        if novo is None:
            del linhas[indice]
        else:
            novo = " ".join(novo.split()).lstrip("- ").strip()
            if not novo:
                return False
            linhas[indice] = f"- {novo} ({dt.date.today().isoformat()})"
        tmp = p.with_suffix(".tmp")
        tmp.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        tmp.replace(p)
        memoria._atualizar_indice()
    try:
        memoria.indexar_busca()
    except Exception:
        log.warning("Não consegui reindexar a busca da memória")
    return True


def editar_linha_memoria(rel: str, indice: int, antigo: str, novo: str) -> bool:
    return _reescrever(rel, indice, antigo, novo)


def apagar_linha_memoria(rel: str, indice: int, antigo: str) -> bool:
    return _reescrever(rel, indice, antigo, None)


def adicionar_memoria(rel: str, fato: str) -> bool:
    from memoria import memoria
    fato = " ".join((fato or "").split())
    return bool(fato) and memoria.aplicar([{"acao": "adicionar", "arquivo": rel, "fato": fato}]) > 0


# ---------------------------------------------------------------- trabalhos (central)
MATERIAS = (("historia", "História"), ("geografia", "Geografia"), ("ciencias", "Ciências"),
            ("biologia", "Biologia"), ("fisica", "Física"), ("quimica", "Química"),
            ("portugues", "Português"), ("redacao", "Português"), ("literatura", "Português"),
            ("matematica", "Matemática"), ("ingles", "Inglês"), ("espanhol", "Espanhol"),
            ("filosofia", "Filosofia"), ("sociologia", "Sociologia"), ("artes", "Artes"),
            ("arte", "Artes"), ("educacao fisica", "Educação Física"))
PRINCIPAIS = (".pdf", ".pptx", ".docx", ".odp", ".odt", ".xlsx", ".ods", ".key", ".doc", ".ppt")
GRUPO_EXT = {".pdf": "PDFs", ".pptx": "Apresentações", ".ppt": "Apresentações",
             ".odp": "Apresentações", ".key": "Apresentações", ".docx": "Documentos",
             ".doc": "Documentos", ".odt": "Documentos", ".xlsx": "Planilhas", ".ods": "Planilhas"}
ESTADOS_TAREFA = {"rodando": "fazendo", "terminou": "pronto", "travou": "esperando",
                  "erro": "erro"}
NOMES_ESTADO = {"fazendo": "fazendo", "pronto": "pronto", "esperando": "esperando você",
                "erro": "deu erro", "pasta": "na pasta"}
_PULAR = {"node_modules", ".git", "__pycache__", ".venv", "venv"}


def arquivo_principal(pasta: Path, limite: int = 600) -> Path | None:
    """O PDF/pptx/docx (etc.) mais recente da pasta (até 2 níveis, sem ocultos)."""
    melhor, quando, vistos = None, -1.0, 0
    pilha = [(Path(pasta), 0)]
    while pilha and vistos < limite:
        atual, nivel = pilha.pop()
        try:
            itens = list(atual.iterdir())
        except OSError:
            continue
        for p in itens:
            vistos += 1
            if p.name.startswith((".", "~$")) or p.name in _PULAR:
                continue
            try:
                if p.is_dir():
                    if nivel < 2:
                        pilha.append((p, nivel + 1))
                elif p.suffix.lower() in PRINCIPAIS:
                    m = p.stat().st_mtime
                    if m > quando:
                        melhor, quando = p, m
            except OSError:
                pass
    return melhor


def _titulo_da_pasta(nome: str) -> tuple:
    """'2026-12-03-trabalho-de-historia' -> ('Trabalho de historia', época do dia)."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)", nome)
    data = None
    if m:
        try:
            data = time.mktime(time.strptime(m.group(1), "%Y-%m-%d"))
        except ValueError:
            data = None
        nome = m.group(2)
    nome = re.sub(r"-\d+$", "", nome).replace("-", " ").replace("_", " ").strip()
    return ((nome[:1].upper() + nome[1:]) if nome else "Trabalho"), data


def grupo_trabalho(titulo: str, tarefa: str = "", escolar: bool = False,
                   principal: Path | None = None, projeto: bool = False) -> str:
    """'Escola · História', 'Escola', 'Projetos', 'PDFs', 'Apresentações'... ou 'Outros'."""
    from executor.ferramentas._comum import normalizar
    t = f" {normalizar(titulo + ' ' + tarefa)} "
    for chave, nome in MATERIAS:
        if f" {chave} " in t:
            return f"Escola · {nome}"
    if escolar or any(f" {p} " in t for p in ("escola", "professor", "professora", "seminario",
                                               "licao", "dever")):
        return "Escola"
    if projeto:
        return "Projetos"
    if principal is not None:
        return GRUPO_EXT.get(Path(principal).suffix.lower(), "Outros")
    return "Outros"


def trabalhos(raiz: Path | None = None, registro: list | None = None) -> list:
    """Os trabalhos que o Atlas fez com o Claude Code, do mais novo para o mais velho:
    [{"titulo", "pasta", "estado", "data", "resumo", "precisa", "grupo", "principal", "tarefa"}].
    Junta o registro de executor/ferramentas/claude_trabalhos com as pastas de
    ~/Documentos/Atlas-trabalhos (pasta sem registro aparece com estado "pasta")."""
    from executor.ferramentas import claude_trabalhos as ct
    raiz = Path(raiz) if raiz is not None else ct._pasta_trabalhos()
    registro = ct.ler_registro() if registro is None else registro
    por_pasta = {}
    for t in registro:
        if isinstance(t, dict) and t.get("pasta"):
            por_pasta[str(Path(t["pasta"]))] = t          # a mais nova da mesma pasta ganha

    def montar(pasta: Path, t: dict | None) -> dict:
        titulo, data = _titulo_da_pasta(pasta.name)
        principal = arquivo_principal(pasta) if pasta.is_dir() else None
        resumo = precisa = ""
        estado = "pasta"
        if t is not None:
            estado = ESTADOS_TAREFA.get(t.get("estado"), "pronto")
            titulo = t.get("titulo") or titulo
            data = t.get("fim") or t.get("inicio") or data
            resumo = t.get("resumo") or ""
            precisa = t.get("precisa") or ""
            if not resumo and estado == "fazendo":
                resumo = primeira_frase(t.get("tarefa") or "", 140)
        if data is None:
            try:
                data = pasta.stat().st_mtime
            except OSError:
                data = 0.0
        projeto = t is not None and raiz != pasta and raiz not in pasta.parents
        return {"titulo": titulo, "pasta": str(pasta), "estado": estado, "data": float(data or 0),
                "resumo": resumo, "precisa": precisa,
                "principal": str(principal) if principal else "",
                "grupo": grupo_trabalho(titulo, (t or {}).get("tarefa") or "",
                                        bool((t or {}).get("escolar")), principal, projeto),
                "tarefa": t}

    try:
        pastas = sorted(p for p in raiz.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        pastas = []
    saida, vistas = [], set()
    for p in pastas:
        vistas.add(str(p))
        saida.append(montar(p, por_pasta.get(str(p))))
    for pasta, t in por_pasta.items():
        if pasta not in vistas:
            saida.append(montar(Path(pasta), t))
    saida.sort(key=lambda x: x["data"], reverse=True)
    return saida


def agrupar_trabalhos(itens: list) -> list:
    """[(grupo, [itens])]: os da escola primeiro, "Outros" por último; dentro, mais novo primeiro."""
    grupos: dict = {}
    for it in itens:
        grupos.setdefault(it["grupo"], []).append(it)
    ordem = sorted(grupos, key=lambda g: (not g.startswith("Escola"), g == "Outros", g))
    return [(g, grupos[g]) for g in ordem]


def pedir_mudanca(item: dict, texto: str) -> dict:
    """Botão "Pedir mudança" da central: continua a sessão da tarefa (claude -p --resume, o
    mesmo caminho do falar_com_sessao) ou, numa pasta sem tarefa registrada, abre uma sessão
    nova nessa pasta. Devolve {"ok", "mensagem"}."""
    from executor.ferramentas import claude_trabalhos as ct
    texto = " ".join((texto or "").split())
    if not texto:
        return {"ok": False, "mensagem": "Escreva o que mudar."}
    t = item.get("tarefa")
    if t and t.get("id"):
        atual = next((x for x in ct.ler_registro() if x.get("id") == t["id"]), t)
        r = ct.continuar(atual, texto)
    else:
        r = ct.pedir(f"Neste trabalho (a pasta atual), faça esta mudança: {texto}",
                     pasta=item["pasta"], titulo=item["titulo"])
    if r.get("ok"):
        ct.ligar_vigia()
    return {"ok": bool(r.get("ok")), "mensagem": r.get("mensagem", "")}
