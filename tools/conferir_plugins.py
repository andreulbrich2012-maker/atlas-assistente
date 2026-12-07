"""Confere os plugins oficiais um por um num Atlas de mentira (pasta temporária).

Para cada plugin: descobre, liga (aceitando as permissões), confere as ferramentas que ele
registrou (nome, descrição, parâmetros) e desliga. Não chama nenhuma ferramenta: nada toca o
PC, a internet paga, mensagens ou o ~/.atlas de verdade.

    QT_QPA_PLATFORM=offscreen nice -n 19 .venv/bin/python tools/conferir_plugins.py [nomes...]
"""
import os
import re
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from config import ajustes                  # noqa: E402
from executor.registro import Registro      # noqa: E402
from plugins.carregador import Carregador   # noqa: E402

OFICIAIS = RAIZ / "plugins" / "exemplos"
NOME_OK = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


def problemas_da_ferramenta(f) -> list:
    erros = []
    if not NOME_OK.match(f.nome):
        erros.append(f"nome ruim: {f.nome!r}")
    if not (f.descricao or "").strip():
        erros.append(f"{f.nome}: sem descrição")
    p = f.parametros or {}
    if p.get("type") != "object":
        erros.append(f"{f.nome}: parâmetros sem type=object")
    props = p.get("properties") or {}
    for obrig in p.get("required") or []:
        if obrig not in props:
            erros.append(f"{f.nome}: obrigatório {obrig!r} não está nas propriedades")
    for nome, esquema in props.items():
        if not isinstance(esquema, dict) or not (esquema.get("type") or esquema.get("enum")
                                                  or esquema.get("anyOf")):
            erros.append(f"{f.nome}.{nome}: parâmetro sem tipo")
    if not callable(f.funcao):
        erros.append(f"{f.nome}: sem função")
    return erros


def conferir(nome: str) -> tuple:
    base = Path(tempfile.mkdtemp(prefix="atlas_conferir_"))
    antes = ajustes.DADOS
    ajustes.DADOS = base
    car = None
    try:
        oficiais = base / "oficiais"
        # os plugins MCP usam a ponte da pasta vizinha qualquer_mcp
        for pasta in {nome, "qualquer_mcp"}:
            shutil.copytree(OFICIAIS / pasta, oficiais / pasta,
                            ignore=shutil.ignore_patterns("__pycache__"))
        registro = Registro(pasta_dados=base, modulos=[])
        car = Carregador(registro, pasta_plugins=base / "plugins", pasta_dados=base / "plugins_dados",
                         mostrar=lambda t: True, pastas_oficiais=[oficiais])
        car.descobrir()
        info = car.plugins.get(nome)
        if info is None:
            return "ERRO", ["não foi descoberto (plugin.toml?)"]
        avisos = list(getattr(info, "avisos", []) or [])
        res = car.ligar(nome, aceitar_permissoes=True)
        if not res.ok:
            if "Veja em Configurar" in (info.erro or ""):      # pede configuração: normal
                return "configurar", [info.erro] + avisos
            return "ERRO", [f"não ligou: {res.mensagem} | {info.erro}"] + avisos
        erros = []
        for fnome in info.ferramentas:
            f = registro.ferramentas.get(fnome)
            if f is None:
                erros.append(f"{fnome}: anunciada mas não registrada")
                continue
            erros += problemas_da_ferramenta(f)
        des = car.desligar(nome)
        if not des.ok and not info.obrigatorio:
            erros.append(f"não desligou: {des.mensagem}")
        return ("ERRO" if erros else "ok"), erros + [f"aviso: {a}" for a in avisos] + \
            [f"{len(info.ferramentas)} ferramentas"]
    except Exception:
        return "ERRO", [traceback.format_exc(limit=4)]
    finally:
        if car is not None:
            for i in list(car.plugins.values()):
                try:
                    car._desligar(i)
                except Exception:
                    pass
        ajustes.DADOS = antes
        shutil.rmtree(base, ignore_errors=True)


def main(nomes):
    nomes = nomes or sorted(p.name for p in OFICIAIS.iterdir() if (p / "plugin.toml").exists())
    ruins = 0
    for nome in nomes:
        estado, notas = conferir(nome)
        ruins += estado == "ERRO"
        print(f"[{estado}] {nome}: " + " | ".join(n.strip().replace("\n", " ⏎ ") for n in notas),
              flush=True)
    print(f"\n{len(nomes) - ruins} ok ou só pedindo configuração, {ruins} com erro, de {len(nomes)}")
    return 1 if ruins else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
