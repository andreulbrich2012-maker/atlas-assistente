"""Testes do "mouse do Atlas" (a gotinha só visual que vai aonde o Atlas vai clicar).

- executor/ferramentas/cursor.py contra a extensão do GNOME FALSA num D-Bus privado
  (a mesma de test_janelas.py: nada toca na sessão real);
- o JS da extensão: interface, sintaxe (node --check) e a matemática do caminho (trajeto.js,
  que não depende do GNOME) rodando de verdade no node.

    PYTHONPATH=. python -m pytest tests/test_cursor.py -q
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.ferramentas import cursor, janelas  # noqa: E402

PASTA_EXT = RAIZ / "config/gnome-extensao/atlas-ilha@atlas"
EXTENSAO = PASTA_EXT / "extension.js"
FALSA = Path(__file__).resolve().parent / "_extensao_janelas_falsa.py"


def _tem_gi_do_sistema() -> bool:
    try:
        return subprocess.run(["/usr/bin/python3", "-c", "from gi.repository import Gio"],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _tem_qtdbus() -> bool:
    import importlib.util
    return importlib.util.find_spec("PySide6.QtDBus") is not None


precisa_dbus = pytest.mark.skipif(
    shutil.which("dbus-daemon") is None or not _tem_gi_do_sistema() or not _tem_qtdbus(),
    reason="sem dbus-daemon, sem gi no python3 do sistema ou sem PySide6")
precisa_node = pytest.mark.skipif(shutil.which("node") is None, reason="sem node")


@pytest.fixture(autouse=True)
def isolar(monkeypatch):
    monkeypatch.setattr(janelas, "ENDERECO", None)


@pytest.fixture
def barramento():
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--print-address", "--nofork"],
                              stdout=subprocess.PIPE, text=True)
    try:
        yield daemon.stdout.readline().strip()
    finally:
        daemon.terminate()
        daemon.wait(5)


def _ligar_falsa(endereco, pasta, antiga=False):
    arq = pasta / "janelas.json"
    arq.write_text("[]")
    cmd = ["/usr/bin/python3", str(FALSA), endereco, str(arq)] + (["--antiga"] if antiga else [])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "pronto"
    return proc


# ----------------------------------------------------------------- Python <-> D-Bus
@precisa_dbus
def test_ir_devolve_a_duracao_em_segundos(barramento, tmp_path, monkeypatch):
    proc = _ligar_falsa(barramento, tmp_path)
    monkeypatch.setattr(janelas, "ENDERECO", barramento)
    try:
        assert cursor.ir(640, 360) == pytest.approx(0.82)              # 600 ms + clique
        assert cursor.ir(10.6, -3, clicar=False) == pytest.approx(0.6)  # arredonda, aceita negativo
        cursor.esconder()
    finally:
        proc.terminate()
        proc.wait(5)


@precisa_dbus
def test_sem_extensao_devolve_zero(barramento, monkeypatch):
    monkeypatch.setattr(janelas, "ENDERECO", barramento)   # barramento vazio: ninguém responde
    assert cursor.ir(100, 100) == 0.0
    cursor.esconder()                                      # não levanta erro


@precisa_dbus
def test_extensao_antiga_devolve_zero(barramento, tmp_path, monkeypatch):
    proc = _ligar_falsa(barramento, tmp_path, antiga=True)  # sem CursorIr (UnknownMethod)
    monkeypatch.setattr(janelas, "ENDERECO", barramento)
    try:
        assert cursor.ir(100, 100) == 0.0
        cursor.esconder()
    finally:
        proc.terminate()
        proc.wait(5)


def test_qualquer_erro_vira_zero(monkeypatch):
    def quebra(*_a):
        raise RuntimeError("gnome-shell travado")
    monkeypatch.setattr(janelas, "chamar", quebra)
    assert cursor.ir(1, 2) == 0.0
    cursor.esconder()
    monkeypatch.setattr(janelas, "chamar", lambda *_a: None)
    assert cursor.ir(1, 2) == 0.0


# ----------------------------------------------------------------- o JS da extensão
def test_interface_do_cursor():
    texto = EXTENSAO.read_text()
    xml = re.search(r"const INTERFACE = `(.*?)`;", texto, re.S).group(1)
    ir = re.search(r'<method name="CursorIr">(.*?)</method>', xml, re.S).group(1)
    tipos = re.findall(r'<arg type="(\w+)" direction="(in|out)"', ir)
    assert tipos == [("i", "in"), ("i", "in"), ("b", "in"), ("u", "out")]
    assert '<method name="CursorEsconder"/>' in xml
    for metodo in ("CursorIr", "CursorEsconder"):
        assert re.search(rf"^    {metodo}\(", texto, re.M), f"falta {metodo} no ServicoIlha"
    assert "from './cursor.js'" in texto
    js = (PASTA_EXT / "cursor.js").read_text()
    # só visual: nada de mexer no ponteiro real nem injetar eventos
    for proibido in ("VirtualInputDevice", "create_virtual_device", "warp_pointer",
                     "notify_button", "notify_absolute_motion", "Clutter.InputDevice"):
        assert proibido not in js
    assert "reactive: false" in js
    # o instalador copia os módulos novos junto
    assert '"$ORIGEM"/*.js' in (RAIZ / "config/instalar_extensao.sh").read_text()


@precisa_node
@pytest.mark.parametrize("nome", ["extension", "cursor", "trajeto"])
def test_js_valido(nome, tmp_path):
    for f in PASTA_EXT.glob("*.js"):       # .mjs: o node lê como ESM, igual ao GNOME 45+
        (tmp_path / f"{f.stem}.mjs").write_text(f.read_text())
    r = subprocess.run(["node", "--check", str(tmp_path / f"{nome}.mjs")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr


SIMULACAO = r"""
import {planejar, posicao, duracaoFitts, suavizar} from './trajeto.mjs';
let semente = 12345;
const aleatorio = () => (semente = (semente * 1103515245 + 12345) % 2147483648) / 2147483648;
const casos = [];
for (let i = 0; i < 600; i++) {
    const de = [aleatorio() * 3840, aleatorio() * 1080];
    const para = [aleatorio() * 3840, aleatorio() * 1080];
    const plano = planejar(de, para, aleatorio);
    const d = Math.hypot(para[0] - de[0], para[1] - de[1]);
    const n = 200, pts = [];
    for (let k = 0; k <= n; k++)
        pts.push(posicao(plano, plano.duracao * k / n));
    // maior afastamento da reta
    const ux = (para[0] - de[0]) / d, uy = (para[1] - de[1]) / d;
    const fora = Math.max(...pts.map(p => Math.abs((p[0] - de[0]) * uy - (p[1] - de[1]) * ux)));
    // quanto passou do alvo (projeção além dele)
    const alem = Math.max(...pts.map(p => (p[0] - para[0]) * ux + (p[1] - para[1]) * uy));
    const vel = [];
    for (let k = 1; k <= n; k++)
        vel.push(Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
    casos.push({d, duracao: plano.duracao, segs: plano.segmentos.length, fora, alem,
        inicio: pts[0], fim: pts[n], de, para,
        vel_ini: vel.slice(0, 10).reduce((a, b) => a + b) / 10,
        vel_meio: vel.slice(90, 110).reduce((a, b) => a + b) / 20,
        vel_fim: vel.slice(-10).reduce((a, b) => a + b) / 10});
}
console.log(JSON.stringify({casos,
    fitts: [10, 100, 400, 1000, 3000].map(d => duracaoFitts(d, () => 0.5)),
    parado: planejar([5, 5], [5.5, 5.5]).duracao,
    suave: [0, 0.5, 1].map(suavizar)}));
"""


@precisa_node
def test_caminho_humano(tmp_path):
    (tmp_path / "trajeto.mjs").write_text((PASTA_EXT / "trajeto.js").read_text())
    (tmp_path / "sim.mjs").write_text(SIMULACAO)
    r = subprocess.run(["node", str(tmp_path / "sim.mjs")], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    res = json.loads(r.stdout)

    assert res["fitts"] == sorted(res["fitts"])                 # mais longe, mais demora...
    assert res["fitts"][0] == 450 and res["fitts"][-1] == 1000  # ...entre 450 e 1000 ms
    assert res["parado"] == 0
    assert res["suave"] == [0, 0.5, 1]

    casos = [c for c in res["casos"] if c["d"] > 150]
    for c in res["casos"]:
        assert 450 <= c["duracao"] <= 1000
        # começa onde estava e termina EXATAMENTE no alvo (sem tremor no fim)
        assert c["inicio"] == pytest.approx(c["de"], abs=1e-6)
        assert c["fim"] == pytest.approx(c["para"], abs=1e-6)
    for c in casos:
        assert c["fora"] > min(0.03 * c["d"], 20)        # não é reto (o desvio tem teto)
        assert c["fora"] < 0.35 * c["d"] + 5             # mas também não dá volta no mundo
        assert c["vel_ini"] < c["vel_meio"] > c["vel_fim"]  # devagar, rápido, freia
    passou = [c for c in casos if c["segs"] == 2]
    assert 0.2 < len(passou) / len(casos) < 0.4          # ~30% passa do alvo e volta
    for c in passou:
        assert 2 < c["alem"] <= 40
