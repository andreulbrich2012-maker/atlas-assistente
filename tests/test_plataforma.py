"""Camada de plataforma: as duas implementações têm tudo o que a interface usa, e fora de
plataforma/ ninguém chama comando do Linux direto.

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_plataforma.py
A implementação do Windows é conferida lendo o código (ast), sem importar (não roda no Linux).
"""
import ast
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
PLAT = RAIZ / "plataforma"
AREAS = sorted(p.stem for p in PLAT.glob("*.py") if p.stem != "__init__")


def _usados(area: str) -> set:
    """Nomes que a interface pega do módulo do sistema (_m.nome ou implementacao(...).nome)."""
    texto = (PLAT / f"{area}.py").read_text(encoding="utf-8")
    nomes = set(re.findall(r"\b_m\.(\w+)", texto))
    nomes |= set(re.findall(r"implementacao\(\"\w+\"\)\.(\w+)", texto))
    return nomes


def _definidos(arquivo: Path) -> set:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    nomes = set()
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.ClassDef)):
            nomes.add(no.name)
        elif isinstance(no, ast.Assign):
            nomes |= {t.id for t in no.targets if isinstance(t, ast.Name)}
    return nomes


@pytest.mark.parametrize("area", AREAS)
@pytest.mark.parametrize("sistema", ["linux", "windows"])
def test_implementacao_completa(area, sistema):
    arquivo = PLAT / sistema / f"{area}.py"
    assert arquivo.exists(), f"falta plataforma/{sistema}/{area}.py"
    faltam = _usados(area) - _definidos(arquivo)
    assert not faltam, f"plataforma/{sistema}/{area}.py não tem: {sorted(faltam)}"


def test_windows_compila():
    for arq in (PLAT / "windows").glob("*.py"):
        compile(arq.read_text(encoding="utf-8"), str(arq), "exec")


def test_no_linux_carrega_a_do_linux():
    import plataforma
    from plataforma import sistema
    assert plataforma.SISTEMA == "linux" and sistema._m.__name__ == "plataforma.linux.sistema"


# ---------------------------------------------------------------- nada de Linux fora daqui
COMANDOS = re.compile(
    r"""\[\s*["'](gsettings|gdbus|wpctl|pw-dump|pw-link|systemctl|systemd-run|notify-send|"""
    r"""xdg-open|xdg-user-dir|loginctl|xdotool|wmctrl|playerctl|gtk-launch|gio|bluetoothctl|"""
    r"""lpstat|lp|scanimage|flatpak|snap|apt|apt-get|gnome-extensions|nice|ip|"""
    r"""xdg-screensaver|pkill|sh|bash)["']\s*,|["']/proc\b|["']/sys/|\bfcntl\b|os\.getuid|"""
    r"""os\.killpg|start_new_session""")

# Ainda não passaram pela camada (próximas fases). A lista só pode diminuir.
PENDENTES = {
    "ouvido/treino/com_calma.py",                  # treino do "Ei, Atlas" (só no PC de quem desenvolve)
    "config/atualizacao.py",                       # atualiza o .deb (só Linux: disponivel() exige pkexec)
}


def _codigo_sem_comentarios(arq: Path) -> str:
    linhas = []
    for linha in arq.read_text(encoding="utf-8", errors="ignore").splitlines():
        sem = linha.split("#", 1)[0] if not linha.lstrip().startswith(("'", '"')) else ""
        linhas.append(sem)
    return "\n".join(linhas)


def test_sem_comando_do_linux_fora_da_camada():
    """Fora de plataforma/ (e do linux.py de cada plugin) ninguém chama comando do Linux."""
    achados = []
    for arq in sorted(RAIZ.rglob("*.py")):
        rel = arq.relative_to(RAIZ).as_posix()
        if rel.startswith((".venv/", "tests/", "plataforma/", ".claude/")) or rel in PENDENTES:
            continue
        if rel.startswith("plugins/exemplos/") and arq.name == "linux.py":
            continue                  # a parte só do Linux de um plugin (com o windows.py ao lado)
        texto = _codigo_sem_comentarios(arq)
        for n, linha in enumerate(texto.splitlines(), 1):
            if COMANDOS.search(linha):
                achados.append(f"{rel}:{n}: {linha.strip()[:90]}")
    assert not achados, "Comando do Linux fora de plataforma/linux:\n" + "\n".join(achados)


# ---------------------------------------------------------------- teclas escolhidas
def test_teclas_do_qt_para_o_formato_do_gtk():
    from plataforma import atalhos as a
    assert a.de_sequencia_qt("Home") == "Home"
    assert a.de_sequencia_qt("Meta+Shift+M") == "<Super><Shift>m"
    assert a.de_sequencia_qt("Ctrl+Alt+F5") == "<Control><Alt>F5"
    assert a.de_sequencia_qt("Shift") == "" and a.de_sequencia_qt("") == ""
    assert a.texto_tecla("<Super><Shift>m") == "Super+Shift+M"
    assert a.texto_tecla("Page_Up") == "Page Up"


