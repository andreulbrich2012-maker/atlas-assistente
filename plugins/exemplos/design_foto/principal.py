# SPDX-License-Identifier: MIT
"""Pacote Design e foto: paleta, contraste WCAG, tamanhos por rede, organizar fotos por data
e achar duplicadas.

- Paleta: gira o matiz (HLS) da cor dada. Contraste: fórmula de luminância relativa do WCAG 2.
- Fotos: a data vem do EXIF (DateTimeOriginal), lido à mão do JPEG/TIFF (sem PIL); se não
  tiver, usa a data do arquivo. Organizar primeiro SIMULA e conta; mover de verdade pede o sim.
  Só mexe nos arquivos soltos da pasta (não entra nas subpastas). Duplicadas: só lista.
"""
from __future__ import annotations

import colorsys
import hashlib
import math
import os
import re
import shutil
import struct
from collections import Counter
from datetime import datetime
from pathlib import Path

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

# ------------------------------------------------------------------ cores

CORES = {
    "vermelho": "#FF0000", "azul": "#0000FF", "verde": "#008000", "amarelo": "#FFFF00",
    "laranja": "#FFA500", "roxo": "#800080", "rosa": "#FFC0CB", "preto": "#000000",
    "branco": "#FFFFFF", "cinza": "#808080", "marrom": "#8B4513", "bege": "#F5F5DC",
    "turquesa": "#40E0D0", "ciano": "#00FFFF", "magenta": "#FF00FF", "vinho": "#800020",
    "dourado": "#FFD700", "prata": "#C0C0C0", "azul marinho": "#000080",
    "azul claro": "#ADD8E6", "azul royal": "#4169E1", "verde limao": "#32CD32",
    "verde escuro": "#006400", "verde agua": "#7FFFD4", "lilas": "#C8A2C8",
    "salmao": "#FA8072", "coral": "#FF7F50", "violeta": "#EE82EE", "indigo": "#4B0082",
    "oliva": "#808000", "creme": "#FFFDD0", "cinza claro": "#D3D3D3", "cinza escuro": "#505050",
    "rosa choque": "#FF1493", "bordo": "#800000", "grafite": "#383838", "mostarda": "#FFDB58",
}
NOMES_TIPO = {"complementar": "complementar", "analoga": "análoga", "triade": "tríade",
              "monocromatica": "monocromática"}


def ler_cor(texto) -> tuple[int, int, int] | None:
    t = b.normal(texto)
    if t in CORES:
        t = CORES[t].lower()
    m = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", t)
    if m:
        rgb = tuple(int(x) for x in m.groups())
        return rgb if all(x <= 255 for x in rgb) else None
    m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", t.replace(" ", ""))
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def hexa(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, round(c))) for c in rgb))


def _girar(rgb, graus):
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    r, g, bb = colorsys.hls_to_rgb((h + graus / 360) % 1, l, s)
    return hexa((r * 255, g * 255, bb * 255))


def paleta(rgb) -> dict[str, list[str]]:
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    mono = []
    for dl in (-0.3, -0.15, 0, 0.15, 0.3):
        nl = min(0.95, max(0.05, l + dl))
        r, g, bb = colorsys.hls_to_rgb(h, nl, s)
        x = hexa((r * 255, g * 255, bb * 255))
        if x not in mono:
            mono.append(x)
    base = hexa(rgb)
    return {"complementar": [base, _girar(rgb, 180)],
            "analoga": [_girar(rgb, -30), base, _girar(rgb, 30)],
            "triade": [base, _girar(rgb, 120), _girar(rgb, 240)],
            "monocromatica": mono}


def luminancia(rgb) -> float:
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, bb = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * bb


def razao_contraste(a, c) -> float:
    la, lc = luminancia(a), luminancia(c)
    claro, escuro = max(la, lc), min(la, lc)
    return (claro + 0.05) / (escuro + 0.05)


