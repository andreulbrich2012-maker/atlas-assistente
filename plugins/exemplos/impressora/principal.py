# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Impressora e scanner.

Imprime e escaneia pela camada plataforma.dispositivos (no Linux, CUPS e SANE; no Windows, o
spooler e o WIA), sem sudo. O print da tela vem de plataforma.janelas ("Print": a extensão do
Atlas no GNOME, onde nenhum outro programa tira print sem pedir). A webcam aparece no SANE
como "scanner" (v4l): ela fica de fora de propósito.
"""
import logging
import re
import subprocess
import time
from pathlib import Path

from atlas_sdk import Plugin, Resultado
from plataforma import dispositivos

log = logging.getLogger("atlas.impressora")
plugin = Plugin()

EXTENSOES = {".pdf", ".txt", ".png", ".jpg", ".jpeg", ".ps", ".odt", ".docx", ".doc", ".odp",
             ".ods", ".xlsx", ".pptx"}
ESCRITORIO = {".odt", ".docx", ".doc", ".odp", ".ods", ".xlsx", ".pptx"}
SEM_IMPRESSORA = ("Não tem impressora configurada no PC. Ligue a impressora e adicione em "
                  "Configurações → Impressoras.")


def _rodar(args: list, tempo: float = 15) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def _impressora() -> str:
    return (plugin.configuracao("impressora", "") or "").strip()


def _impressoras() -> tuple[list, str]:
    try:
        return dispositivos.impressoras()
    except Exception as e:          # noqa: BLE001
        log.info("impressoras: %s", e)
        return [], ""


def _destino() -> tuple[str | None, str]:
    lista, padrao = _impressoras()
    if not lista:
        return None, SEM_IMPRESSORA
    pedida = _impressora()
    if pedida:
        if any(i["nome"] == pedida for i in lista):
            return pedida, ""
        return None, f"Não achei a impressora {pedida}; as que tem são: " + \
            ", ".join(i["nome"] for i in lista) + "."
    return padrao or lista[0]["nome"], ""


def _imprimir(arquivo: Path, copias: int) -> Resultado:
    destino, erro = _destino()
    if destino is None:
        return Resultado(False, erro)
    try:
        ok, motivo = dispositivos.imprimir(destino, arquivo, copias)
    except (OSError, subprocess.TimeoutExpired):
        return Resultado(False, "A impressora não respondeu.")
    if not ok:
        log.info("imprimir: %s", motivo)
        return Resultado(False, "A impressora recusou o arquivo.")
    vezes = "" if copias == 1 else f" ({copias} cópias)"
    return Resultado(True, f"Mandei {arquivo.name} para a impressora{vezes}.",
                     dados={"impressora": destino})


def _achar_arquivo(nome: str) -> Path | None:
    p = Path(nome).expanduser()
    if p.is_file():
        return p
    alvo = nome.strip().lower()
    candidatos = []
    for pasta in ("Documentos", "Documents", "Downloads", "Área de trabalho", "Desktop", "Imagens"):
        raiz = Path.home() / pasta
        if not raiz.is_dir():
            continue
        for arq in raiz.rglob("*"):
            if arq.suffix.lower() in EXTENSOES and alvo in arq.name.lower() and arq.is_file():
                candidatos.append(arq)
            if len(candidatos) > 50:
                break
    return max(candidatos, key=lambda a: a.stat().st_mtime) if candidatos else None


@plugin.ferramenta(
    descricao="Imprime um arquivo (PDF, imagem, texto, Word, LibreOffice). 'arquivo' pode ser o "
              "caminho ou parte do nome; procura em Documentos, Downloads e Área de trabalho.",
    parametros={"arquivo": {"type": "string"},
                "copias": {"type": "integer", "minimum": 1, "maximum": 20}},
    obrigatorios=["arquivo"], nivel="avisa", tempo_maximo=60)
def imprimir_arquivo(arquivo: str, copias: int = 1) -> Resultado:
    achado = _achar_arquivo(arquivo)
    if achado is None:
        return Resultado(False, f"Não achei o arquivo {arquivo}.")
    if achado.suffix.lower() not in EXTENSOES:
        return Resultado(False, "Esse tipo de arquivo eu não sei imprimir.")
    if dispositivos.precisa_pdf(achado.suffix):   # o CUPS não abre Word/LibreOffice sozinho
        pasta = plugin.pasta / "imprimir"
        pasta.mkdir(parents=True, exist_ok=True)
        pdf = pasta / (achado.stem + ".pdf")
        pdf.unlink(missing_ok=True)           # não imprime um PDF velho se a conversão falhar
        try:
            _rodar(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(pasta),
                    str(achado)], 60)
        except (OSError, subprocess.TimeoutExpired):
            return Resultado(False, "Para imprimir esse arquivo preciso do LibreOffice instalado.")
        if not pdf.is_file():
            return Resultado(False, "Não consegui preparar o arquivo para imprimir.")
        resultado = _imprimir(pdf, max(1, min(int(copias or 1), 20)))
        resultado.mensagem = resultado.mensagem.replace(pdf.name, achado.name)
        return resultado
    return _imprimir(achado, max(1, min(int(copias or 1), 20)))


@plugin.ferramenta(descricao="Imprime o que está na tela agora (um print da tela inteira).",
                   nivel="avisa", tempo_maximo=40)
def imprimir_tela() -> Resultado:
    destino, erro = _destino()
    if destino is None:
        return Resultado(False, erro)
    png = plugin.pasta / "tela.png"
    try:
        from executor.ferramentas import janelas
        janelas.chamar("Print", str(png))
    except Exception as e:
        log.info("print da tela: %s", e)
    if not png.is_file() or png.stat().st_size == 0:
        return Resultado(False, "Não consegui tirar o print da tela.")
    try:
        resultado = _imprimir(png, 1)
    finally:
        png.unlink(missing_ok=True)          # o print não fica guardado
    if resultado.ok:
        resultado.mensagem = "Mandei a tela para a impressora."
    return resultado


@plugin.ferramenta(descricao="Diz se a impressora está pronta e quantos trabalhos estão na fila.")
def impressora_status() -> Resultado:
    lista, padrao = _impressoras()
    if not lista:
        return Resultado(False, SEM_IMPRESSORA)
    nome = _impressora() or padrao or lista[0]["nome"]
    info = next((i for i in lista if i["nome"] == nome), lista[0])
    try:
        fila = dispositivos.fila_impressao(info["nome"])
    except Exception:          # noqa: BLE001
        fila = []
    estado = "pronta" if info["pronta"] else "parada"
    frase = f"A impressora {info['nome']} está {estado}"
    frase += f", com {len(fila)} na fila." if fila else ", sem nada na fila."
    return Resultado(True, frase, dados={"impressora": info["nome"], "fila": len(fila)})


# ---------------------------------------------------------------- scanner
def _pasta_escaneados() -> Path:
    p = (plugin.configuracao("pasta_escaneados", "") or "").strip()
    if p:
        return Path(p).expanduser()
    docs = Path.home() / "Documentos"
    return (docs if docs.is_dir() else Path.home() / "Documents") / "Escaneados"


@plugin.ferramenta(
    descricao="Escaneia o papel que está no scanner e salva em PDF (padrão) ou imagem. "
              "Use em 'escaneia esse documento', 'digitaliza a folha'.",
    parametros={"formato": {"type": "string", "enum": ["pdf", "jpeg", "png"]},
                "nome": {"type": "string", "description": "Nome do arquivo (opcional)."}},
    nivel="avisa", tempo_maximo=120)
def escanear(formato: str = "pdf", nome: str = "") -> Resultado:
    try:
        aparelhos = dispositivos.scanners()
    except (OSError, subprocess.TimeoutExpired):
        return Resultado(False, "O programa do scanner não está instalado.")
    if not aparelhos:
        return Resultado(False, "Não achei scanner ligado no PC.")
    formato = formato if formato in ("pdf", "jpeg", "png") else "pdf"
    pasta = _pasta_escaneados()
    pasta.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^\w\- ]+", "", nome).strip() or time.strftime("Escaneado %Y-%m-%d %H-%M-%S")
    ext = "jpg" if formato == "jpeg" else formato
    destino = pasta / f"{base}.{ext}"
    n = 2
    while destino.exists():                  # nunca escreve por cima de um escaneado antigo
        destino = pasta / f"{base} ({n}).{ext}"
        n += 1
    resolucao = str(plugin.configuracao("resolucao", "300") or "300")
    plugin.mostrar("📠 Escaneando...")
    try:
        ok, motivo = dispositivos.escanear(aparelhos[0], formato, resolucao, destino)
    except subprocess.TimeoutExpired:
        return Resultado(False, "O scanner demorou demais.")
    if not ok or not destino.is_file() or destino.stat().st_size == 0:
        log.info("escanear: %s", motivo)
        destino.unlink(missing_ok=True)
        return Resultado(False, "O scanner não conseguiu escanear. Tem papel nele?")
    return Resultado(True, f"Escaneei e salvei em {pasta.name} como {destino.name}.",
                     dados={"arquivo": str(destino)})
