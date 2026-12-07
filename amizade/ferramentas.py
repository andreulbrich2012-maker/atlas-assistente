"""Ferramenta como_esta_nossa_amizade (LIVRE): o usuário pergunta como está a amizade."""
from executor.contrato import Ferramenta, Nivel, Resultado
from amizade import amizade


def como_esta_nossa_amizade() -> Resultado:
    a = amizade.atual() or amizade.Amizade()
    e = a.estado(ultimos=0)
    dados = {"nivel": e["nivel"], "pontos": e["pontos"], "proximo_nivel": e["proximo"],
             "faltam": e["faltam"], "dias_seguidos": e["sequencia"],
             "dias_sem_falar": e["dias_sem_falar"], "humor": e["humor"],
             "conquistas": [nome for _c, nome, _d in e["conquistas"]]}
    return Resultado(True, a.resumo_falado(), dados=dados, verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="como_esta_nossa_amizade",
        descricao="Diz como está a amizade entre você e o usuário: nível, pontos de 0 a 100, "
                  "quanto falta para o próximo nível, dias seguidos e conquistas. Use quando ele "
                  "perguntar da amizade de vocês.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=como_esta_nossa_amizade, tempo_maximo=3, tags=["amizade"]),
]
