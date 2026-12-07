# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Manutenção do PC (Linux).

- Espaço: quanto sobra no disco e as pastas da casa que mais ocupam (du com tempo limite).
- Limpar: só coisas que o sistema refaz sozinho: lixeira, miniaturas, cache do pip/npm/loja de
  apps e "uv cache prune". NUNCA mexe nos arquivos do usuário nem em modelos baixados
  (huggingface etc.). Sempre com confirmação.
- Atualizações: só CONTA (apt list --upgradable, flatpak, snap) e abre a loja de apps; instalar
  pede senha, e o Atlas nunca digita senha.
- Backup: rsync das pastas escolhidas para o pendrive/HD configurado, em segundo plano, com
  aviso no fim. Copia e atualiza; não apaga nada no destino. Com confirmação.
- A temperatura e o uso de CPU/memória já são do Atlas (ver_temperatura, ver_uso_pc).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

PASTAS_PADRAO = ["Documentos", "Imagens", "Vídeos", "Música", "Área de Trabalho",
                 "Documents", "Pictures", "Videos", "Music", "Desktop"]
# (nome falado, caminho relativo à casa) — só caches que os programas refazem sozinhos
CACHES = [("miniaturas", ".cache/thumbnails"), ("cache do pip", ".cache/pip"),
          ("cache do npm", ".npm/_cacache"), ("cache do yarn", ".cache/yarn"),
          ("cache da loja de apps", ".cache/gnome-software")]


def casa() -> Path:
    return Path.home()


