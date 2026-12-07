"""Camada de plataforma: as três implementações têm tudo o que a interface usa, e fora de
plataforma/ ninguém chama comando do Linux direto.

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_plataforma.py
As do Windows e do Mac são conferidas lendo o código (ast); as partes do Mac que não dependem
do macOS (leitores de saída, teclas) também rodam aqui.
"""
import ast
import re
import sys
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
@pytest.mark.parametrize("sistema", ["linux", "windows", "mac"])
def test_implementacao_completa(area, sistema):
    arquivo = PLAT / sistema / f"{area}.py"
    assert arquivo.exists(), f"falta plataforma/{sistema}/{area}.py"
    faltam = _usados(area) - _definidos(arquivo)
    assert not faltam, f"plataforma/{sistema}/{area}.py não tem: {sorted(faltam)}"


@pytest.mark.parametrize("sistema", ["windows", "mac"])
def test_compila(sistema):
    for arq in (PLAT / sistema).glob("*.py"):
        compile(arq.read_text(encoding="utf-8"), str(arq), "exec")


def test_carrega_a_do_proprio_sistema():
    import sys
    import plataforma
    from plataforma import sistema
    esperado = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
    assert plataforma.SISTEMA == esperado and sistema._m.__name__ == f"plataforma.{esperado}.sistema"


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
        if rel.startswith("plugins/exemplos/") and arq.name in ("linux.py", "mac.py"):
            continue                  # a parte só do Linux/Mac de um plugin (com o windows.py ao lado)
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
@pytest.mark.parametrize("sistema", ["windows", "mac"])
def test_faz_todos_os_metodos_da_extensao(sistema):
    """Todo método que a extensão do GNOME publica tem a versão do Windows e a do Mac."""
    ext = (RAIZ / "config" / "gnome-extensao" / "atlas-ilha@atlas" / "extension.js").read_text(
        encoding="utf-8")
    metodos = set(re.findall(r'<method name="(\w+)"', ext))
    codigo = (PLAT / sistema / "janelas.py").read_text(encoding="utf-8")
    faltam = {m for m in metodos if f'"{m}"' not in codigo}
    assert metodos and not faltam, f"o {sistema} não faz: {sorted(faltam)}"


SO_NO_LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="usa a do Linux")


@SO_NO_LINUX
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
@pytest.mark.parametrize("outro", ["windows.py", "mac.py"])
def test_plugin_tem_as_tres_partes(plugin, outro):
    """Quem tem linux.py tem windows.py e mac.py com as mesmas funções e constantes públicas."""
    pasta = RAIZ / "plugins" / "exemplos" / plugin
    linux = {n for n in _definidos(pasta / "linux.py") if not n.startswith("_")}
    assert (pasta / outro).exists(), f"falta {plugin}/{outro}"
    dele = {n for n in _definidos(pasta / outro) if not n.startswith("_")}
    assert not linux - dele, f"{plugin}/{outro} não tem: {sorted(linux - dele)}"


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


# ---------------------------------------------------------------- Mac (o que dá para testar aqui)
def test_mac_entende_as_teclas():
    from plataforma.mac import atalhos as m
    assert m.para_pynput("<Control><Alt>a") == "<ctrl>+<alt>+a"
    assert m.para_pynput("<Super><Shift>m") == "<cmd>+<shift>+m"
    assert m.para_pynput("Home") == "<home>" and m.para_pynput("F9") == "<f9>"
    assert m.para_pynput("<Hiper>x") is None and m.para_pynput("Ç") is None
    from plataforma import atalhos
    assert all(atalhos.tecla_valida(t) for t in m.TECLAS_PADRAO.values())


def test_mac_le_o_launchctl():
    from plataforma.mac import servico as s
    saida = "com.atlas.Atlas = {\n\tactive count = 1\n\tstate = running\n\tpid = 4321\n}\n"
    assert s.interpretar_print(saida) == {"state": "running", "pid": "4321"}
    assert s.comando("com_o_pc", s.UNIDADE)[:2] == ["launchctl", "enable"]
    assert s.comando("ligar", s.UNIDADE)[-1] == "ligar"


def test_mac_le_som_e_bluetooth():
    from plataforma.mac import dispositivos as d
    texto = ('{"name": "Alto-falantes do MacBook", "type": "output", "id": "73"}\n'
             '{"name": "Fone JBL", "type": "output", "id": "91"}\n')
    assert d.ler_saidas(texto, "Fone JBL") == [
        {"id": "73", "nome": "Alto-falantes do MacBook", "padrao": False},
        {"id": "91", "nome": "Fone JBL", "padrao": True}]
    pareados = d.ler_aparelhos('[{"address": "aa-bb-cc-dd-ee-ff", "name": "Fone JBL"}]')
    assert pareados == [{"mac": "AA:BB:CC:DD:EE:FF", "nome": "Fone JBL"}]


def test_mac_gsettings_no_formato_certo(monkeypatch):
    from plataforma.mac import configuracoes as c
    monkeypatch.setattr(c, "_escuro", lambda: True)
    assert c.gsettings("get", "org.gnome.desktop.interface", "color-scheme") == (True, "'prefer-dark'")
    ok, motivo = c.gsettings("set", "org.gnome.desktop.a11y.interface", "high-contrast", "true")
    assert not ok and "Ajustes do Sistema" in motivo
    assert not c.gsettings("get", "org.gnome.desktop.interface", "nao-existe")[0]


def test_mac_fila_pesada_trava_e_roda(tmp_path):
    import subprocess
    import sys
    trava = tmp_path / "trava"
    r = subprocess.run([sys.executable, str(PLAT / "mac" / "fila.py"), str(trava), "echo", "oi"],
                       capture_output=True, text=True, timeout=10)
    assert r.returncode == 0 and r.stdout.strip() == "oi" and trava.exists()


# ---------------------------------------------------------------- instalador do Mac
def test_atlas_mac_tem_os_comandos_do_atlas_sh():
    sh = (RAIZ / "atlas.sh").read_text(encoding="utf-8")
    mac = (RAIZ / "atlas_mac.sh").read_text(encoding="utf-8")
    comandos = set(re.findall(r"^  (\w+)\)", sh, re.M))
    faltam = {c for c in comandos if not re.search(rf"^  {c}\)", mac, re.M)}
    assert comandos and not faltam, f"atlas_mac.sh não tem: {sorted(faltam)}"


def test_instalar_mac_faz_o_que_o_instalar_sh_faz():
    sh = (RAIZ / "instalar_mac.sh").read_text(encoding="utf-8")
    for coisa in ("requirements.txt", "requirements-mac.txt", "--no-deps openwakeword",
                  "download_models", "instalar_local.sh piper", "three.module.min.js",
                  "claude-code", ".env.exemplo", "plataforma.mac.instalar_app"):
        assert coisa in sh, coisa
    assert "sudo" not in sh.replace("sem sudo", "").replace("Sem sudo", "")


def test_mac_app_e_agente_do_launchd():
    from plataforma.mac import instalar_app as i
    ag = i.agente(Path("/Users/x/Atlas"))
    assert ag["Label"] == "com.atlas.Atlas" and ag["RunAtLoad"]
    assert ag["ProgramArguments"] == ["/Users/x/Atlas/atlas_mac.sh"]
    assert ag["KeepAlive"] == {"SuccessfulExit": False}
    assert "atlas_mac.sh' ajustes" in i.lancador(Path("/Users/x/Atlas"))
    assert i.info_plist()["CFBundleExecutable"] == "Atlas"
