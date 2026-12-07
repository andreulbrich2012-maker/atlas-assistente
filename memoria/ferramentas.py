"""Ferramentas da memória para o Haiku: abrir um arquivo de detalhes e procurar (LIVRE).

O prompt já leva o perfil e o índice; os detalhes (pessoas, projetos, rotina, decisões,
diário) ficam nos arquivos e o Haiku abre quando precisa.
"""
from executor.contrato import Ferramenta, Nivel, Resultado
from memoria import memoria

LIMITE = 4000


def ler_memoria(arquivo: str) -> Resultado:
    texto = memoria.ler(arquivo.strip())
    if not texto:
        achados = memoria.buscar(arquivo, 3)
        if achados:
            return Resultado(True, "Não achei esse arquivo; parecidos: "
                             + "; ".join(a for a, _ in achados))
        return Resultado(False, "Não tenho esse arquivo na memória.")
    return Resultado(True, texto[:LIMITE])


def buscar_memoria(termos: str) -> Resultado:
    memoria.indexar_busca()
    achados = memoria.buscar(termos, 5)
    if not achados:
        return Resultado(True, "Não achei nada sobre isso na memória.")
    return Resultado(True, "\n".join(f"{a}: {trecho}" for a, trecho in achados))


FERRAMENTAS = [
    Ferramenta(
        nome="ler_memoria",
        descricao="Abre um arquivo da sua memória de longo prazo sobre o usuário (os nomes estão "
                  "no índice do prompt, ex.: 'pessoas/void.md', 'projetos/atlas.md', "
                  "'pessoas/contatos-whatsapp.md'). Use antes de responder sobre detalhes.",
        parametros={"type": "object", "properties": {"arquivo": {"type": "string"}},
                    "required": ["arquivo"]},
        nivel=Nivel.LIVRE, funcao=ler_memoria, tempo_maximo=5.0, tags=["memoria"]),
    Ferramenta(
        nome="buscar_memoria",
        descricao="Procura palavras em toda a memória (pessoas, projetos, rotina, diário).",
        parametros={"type": "object", "properties": {"termos": {"type": "string"}},
                    "required": ["termos"]},
        nivel=Nivel.LIVRE, funcao=buscar_memoria, tempo_maximo=5.0, tags=["memoria"]),
]
