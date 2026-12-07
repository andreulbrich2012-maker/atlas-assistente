# SPDX-License-Identifier: MIT
"""Pacote Criador de conteúdo: ideias, roteiros, calendário de postagens, conferência de
legenda/título e checklist de thumbnail.

- O roteiro vem pronto do Haiku: aqui ele é guardado em .md com o tempo estimado de fala.
- Limites de texto são "seguros" (os que as plataformas publicam há anos); as regras mudam, então
  a resposta pede para conferir quando passa perto.
- Tudo fica no PC, na pasta do plugin.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "conteudo.json",
                {"ideias": [], "posts": [], "roteiros": [], "seq": 0, "aviso_em": ""})

PLATAFORMAS = {"youtube": "YouTube", "shorts": "YouTube Shorts", "instagram": "Instagram",
               "reels": "Reels", "tiktok": "TikTok", "x": "X", "linkedin": "LinkedIn",
               "podcast": "podcast", "blog": "blog", "outra": "outra"}

# tipo: (limite de caracteres, nome falado, hashtags sugeridas, máximo de hashtags que a plataforma aceita)
LIMITES = {
    "x_post": (280, "post do X", 2, None),
    "youtube_titulo": (100, "título do YouTube", 0, None),
    "youtube_descricao": (5000, "descrição do YouTube", 3, 15),
    "instagram_legenda": (2200, "legenda do Instagram", 5, 30),
}

TAMANHOS = {
    "youtube": ("thumbnail do YouTube", "1280 por 720 (16:9), mínimo 640 de largura, JPG ou PNG de até 2 MB"),
    "shorts": ("capa de Shorts", "1080 por 1920 (9:16)"),
    "instagram": ("post do Instagram", "1080 por 1350 (4:5) ou 1080 por 1080 (quadrado)"),
    "reels": ("capa de Reels e stories", "1080 por 1920 (9:16); o centro 1080 por 1350 aparece no perfil"),
    "tiktok": ("capa do TikTok", "1080 por 1920 (9:16)"),
    "x": ("imagem do X", "1600 por 900 (16:9)"),
}

CHECKLIST = [
    "um rosto ou objeto grande com expressão clara",
    "no máximo 3 ou 4 palavras, grandes, que não repetem o título",
    "contraste forte entre texto e fundo",
    "teste pequeno: tem que dar para ler no tamanho do celular",
    "nada importante no canto de baixo à direita (o YouTube põe a duração ali)",
    "a promessa da capa tem que acontecer no vídeo",
]


def plataforma_de(texto: str) -> str:
    t = b.normal(texto)
    if not t:
        return plugin.configuracao("plataforma", "youtube") or "youtube"
    for chave in ("shorts", "reels", "tiktok", "instagram", "youtube", "linkedin", "podcast", "blog"):
        if chave in t:
            return chave
    if t in ("x", "twitter") or "twitter" in t:
        return "x"
    if "insta" in t:
        return "instagram"
    return "outra"


# ------------------------------------------------------------------ ideias

@plugin.ferramenta(
    descricao="Guarda uma ideia de conteúdo (vídeo, post, reels) no banco de ideias, por plataforma.",
    parametros={"ideia": {"type": "string"},
                "plataforma": {"type": "string", "description": "youtube, shorts, instagram, reels, tiktok, x, linkedin, podcast, blog."}},
    obrigatorios=["ideia"], nivel="avisa")
def conteudo_ideia(ideia: str, plataforma: str = "") -> Resultado:
    if not ideia.strip():
        return Resultado(False, "Qual é a ideia?")
    p = plataforma_de(plataforma)
    with banco.mudar() as d:
        d["ideias"].append({"id": banco.novo_id(d), "texto": ideia.strip(), "plataforma": p,
                            "criada": b.hoje().isoformat(), "usada": False})
        total = sum(1 for i in d["ideias"] if not i["usada"] and i["plataforma"] == p)
    return Resultado(True, f"Ideia guardada para {PLATAFORMAS[p]}. Você tem {total} "
                     f"{'ideia' if total == 1 else 'ideias'} esperando lá.")


@plugin.ferramenta(
    descricao="Lista as ideias guardadas que ainda não viraram postagem, de uma plataforma ou de todas.",
    parametros={"plataforma": {"type": "string"}})
def conteudo_ideias(plataforma: str = "") -> Resultado:
    p = plataforma_de(plataforma) if plataforma else ""
    livres = [i for i in banco.ler()["ideias"] if not i["usada"] and (not p or i["plataforma"] == p)]
    if not livres:
        return Resultado(True, "Nenhuma ideia guardada" + (f" para {PLATAFORMAS[p]}." if p else "."), dados=[])
    livres.sort(key=lambda i: i["id"], reverse=True)
    partes = [i["texto"] + ("" if p else f" ({PLATAFORMAS[i['plataforma']]})") for i in livres[:6]]
    extra = f" E mais {len(livres) - 6}." if len(livres) > 6 else ""
    return Resultado(True, f"{len(livres)} {'ideia' if len(livres) == 1 else 'ideias'}: "
                     + "; ".join(partes) + "." + extra, dados=[i["texto"] for i in livres])


# ------------------------------------------------------------------ roteiro

@plugin.ferramenta(
    descricao=("Salva um roteiro que VOCÊ (Haiku) já escreveu (gancho, desenvolvimento, chamada "
               "final) em .md, com o tempo estimado de fala. Avisa se passar do tempo desejado."),
    parametros={"titulo": {"type": "string"}, "texto": {"type": "string", "description": "O roteiro completo."},
                "plataforma": {"type": "string"},
                "duracao_alvo": {"type": "integer", "minimum": 5, "maximum": 7200,
                                 "description": "Segundos que o vídeo deve ter (ex.: 60 para Reels)."}},
    obrigatorios=["titulo", "texto"], nivel="avisa")
def conteudo_roteiro(titulo: str, texto: str, plataforma: str = "", duracao_alvo: int = 0) -> Resultado:
    palavras = len(re.findall(r"\w+", texto or ""))
    if palavras < 5:
        return Resultado(False, "O roteiro está vazio ou curto demais.")
    p = plataforma_de(plataforma)
    ppm = float(plugin.configuracao("palavras_por_minuto", 150) or 150)
    segundos = round(palavras * 60 / ppm)
    tempo = f"{segundos} segundos" if segundos < 90 else f"{b.numero(segundos / 60)} minutos"
    md = (f"# {titulo.strip()}\n\n**Plataforma:** {PLATAFORMAS[p]}  \n**Data:** {b.data_curta(b.hoje())}  \n"
          f"**Tempo estimado:** {tempo} ({palavras} palavras)\n\n---\n\n{texto.strip()}\n")
    destino = b.salvar_texto(plugin.pasta / "roteiros", titulo, md)
    with banco.mudar() as d:
        d["roteiros"].append({"titulo": titulo.strip(), "plataforma": p, "arquivo": str(destino),
                              "segundos": segundos, "data": b.hoje().isoformat()})
    plugin.mostrar(f"🎬 {destino}")
    msg = f"Roteiro salvo: {palavras} palavras, uns {tempo} falando."
    if duracao_alvo and segundos > duracao_alvo * 1.1:
        corte = round(palavras - duracao_alvo * ppm / 60)
        msg += f" Passa do alvo de {duracao_alvo} segundos: corte umas {corte} palavras."
    return Resultado(True, msg, dados={"arquivo": str(destino), "segundos": segundos, "palavras": palavras})


# ------------------------------------------------------------------ calendário

@plugin.ferramenta(
    descricao=("Agenda uma postagem no calendário (o que, onde, dia e hora). Se veio de uma ideia "
               "guardada, ela sai do banco de ideias. Com publicado=true, marca uma postagem "
               "agendada como já publicada."),
    parametros={"titulo": {"type": "string"}, "plataforma": {"type": "string"},
                "data": {"type": "string", "description": "'quinta', '12/12', 'amanhã'."},
                "hora": {"type": "string", "description": "'19h', '12:30'."},
                "publicado": {"type": "boolean"}},
    obrigatorios=["titulo"], nivel="avisa")
def conteudo_agendar(titulo: str, plataforma: str = "", data: str = "", hora: str = "",
                     publicado: bool = False) -> Resultado:
    with banco.mudar() as d:
        if publicado:
            pend = [x for x in d["posts"] if not x["feito"]]
            post = b.achar(pend, titulo, campo="titulo")
            if not post:
                return Resultado(False, f"Não achei a postagem {titulo} no calendário.")
            post["feito"] = True
            return Resultado(True, f"Marquei {post['titulo']} como publicado.")
        dia = b.ler_data(data) if data else None
        if not dia:
            return Resultado(False, "Para que dia é a postagem?")
        h = b.ler_hora(hora) if hora else ""
        if hora and not h:
            return Resultado(False, "Não entendi a hora.")
        p = plataforma_de(plataforma)
        ideia = b.achar([i for i in d["ideias"] if not i["usada"]], titulo, campo="texto")
        if ideia:
            ideia["usada"] = True
            if not plataforma:
                p = ideia["plataforma"]
        mesmo_dia = [x for x in d["posts"] if x["data"] == dia.isoformat() and x["plataforma"] == p]
        d["posts"].append({"id": banco.novo_id(d), "titulo": titulo.strip(), "plataforma": p,
                           "data": dia.isoformat(), "hora": h, "feito": False})
    msg = f"{titulo.strip()} agendado no {PLATAFORMAS[p]} para {b.data_falada(dia)}"
    msg += f" às {b.hora_falada(h)}." if h else "."
    if mesmo_dia:
        msg += f" Já tem {len(mesmo_dia)} no mesmo dia nessa plataforma."
    return Resultado(True, msg)


@plugin.ferramenta(
    descricao=("Mostra o calendário de postagens da semana (segunda a domingo) e o que ficou "
               "atrasado sem publicar. Use para 'o que eu posto esta semana?' ou 'semana que vem'."),
    parametros={"data": {"type": "string", "description": "Um dia da semana desejada; padrão hoje. 'daqui a 7 dias' = semana que vem."}})
def conteudo_semana(data: str = "hoje") -> Resultado:
    dia = b.ler_data(data or "hoje")
    if not dia:
        return Resultado(False, "Não entendi a semana.")
    ini = dia - timedelta(days=dia.weekday())
    fim = ini + timedelta(days=6)
    hj = b.hoje()
    posts = banco.ler()["posts"]
    semana = sorted((x for x in posts if ini.isoformat() <= x["data"] <= fim.isoformat()),
                    key=lambda x: (x["data"], x["hora"] or "99"))
    atrasados = [x for x in posts if not x["feito"] and x["data"] < hj.isoformat()
                 and x["data"] < ini.isoformat()]
    if not semana and not atrasados:
        return Resultado(True, f"Nada agendado de {b.data_curta(ini)[:5]} a {b.data_curta(fim)[:5]}.")
    partes = []
    for x in semana[:10]:
        dt = date.fromisoformat(x["data"])
        quando = b.DIAS[dt.weekday()] + (f" {b.hora_falada(x['hora'])}" if x["hora"] else "")
        estado = " (publicado)" if x["feito"] else (" (atrasado)" if dt < hj else "")
        partes.append(f"{quando}, {x['titulo']} no {PLATAFORMAS[x['plataforma']]}{estado}")
    msg = (f"{len(semana)} na semana: " + "; ".join(partes) + ".") if semana else "Nada nesta semana."
    if atrasados:
        msg += f" Ficaram para trás: {b.lista_falada(x['titulo'] for x in atrasados[:3])}."
    return Resultado(True, msg, dados=[x["titulo"] for x in semana])


# ------------------------------------------------------------------ legenda e thumbnail

@plugin.ferramenta(
    descricao=("Confere um texto antes de postar: post do X (280), título do YouTube (100), "
               "descrição do YouTube (5000) ou legenda do Instagram (2200). Conta caracteres e "
               "hashtags e diz se passou e quantas hashtags usar."),
    parametros={"texto": {"type": "string"},
                "tipo": {"type": "string", "enum": list(LIMITES)}},
    obrigatorios=["texto", "tipo"])
def conteudo_conferir_texto(texto: str, tipo: str) -> Resultado:
    if tipo not in LIMITES:
        return Resultado(False, "Confiro post do X, título e descrição do YouTube e legenda do Instagram.")
    limite, nome, sugeridas, max_tags = LIMITES[tipo]
    tamanho = len(texto)
    if tipo == "x_post":                                   # link conta como 23 no X
        tamanho = len(re.sub(r"https?://\S+", "x" * 23, texto))
    tags = re.findall(r"(?<!\w)#\w+", texto)
    repetidas = len(tags) - len({t.lower() for t in tags})
    if tamanho > limite:
        msg = f"Passou: o {nome} tem {tamanho} caracteres, o limite é {limite}. Corte {tamanho - limite}."
        ok_tam = False
    else:
        msg = f"Cabe: {tamanho} de {limite} caracteres no {nome}."
        ok_tam = True
        if tamanho > limite * 0.95:
            msg += " Está no limite; confira na hora de postar."
    if tipo == "youtube_titulo" and tamanho > 70:
        msg += " Títulos acima de uns 70 caracteres costumam ser cortados na busca."
    if tags:
        msg += f" {len(tags)} hashtag{'s' if len(tags) > 1 else ''}."
        if max_tags and len(tags) > max_tags:
            msg += f" Acima de {max_tags} a plataforma pode ignorar ou bloquear; use até {sugeridas}."
        elif not sugeridas:
            msg += " Hashtag no título gasta espaço; melhor pôr na descrição."
        elif len(tags) > sugeridas:
            msg += f" Sugiro no máximo {sugeridas}, as mais específicas do assunto."
        if repetidas:
            msg += f" Tem {repetidas} repetida{'s' if repetidas > 1 else ''}."
    elif sugeridas:
        msg += f" Sem hashtag; pode pôr até {sugeridas} bem específicas."
    return Resultado(True, msg, dados={"caracteres": tamanho, "limite": limite, "cabe": ok_tam,
                                       "hashtags": len(tags)})


@plugin.ferramenta(
    descricao=("Diz o tamanho certo da thumbnail/capa (YouTube 1280x720, Shorts, Instagram, "
               "Reels, TikTok, X) e o checklist de uma boa thumbnail."),
    parametros={"plataforma": {"type": "string"}})
def conteudo_thumbnail(plataforma: str = "") -> Resultado:
    p = plataforma_de(plataforma)
    if p not in TAMANHOS:
        p = "youtube"
    nome, tam = TAMANHOS[p]
    plugin.mostrar(f"🖼️ {nome}: {tam}\n" + "\n".join(f"☐ {c}" for c in CHECKLIST))
    return Resultado(True, f"{nome[0].upper() + nome[1:]}: {tam}. Checklist: "
                     + "; ".join(CHECKLIST[:4]) + ". Pus a lista completa na tela.",
                     dados={"tamanho": tam, "checklist": CHECKLIST})


# ------------------------------------------------------------------ aviso do dia

@plugin.ao("acordou")
def aviso_do_dia(**_):
    """Uma vez por dia, na ilha (sem falar): o que tem para postar hoje."""
    if not plugin.configuracao("avisar_postagens", True):
        return
    hj = b.hoje().isoformat()
    with banco.mudar() as d:
        if d.get("aviso_em") == hj:
            return
        d["aviso_em"] = hj
        hoje_ = [x for x in d["posts"] if x["data"] == hj and not x["feito"]]
    if hoje_:
        plugin.mostrar("📅 Para postar hoje: " + ", ".join(
            x["titulo"] + (f" {b.hora_falada(x['hora'])}" if x["hora"] else "") for x in hoje_[:4]))
