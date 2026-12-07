"""Ajudante dos testes dos plugins de aparelhos (tv, navegador, celular, relogio, casa,
som_bluetooth, impressora, cameras): liga UM plugin oficial numa pasta temporária, com as
configurações que o teste quiser, sem mexer no ~/.atlas de verdade."""
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                     # noqa: E402
from executor.registro import Registro         # noqa: E402
from plugins import carregador as mod          # noqa: E402
from plugins.carregador import Carregador      # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"


class Ambiente:
    def __init__(self, nome, tmp_path, monkeypatch, config=None, mostrar=None):
        self.nome = nome
        self.mostrados = []
        monkeypatch.setattr(ajustes, "DADOS", tmp_path)
        self.prefs = {nome: {"ligado": True, "config": dict(config or {}),
                             "permissoes": ["internet", "arquivos", "tela", "controlar_pc"]}}
        monkeypatch.setattr(mod, "_prefs", lambda: self.prefs)
        oficiais = tmp_path / "oficiais"
        shutil.copytree(OFICIAIS / nome, oficiais / nome,
                        ignore=shutil.ignore_patterns("__pycache__", "config.json"))
        self.registro = Registro(pasta_dados=tmp_path, modulos=[])
        self.car = Carregador(self.registro, pasta_plugins=tmp_path / "plugins",
                              pasta_dados=tmp_path / "plugins_dados",
                              mostrar=mostrar or (lambda t: self.mostrados.append(t) or True),
                              pastas_oficiais=[oficiais])
        self.car.descobrir()
        self.info = self.car.plugins[nome]

    def ligar(self):
        r = self.car.ligar(self.nome, aceitar_permissoes=True)
        assert r.ok, r.mensagem
        return self

    @property
    def plugin(self):
        return self.info.objeto

    def usar(self, ferramenta, **args):
        return self.registro.executar(ferramenta, args)

    def configurar(self, **novas):
        self.prefs[self.nome]["config"].update(novas)
        self.car.sincronizar()

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)


def ambiente(nome, tmp_path, monkeypatch, config=None):
    return Ambiente(nome, tmp_path, monkeypatch, config).ligar()


def modulo(amb) -> dict:
    """As globais do principal.py do plugin (para os testes trocarem peças por falsas)."""
    p = amb.plugin
    funcoes = [*p._ao_ligar, *p._ao_desligar, *[f.funcao for f in p.ferramentas]]
    for f in funcoes:
        if f.__globals__.get("plugin") is p:
            return f.__globals__
    raise LookupError("não achei o módulo do plugin")