def rodar(cmd: list, tempo: float = 20) -> tuple[int, str]:
    """Roda um comando sem shell e sem senha (os testes trocam esta função)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                           stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def abrir(cmd: list):
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def tamanho(caminho: Path) -> int:
    total = 0
    for raiz, _, arqs in os.walk(caminho):
        for a in arqs:
            try:
                total += os.lstat(os.path.join(raiz, a)).st_size
            except OSError:
                pass
    return total


def gb(n: float) -> str:
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")
    if n >= 1024 ** 2:
        return f"{round(n / 1024 ** 2)} MB"
    return f"{max(1, round(n / 1024))} KB" if n else "nada"


def lixeira() -> Path:
    return casa() / ".local" / "share" / "Trash"


# ------------------------------------------------------------------ espaço
@plugin.ferramenta(
    descricao="Quanto espaço sobra no disco do PC e, se pedir, as pastas que mais ocupam e "
              "quanto dá para limpar ('quanto espaço tem?', 'o que está ocupando o PC?').",
    parametros={"detalhar": {"type": "boolean",
                             "description": "true para dizer as pastas que mais ocupam."}},
    tempo_maximo=40)
def espaco_em_disco(detalhar: bool = False) -> Resultado:
    uso = shutil.disk_usage(casa())
    livre_pct = round(100 * uso.free / uso.total)
    msg = f"Sobram {gb(uso.free)} de {gb(uso.total)} ({livre_pct}% livre)."
    if livre_pct < 10:
        msg += " Está quase cheio."
    limpavel = sum(tamanho(casa() / c) for _, c in CACHES) + tamanho(lixeira())
    if limpavel > 50 * 1024 ** 2:
        msg += f" Dá para limpar uns {gb(limpavel)} sem perder nada seu."
    dados = {"livre": uso.free, "total": uso.total, "limpavel": limpavel}
    if detalhar:
        cod, saida = rodar(["du", "-sx", "--block-size=1", *[
            str(p) for p in casa().iterdir() if not p.is_symlink()]], tempo=30)
        maiores = []
        for linha in saida.splitlines():
            n, _, caminho = linha.partition("\t")
            if n.isdigit():
                maiores.append((int(n), Path(caminho).name))
        maiores.sort(reverse=True)
        if maiores:
            dados["maiores"] = maiores[:5]
            nomes = {".cache": "programas guardados (.cache)", ".local": "apps e dados (.local)"}
            msg += " O que mais ocupa: " + ", ".join(
                f"{nomes.get(n, n)} {gb(t)}" for t, n in maiores[:4]) + "."
    return Resultado(True, msg, dados=dados, verificado=True)


# ------------------------------------------------------------------ limpar
def _apagar_conteudo(pasta: Path) -> int:
    antes = tamanho(pasta)
    if pasta.is_dir():
        for item in pasta.iterdir():
            try:
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink()
            except OSError:
                pass
    return antes - tamanho(pasta)


@plugin.ferramenta(
    descricao="Limpa o lixo do PC: esvazia a lixeira, apaga miniaturas e restos de programas "
              "(caches que eles refazem sozinhos). Nunca apaga arquivos do usuário. o_que: "
              "lixeira, restos ou tudo.",
    parametros={"o_que": {"type": "string", "enum": ["tudo", "lixeira", "restos"]}},
    nivel="confirma", tempo_maximo=120)
def limpar_espaco(o_que: str = "tudo") -> Resultado:
    liberado, feito = 0, []
    if o_que in ("tudo", "lixeira"):
        antes = tamanho(lixeira())
        cod, _ = rodar(["gio", "trash", "--empty"], tempo=60)
        if cod != 0:
            for sub in ("files", "info"):
                _apagar_conteudo(lixeira() / sub)
        liberado += max(0, antes - tamanho(lixeira()))
        feito.append("lixeira")
    if o_que in ("tudo", "restos"):
        for nome, rel in CACHES:
            liberado += max(0, _apagar_conteudo(casa() / rel))
        uv = casa() / ".cache" / "uv"
        if uv.is_dir() and shutil.which("uv"):
            antes = tamanho(uv)
            rodar(["uv", "cache", "prune"], tempo=90)
            liberado += max(0, antes - tamanho(uv))
        feito.append("restos de programas")
    livre = shutil.disk_usage(casa()).free
    return Resultado(True, f"Limpei {' e '.join(feito)}: liberei {gb(liberado)}. Agora sobram "
                           f"{gb(livre)}.", dados={"liberado": liberado}, verificado=True)


# ------------------------------------------------------------------ atualizações
def _contar_atualizacoes() -> dict:
    contas = {}
    if shutil.which("apt"):
        cod, saida = rodar(["apt", "list", "--upgradable"], tempo=30)
        if cod == 0:
            contas["sistema"] = sum(1 for l in saida.splitlines() if "/" in l and "[" in l)
    if shutil.which("flatpak"):
        cod, saida = rodar(["flatpak", "remote-ls", "--updates", "--columns=application"], tempo=30)
        if cod == 0:
            contas["flatpak"] = len([l for l in saida.splitlines() if l.strip()])
    if shutil.which("snap"):
        cod, saida = rodar(["snap", "refresh", "--list"], tempo=30)
        if cod == 0:
            contas["snap"] = max(0, len([l for l in saida.splitlines() if l.strip()]) - 1)
    return contas


@plugin.ferramenta(
    descricao="Vê se tem atualização do sistema e dos apps para instalar ('tem atualização?'). "
              "Só conta e, se abrir_loja, abre a loja de apps na parte de atualizações: instalar "
              "pede a senha, que é o usuário quem digita.",
    parametros={"abrir_loja": {"type": "boolean"}}, tempo_maximo=60)
def ver_atualizacoes(abrir_loja: bool = False) -> Resultado:
    contas = _contar_atualizacoes()
    if not contas:
        return Resultado(False, "Não consegui ver as atualizações neste PC.")
    total = sum(contas.values())
    if abrir_loja and shutil.which("gnome-software"):
        abrir(["gnome-software", "--mode=updates"])
    if not total:
        return Resultado(True, "Está tudo atualizado.", dados=contas, verificado=True)
    nomes = {"sistema": "do sistema", "flatpak": "de apps Flatpak", "snap": "de apps Snap"}
    partes = [f"{n} {nomes[k]}" for k, n in contas.items() if n]
    msg = (f"Tem {total} atualizações: " if total > 1 else "Tem 1 atualização: ") + ", ".join(partes) + "."
    msg += " Abri a loja para instalar; ela vai pedir sua senha." if abrir_loja else \
        " Quer que eu abra a loja para instalar?"
    return Resultado(True, msg, dados=contas, verificado=True)


# ------------------------------------------------------------------ backup
_backup = {"rodando": False, "ultimo": ""}


def _pastas_backup() -> list[Path]:
    txt = plugin.configuracao("pastas_backup", "") or ""
    if txt.strip():
        pastas = [Path(os.path.expanduser(p.strip())) for p in txt.split(",") if p.strip()]
    else:
        pastas = [casa() / n for n in PASTAS_PADRAO]
    return [p for p in pastas if p.is_dir()]


def _copiar(pastas: list[Path], alvo: Path):
    erros = 0
    for p in pastas:
        cod, _ = rodar(["nice", "-n", "19", "rsync", "-a", "--update", "--exclude=.cache",
                        str(p) + "/", str(alvo / p.name) + "/"], tempo=6 * 3600)
        erros += cod != 0
    _backup["rodando"] = False
    _backup["ultimo"] = time.strftime("%d/%m às %H:%M")
    (plugin.pasta / "ultimo_backup.txt").write_text(_backup["ultimo"], encoding="utf-8")
    if erros:
        plugin.avisar(f"Backup terminou, mas {erros} de {len(pastas)} pastas deram erro. O pendrive ainda está aí?")
    else:
        plugin.avisar("Backup pronto: suas pastas estão copiadas.")


@plugin.ferramenta(
    descricao="Faz a cópia de segurança (backup) das pastas do usuário para o pendrive ou HD "
              "configurado, em segundo plano, avisando no fim. Só copia e atualiza: não apaga "
              "nada. Também responde quando foi o último backup (so_ver=true).",
    parametros={"so_ver": {"type": "boolean"}}, nivel="confirma", tempo_maximo=10)
def fazer_backup(so_ver: bool = False) -> Resultado:
    ultimo = _backup["ultimo"]
    if not ultimo:
        try:
            ultimo = (plugin.pasta / "ultimo_backup.txt").read_text(encoding="utf-8").strip()
        except OSError:
            ultimo = ""
    if so_ver:
        if _backup["rodando"]:
            return Resultado(True, "O backup está rodando agora.", verificado=True)
        return Resultado(True, f"O último backup foi em {ultimo}." if ultimo else
                         "Ainda não fiz nenhum backup.", verificado=True)
    if _backup["rodando"]:
        return Resultado(True, "O backup já está rodando; aviso quando acabar.")
    destino = (plugin.configuracao("destino_backup", "") or "").strip()
    if not destino:
        return Resultado(False, "Falta escolher onde guardar: nos ajustes do plugin Manutenção, "
                                "ponha a pasta do pendrive ou HD.")
    destino = Path(os.path.expanduser(destino))
    if not destino.is_dir():
        return Resultado(False, "Não achei o pendrive ou HD do backup. Ele está conectado?")
    if not shutil.which("rsync"):
        return Resultado(False, "Falta o programa rsync para copiar.")
    pastas = _pastas_backup()
    if not pastas:
        return Resultado(False, "Não achei as pastas para copiar.")
    alvo = destino / "Backup do Atlas"
    try:
        alvo.mkdir(exist_ok=True)
    except OSError:
        return Resultado(False, "Não consegui escrever no pendrive. Ele está só para leitura?")
    precisa = sum(tamanho(p) for p in pastas)
    if precisa > shutil.disk_usage(destino).free + tamanho(alvo):
        return Resultado(False, f"Não cabe: as pastas têm {gb(precisa)} e o pendrive tem "
                                f"{gb(shutil.disk_usage(destino).free)} livre.")
    _backup["rodando"] = True
    threading.Thread(target=_copiar, args=(pastas, alvo), daemon=True,
                     name="atlas-backup").start()
    qual = f"de {len(pastas)} pastas" if len(pastas) > 1 else f"da pasta {pastas[0].name}"
    return Resultado(True, f"Comecei o backup {qual} ({gb(precisa)}). Aviso "
                           "quando acabar; não tira o pendrive antes.",
                     dados={"pastas": [p.name for p in pastas]})


# ------------------------------------------------------------------ aviso de disco cheio
_parar = threading.Event()


def conferir_disco(hoje: str | None = None) -> bool:
    """Avisa uma vez por dia se sobrar menos de 10%. Devolve se avisou."""
    if not plugin.configuracao("avisar_disco_cheio", True):
        return False
    hoje = hoje or time.strftime("%Y-%m-%d")
    marca = plugin.pasta / "avisado_disco.txt"
    try:
        if marca.read_text(encoding="utf-8").strip() == hoje:
            return False
    except OSError:
        pass
    uso = shutil.disk_usage(casa())
    if uso.free / uso.total >= 0.10:
        return False
    marca.write_text(hoje, encoding="utf-8")
    plugin.avisar(f"O disco está quase cheio: sobram {gb(uso.free)}. Quer que eu limpe o lixo?")
    return True


def _vigiar():
    while not _parar.wait(600):
        try:
            conferir_disco()
        except Exception:
            pass


@plugin.ao_ligar
def _ligar():
    _parar.clear()
    threading.Thread(target=_vigiar, daemon=True, name="atlas-disco").start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
