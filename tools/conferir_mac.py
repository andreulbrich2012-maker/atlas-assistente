"""Conferência do Atlas num Mac sem tela, microfone nem permissões (o runner do GitHub).

Importa todas as partes de plataforma/mac e chama o que não precisa de permissão: se algo
quebrar só no macOS (nome de função, biblioteca faltando, saída de comando diferente), aparece
aqui. Rodar:  python tools/conferir_mac.py
"""
import importlib
import json
import pkgutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

falhas = []


def conferir(nome, funcao, valida=lambda v: True):
    try:
        valor = funcao()
        ok = valida(valor)
        print(f"{'ok ' if ok else 'ERRO'} {nome}: {str(valor)[:100]}")
        if not ok:
            falhas.append(nome)
    except Exception as e:          # noqa: BLE001
        print(f"ERRO {nome}: {type(e).__name__}: {e}")
        falhas.append(nome)


def main() -> int:
    import plataforma
    assert plataforma.SISTEMA == "mac", plataforma.SISTEMA
    import plataforma.mac as pm
    for m in pkgutil.iter_modules(pm.__path__):
        conferir(f"importa plataforma.mac.{m.name}",
                 lambda n=m.name: importlib.import_module(f"plataforma.mac.{n}").__name__)

    from plataforma import apps, audio, energia, janelas, sensores, servico, sistema
    conferir("pasta de Documentos", lambda: sistema.pasta_usuario("DOCUMENTS"))
    conferir("pasta de config", lambda: sistema.pasta_config("atlas"))
    conferir("memória", sistema.memoria_kb, lambda v: v[0] > 0)
    conferir("CPU", sistema.cpu_tempos, lambda v: v[0] > 0)
    conferir("ligado há", sistema.ligado_ha, lambda v: v > 0)
    conferir("IPs", sistema.enderecos_ipv4, lambda v: isinstance(v, list))
    conferir("processos", lambda: len(list(sistema.processos_do_usuario())), lambda v: v > 0)
    conferir("apps instalados", lambda: [a["nome"] for a in apps.listar_apps()][:8],
             lambda v: len(v) > 0)
    conferir("acha a Calculadora", lambda: [a["id"] for a in apps.listar_apps()
                                            if "calculator" in a["nomes"]], lambda v: len(v) > 0)
    conferir("sensores", lambda: sensores.Sensores().leitura(), lambda v: v["nucleos"] > 0)
    conferir("tempo parado", energia.segundos_parado)
    conferir("serviço (sem instalar)", lambda: servico.ler_props(servico.UNIDADE))
    conferir("janelas: Estado", lambda: json.loads(janelas.chamar("Estado")),
             lambda v: len(v["monitores"]) >= 1)
    conferir("janelas: ListarJanelas", lambda: json.loads(janelas.chamar("ListarJanelas")),
             lambda v: isinstance(v, list))
    conferir("área de transferência", lambda: janelas.chamar("CopiarArea", "oi do Atlas")
             and janelas.chamar("LerArea"), lambda v: v == "oi do Atlas")
    conferir("volume", audio.ler_volume)
    conferir("fila pesada", lambda: sistema.fila_pesada(["echo", "oi"]))

    from plataforma import configuracoes
    conferir("tema (gsettings)", lambda: configuracoes.gsettings(
        "get", "org.gnome.desktop.interface", "color-scheme"), lambda v: v[0])
    from plataforma import tela
    conferir("ajudante da tela", tela.comando_ajudante, lambda v: Path(v[0][1]).exists())

    print("\nFalhas:", falhas or "nenhuma")
    # volume pode falhar sem placa de som no runner: não derruba a conferência
    return 1 if [f for f in falhas if f not in ("volume", "tempo parado")] else 0


if __name__ == "__main__":
    sys.exit(main())
