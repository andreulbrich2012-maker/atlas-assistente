"""Tema do assistente: o jeito inteiro dele (como se chama, a palavra que o acorda e o visual).

"atlas" é o normal: "Ei, Atlas", a ilha com o bonequinho. Um plugin de tema (por exemplo o
Jarvis) troca tudo de uma vez com mudar("jarvis") e volta com mudar("atlas") ao desligar.
Quem precisa reagir (o núcleo: detector da palavra, orbe e ilha) se cadastra em ouvir().
Pode ser chamado de qualquer thread; os ouvintes cuidam de levar para a thread da tela.
"""
import logging
import threading
from pathlib import Path

log = logging.getLogger("atlas.tema")


def _achar_modelo(nome: str):
    """Primeiro o treinado aqui (modelos/), senão o que vem dentro do openWakeWord."""
    from config import ajustes
    proprio = ajustes.MODELOS / nome
    return proprio if proprio.exists() else _modelo_openwakeword(nome)


def _modelo_openwakeword(nome: str):
    """Um modelo que já vem dentro do openWakeWord (ex.: hey_jarvis_v0.1.onnx)."""
    try:
        import openwakeword
        caminho = Path(openwakeword.__file__).parent / "resources" / "models" / nome
        return caminho if caminho.exists() else None
    except Exception:
        return None


# nome: o que ele diz ser; chamado: como acordar; modelo: None = o "Ei, Atlas" treinado aqui;
# visual: "ilha" (bonequinho) ou "orbe" (a esfera do começo do Atlas, só durante a conversa)
TEMAS = {
    "atlas": {"nome": "Atlas", "chamado": "Ei, Atlas", "modelo": None, "limiar": None,
              "visual": "ilha"},
    # "Ei, Jarvis" treinado aqui (fala de brasileiro) quando existir; senão o "Hey Jarvis" pronto
    # do openWakeWord, que só entende a pronúncia em inglês
    "jarvis": {"nome": "Jarvis", "chamado": "Ei, Jarvis", "modelo": ["ei_jarvis.onnx",
               "hey_jarvis_v0.1.onnx"], "limiar": 0.5, "visual": "orbe"},
}

_trava = threading.Lock()
_atual = "atlas"
_ouvintes = []


def atual() -> str:
    return _atual


def info(nome: str | None = None) -> dict:
    return dict(TEMAS.get(nome or _atual, TEMAS["atlas"]))


def caminho_modelo(nome: str | None = None):
    """O arquivo do modelo da palavra de ativação do tema (None = o padrão do Atlas)."""
    arquivos = info(nome)["modelo"] or []
    for arquivo in [arquivos] if isinstance(arquivos, str) else arquivos:
        caminho = _achar_modelo(arquivo)
        if caminho is not None:
            return caminho
    return None


def ouvir(funcao):
    """funcao(nome_do_tema) roda a cada troca de tema."""
    with _trava:
        _ouvintes.append(funcao)
    return funcao


def mudar(nome: str) -> bool:
    global _atual
    if nome not in TEMAS:
        return False
    with _trava:
        if nome == _atual:
            return True
        _atual = nome
        ouvintes = list(_ouvintes)
    log.info("Tema: %s", nome)
    for f in ouvintes:
        try:
            f(nome)
        except Exception:
            log.exception("Tema: um ouvinte falhou")
    return True


def _zerar_para_testes():
    global _atual
    with _trava:
        _atual = "atlas"
        _ouvintes.clear()
