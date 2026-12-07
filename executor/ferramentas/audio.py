"""Volume do som (PipeWire, via wpctl): definir, subir, baixar, mudo."""
import re

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import rodar, tem

SAIDA = "@DEFAULT_AUDIO_SINK@"
PASSO = 10          # por cento, quando ele só diz "sobe o volume"
MAXIMO = 100        # teto pedido por voz (plugin "controle_pc" → configurações)


def ler_volume() -> tuple:
    """(volume em %, está no mudo?)"""
    r = rodar(["wpctl", "get-volume", SAIDA], 3)
    m = re.search(r"Volume:\s*([\d.]+)", r.stdout)
    if r.returncode != 0 or not m:
        raise RuntimeError("não consegui ler o volume")
    return round(float(m.group(1)) * 100), "MUTED" in r.stdout


def _definir(porcento: int):
    porcento = max(0, min(100, int(porcento)))
    rodar(["wpctl", "set-volume", SAIDA, f"{porcento / 100:.2f}"], 3).check_returncode()


def _mudo(valor: str):
    rodar(["wpctl", "set-mute", SAIDA, valor], 3).check_returncode()


def mudar_volume(acao: str, valor: int = None) -> Resultado:
    if not tem("wpctl"):
        return Resultado(False, "O controle de som não está instalado.")
    antes, mudo_antes = ler_volume()
    if acao == "definir":
        if valor is None:
            return Resultado(False, "Faltou dizer para quanto.")
        alvo = valor
    elif acao == "subir":
        alvo = antes + (valor or PASSO)
    else:
        alvo = antes - (valor or PASSO)
    alvo = max(0, min(MAXIMO, int(alvo)))
    _definir(alvo)
    if mudo_antes and alvo > 0:
        _mudo("0")              # quem pede para subir quer ouvir

    def desfazer():
        _definir(antes)
        if mudo_antes:
            _mudo("1")
        return Resultado(True, f"Voltei o volume para {antes} por cento.")

    return Resultado(True, f"Volume em {alvo} por cento.",
                     dados={"antes": antes, "agora": alvo}, desfazer=desfazer)


def _verificar_volume(resultado: Resultado, **_) -> bool:
    agora, _mudo_ = ler_volume()
    return abs(agora - resultado.dados["agora"]) <= 2


def ver_volume() -> Resultado:
    if not tem("wpctl"):
        return Resultado(False, "O controle de som não está instalado.")
    vol, mudo = ler_volume()
    msg = f"O volume está em {vol} por cento" + (", mas está no mudo." if mudo else ".")
    return Resultado(True, msg, dados={"volume": vol, "mudo": mudo}, verificado=True)


def mudo(ligar: bool) -> Resultado:
    if not tem("wpctl"):
        return Resultado(False, "O controle de som não está instalado.")
    _vol, antes = ler_volume()
    _mudo("1" if ligar else "0")

    def desfazer():
        _mudo("1" if antes else "0")
        return Resultado(True, "Voltei o som como estava.")

    return Resultado(True, "Som no mudo." if ligar else "Som de volta.",
                     dados={"mudo": ligar}, desfazer=desfazer)


def _verificar_mudo(ligar: bool, resultado: Resultado, **_) -> bool:
    return ler_volume()[1] == ligar


FERRAMENTAS = [
    Ferramenta(
        nome="mudar_volume",
        descricao="Muda o volume do som do PC. acao 'definir' usa valor em por cento (0 a 100); "
                  "'subir' e 'baixar' mudam 10 por cento, ou o valor dado.",
        parametros={
            "type": "object",
            "properties": {
                "acao": {"type": "string", "enum": ["definir", "subir", "baixar"]},
                "valor": {"type": "integer", "minimum": 0, "maximum": 100,
                          "description": "por cento"},
            },
            "required": ["acao"],
        },
        nivel=Nivel.LIVRE, funcao=mudar_volume, verificar=_verificar_volume,
        tempo_maximo=5, tags=["audio"]),
    Ferramenta(
        nome="ver_volume",
        descricao="Diz em quanto está o volume e se está no mudo.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=ver_volume, tempo_maximo=3, tags=["audio"]),
    Ferramenta(
        nome="mudo",
        descricao="Liga (ligar=true) ou desliga (ligar=false) o mudo do som do PC.",
        parametros={
            "type": "object",
            "properties": {"ligar": {"type": "boolean"}},
            "required": ["ligar"],
        },
        nivel=Nivel.LIVRE, funcao=mudo, verificar=_verificar_mudo,
        tempo_maximo=5, tags=["audio"]),
]
