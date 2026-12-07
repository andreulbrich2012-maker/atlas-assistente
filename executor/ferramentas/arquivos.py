"""Pastas e arquivos: abrir pasta conhecida, buscar arquivo pelo nome, abrir arquivo, Lixeira.

Tudo fica dentro da pasta pessoal. Nunca apaga de vez: o máximo é mandar para a Lixeira
(e isso pede confirmação).
"""
import os
import time
from pathlib import Path
from urllib.parse import unquote

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import abrir_destacado, normalizar, rodar, tem

# nome falado -> chave do xdg-user-dir (e nome padrão, se o comando faltar)
PASTAS = {
    "pessoal": (None, ""),
    "downloads": ("DOWNLOAD", "Downloads"),
    "documentos": ("DOCUMENTS", "Documentos"),
    "imagens": ("PICTURES", "Imagens"),
    "musicas": ("MUSIC", "Música"),
    "videos": ("VIDEOS", "Vídeos"),
    "area de trabalho": ("DESKTOP", "Área de Trabalho"),
}
IGNORAR = {"node_modules", "__pycache__", "site-packages", "snap", "venv", "env", "build", "dist"}
BUSCA_TEMPO = 4.0           # segundos procurando
BUSCA_MAXIMO = 10           # resultados
PERIGOSOS = {".desktop", ".sh", ".run", ".appimage", ".bin", ".exe", ".py", ".deb"}


def pasta_conhecida(nome: str) -> Path:
    chave, padrao = PASTAS[nome]
    if chave and tem("xdg-user-dir"):
        r = rodar(["xdg-user-dir", chave], 2)
        caminho = r.stdout.strip()
        if r.returncode == 0 and caminho and Path(caminho) != Path.home():
            return Path(caminho)
    return Path.home() / padrao


def _dentro_de_casa(caminho: Path) -> bool:
    casa = Path.home().resolve()
    try:
        caminho.resolve().relative_to(casa)
        return True
    except ValueError:
        return False


def _nome_falado(caminho: Path) -> str:
    """'/home/x/Documentos/escola/a.pdf' -> 'a.pdf em Documentos/escola'"""
    try:
        pai = caminho.parent.relative_to(Path.home())
        lugar = "pasta pessoal" if str(pai) == "." else str(pai)
    except ValueError:
        lugar = str(caminho.parent)
    return f"{caminho.name} em {lugar}"


def abrir_pasta(pasta: str) -> Resultado:
    caminho = pasta_conhecida(pasta)
    if not caminho.is_dir():
        return Resultado(False, "Essa pasta não existe neste PC.")
    abrir_destacado(["gio", "open", str(caminho)])
    return Resultado(True, f"Abrindo {caminho.name or 'a pasta pessoal'}.",
                     dados={"caminho": str(caminho)}, verificado=True)


def buscar(nome: str, raiz: Path = None, tempo: float = BUSCA_TEMPO,
           maximo: int = BUSCA_MAXIMO) -> tuple:
    """Procura arquivos e pastas cujo nome tem todas as palavras pedidas (sem acento).
    Pula pastas ocultas e pesadas. Devolve (lista de Path mais recentes primeiro, acabou_o_tempo)."""
    raiz = Path(raiz or Path.home())
    palavras = normalizar(nome).split()
    if not palavras:
        return [], False
    achados, fila, limite = [], [raiz], time.monotonic() + tempo
    estourou = False
    while fila:
        if time.monotonic() > limite or len(achados) >= maximo * 5:
            estourou = time.monotonic() > limite
            break
        pasta = fila.pop(0)                     # largura primeiro: o mais raso aparece antes
        try:
            with os.scandir(pasta) as itens:
                for item in itens:
                    if item.name.startswith("."):
                        continue
                    n = normalizar(item.name)
                    if all(p in n for p in palavras):
                        achados.append(Path(item.path))
                    if item.is_dir(follow_symlinks=False) and item.name not in IGNORAR:
                        fila.append(item.path)
        except OSError:
            continue

    def recente(p: Path):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0
    achados.sort(key=recente, reverse=True)
    return achados[:maximo], estourou


def buscar_arquivo(nome: str) -> Resultado:
    achados, estourou = buscar(nome)
    if not achados:
        extra = " Procurei só um pedaço, porque demorou." if estourou else ""
        return Resultado(True, f"Não achei nenhum arquivo com {nome} no nome.{extra}",
                         dados={"arquivos": []}, verificado=True)
    falados = [_nome_falado(p) for p in achados[:3]]
    if len(achados) == 1:
        msg = f"Achei um: {falados[0]}."
    else:
        msg = f"Achei {len(achados)}. Os mais recentes: " + "; ".join(falados) + "."
    return Resultado(True, msg, dados={"arquivos": [str(p) for p in achados]}, verificado=True)