def test_teclas_escolhidas_e_invalidas(tmp_path, monkeypatch):
    from config import ajustes, preferencias
    from plataforma import atalhos as a
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    assert a.teclas_escolhidas() == a.TECLAS_PADRAO
    preferencias.salvar_extra("teclas", {"acordar": "<Control><Alt>a", "privado": "F9"})
    assert a.teclas_escolhidas() == {"acordar": "<Control><Alt>a", "privado": "F9"}
    preferencias.salvar_extra("teclas", {"acordar": "<Hiper>x; rm"})          # inválida: padrão
    assert a.teclas_escolhidas() == a.TECLAS_PADRAO


def test_linux_cadastra_as_teclas_escolhidas(monkeypatch, tmp_path):
    from plataforma.linux import atalhos as gnome
    feitos = []
    monkeypatch.setattr(gnome, "_gs", lambda *a: feitos.append(a) or "@as []")
    gnome.instalar_atalhos(tmp_path, None, {"acordar": "F9", "privado": "<Control><Alt>m"})
    assert any(a[-1] == "F9" for a in feitos) and any(a[-1] == "<Control><Alt>m" for a in feitos)


def test_windows_entende_as_teclas():
    ast.parse((PLAT / "windows" / "atalhos.py").read_text(encoding="utf-8"))
    import importlib
    try:
        w = importlib.import_module("plataforma.windows.atalhos")
    except (ImportError, ValueError):
        pytest.skip("ctypes.wintypes não carrega aqui")
    assert w.para_windows("Home") == (0, 0x24)
    assert w.para_windows("<Super><Shift>m") == (w.MOD_WIN | w.MOD_SHIFT, ord("M"))
    assert w.para_windows("<Control><Alt>F5") == (w.MOD_CONTROL | w.MOD_ALT, 0x74)
    assert w.para_windows("<Hiper>x") is None


# ---------------------------------------------------------------- janelas no Windows
def test_windows_faz_todos_os_metodos_da_extensao():
    """Todo método que a extensão do GNOME publica tem a versão do Windows."""
    ext = (RAIZ / "config" / "gnome-extensao" / "atlas-ilha@atlas" / "extension.js").read_text(
        encoding="utf-8")
    metodos = set(re.findall(r'<method name="(\w+)"', ext))
    win = (PLAT / "windows" / "janelas.py").read_text(encoding="utf-8")
    faltam = {m for m in metodos if f'"{m}"' not in win}
    assert metodos and not faltam, f"o Windows não faz: {sorted(faltam)}"


def test_janelas_passa_pela_camada(monkeypatch):
    from executor.ferramentas import janelas
    from plataforma.linux import janelas as lj
    pedidos = []
    monkeypatch.setattr(lj, "chamar", lambda m, *a, **k: pedidos.append((m, a, k)) or "[]")
    monkeypatch.setattr(janelas, "ENDERECO", "unix:path=/tmp/x")
    assert janelas.listar() == []
    assert pedidos[0][0] == "ListarJanelas" and pedidos[0][2]["endereco"] == "unix:path=/tmp/x"


def test_diagnostico_do_windows_so_olha_o_nivel(monkeypatch):
    import importlib
    from nucleo import diagnostico as d
    w = importlib.import_module("plataforma.windows.diagnostico")
    x = d.Diagnostico(pid=1, segundos_sem_som=lambda: 1.0)
    assert w.microfone(x).ok and w.ilha(x).ok and not w.cadeia_configurada()


# ---------------------------------------------------------------- plugins com parte do sistema
PLUGINS_COM_SISTEMA = sorted(p.parent.name for p in (RAIZ / "plugins" / "exemplos").glob("*/linux.py"))


@pytest.mark.parametrize("plugin", PLUGINS_COM_SISTEMA)
def test_plugin_tem_as_duas_partes(plugin):
    """Quem tem linux.py tem windows.py com as mesmas funções e constantes públicas."""
    pasta = RAIZ / "plugins" / "exemplos" / plugin
    linux = {n for n in _definidos(pasta / "linux.py") if not n.startswith("_")}
    windows = {n for n in _definidos(pasta / "windows.py") if not n.startswith("_")}
    assert not linux - windows, f"{plugin}/windows.py não tem: {sorted(linux - windows)}"


# ---------------------------------------------------------------- instalador do Windows
def test_atlas_ps1_tem_os_comandos_do_atlas_sh():
    sh = (RAIZ / "atlas.sh").read_text(encoding="utf-8")
    ps1 = (RAIZ / "atlas.ps1").read_text(encoding="utf-8-sig")
    comandos = set(re.findall(r"^  (\w+)\)", sh, re.M))
    faltam = {c for c in comandos if f"'{c}'" not in ps1}
    assert comandos and not faltam, f"atlas.ps1 não tem: {sorted(faltam)}"


@pytest.mark.parametrize("arquivo", ["instalar.ps1", "atlas.ps1", "config/backup.ps1"])
def test_ps1_com_bom_para_os_acentos(arquivo):
    """O PowerShell 5.1 (o que vem no Windows) só lê acento certo em UTF-8 com BOM."""
    assert (RAIZ / arquivo).read_bytes().startswith(b"\xef\xbb\xbf")


def test_instalar_ps1_faz_o_que_o_instalar_sh_faz():
    ps1 = (RAIZ / "instalar.ps1").read_text(encoding="utf-8-sig")
    for coisa in ("requirements.txt", "requirements-windows.txt", "--no-deps openwakeword",
                  "download_models", "piper", "three.module.min.js", "claude-code", ".env.exemplo",
                  "plataforma.windows.instalar_app"):
        assert coisa in ps1, coisa
