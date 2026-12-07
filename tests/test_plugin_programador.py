"""Pacote Programador (plugins/exemplos/programador): git num repositório de verdade (tmp),
testes com subprocesso falso, GitHub com respostas gravadas, erro copiado falso."""
import subprocess

import pytest

from _pacotes_trabalho import ligar, manifesto


def git(pasta, *args):
    subprocess.run(["git", "-c", "user.name=Teste", "-c", "user.email=t@t", *args], cwd=pasta,
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    pasta = tmp_path / "meuapp"
    pasta.mkdir()
    git(pasta, "init", "-q", "-b", "main")
    (pasta / "a.py").write_text("print(1)\n")
    git(pasta, "add", "a.py")
    git(pasta, "commit", "-q", "-m", "Primeiro commit")
    git(pasta, "remote", "add", "origin", "git@github.com:fulano/meuapp.git")
    return pasta


@pytest.fixture
def amb(tmp_path, monkeypatch, repo):
    yield from ligar("programador", tmp_path, monkeypatch, config={"projetos": f"{repo}, ~/nada"})


def test_manifesto():
    info = manifesto("programador")
    assert info.para == ["programador"] and set(info.permissoes) == {"arquivos", "internet"}
    login = [c for c in info.configuracoes if c["tipo"] == "login"]
    assert login and login[0]["servico"] == "github"


def test_git_situacao(amb, repo):
    r = amb.rodar("dev_git_situacao")
    assert r.ok and r.mensagem.startswith("meuapp, branch main, tudo commitado.")
    assert "Último commit: Primeiro commit (há" in r.mensagem
    (repo / "a.py").write_text("print(2)\n")
    (repo / "b.py").write_text("x\n")
    r = amb.rodar("dev_git_situacao", projeto="meuapp")
    assert "1 arquivo mudado, 1 novo fora do git" in r.mensagem


def test_sem_projeto(amb, tmp_path):
    assert not amb.rodar("dev_git_situacao", projeto="inexistente").ok
    amb.m.plugin._contexto.configuracoes["projetos"] = ""
    r = amb.rodar("dev_commits")
    assert not r.ok and "Configurar" in r.mensagem
    (tmp_path / "solto").mkdir()
    assert "não é um repositório" in amb.rodar("dev_git_situacao", projeto=str(tmp_path / "solto")).mensagem


def test_commits(amb):
    r = amb.rodar("dev_commits", quantos=2)
    assert r.mensagem.startswith("Primeiro commit (Teste, há")


SAIDA_PYTEST = """..F.
=================================== FAILURES ===================================
____________________________ test_soma ____________________________
    def test_soma():
>       assert soma(2, 2) == 5
E       assert 4 == 5
=========================== short test summary info ============================
FAILED tests/test_x.py::test_soma - assert 4 == 5
1 failed, 3 passed in 0.12s
"""


def test_rodar_testes_e_pegar_erro(amb, repo, monkeypatch):
    (repo / "tests").mkdir()
    chamados = []
    original = amb.m.rodar

    def falso(cmd, pasta, tempo=20):
        if "pytest" in cmd:
            chamados.append((cmd, tempo))
            return 1, SAIDA_PYTEST
        return original(cmd, pasta, tempo)
    monkeypatch.setattr(amb.m, "rodar", falso)
    r = amb.rodar("dev_rodar_testes")
    assert not r.ok and r.mensagem == "Testes de meuapp: 3 passaram e 1 falharam. Primeira falha: test_soma."
    assert chamados[0][0][:3] == ["nice", "-n", "15"] and chamados[0][1] == 300
    assert amb.ilha[-1].startswith("❌ meuapp")
    e = amb.rodar("dev_pegar_erro", origem="ultimo_teste")
    assert "assert 4 == 5" in e.dados["erro"]


def test_resumos(amb):
    m = amb.m
    assert m.resumo_testes("Tests:       2 failed, 10 passed, 12 total", 1) == "10 passaram e 2 falharam"
    assert m.resumo_testes("test result: FAILED. 4 passed; 1 failed;", 101) == "4 passaram e 1 falharam"
    assert m.resumo_testes("", 124) == "o tempo acabou antes de terminar"
    assert m.resumo_testes("ok", 0) == "tudo passou"


def test_sem_testes(amb):
    assert "Não achei como rodar" in amb.rodar("dev_rodar_testes").mensagem


TRACE = """bla bla
Traceback (most recent call last):
  File "x.py", line 1, in <module>
    import foo
ModuleNotFoundError: No module named 'foo'
"""


def test_erro_copiado(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "ler_copiado", lambda: "")
    assert not amb.rodar("dev_pegar_erro").ok
    monkeypatch.setattr(amb.m, "ler_copiado", lambda: "log antigo\nTraceback (most recent call last):\nVelho\n" + TRACE)
    r = amb.rodar("dev_pegar_erro")
    assert r.dados["erro"].startswith("Traceback") and r.dados["erro"].count("Traceback") == 1
    assert "No module named 'foo'" in r.mensagem
    assert len(amb.m.trecho_do_erro("Error " + "x" * 5000)) <= 1501


class GitHub:
    def __init__(self):
        self.urls, self.modo = [], "ok"

    def __call__(self, url, token=None):
        self.urls.append((url, token))
        if self.modo == "offline":
            raise SemInternetFalsa()
        if "/pulls" in url:
            return [{"number": 12, "title": "Arruma login"}, {"number": 9, "title": "Tema escuro"}]
        if "/issues" in url:
            return [{"number": 12, "title": "Arruma login", "pull_request": {}},
                    {"number": 3, "title": "Trava ao abrir"}]
        if "/actions/runs" in url:
            return {"workflow_runs": [{"name": "Testes", "head_branch": "main",
                                       "status": "completed", "conclusion": "failure"}]}
        raise AssertionError(url)


class SemInternetFalsa(Exception):
    pass


def test_github(amb, monkeypatch):
    gh = GitHub()
    monkeypatch.setattr(amb.m, "baixar", gh)
    monkeypatch.setattr(amb.m, "SemInternet", SemInternetFalsa)
    r = amb.rodar("dev_github", o_que="prs")
    assert r.mensagem == "fulano/meuapp: 2 pull requests abertos. #12 Arruma login; #9 Tema escuro."
    assert gh.urls[0][0].startswith("https://api.github.com/repos/fulano/meuapp/pulls") and gh.urls[0][1] is None
    assert amb.rodar("dev_github", o_que="issues").mensagem == "fulano/meuapp: 1 issue aberta. #3 Trava ao abrir."
    assert amb.rodar("dev_github", o_que="ci", projeto="outro/repo").mensagem == \
        "O último CI de outro/repo (Testes, branch main) falhou."
    gh.modo = "offline"
    assert "sem internet" in amb.rodar("dev_github", o_que="prs").mensagem


def test_branch_com_ponto_e_tempo_esgotado(amb, repo, monkeypatch):
    git(repo, "checkout", "-q", "-b", "release-1.2")
    assert amb.rodar("dev_git_situacao").mensagem.startswith("meuapp, branch release-1.2, ")

    def demorou(*a, **k):
        raise subprocess.TimeoutExpired(["x"], 1, output=b"meio caminho")
    monkeypatch.setattr(amb.m.subprocess, "run", demorou)
    cod, saida = amb.m.rodar(["x"], repo, 1)
    assert cod == 124 and saida.startswith("meio caminho\n") and "b'" not in saida


def test_pasta_do_projeto_que_nao_existe(amb, tmp_path):
    cod, saida = amb.m.rodar(["git", "status"], tmp_path / "sumiu")
    assert cod == 127 and "não existe" in saida
