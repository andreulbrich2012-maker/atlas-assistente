"""Ajudante dos testes dos plugins de Diversão (grupo G do catálogo).

Monta um Atlas de mentira numa pasta temporária: copia só os plugins oficiais pedidos, cria um
Registro sem os módulos do núcleo e um Carregador, e liga os plugins (aceitando as permissões).
Nada toca o ~/.atlas de verdade nem a internet.
"""
import shutil
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                  # noqa: E402
from executor.registro import Registro      # noqa: E402
from plugins.carregador import Carregador   # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"
FIX = RAIZ / "tests" / "fixtures" / "diversao"


class Ambiente:
    def __init__(self, *nomes, modulos=(), ligar=True):
        self.base = Path(tempfile.mkdtemp(prefix="atlas_diversao_"))
        self._antes = ajustes.DADOS
        ajustes.DADOS = self.base
        oficiais = self.base / "oficiais"
        for nome in nomes:
            shutil.copytree(OFICIAIS / nome, oficiais / nome,
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.na_ilha = []
        self.registro = Registro(pasta_dados=self.base, modulos=list(modulos))
        self.car = Carregador(self.registro, pasta_plugins=self.base / "plugins",
                              pasta_dados=self.base / "plugins_dados",
                              mostrar=lambda t: self.na_ilha.append(t) or True,
                              pastas_oficiais=[oficiais])
        self.car.descobrir()
        if ligar:
            for nome in nomes:
                res = self.car.ligar(nome, aceitar_permissoes=True)
                assert res.ok, (nome, res.mensagem, self.car.plugins[nome].erro)

    def plugin(self, nome):
        return self.car.plugins[nome].objeto

    def usar(self, _ferramenta, **args):
        return self.registro.executar(_ferramenta, args)

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)
        ajustes.DADOS = self._antes
        shutil.rmtree(self.base, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.fechar()


def conferir_manifesto(car, nome, ferramentas, permissoes=()):
    """O básico do pacote: oficial, não obrigatório, descrição, exemplos, para, sem dobro."""
    info = car.plugins[nome]
    assert info.oficial and not info.obrigatorio, nome
    assert info.estado == "ligado", info.erro
    assert len(info.descricao) > 30
    assert 3 <= len(info.exemplos) <= 5
    assert info.para
    assert sorted(info.permissoes) == sorted(permissoes)
    assert set(info.ferramentas) == set(ferramentas), set(info.ferramentas) ^ set(ferramentas)