def abrir_arquivo(caminho: str) -> Resultado:
    p = Path(caminho).expanduser()
    if not p.exists():
        return Resultado(False, "Esse arquivo não existe.")
    if not _dentro_de_casa(p):
        return Resultado(False, "Só abro arquivos da pasta pessoal.")
    if p.is_file() and (p.suffix.lower() in PERIGOSOS or os.access(p, os.X_OK)):
        return Resultado(False, "Esse arquivo é um programa. Por segurança, não abro por voz.")
    abrir_destacado(["gio", "open", str(p)])
    return Resultado(True, f"Abrindo {p.name}.", dados={"caminho": str(p)})


def _protegido(p: Path) -> bool:
    """Pastas que nunca vão para a Lixeira por voz."""
    casa = Path.home().resolve()
    r = p.resolve()
    if r == casa or not _dentro_de_casa(p):
        return True
    rel = r.relative_to(casa)
    if rel.parts[0].startswith("."):            # .atlas, .config, .ssh...
        return True
    if rel.parts[0] == "Atlas":                 # o próprio Atlas
        return True
    if any(r == pasta_conhecida(n).resolve() for n in PASTAS):
        return True
    return False


def _restaurar_da_lixeira(original: Path) -> Resultado:
    info = Path.home() / ".local/share/Trash/info"
    candidatos = []
    for arq in info.glob("*.trashinfo"):
        try:
            texto = arq.read_text(errors="ignore")
        except OSError:
            continue
        for linha in texto.splitlines():
            if linha.startswith("Path=") and Path(unquote(linha[5:])) == original:
                candidatos.append(arq)
    if not candidatos:
        return Resultado(False, "Não achei esse arquivo na Lixeira.")
    ultimo = max(candidatos, key=lambda a: a.stat().st_mtime)
    r = rodar(["gio", "trash", "--restore", "trash:///" + ultimo.stem], 10)
    if r.returncode != 0 or not original.exists():
        return Resultado(False, "Não consegui tirar da Lixeira. Dá para fazer pela pasta Lixeira.")
    return Resultado(True, f"Tirei {original.name} da Lixeira.", verificado=True)


def mover_para_lixeira(caminho: str) -> Resultado:
    p = Path(caminho).expanduser()
    if not p.exists():
        return Resultado(False, "Esse arquivo não existe.")
    if _protegido(p):
        return Resultado(False, "Essa pasta é protegida. Não mando para a Lixeira.")
    original = p.absolute()
    r = rodar(["gio", "trash", str(original)], 15)
    if r.returncode != 0:
        return Resultado(False, "Não consegui mandar para a Lixeira.")
    return Resultado(True, f"Mandei {p.name} para a Lixeira.", dados={"caminho": str(original)},
                     desfazer=lambda: _restaurar_da_lixeira(original))


def _verificar_lixeira(caminho: str, resultado: Resultado, **_) -> bool:
    return not Path(resultado.dados["caminho"]).exists()


FERRAMENTAS = [
    Ferramenta(
        nome="abrir_pasta",
        descricao="Abre uma pasta conhecida no gerenciador de arquivos.",
        parametros={
            "type": "object",
            "properties": {"pasta": {"type": "string", "enum": list(PASTAS)}},
            "required": ["pasta"],
        },
        nivel=Nivel.LIVRE, funcao=abrir_pasta, tempo_maximo=5, tags=["arquivos"]),
    Ferramenta(
        nome="buscar_arquivo",
        descricao="Procura arquivos ou pastas pelo nome dentro da pasta pessoal e diz onde estão. "
                  "Devolve os caminhos em dados, para abrir_arquivo ou mover_para_lixeira.",
        parametros={
            "type": "object",
            "properties": {"nome": {"type": "string", "description": "parte do nome do arquivo"}},
            "required": ["nome"],
        },
        nivel=Nivel.LIVRE, funcao=buscar_arquivo, tempo_maximo=BUSCA_TEMPO + 3, tags=["arquivos"]),
    Ferramenta(
        nome="abrir_arquivo",
        descricao="Abre um arquivo ou pasta com o programa padrão. Use o caminho completo "
                  "que veio do buscar_arquivo.",
        parametros={
            "type": "object",
            "properties": {"caminho": {"type": "string"}},
            "required": ["caminho"],
        },
        nivel=Nivel.LIVRE, funcao=abrir_arquivo, tempo_maximo=5, tags=["arquivos"]),
    Ferramenta(
        nome="mover_para_lixeira",
        descricao="Manda um arquivo ou pasta para a Lixeira (dá para recuperar). Use o caminho "
                  "completo que veio do buscar_arquivo. Precisa do sim do usuário.",
        parametros={
            "type": "object",
            "properties": {"caminho": {"type": "string"}},
            "required": ["caminho"],
        },
        nivel=Nivel.CONFIRMA, funcao=mover_para_lixeira, verificar=_verificar_lixeira,
        tempo_maximo=20, tags=["arquivos"]),
]
