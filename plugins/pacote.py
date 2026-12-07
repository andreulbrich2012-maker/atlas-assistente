"""O pacote de plugins recomendado pelas respostas do configurador.

recomendar(respostas, idade) olha o que a pessoa contou (estuda? trabalha com o quê? do que
gosta? o que quer que o Atlas faça?) e devolve os plugins que fazem sentido, cada um com o
motivo. Só entram plugins que existem, funcionam e não são obrigatórios (esses já vêm ligados).
ligar(nomes) liga de uma vez, aceitando as permissões (a pessoa viu o que cada um usa).
"""
from __future__ import annotations

from executor.ferramentas._comum import normalizar

# o que quase todo mundo usa no dia a dia: vem primeiro e marcado para qualquer pessoa
ESSENCIAIS = (("mensagens", "WhatsApp, Telegram e Discord por voz"),
              ("email", "ler e responder e-mails por voz"),
              ("google", "Gmail, Google Agenda e Drive"),
              ("tarefas", "lista do que fazer"))
PARA_TODOS = ("navegador", "musica", "noticias", "tradutor", "contas_numeros")

GOSTOS = {
    "jogos": ("jogos_voz", "games"), "musica": ("musica",),
    "filmes e series": ("filmes_series", "tv", "quiz_filmes"), "esportes": ("esportes",),
    "programacao": ("programador", "github_gitlab"), "desenho": ("imagens",),
    "leitura": ("documentos",), "cozinhar": ("cozinha",), "noticias": ("noticias",),
    "animes": ("filmes_series", "tv"),
}
QUER = {
    "estudar": ("escola", "modo_estudo", "professor"),
    "organizar a agenda": ("tarefas", "notas"),
    "controlar o pc": ("navegador", "manutencao_pc"),
    "conversar": ("amizade",),
    "trabalhar": ("escritorio", "email", "tarefas", "notas"),
    "me divertir": ("jogos_voz", "festa", "xadrez", "curiosidades"),
}
ESTUDANTE = ("escola", "modo_estudo", "professor", "redacao", "idiomas")
JOVEM = ("amizade", "jogos_voz")
# palavras do "trabalha com o quê?" -> plugin de profissão
PROFISSOES = {
    "program": "programador", "desenvolv": "programador", "software": "programador",
    "dev": "programador", "ti": "programador",
    "advog": "advogado", "direito": "advogado", "juridic": "advogado",
    "arquitet": "arquitetura", "engenh": "arquitetura", "obra": "arquitetura",
    "professor": "sala_de_aula", "ensino": "sala_de_aula", "aula": "sala_de_aula",
    "venda": "vendas", "loja": "vendas", "comerci": "vendas", "negocio": "vendas",
    "youtube": "criador_conteudo", "conteudo": "criador_conteudo", "influenc": "criador_conteudo",
    "stream": "streamer", "twitch": "streamer", "live": "streamer",
    "medic": "consultorio", "dentist": "consultorio", "psicolog": "consultorio",
    "nutri": "consultorio", "fisio": "consultorio", "clinica": "consultorio",
    "escritorio": "escritorio", "administr": "escritorio", "secretari": "escritorio",
    "design": "design_foto", "fotograf": "design_foto",
    "motorista": "motorista", "uber": "motorista", "entreg": "motorista",
    "contab": "contador", "contador": "contador",
    "imove": "corretor", "corretor": "corretor",
    "jornal": "jornalista", "escritor": "jornalista", "redator": "jornalista",
    "music": "musico", "banda": "musico",
    "restaurante": "restaurante", "cozinheir": "restaurante", "chef": "restaurante",
    "mecanic": "oficina", "eletric": "oficina", "tecnico": "oficina", "oficina": "oficina",
    "agro": "agro", "fazenda": "agro", "lavoura": "agro", "rural": "agro",
    "personal": "personal", "academia": "personal", "educacao fisica": "personal",
    "salao": "salao", "cabelei": "salao", "estetic": "salao", "manicure": "salao",
}


def _disponiveis(lista) -> dict:
    return {x["nome"]: x for x in lista
            if not x.get("obrigatorio") and x.get("estado") != "quebrado"}


def recomendar(respostas: dict | None, idade: int | None = None, lista=None) -> list:
    """[{"nome", "titulo", "icone", "motivo", "permissoes"}] na ordem de importância."""
    from plugins import grupos
    if lista is None:
        from plugins.carregador import Carregador
        lista = Carregador(registro=None).lista()
    ok = _disponiveis(lista)
    r = respostas or {}
    escolhidos: dict[str, str] = {}

    def por(nomes, motivo):
        for n in nomes:
            if n in ok and n not in escolhidos:
                escolhidos[n] = motivo

    for nome, motivo in ESSENCIAIS:
        por((nome,), motivo)
    if r.get("estuda"):
        por(ESTUDANTE, "você estuda")
        if idade is None or idade >= 14:
            por(("enem",), "você estuda")
    if r.get("trabalha") and r.get("trabalho"):
        texto = " " + normalizar(r["trabalho"]) + " "
        for chave, plugin in PROFISSOES.items():
            if (" " + chave) in texto:
                por((plugin,), "seu trabalho")
    for g in r.get("gostos") or []:
        por(GOSTOS.get(normalizar(g), ()), f"você gosta de {g.lower()}")
    for q in r.get("quer") or []:
        por(QUER.get(normalizar(q), ()), f"você quer {q.lower()}")
    if idade is not None and idade < 18:
        por(JOVEM, "para conversar e se divertir")
    por(PARA_TODOS, "útil para todo mundo")
    return [{"nome": n, "titulo": grupos.titulo(n), "icone": grupos.icone(n), "motivo": m,
             "permissoes": list(ok[n].get("permissoes") or [])}
            for n, m in escolhidos.items()]


def ligar(itens: list) -> list:
    """Liga os plugins escolhidos (itens de recomendar ou nomes). Devolve os nomes ligados."""
    from plugins import carregador as mod
    feitos = []
    for it in itens:
        nome = it["nome"] if isinstance(it, dict) else it
        perms = it.get("permissoes") if isinstance(it, dict) else None
        mod._gravar(nome, True, perms or [])
        feitos.append(nome)
    return feitos