@plugin.ferramenta(
    descricao=("Monta uma paleta de cores a partir de uma cor (hex como #1E90FF ou nome comum "
               "como 'azul marinho'): complementar, análoga, tríade e monocromática, com os hex."),
    parametros={"cor": {"type": "string"},
                "tipo": {"type": "string", "enum": ["todas", *NOMES_TIPO]}},
    obrigatorios=["cor"])
def designer_paleta(cor: str, tipo: str = "todas") -> Resultado:
    rgb = ler_cor(cor)
    if rgb is None:
        return Resultado(False, "Não conheço essa cor. Diga o hex, tipo 1E90FF, ou um nome comum.")
    p = paleta(rgb)
    escolhidos = p if tipo not in NOMES_TIPO else {tipo: p[tipo]}
    partes = [f"{NOMES_TIPO[k]}: {', '.join(v)}" for k, v in escolhidos.items()]
    plugin.mostrar("🎨 " + " | ".join(partes))
    return Resultado(True, f"Paleta de {hexa(rgb)}. " + ". ".join(partes) + ".", dados=escolhidos)


@plugin.ferramenta(
    descricao=("Calcula o contraste entre duas cores (texto e fundo) pela regra WCAG 2: a razão "
               "e se passa AA e AAA para texto normal e texto grande."),
    parametros={"texto": {"type": "string", "description": "Cor do texto (hex ou nome)."},
                "fundo": {"type": "string", "description": "Cor do fundo (hex ou nome)."}},
    obrigatorios=["texto", "fundo"])
def designer_contraste(texto: str, fundo: str) -> Resultado:
    a, c = ler_cor(texto), ler_cor(fundo)
    if a is None or c is None:
        return Resultado(False, "Não entendi uma das cores. Diga o hex ou um nome comum.")
    r = razao_contraste(a, c)
    r2 = math.floor(r * 100) / 100                  # nunca arredonda para cima de um limite
    if r >= 7:
        veredito = "Passa AAA para qualquer texto."
    elif r >= 4.5:
        veredito = "Passa AA para texto normal e AAA para texto grande."
    elif r >= 3:
        veredito = "Só passa AA para texto grande (18 pontos, ou 14 em negrito). Para texto normal, não."
    else:
        veredito = "Não passa nem para texto grande. Escureça ou clareie uma das cores."
    plugin.mostrar(f"🔲 {hexa(a)} em {hexa(c)}: {b.numero(r2, 2)}:1")
    return Resultado(True, f"Contraste de {b.numero(r2, 2)} para 1. {veredito}",
                     dados={"razao": round(r, 2), "aa_normal": r >= 4.5, "aa_grande": r >= 3,
                            "aaa_normal": r >= 7, "aaa_grande": r >= 4.5})


# ------------------------------------------------------------------ tamanhos por rede

TAMANHOS = {
    "instagram_feed_retrato": ("Instagram feed retrato (4:5)", 1080, 1350),
    "instagram_feed_quadrado": ("Instagram feed quadrado", 1080, 1080),
    "instagram_feed_paisagem": ("Instagram feed paisagem (1,91:1)", 1080, 566),
    "instagram_stories_reels": ("Instagram stories e reels (9:16)", 1080, 1920),
    "tiktok": ("TikTok (9:16)", 1080, 1920),
    "youtube_thumbnail": ("Thumbnail do YouTube (16:9)", 1280, 720),
    "youtube_shorts": ("YouTube Shorts (9:16)", 1080, 1920),
    "youtube_capa": ("Capa do canal do YouTube", 2560, 1440),
    "youtube_video_full_hd": ("Vídeo Full HD (16:9)", 1920, 1080),
    "x_capa": ("Capa do X/Twitter (3:1)", 1500, 500),
    "linkedin_capa": ("Capa do perfil do LinkedIn (4:1)", 1584, 396),
    "pinterest_pin": ("Pin do Pinterest (2:3)", 1000, 1500),
}


