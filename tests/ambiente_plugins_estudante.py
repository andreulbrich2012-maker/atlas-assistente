"""Ajuda dos testes dos plugins oficiais: um Atlas de mentira numa pasta temporária, só com
o plugin pedido (copiado de plugins/exemplos), sem rede e sem mexer no ~/.atlas de verdade.

    def test_x(tmp_path, monkeypatch):
        amb = Ambiente("redacao", tmp_path, monkeypatch)
        r = amb.usar("tema_de_redacao", ano=2019)
"""
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                      # noqa: E402
from executor.registro import Registro          # noqa: E402
from plugins import carregador as mod           # noqa: E402
from plugins.carregador import Carregador       # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"


class Ambiente:
    def __init__(self, nome, tmp_path, monkeypatch, modulos=(), ligar=True):
        self.nome = nome
        monkeypatch.setattr(ajustes, "DADOS", Path(tmp_path))
        oficiais = Path(tmp_path) / "oficiais"
        shutil.copytree(OFICIAIS / nome, oficiais / nome,
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.mostrados = []
        self.registro = Registro(pasta_dados=tmp_path, modulos=list(modulos))
        self.car = Carregador(self.registro, pasta_plugins=Path(tmp_path) / "plugins",
                              pasta_dados=Path(tmp_path) / "plugins_dados",
                              mostrar=lambda t: self.mostrados.append(t) or True,
                              pastas_oficiais=[oficiais])
        self.car.descobrir()
        self.resultado_ligar = self.car.ligar(nome, aceitar_permissoes=True) if ligar else None

    @property
    def info(self):
        return self.car.plugins[self.nome]

    @property
    def modulo(self):
        return sys.modules[f"{mod._pacote(self.nome)}.principal"]

    @property
    def plugin(self):
        return self.info.objeto

    def usar(self, _ferramenta, **args):
        return self.registro.executar(_ferramenta, args)

    def configurar(self, **valores):
        r = self.car.salvar_config(self.nome, {**self.car.config_de(self.nome), **valores})
        assert r.ok, r.mensagem

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)
