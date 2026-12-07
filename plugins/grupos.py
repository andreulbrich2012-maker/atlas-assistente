"""Como o app mostra os plugins: grupo (para os filtros), nome bonito e ícone.

Só aparência. Plugin que não está aqui cai num grupo pelo `para` do plugin.toml e o nome
vem da pasta ("contas_casa" -> "Contas casa").
"""
from __future__ import annotations

# chave -> título do filtro (na ordem dos chips)
GRUPOS = {
    "aparelhos": "Aparelhos",
    "conectores": "Conectores",
    "dia": "Dia a dia",
    "estudo": "Estudo",
    "familia": "Família",
    "diversao": "Diversão",
    "trabalho": "Trabalho",
    "criar": "Criar e visual",
}

# nome da pasta -> (grupo, título, ícone)
PLUGINS = {
    # essenciais (não aparecem na lista; ficam no rodapé)
    "alertas": ("dia", "Alertas", "🚨"), "lembretes": ("dia", "Lembretes e alarmes", "⏰"),
    "agenda": ("dia", "Agenda do Atlas", "📅"), "clima": ("dia", "Clima", "🌤"),
    "rotinas": ("dia", "Rotinas do dia", "🌅"), "controle_pc": ("dia", "Controle do PC", "🖥"),
    "atualizacoes": ("dia", "Atualizações do Atlas", "⬆️"),
    # aparelhos
    "navegador": ("aparelhos", "Navegador do Atlas", "🌐"), "tv": ("aparelhos", "TV", "📺"),
    "celular": ("aparelhos", "Celular", "📱"), "relogio": ("aparelhos", "Relógio", "⌚"),
    "casa": ("aparelhos", "Casa inteligente", "💡"),
    "som_bluetooth": ("aparelhos", "Som e Bluetooth", "🎧"),
    "impressora": ("aparelhos", "Impressora e scanner", "🖨"),
    "cameras": ("aparelhos", "Câmeras", "📷"),
    # conectores
    "google": ("conectores", "Google", "🔵"), "microsoft": ("conectores", "Microsoft", "🟦"),
    "apple_icloud": ("conectores", "Apple iCloud", "☁"), "notion": ("conectores", "Notion", "📓"),
    "github_gitlab": ("conectores", "GitHub e GitLab", "🐙"), "slack": ("conectores", "Slack", "💬"),
    "dropbox_box": ("conectores", "Dropbox e Box", "📦"), "figma": ("conectores", "Figma", "🎨"),
    "canva": ("conectores", "Canva", "🖌"), "zoom_meet": ("conectores", "Zoom e Meet", "🎥"),
    "jira_linear": ("conectores", "Jira e Linear", "📋"), "airtable": ("conectores", "Airtable", "🗂"),
    "obsidian": ("conectores", "Obsidian", "💎"), "qualquer_mcp": ("conectores", "Qualquer MCP", "🔌"),
    "mcp_exemplo": ("conectores", "MCP de exemplo", "🧪"), "muse": ("conectores", "Muse (Meta)", "🌀"),
    # dia a dia
    "musica": ("dia", "Música", "🎵"), "filmes_series": ("dia", "Filmes e séries", "🎬"),
    "mensagens": ("dia", "Mensagens", "💬"), "email": ("dia", "E-mail", "✉"),
    "tarefas": ("dia", "Tarefas", "✅"), "notas": ("dia", "Notas e ideias", "📝"),
    "foco": ("dia", "Foco", "🎯"), "noticias": ("dia", "Notícias", "📰"),
    "tradutor": ("dia", "Tradutor", "🌎"), "contas_numeros": ("dia", "Contas e números", "🧮"),
    "documentos": ("dia", "Documentos", "📄"), "mapas": ("dia", "Mapas e trânsito", "🗺"),
    "dinheiro": ("dia", "Dinheiro", "💰"), "saude": ("dia", "Saúde e rotina", "💧"),
    "cozinha": ("dia", "Cozinha", "🍳"), "compras": ("dia", "Compras", "🛒"),
    "viagem": ("dia", "Viagem", "🧳"), "fotos": ("dia", "Fotos", "🖼"),
    "manutencao_pc": ("dia", "Manutenção do PC", "🧹"), "acessibilidade": ("dia", "Acessibilidade", "♿"),
    # estudo
    "escola": ("estudo", "Escola", "🎒"), "modo_estudo": ("estudo", "Modo estudo", "📚"),
    "professor": ("estudo", "Professor particular", "🧑‍🏫"),
    "redacao": ("estudo", "Redação", "✍"), "idiomas": ("estudo", "Idiomas", "🗣"),
    "enem": ("estudo", "ENEM e vestibular", "🎓"),
    # família
    "controle_pais": ("familia", "Controle dos pais", "🛡"),
    "rotina_criancas": ("familia", "Rotina das crianças", "⭐"), "pets": ("familia", "Pets", "🐶"),
    "plantas": ("familia", "Plantas", "🪴"), "contas_casa": ("familia", "Contas da casa", "🧾"),
    "historias_dormir": ("familia", "Histórias para dormir", "🌙"),
    # diversão
    "amizade": ("diversao", "Amizade", "💗"), "jogos_voz": ("diversao", "Jogos de voz", "🎲"),
    "mestre_rpg": ("diversao", "Mestre de RPG", "🐉"), "festa": ("diversao", "Festa", "🎉"),
    "xadrez": ("diversao", "Xadrez", "♟"), "esportes": ("diversao", "Esportes", "⚽"),
    "games": ("diversao", "Games", "🎮"), "visual": ("diversao", "Visual do bonequinho", "🎩"),
    "jarvis": ("diversao", "Tema Jarvis", "🔵"),
    "quiz_filmes": ("diversao", "Quiz de filmes e séries", "🍿"),
    "curiosidades": ("diversao", "Curiosidades e piadas", "💡"),
    # trabalho
    "advogado": ("trabalho", "Advogado", "⚖"), "arquitetura": ("trabalho", "Arquitetura e engenharia", "📐"),
    "programador": ("trabalho", "Programador", "💻"),
    "sala_de_aula": ("trabalho", "Professor (sala de aula)", "🍎"),
    "vendas": ("trabalho", "Vendas e pequeno negócio", "🤝"),
    "criador_conteudo": ("trabalho", "Criador de conteúdo", "🎬"), "streamer": ("trabalho", "Streamer", "🔴"),
    "consultorio": ("trabalho", "Consultório", "🩺"), "escritorio": ("trabalho", "Escritório e reuniões", "🗓"),
    "design_foto": ("trabalho", "Design e foto", "🎨"), "motorista": ("trabalho", "Motorista e entregas", "🚗"),
    "contador": ("trabalho", "Contador", "📊"), "corretor": ("trabalho", "Corretor de imóveis", "🏠"),
    "jornalista": ("trabalho", "Jornalista e escritor", "🗞"), "musico": ("trabalho", "Músico", "🎸"),
    "restaurante": ("trabalho", "Restaurante", "🍽"), "oficina": ("trabalho", "Oficina e técnicos", "🔧"),
    "agro": ("trabalho", "Agro", "🌾"), "personal": ("trabalho", "Personal e academia", "🏋"),
    "salao": ("trabalho", "Salão e estética", "💇"),
    # criar e visual
    "imagens": ("criar", "Imagens", "🖼"), "musica_ia": ("criar", "Música com IA", "🎼"),
    "apresentacoes": ("criar", "Apresentações", "📽"), "sites": ("criar", "Sites simples", "🌐"),
    "videos_curtos": ("criar", "Vídeos curtos", "🎞"), "tema_pc": ("criar", "Tema do PC", "🎨"),
    "widgets_ilha": ("criar", "Widgets da ilha", "🧩"), "vozes": ("criar", "Vozes", "🎙"),
    "papel_de_parede": ("criar", "Papel de parede vivo", "🌄"), "sons_atlas": ("criar", "Sons do Atlas", "🔔"),
}