@plugin.ferramenta(
    descricao=("Diz o tamanho em pixels recomendado para posts e capas: Instagram (feed retrato, "
               "quadrado, paisagem, stories/reels), TikTok, YouTube (thumbnail, shorts, capa, vídeo), "
               "capa do X e do LinkedIn, pin do Pinterest. Sem formato, lista todos."),
    parametros={"formato": {"type": "string", "enum": list(TAMANHOS) + ["instagram", "youtube", "todos"]}})
def designer_tamanho_rede(formato: str = "todos") -> Resultado:
    f = b.normal(formato or "todos").replace(" ", "_")
    if f in TAMANHOS:
        escolhidos = [TAMANHOS[f]]
    elif f in ("todos", ""):
        escolhidos = list(TAMANHOS.values())
    else:
        escolhidos = [v for k, v in TAMANHOS.items() if f in k]
    if not escolhidos:
        return Resultado(False, "Não tenho esse formato. Tenho Instagram, TikTok, YouTube, X, LinkedIn e Pinterest.")
    partes = [f"{n}: {w} por {h}" for n, w, h in escolhidos]
    plugin.mostrar("📐 " + "; ".join(f"{n} {w}×{h}" for n, w, h in escolhidos[:6]))
    extra = " As redes mudam isso às vezes: confira na central de ajuda delas." if len(escolhidos) > 3 else ""
    return Resultado(True, "; ".join(partes) + "." + extra,
                     dados=[{"formato": n, "largura": w, "altura": h} for n, w, h in escolhidos])


# ------------------------------------------------------------------ fotos

EXTENSOES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".dng",
             ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2", ".gif", ".bmp"}


def _ler_tiff(dados: bytes) -> datetime | None:
    """Procura DateTimeOriginal (0x9003) no Exif IFD, senão DateTime (0x0132), num bloco TIFF."""
    if dados[:2] == b"II":
        e = "<"
    elif dados[:2] == b"MM":
        e = ">"
    else:
        return None

    def ifd(pos):
        tags = {}
        if pos + 2 > len(dados):
            return tags
        n = struct.unpack_from(e + "H", dados, pos)[0]
        for i in range(min(n, 500)):
            p = pos + 2 + i * 12
            if p + 12 > len(dados):
                break
            tag, tipo, cont = struct.unpack_from(e + "HHI", dados, p)
            if tipo == 2:                                     # ASCII
                if cont <= 4:
                    valor = dados[p + 8:p + 8 + cont]
                else:
                    off = struct.unpack_from(e + "I", dados, p + 8)[0]
                    valor = dados[off:off + cont]
                tags[tag] = valor.split(b"\0")[0].decode("ascii", "ignore")
            elif tipo in (4, 13):                             # LONG / IFD
                tags[tag] = struct.unpack_from(e + "I", dados, p + 8)[0]
        return tags

    try:
        ifd0 = ifd(struct.unpack_from(e + "I", dados, 4)[0])
        textos = []
        if isinstance(ifd0.get(0x8769), int):
            exif = ifd(ifd0[0x8769])
            textos += [exif.get(0x9003), exif.get(0x9004)]
        textos.append(ifd0.get(0x0132))
        for t in textos:
            if isinstance(t, str):
                try:
                    return datetime.strptime(t.strip()[:19], "%Y:%m:%d %H:%M:%S")
                except ValueError:
                    continue
    except struct.error:
        return None
    return None


