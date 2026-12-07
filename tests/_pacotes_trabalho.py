"""Ajuda comum dos testes dos pacotes de trabalho (grupo H: profissões).

    @pytest.fixture
    def amb(tmp_path, monkeypatch):
        yield from ligar("advogado", tmp_path, monkeypatch, config={"justica": "federal"})

amb.rodar("ferramenta", **args) chama a ferramenta; amb.ilha guarda o que foi mostrado;
amb.base é o _base do plugin (com a data fixa AGORA); amb.m é o principal.py.
"""
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"
AGORA = datetime(2026, 12, 7, 10, 0)          # segunda-feira, 10h


class Ambiente:
    pass


def ligar(nome, tmp_path, monkeypatch, config=None, agora=AGORA):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "Ana", "cidade": "Curitiba"})
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    r = car.ligar(nome, aceitar_permissoes=True)
    assert r.ok, (r.mensagem, car.plugins[nome].erro)
    m = sys.modules[f"atlas_plugins_{nome}.principal"]
    base = sys.modules[f"atlas_plugins_{nome}._base"]
    monkeypatch.setattr(base, "agora", lambda: agora)
    if config:
        m.plugin._contexto.configuracoes.update(config)
    a = Ambiente()
    a.car, a.m, a.base, a.ilha, a.voz = car, m, base, ilha, voz
    a.rodar = lambda ferramenta, **kw: car.registro.ferramentas[ferramenta].funcao(**kw)
    a.info = car.plugins[nome]
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def manifesto(nome):
    """O plugin.toml lido pelo carregador (sem ligar)."""
    info = mod.ler_manifesto(EXEMPLOS / nome, oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    return info