# Os mais gerais (servem para quase todo mundo) vêm primeiro na lista, nesta ordem
DESTAQUE = ["modo_estudo", "musica", "mensagens", "tarefas", "notas", "email", "noticias",
            "foco", "filmes_series", "tradutor", "navegador", "celular", "google", "escola",
            "mapas", "dinheiro", "contas_numeros", "documentos", "fotos", "saude"]

# Depois deles, por grupo nesta ordem (profissões por último) e pelo nome
ORDEM_GRUPOS = ["dia", "estudo", "familia", "diversao", "aparelhos", "criar", "conectores",
                "trabalho"]


def ordem(nome: str, para=()) -> tuple:
    """Chave para ordenar a lista de plugins: os gerais primeiro, depois por grupo e nome."""
    if nome in DESTAQUE:
        return (0, DESTAQUE.index(nome), "")
    g = grupo(nome, para)
    pos = ORDEM_GRUPOS.index(g) if g in ORDEM_GRUPOS else len(ORDEM_GRUPOS)
    return (1, pos, titulo(nome).lower())


_PARA_GRUPO = (("estudante", "estudo"), ("familia", "familia"), ("pais", "familia"),
               ("criancas", "familia"), ("criador", "criar"), ("todos", "dia"))


def grupo(nome: str, para=()) -> str:
    if nome in PLUGINS:
        return PLUGINS[nome][0]
    para = [str(p).lower() for p in para or ()]
    for chave, g in _PARA_GRUPO:
        if chave in para:
            return g
    return "trabalho" if para else "dia"


def titulo(nome: str) -> str:
    if nome in PLUGINS:
        return PLUGINS[nome][1]
    t = nome.replace("_", " ").strip()
    return t[:1].upper() + t[1:]


def icone(nome: str) -> str:
    return PLUGINS[nome][2] if nome in PLUGINS else "🧩"


def frase_curta(descricao: str, limite: int = 90) -> str:
    """A primeira frase da descrição, cortada com reticências se passar do limite."""
    d = " ".join((descricao or "").split())
    for sep in (". ", ": ", "; "):
        i = d.find(sep)
        if 0 < i < limite:
            return d[:i + (1 if sep == ". " else 0)].rstrip(":;")
    return d if len(d) <= limite else d[:limite - 1].rsplit(" ", 1)[0] + "…"
