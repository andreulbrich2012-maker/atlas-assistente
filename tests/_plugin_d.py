"""Ajudante dos testes dos plugins do grupo D ("para todo mundo"): liga UM plugin oficial de
plugins/exemplos num Atlas de mentira (pasta temporária, sem rede, sem ilha de verdade)."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"


class Ambiente:
    def __init__(self, car, nome, ilha, voz):
        self.car, self.nome, self.ilha, self.voz = car, nome, ilha, voz
        self.m = sys.modules[f"atlas_plugins_{nome}.principal"]
        self.info = car.plugins[nome]

    @property
    def ferramentas(self) -> dict:
        return {n: f for n, f in self.car.registro.ferramentas.items() if "plugin" in f.tags}

    def rodar(self, _ferramenta, **kw):
        return self.car.registro.ferramentas[_ferramenta].funcao(**kw)

    def configurar(self, **valores):
        atual = dict(self.info.objeto.configuracoes)
        atual.update(valores)
        self.info.objeto._mudar_configuracoes(atual)

    def desligar(self):
        for info in self.car.plugins.values():
            if info.estado == mod.LIGADO:
                self.car._desligar(info)


def ligar(nome, tmp_path, monkeypatch, usuario=None, antes=None) -> Ambiente:
    """antes(modulo) roda depois do import e antes do teste (para trocar rede/processos)."""
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: usuario or {"nome": "Ana",
                                                            "cidade": "Florianópolis, SC"})
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    res = car.ligar(nome, aceitar_permissoes=True)
    assert res.ok, (res.mensagem, car.plugins[nome].erro)
    amb = Ambiente(car, nome, ilha, voz)
    if antes:
        antes(amb.m)
    return amb


def manifesto(nome):
    info = mod.ler_manifesto(EXEMPLOS / nome, oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio, "plugins novos vêm desligados"
    assert info.para and info.exemplos and info.descricao
    return info
