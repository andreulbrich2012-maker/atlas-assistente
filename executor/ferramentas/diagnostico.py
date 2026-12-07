"""Ferramenta "diagnostico": o usuário pergunta "tá tudo certo?" e o Atlas confere a si mesmo.

Usa o autodiagnóstico do núcleo (nucleo/diagnostico.py): microfone no PipeWire, extensão da
ilha, TV e servidor do celular. Conserta o que for seguro antes de responder.
"""
from executor.contrato import Ferramenta, Nivel, Resultado


def diagnostico() -> Resultado:
    from nucleo import diagnostico as d
    diag = d.atual or d.Diagnostico()          # fora do Atlas ligado (testes): sem os ganchos
    itens = diag.conferir(consertar=True, avisar=False)
    quebrados = [it for it in itens if it.ok is False]
    consertados = [it for it in itens if it.consertos and it.ok]
    dados = [{"parte": it.nome, "ok": it.ok, "detalhe": it.detalhe, "consertos": it.consertos}
             for it in itens]
    if not quebrados:
        msg = "Tudo certo: " + ", ".join(it.nome for it in itens if it.ok) + "."
        if consertados:
            msg += " Consertei sozinho: " + "; ".join(c for it in consertados for c in it.consertos) + "."
    else:
        msg = "Com problema: " + "; ".join(f"{it.nome} ({it.detalhe})" for it in quebrados) + "."
    msg += (" Responda em uma frase curta: \"Tudo certo.\" ou só o que está com problema "
            "(e o que você consertou, se consertou).")
    return Resultado(True, msg, dados=dados, verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="diagnostico",
        descricao="Confere se o Atlas está funcionando: microfone (PipeWire), a ilha do topo, "
                  "a TV e o servidor do celular; conserta sozinho o que for seguro. Use quando "
                  "o usuário perguntar \"tá tudo certo?\", \"tá me ouvindo bem?\" ou se algo parece quebrado.",
        parametros={"type": "object", "properties": {}},
        nivel=Nivel.LIVRE, funcao=diagnostico, tempo_maximo=40, tags=["sistema"]),
]
