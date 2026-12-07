"""Versão nova do Atlas: procurar (a cada hora), avisar e instalar.

Só vale para quem instalou pelo .deb (tem o arquivo VERSAO e o comando atlas-assistente).
Quem roda o código direto do Git (desenvolvimento) nunca é atualizado por aqui.

- checar(): pergunta ao GitHub qual é a última versão publicada. Sem internet, devolve None.
- instalar(info): baixa o .deb, confere que é mesmo o pacote do Atlas e instala com
  `pkexec apt-get install` (o Ubuntu abre a janelinha de senha; quem digita é a pessoa).
- reiniciar_atualizado(): roda `atlas-assistente --atualizar` solto, que prepara a versão nova
  (com a barrinha) e reinicia o serviço. Memória e preferências ficam em ~/.atlas e não mudam.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from config import ajustes

log = logging.getLogger("atlas.atualizacao")

REPO = "andreulbrich2012-maker/atlas-assistente"
# a página (não a API, que tem limite de 60 por hora) redireciona para .../releases/tag/vX.Y.Z
URL_ULTIMA = f"https://github.com/{REPO}/releases/latest"
PACOTE = "atlas-assistente"
INTERVALO = 3600                       # segundos entre uma procura e outra


def _estado_arquivo() -> Path:
    return Path(ajustes.DADOS) / "atualizacao.json"


def _cache() -> Path:
    return Path.home() / ".cache" / PACOTE


def versao_atual() -> str | None:
    try:
        texto = (Path(ajustes.RAIZ) / "VERSAO").read_text().strip()
    except OSError:
        return None
    return texto or None


def pode_atualizar() -> bool:
    """Instalado pelo .deb e com o que precisa para instalar a versão nova."""
    return bool(versao_atual() and shutil.which(PACOTE) and shutil.which("pkexec"))


def tupla(versao: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", versao or "")[:3]) or (0,)


def ler_estado() -> dict:
    try:
        return json.loads(_estado_arquivo().read_text())
    except (OSError, ValueError):
        return {}


def _salvar_estado(estado: dict):
    try:
        arq = _estado_arquivo()
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(estado, ensure_ascii=False, indent=1))
    except OSError:
        log.warning("Atualização: não deu para salvar o estado")


def nova_disponivel() -> dict | None:
    """A versão nova já encontrada (sem ir à internet), se ainda for mais nova que a atual."""
    nova = ler_estado().get("nova")
    atual = versao_atual()
    if nova and atual and tupla(nova.get("versao", "")) > tupla(atual):
        return nova
    return None


def _ultima_tag(url: str, tempo: float = 10.0) -> str:
    """Segue o redirecionamento de releases/latest e devolve a tag (ex.: "v0.1.2")."""
    pedido = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "atlas-assistente"})
    with urllib.request.urlopen(pedido, timeout=tempo) as r:
        final = r.geturl()
    return final.rstrip("/").rsplit("/tag/", 1)[-1] if "/tag/" in final else ""


def endereco_deb(versao: str) -> str:
    return (f"https://github.com/{REPO}/releases/download/v{versao}/"
            f"{PACOTE}_{versao}_all.deb")


def checar(buscar=_ultima_tag) -> dict | None:
    """{"versao", "deb"} se o GitHub tem uma versão mais nova; senão None."""
    atual = versao_atual()
    if not atual:
        return None
    try:
        tag = buscar(URL_ULTIMA)
    except Exception as e:                       # sem internet, GitHub fora do ar...
        log.info("Atualização: não deu para procurar agora (%s)", e)
        return None
    versao = str(tag or "").lstrip("vV")
    nova = None
    if re.fullmatch(r"\d+\.\d+\.\d+", versao) and tupla(versao) > tupla(atual):
        nova = {"versao": versao, "deb": endereco_deb(versao)}
    _salvar_estado({"checado": time.time(), "atual": atual, "nova": nova})
    return nova


# ---------------------------------------------------------------- instalar

def _baixar_arquivo(url: str, destino: Path, tempo: float = 60.0):
    pedido = urllib.request.Request(url, headers={"User-Agent": "atlas-assistente"})
    with urllib.request.urlopen(pedido, timeout=tempo) as r, open(destino, "wb") as f:
        shutil.copyfileobj(r, f)


def _conferir_deb(arquivo: Path, rodar=subprocess.run) -> bool:
    """É um .deb de verdade e é o pacote do Atlas (não instala outra coisa por engano)."""
    try:
        with open(arquivo, "rb") as f:
            if f.read(8) != b"!<arch>\n":
                return False
        r = rodar(["dpkg-deb", "-f", str(arquivo), "Package"], capture_output=True, text=True,
                  timeout=30)
        return r.returncode == 0 and r.stdout.strip() == PACOTE
    except (OSError, subprocess.SubprocessError):
        return False


def instalar(info: dict, rodar=subprocess.run, baixar=_baixar_arquivo) -> tuple[bool, str]:
    """Baixa e instala a versão nova. Devolve (deu_certo, mensagem para a pessoa)."""
    url = info.get("deb") or ""
    if not url.startswith(f"https://github.com/{REPO}/releases/download/"):
        return False, "O endereço da versão nova não é o do Atlas. Não instalei."
    pasta = _cache()
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / url.rsplit("/", 1)[-1]
    try:
        baixar(url, arquivo)
    except Exception:
        log.exception("Atualização: falhou ao baixar")
        return False, "Não deu para baixar a versão nova. Confira a internet."
    if not _conferir_deb(arquivo, rodar):
        arquivo.unlink(missing_ok=True)
        return False, "O arquivo baixado não é o Atlas. Não instalei."
    try:
        r = rodar(["pkexec", "apt-get", "install", "-y", str(arquivo)], capture_output=True,
                  text=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        log.exception("Atualização: falhou ao instalar")
        return False, "Não deu para instalar a versão nova."
    if r.returncode in (126, 127):               # pkexec: senha cancelada / não autorizado
        return False, "A instalação foi cancelada."
    if r.returncode != 0:
        log.warning("Atualização: apt-get saiu com %s: %s", r.returncode, (r.stderr or "")[-400:])
        return False, "A instalação deu erro. Tente de novo mais tarde."
    arquivo.unlink(missing_ok=True)
    return True, f"Versão {info.get('versao')} instalada. O Atlas vai reiniciar."


def reiniciar_atualizado(abrir=subprocess.Popen) -> bool:
    """Prepara a versão nova e reinicia o Atlas, num processo solto (sobrevive ao reinício)."""
    comando = shutil.which(PACOTE)
    if not comando:
        return False
    abrir([comando, "--atualizar"], start_new_session=True, stdin=subprocess.DEVNULL,
          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True