def data_exif(caminho: Path) -> datetime | None:
    try:
        with open(caminho, "rb") as f:
            cabeca = f.read(2)
            if cabeca == b"\xff\xd8":                         # JPEG: procura o APP1 Exif
                while True:
                    marca = f.read(4)
                    if len(marca) < 4 or marca[0] != 0xFF:
                        return None
                    tipo, tam = marca[1], struct.unpack(">H", marca[2:])[0]
                    if tipo == 0xDA:                          # começo da imagem: sem Exif
                        return None
                    bloco = f.read(tam - 2)
                    if tipo == 0xE1 and bloco[:6] == b"Exif\0\0":
                        return _ler_tiff(bloco[6:])
            if cabeca in (b"II", b"MM"):                      # TIFF e RAW que são TIFF
                return _ler_tiff(cabeca + f.read(512 * 1024))
    except OSError:
        return None
    return None


def data_da_foto(caminho: Path) -> tuple[datetime, str]:
    d = data_exif(caminho)
    if d:
        return d, "exif"
    return datetime.fromtimestamp(caminho.stat().st_mtime), "arquivo"


def _pasta(texto: str) -> Path | None:
    t = (texto or "").strip() or plugin.configuracao("pasta_fotos", "~/Imagens") or "~/Imagens"
    p = Path(os.path.expanduser(t))
    if not p.is_absolute():
        p = Path.home() / p
    return p if p.is_dir() else None


def _plano(pasta: Path):
    """[(origem, destino, fonte_da_data)] dos arquivos de foto soltos na pasta."""
    plano, usados = [], set()
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() not in EXTENSOES:
            continue
        quando, fonte = data_da_foto(arq)
        alvo_dir = pasta / f"{quando.year:04d}" / f"{quando.month:02d}"
        destino = alvo_dir / arq.name
        n = 2
        while destino.exists() or destino in usados:
            destino = alvo_dir / f"{arq.stem}-{n}{arq.suffix}"
            n += 1
        usados.add(destino)
        plano.append((arq, destino, fonte))
    return plano


def _resumo_meses(plano) -> str:
    meses = Counter(f"{d.parent.parent.name}/{d.parent.name}" for _, d, _ in plano)
    partes = [f"{b.MESES[int(m[5:]) - 1]} de {m[:4]}: {n}" for m, n in sorted(meses.items())[:6]]
    extra = f" e mais {len(meses) - 6} meses" if len(meses) > 6 else ""
    return "; ".join(partes) + extra


@plugin.ferramenta(
    descricao=("SIMULA a organização das fotos soltas de uma pasta em subpastas ano/mês (AAAA/MM) "
               "pela data da foto (EXIF; senão a data do arquivo). Não mexe em nada: só conta. "
               "Use antes de fotografo_organizar_mover."),
    parametros={"pasta": {"type": "string", "description": "Caminho da pasta: '~/Imagens/Casamento'. Vazio = pasta padrão."}})
def fotografo_organizar_simular(pasta: str = "") -> Resultado:
    p = _pasta(pasta)
    if not p:
        return Resultado(False, "Não achei essa pasta.")
    plano = _plano(p)
    if not plano:
        return Resultado(True, f"Não tem foto solta em {p.name} para organizar.", dados={"fotos": 0})
    sem_exif = sum(1 for *_, f in plano if f == "arquivo")
    msg = f"Simulei: {len(plano)} fotos iriam para {_resumo_meses(plano)}."
    if sem_exif:
        msg += f" {sem_exif} sem data da câmera, usei a data do arquivo."
    msg += " Quer que eu mova de verdade?"
    return Resultado(True, msg, dados={"fotos": len(plano), "pasta": str(p), "sem_exif": sem_exif,
                                       "exemplos": [(o.name, str(d.relative_to(p))) for o, d, _ in plano[:10]]})


@plugin.ferramenta(
    descricao=("Move DE VERDADE as fotos soltas de uma pasta para subpastas ano/mês (AAAA/MM) pela "
               "data da foto. Só depois de simular com fotografo_organizar_simular e o usuário concordar."),
    parametros={"pasta": {"type": "string"}},
    nivel="confirma")
