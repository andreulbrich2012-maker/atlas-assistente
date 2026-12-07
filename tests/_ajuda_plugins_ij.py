"""Ajuda dos testes dos plugins 91–100 (Criar com IA e Personalizar): liga um plugin oficial
num Atlas de mentira (pasta de dados temporária, sem rede, sem mexer no sistema)."""
import subprocess
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"


class Amb:
    pass


def sem_rede(*_a, **_k):
    raise OSError("sem rede no teste")


def ligar(nome, tmp_path, monkeypatch, cidade="Curitiba, PR", config=None):
    """Liga o plugin com o sistema bloqueado (sem rede, subprocess falha) durante o ao_ligar."""
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "Ana", "cidade": cidade})
    monkeypatch.setattr(urllib.request, "urlopen", sem_rede)
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    car.descobrir()
    info = car.plugins[nome]
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio                          # todos do grupo vêm desligados
    run_real = subprocess.run
    monkeypatch.setattr(subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a[0] if a else [], 1, "", ""))
    try:
        if config:
            car.salvar_config(nome, config)
        r = car.ligar(nome, aceitar_permissoes=True)
        assert r.ok, (r.mensagem, info.erro)
    finally:
        monkeypatch.setattr(subprocess, "run", run_real)
    a = Amb()
    a.car, a.ilha, a.voz, a.info = car, ilha, voz, info
    a.m = sys.modules[f"atlas_plugins_{nome}.principal"]
    a.rodar = lambda ferramenta, **kw: car.registro.ferramentas[ferramenta].funcao(**kw)
    a.ferramentas = car.registro.ferramentas
    a.dados = tmp_path / "dados" / nome
    return a


def desligar(a):
    for info in a.car.plugins.values():
        if info.estado == mod.LIGADO:
            a.car._desligar(info)


class GSettingsFalso:
    """gsettings de mentira: guarda os valores num dicionário."""

    def __init__(self, valores: dict, chaves_extras=()):
        self.v = dict(valores)
        self.chamadas = []
        self.extras = set(chaves_extras)

    def __call__(self, *args):
        self.chamadas.append(args)
        if args[0] == "get":
            k = (args[1], args[2])
            return (k in self.v), (f"'{self.v[k]}'" if k in self.v else "")
        if args[0] == "set":
            self.v[(args[1], args[2])] = args[3]
            return True, ""
        if args[0] == "list-keys":
            return True, "\n".join([k for (s, k) in self.v if s == args[1]] + list(self.extras))
        return False, ""
