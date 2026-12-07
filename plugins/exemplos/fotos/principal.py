# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Fotos: achar, organizar por data e tirar as repetidas.

- Achar: pelo nome do arquivo e das pastas ("praia", "aniversário") e pela data em que a foto
  foi tirada (EXIF DateTimeOriginal lido direto do JPEG, sem biblioteca; senão a data no nome,
  tipo IMG_20251206; senão a data do arquivo). Várias fotos achadas abrem juntas numa pasta
  de atalhos (<dados>/achadas), sem copiar nada.
- Organizar: move para <pasta>/<ano>/<mês> (nível "confirma": o Atlas pergunta antes). Antes,
  planejar_organizacao diz quantas fotos e pastas.
- Repetidas: mesmo tamanho + mesmo SHA-1. Fica a mais antiga; as cópias vão para a LIXEIRA
  (gio trash), nunca apagadas de vez (confirma antes).
Não olha o conteúdo das fotos nem manda nada para fora.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import threading
import unicodedata
from datetime import date, datetime
from pathlib import Path

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

EXTENSOES = {".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
PASTAS_PADRAO = ["Imagens", "Pictures", "Fotos", "Photos"]
MESES = ["01 janeiro", "02 fevereiro", "03 março", "04 abril", "05 maio", "06 junho",
         "07 julho", "08 agosto", "09 setembro", "10 outubro", "11 novembro", "12 dezembro"]
DATA_NOME = re.compile(r"(20\d{2}|19\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])")
MAXIMO = 20000


def casa() -> Path:
    return Path.home()


def abrir(caminho: str):
    subprocess.Popen(["xdg-open", caminho], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def lixeira(caminho: Path) -> bool:
    """Manda para a lixeira (dá para voltar). Os testes trocam."""
    if not shutil.which("gio"):
        return False
    r = subprocess.run(["gio", "trash", str(caminho)], capture_output=True, timeout=30)
    return r.returncode == 0


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _pastas() -> list:
    base = casa()
    pastas = [base / p for p in PASTAS_PADRAO]
    for extra in (plugin.configuracao("pastas", "") or "").split(","):
        if extra.strip():
            p = Path(extra.strip()).expanduser()
            pastas.append(p if p.is_absolute() else base / p)
    vistas, saida = set(), []
    for p in pastas:
        if p.is_dir() and p.resolve() not in vistas:
            vistas.add(p.resolve())
            saida.append(p)
    return saida


def fotos(pastas: list | None = None):
    n = 0
    vistas = set()          # a mesma foto só uma vez (pasta extra dentro de Imagens)
    for pasta in pastas or _pastas():
        for raiz, dirs, arqs in os.walk(pasta):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for a in arqs:
                if Path(a).suffix.lower() in EXTENSOES and not a.startswith("."):
                    caminho = os.path.join(raiz, a)
                    if os.path.islink(caminho):     # atalho: a foto de verdade está noutro lugar
                        continue
                    real = os.path.realpath(caminho)
                    if real in vistas:
                        continue
                    vistas.add(real)
                    yield Path(raiz) / a
                    n += 1
                    if n >= MAXIMO:
                        return


# ------------------------------------------------------------------ data da foto
def data_exif(caminho: Path) -> date | None:
    """DateTimeOriginal do EXIF de um JPEG (sem biblioteca). None se não tiver."""
    try:
        with open(caminho, "rb") as f:
            cabeca = f.read(131072)
    except OSError:
        return None
    if cabeca[:2] != b"\xff\xd8":
        return None
    i = cabeca.find(b"Exif\x00\x00")
    if i < 0:
        return None
    tiff = cabeca[i + 6:]
    if len(tiff) < 8:
        return None
    end = "<" if tiff[:2] == b"II" else ">"

    def ifd(offset):
        try:
            n = struct.unpack(end + "H", tiff[offset:offset + 2])[0]
            for k in range(n):
                e = offset + 2 + k * 12
                tag, tipo, qtd, valor = struct.unpack(end + "HHII", tiff[e:e + 12])
                yield tag, tipo, qtd, valor
        except struct.error:
            return

    def texto(qtd, valor):
        return tiff[valor:valor + qtd].split(b"\x00")[0].decode("ascii", "ignore")

    try:
        primeiro = struct.unpack(end + "I", tiff[4:8])[0]
    except struct.error:
        return None
    data_ifd0 = None
    for tag, tipo, qtd, valor in ifd(primeiro):
        if tag == 0x8769:                                    # ponteiro para o Exif IFD
            for t2, _, q2, v2 in ifd(valor):
                if t2 == 0x9003:                             # DateTimeOriginal
                    return _data_txt(texto(q2, v2))
        elif tag == 0x0132:                                  # DateTime (plano B)
            data_ifd0 = _data_txt(texto(qtd, valor))
    return data_ifd0


def _data_txt(t: str) -> date | None:
    try:
        return datetime.strptime(t[:10], "%Y:%m:%d").date()
    except ValueError:
        return None


def data_da_foto(caminho: Path) -> date:
    if caminho.suffix.lower() in (".jpg", ".jpeg"):
        d = data_exif(caminho)
        if d:
            return d
    m = DATA_NOME.search(caminho.name)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return datetime.fromtimestamp(caminho.stat().st_mtime).date()


# ------------------------------------------------------------------ achar
_trava = threading.Lock()


def _mostrar_varias(achadas: list) -> Path:
    """Pasta de atalhos com as fotos achadas (troca a anterior)."""
    pasta = plugin.pasta / "achadas"
    if pasta.exists():
        for a in pasta.iterdir():
            if a.is_symlink() or a.is_file():
                a.unlink()
    pasta.mkdir(parents=True, exist_ok=True)
    for n, f in enumerate(achadas[:500], 1):
        destino = pasta / f"{n:03d} {f.name}"
        try:
            destino.symlink_to(f)
        except OSError:
            pass
    return pasta


@plugin.ferramenta(
    descricao="Acha fotos do PC pelo nome/pasta (praia, aniversário, Minecraft) e/ou pela data "
              "em que foram tiradas, e abre para ver ('mostra as fotos da praia', 'fotos de "
              "dezembro do ano passado' -> desde 2025-12-01 ate 2025-12-31). Não enxerga o que "
              "tem dentro da foto: só nome, pasta e data.",
    parametros={"termos": {"type": "string"},
                "desde": {"type": "string", "description": "AAAA-MM-DD"},
                "ate": {"type": "string", "description": "AAAA-MM-DD"},
                "mostrar": {"type": "boolean", "description": "Abrir para ver (padrão sim)."}},
    tempo_maximo=60)
def achar_fotos(termos: str = "", desde: str = "", ate: str = "",
                mostrar: bool = True) -> Resultado:
    try:
        d0 = date.fromisoformat(desde[:10]) if desde else None
        d1 = date.fromisoformat(ate[:10]) if ate else None
    except ValueError:
        return Resultado(False, "Data estranha: use AAAA-MM-DD.")
    if not _pastas():
        return Resultado(False, "Não achei a pasta Imagens. Diga onde ficam as fotos nas "
                                "configurações do plugin Fotos.")
    palavras = [p for p in _normal(termos).split() if p not in {"foto", "fotos", "de", "da",
                                                                 "do", "das", "dos", "minhas"}]
    achadas = []
    for f in fotos():
        if palavras:
            caminho = _normal(str(f.relative_to(casa())) if f.is_relative_to(casa()) else str(f))
            if not all(p in caminho for p in palavras):
                continue
        if d0 or d1:
            d = data_da_foto(f)
            if (d0 and d < d0) or (d1 and d > d1):
                continue
        achadas.append(f)
    if not achadas:
        return Resultado(True, "Não achei nenhuma foto assim.", verificado=True)
    achadas.sort(key=lambda f: f.stat().st_mtime)
    if mostrar:
        abrir(str(achadas[0]) if len(achadas) == 1 else str(_mostrar_varias(achadas)))
    total = "1 foto" if len(achadas) == 1 else f"{len(achadas)} fotos"
    aberta = " Abri para você ver." if mostrar else ""
    return Resultado(True, f"Achei {total}.{aberta}", dados={"quantas": len(achadas)},
                     verificado=True)


# ------------------------------------------------------------------ organizar
def _plano(pasta: Path) -> list:
    """[(foto, destino)] das fotos soltas na raiz da pasta (as de subpastas ficam onde estão)."""
    plano = []
    for f in sorted(pasta.iterdir()):
        if f.is_file() and f.suffix.lower() in EXTENSOES and not f.name.startswith("."):
            d = data_da_foto(f)
            destino = pasta / str(d.year) / MESES[d.month - 1] / f.name
            plano.append((f, destino))
    return plano


def _pasta_alvo(pasta: str) -> Path | None:
    if pasta:
        p = Path(pasta).expanduser()
        p = p if p.is_absolute() else casa() / p
        return p if p.is_dir() else None
    pastas = _pastas()
    return pastas[0] if pastas else None


@plugin.ferramenta(
    descricao="Diz quantas fotos soltas seriam organizadas em pastas por ano e mês, sem mexer "
              "em nada. Use antes de organizar_fotos para contar ao usuário.",
    parametros={"pasta": {"type": "string", "description": "Vazio = Imagens."}},
    tempo_maximo=60)
def planejar_organizacao(pasta: str = "") -> Resultado:
    alvo = _pasta_alvo(pasta)
    if alvo is None:
        return Resultado(False, "Não achei essa pasta.")
    plano = _plano(alvo)
    if not plano:
        return Resultado(True, f"Não tem foto solta em {alvo.name}: já está organizado.",
                         verificado=True)
    meses = {d.parent for _, d in plano}
    return Resultado(True, f"{len(plano)} fotos soltas em {alvo.name} iriam para {len(meses)} "
                           "pastas de ano e mês. Pergunte se pode organizar.", verificado=True)


@plugin.ferramenta(
    descricao="Organiza as fotos soltas de uma pasta em subpastas por ano e mês (2025/12 "
              "dezembro). Move os arquivos (não apaga nada). Só quando o usuário pedir.",
    parametros={"pasta": {"type": "string", "description": "Vazio = Imagens."}},
    nivel="confirma", tempo_maximo=300)
def organizar_fotos(pasta: str = "") -> Resultado:
    alvo = _pasta_alvo(pasta)
    if alvo is None:
        return Resultado(False, "Não achei essa pasta.")
    movidas = 0
    with _trava:
        for f, destino in _plano(alvo):
            destino.parent.mkdir(parents=True, exist_ok=True)
            final = destino
            n = 1
            while final.exists():
                final = destino.with_name(f"{destino.stem} ({n}){destino.suffix}")
                n += 1
            try:
                f.rename(final)
                movidas += 1
            except OSError:
                continue
    if not movidas:
        return Resultado(True, "Não tinha foto solta para organizar.", verificado=True)
    return Resultado(True, f"Organizei {movidas} fotos em pastas por ano e mês dentro de "
                           f"{alvo.name}.", verificado=True)


# ------------------------------------------------------------------ repetidas
def _sha1(f: Path) -> str:
    h = hashlib.sha1()
    with open(f, "rb") as arq:
        for bloco in iter(lambda: arq.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def repetidas() -> list:
    """[[original, cópia, ...]] (o original é o mais antigo)."""
    por_tamanho: dict = {}
    for f in fotos():
        try:
            por_tamanho.setdefault(f.stat().st_size, []).append(f)
        except OSError:
            continue
    grupos = []
    for mesmos in por_tamanho.values():
        if len(mesmos) < 2:
            continue
        por_hash: dict = {}
        for f in mesmos:
            try:
                por_hash.setdefault(_sha1(f), []).append(f)
            except OSError:
                continue
        for g in por_hash.values():
            if len(g) > 1:
                grupos.append(sorted(g, key=lambda f: (f.stat().st_mtime, len(str(f)))))
    return grupos


def _mb(n: int) -> str:
    return f"{n / 1e6:.1f} MB".replace(".", ",") if n < 1e9 else f"{n / 1e9:.1f} GB".replace(".", ",")


@plugin.ferramenta(
    descricao="Procura fotos repetidas (cópias exatas) e diz quantas e quanto espaço ocupam. "
              "Não apaga nada.",
    tempo_maximo=300)
def achar_repetidas() -> Resultado:
    grupos = repetidas()
    copias = [f for g in grupos for f in g[1:]]
    if not copias:
        return Resultado(True, "Não tem foto repetida.", verificado=True)
    espaco = sum(f.stat().st_size for f in copias)
    quantas = "1 cópia repetida" if len(copias) == 1 else f"{len(copias)} cópias repetidas"
    return Resultado(True, f"{quantas}, ocupando {_mb(espaco)}. Posso mandar "
                           "as cópias para a lixeira (fica a mais antiga de cada).",
                     dados={"copias": len(copias)}, verificado=True)


@plugin.ferramenta(
    descricao="Manda as fotos repetidas para a lixeira (fica a mais antiga de cada; dá para "
              "recuperar na lixeira). Só quando o usuário pedir.",
    nivel="confirma", tempo_maximo=300)
def apagar_repetidas() -> Resultado:
    with _trava:
        grupos = repetidas()
        copias = [f for g in grupos for f in g[1:]]
        if not copias:
            return Resultado(True, "Não tem foto repetida.", verificado=True)
        foram, espaco = 0, 0
        for f in copias:
            tamanho = f.stat().st_size
            if lixeira(f):
                foram += 1
                espaco += tamanho
    if not foram:
        return Resultado(False, "Não consegui mandar para a lixeira (falta o gio).")
    return Resultado(True, f"Mandei {foram} cópias para a lixeira e liberei {_mb(espaco)}.",
                     verificado=True)