def fotografo_organizar_mover(pasta: str = "") -> Resultado:
    p = _pasta(pasta)
    if not p:
        return Resultado(False, "Não achei essa pasta.")
    plano = _plano(p)
    if not plano:
        return Resultado(True, "Não tinha foto solta para mover.", dados={"movidas": 0})
    movidas, erros = 0, 0
    registro = []
    for origem, destino, _ in plano:
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(origem), str(destino))
            movidas += 1
            registro.append(f"{origem} -> {destino}")
        except OSError:
            erros += 1
    b.salvar_texto(plugin.pasta / "registros", f"organizou {p.name} {b.hoje().isoformat()}",
                   "\n".join(registro) + "\n", extensao=".txt")
    msg = f"Pronto: movi {movidas} fotos para {_resumo_meses(plano)}."
    if erros:
        msg += f" {erros} não consegui mover."
    plugin.mostrar(f"📁 {movidas} fotos organizadas em {p}")
    return Resultado(True, msg, dados={"movidas": movidas, "erros": erros})


def _hash(arq: Path) -> str:
    h = hashlib.sha256()
    with open(arq, "rb") as f:
        for pedaco in iter(lambda: f.read(1 << 20), b""):
            h.update(pedaco)
    return h.hexdigest()


@plugin.ferramenta(
    descricao=("Lista fotos duplicadas (conteúdo idêntico, mesmo com nome diferente) numa pasta e "
               "subpastas. Só lista e salva um relatório: não apaga nada."),
    parametros={"pasta": {"type": "string"}},
    tempo_maximo=120)
def fotografo_duplicadas(pasta: str = "") -> Resultado:
    p = _pasta(pasta)
    if not p:
        return Resultado(False, "Não achei essa pasta.")
    por_tamanho: dict[int, list[Path]] = {}
    vistos = 0
    for raiz, _, arquivos in os.walk(p):
        if vistos > 50000:
            break
        for nome in arquivos:
            arq = Path(raiz) / nome
            if arq.suffix.lower() not in EXTENSOES or arq.is_symlink():
                continue
            vistos += 1
            if vistos > 50000:
                break
            try:
                por_tamanho.setdefault(arq.stat().st_size, []).append(arq)
            except OSError:
                continue
    grupos = []
    for tam, arqs in por_tamanho.items():
        if len(arqs) < 2 or tam == 0:
            continue
        por_hash: dict[str, list[Path]] = {}
        for a in arqs:
            try:
                por_hash.setdefault(_hash(a), []).append(a)
            except OSError:
                continue
        grupos += [(tam, sorted(g)) for g in por_hash.values() if len(g) > 1]
    if not grupos:
        return Resultado(True, f"Nenhuma foto repetida entre {vistos} fotos.", dados={"grupos": []})
    grupos.sort(key=lambda g: -g[0] * (len(g[1]) - 1))
    sobra = sum(t * (len(g) - 1) for t, g in grupos)
    linhas = [f"Fotos duplicadas em {p} ({b.data_curta(b.hoje())})", ""]
    for t, g in grupos:
        linhas.append(f"{len(g)} cópias, {b.numero(t / 1e6, 1)} MB cada:")
        linhas += [f"  {a.relative_to(p)}" for a in g] + [""]
    rel = b.salvar_texto(plugin.pasta / "relatorios", f"duplicadas {p.name}", "\n".join(linhas), ".txt")
    exemplo = " e ".join(str(a.relative_to(p)) for a in grupos[0][1][:2])
    plugin.mostrar(f"🧩 {len(grupos)} grupos de duplicadas. Lista: {rel}")
    return Resultado(True, f"Achei {len(grupos)} {'foto repetida' if len(grupos) == 1 else 'fotos repetidas'}, "
                           f"ocupando {b.numero(sobra / 1e6, 1)} MB a mais. Por exemplo, {exemplo}. "
                           "Salvei a lista; não apaguei nada.",
                     dados={"grupos": [[str(a) for a in g] for _, g in grupos[:20]], "relatorio": str(rel)})
