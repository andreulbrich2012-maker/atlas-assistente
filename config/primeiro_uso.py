"""Primeiro uso: o que o configurador grava e como o Atlas sabe de onde vem o cérebro.

Três jeitos de o Atlas pensar (preferência "cerebro", mudada no configurador ou nos Ajustes):
  "chaves"      a pessoa cola a chave de uma IA (Anthropic, o padrão; OpenAI; Gemini; Groq):
                ela paga o uso da API direto para a empresa. Nunca aparece propaganda de plano
                nesse modo. As IAs ficam em cerebro/provedores/.
  "assinatura"  o Claude Code da conta Claude da pessoa (Pro/Max), no Haiku, ou o Codex CLI da
                conta do ChatGPT (Plus/Pro), com as ferramentas do PC por MCP
                (cerebro/mcp_ponte.py). Não paga nada a mais; conta no limite da assinatura.
  "plano"       plano do Atlas, sem chave nenhuma: a pessoa entra na conta do plano e o Atlas
                pensa e ouve pelo servidor do Atlas (config/plano.py). Enquanto o pagamento não
                abre (ajustes.PLANO_ABERTO), fica EM_BREVE: aparece, mas não deixa escolher.

As chaves vão para o .env da pasta do Atlas (permissão 600). Nada aqui devolve, mostra ou
registra no log o valor de uma chave: só se ela existe.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from config import ajustes

MODOS = ("chaves", "assinatura", "plano")
EM_BREVE = set() if getattr(ajustes, "PLANO_ABERTO", False) else {"plano"}
CHAVE_ANTHROPIC = "ANTHROPIC_API_KEY"
CHAVE_GROQ = "GROQ_API_KEY"
CHAVE_OPENAI = "OPENAI_API_KEY"
CHAVE_GEMINI = "GEMINI_API_KEY"
CHAVE_PLANO = "ATLAS_PLANO_TOKEN"            # o token da conta do plano (config/plano.py)
NOMES_CHAVES = (CHAVE_ANTHROPIC, CHAVE_GROQ, CHAVE_OPENAI, CHAVE_GEMINI, CHAVE_PLANO)

# Fase 2: cada parte escolhe de onde vem (preferências "cerebro", "ouvido" e "voz_provedor").
#   cerebro  {"modo": "chaves", "provedor": anthropic|openai|gemini|groq}
#            {"modo": "assinatura", "assinatura": claude|chatgpt}
#   ouvido   groq (padrão, grátis) | openai (paga) | local (faster-whisper no PC, grátis)
#   voz      edge (padrão, grátis) | piper (no PC, grátis) | openai (paga)
#            A Piper também é a reserva automática da voz: ver voz/provedores.py.
ASSINATURAS = ("claude", "chatgpt")
OUVIDOS = {
    "groq": ("Groq", "Grátis no plano gratuito do Groq. Rápido e bom em português.", CHAVE_GROQ),
    "openai": ("OpenAI", "Você paga a OpenAI por minuto de áudio ouvido (centavos por hora).",
               CHAVE_OPENAI),
    "local": ("No seu PC", "Grátis e não manda sua voz para a internet. Mais lento e usa o "
              "processador.", None),
}
VOZES_PROVEDORES = {
    "edge": ("Microsoft Edge", "Grátis. Voz natural pela internet, mas não é um serviço oficial "
             "(pode parar sem aviso).", None),
    "piper": ("Piper (no seu PC)", "Grátis e sem internet. Mais robótica.", None),
    "openai": ("OpenAI", "Você paga a OpenAI por fala. A OpenAI avisou que este modelo de voz "
               "sai do ar em 06/01/2027.", CHAVE_OPENAI),
}

# vozes do Edge em português do Brasil (grátis)
VOZES = {
    "pt-BR-ThalitaMultilingualNeural": "Thalita (feminina, natural)",
    "pt-BR-FranciscaNeural": "Francisca (feminina)",
    "pt-BR-AntonioNeural": "Antônio (masculina)",
}

TEXTOS = {
    "chaves": ("Usar minhas chaves",
               "Grátis no Atlas. Você paga o uso da IA direto para a empresa dela (Anthropic, "
               "OpenAI, Google ou Groq), com a sua chave. Para ouvir, o Groq tem plano grátis."),
    "assinatura": ("Usar minha assinatura",
                   "Usa o Claude Code (Claude Pro ou Max) ou o Codex (ChatGPT Plus ou Pro) da "
                   "sua conta. Não paga nada a mais: conta dentro do limite da sua assinatura. "
                   "Responde um pouco mais devagar."),
    "plano": ("Configurar automático com plano",
              "Aqui você não paga nada a mais para usar, só o preço do plano. "
              "Sem chave, sem configurar nada."),
}


# ------------------------------------------------------------------ .env
def arquivo_env() -> Path:
    return Path(ajustes.RAIZ) / ".env"


def _ler_env() -> list[str]:
    try:
        return arquivo_env().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def tem_chave(nome: str) -> bool:
    """A chave existe no .env (ou no ambiente)? Nunca devolve o valor."""
    if os.environ.get(nome, "").strip():
        return True
    padrao = re.compile(rf"^\s*{re.escape(nome)}\s*=\s*\S")
    return any(padrao.match(l) for l in _ler_env())


def salvar_chave(nome: str, valor: str) -> None:
    """Grava (ou troca) uma chave no .env, com permissão só do dono."""
    if nome not in NOMES_CHAVES:
        raise ValueError(nome)
    valor = (valor or "").strip()
    if not valor or any(c in valor for c in "\n\r\"' "):
        raise ValueError("chave inválida")
    linhas = [l for l in _ler_env() if not re.match(rf"^\s*{re.escape(nome)}\s*=", l)]
    linhas.append(f"{nome}={valor}")
    destino = arquivo_env()
    tmp = destino.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    os.replace(tmp, destino)
    os.chmod(destino, 0o600)
    os.environ[nome] = valor           # vale já para este processo (o teste usa)


def apagar_chave(nome: str) -> None:
    """Tira uma chave do .env (sair da conta do plano)."""
    if nome not in NOMES_CHAVES:
        raise ValueError(nome)
    linhas = [l for l in _ler_env() if not re.match(rf"^\s*{re.escape(nome)}\s*=", l)]
    destino = arquivo_env()
    if destino.exists():
        tmp = destino.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(linhas) + ("\n" if linhas else ""))
        os.replace(tmp, destino)
    os.environ.pop(nome, None)


# ------------------------------------------------------------------ testes das chaves
def testar_anthropic(valor: str) -> tuple[bool, str]:
    """Confere a chave contando tokens (não gasta nada)."""
    try:
        import anthropic
        c = anthropic.Anthropic(api_key=valor.strip(), timeout=15, max_retries=0)
        c.messages.count_tokens(model=ajustes.MODELO_CONVERSA,
                                messages=[{"role": "user", "content": "oi"}])
        return True, "Chave da Anthropic funcionando."
    except Exception as e:                     # noqa: BLE001
        return False, _erro_amigavel(e, "Anthropic")


def testar_groq(valor: str) -> tuple[bool, str]:
    """Confere a chave listando os modelos (não gasta nada)."""
    try:
        from groq import Groq
        Groq(api_key=valor.strip(), timeout=15, max_retries=0).models.list()
        return True, "Chave do Groq funcionando."
    except Exception as e:                     # noqa: BLE001
        return False, _erro_amigavel(e, "Groq")


def _erro_amigavel(e: Exception, onde: str) -> str:
    status = getattr(e, "status_code", None)
    if status in (401, 403):
        return f"O {onde} recusou essa chave. Confira se copiou ela inteira."
    if status is None and "connect" in type(e).__name__.lower():
        return f"Sem internet para falar com o {onde}."
    return f"Não deu para testar a chave do {onde} agora ({type(e).__name__})."


def claude_instalado() -> bool:
    from cerebro import claude_code
    cli = claude_code._cli()
    return Path(cli).exists() or shutil.which("claude") is not None


def testar_assinatura(rodar=subprocess.run) -> tuple[bool, str]:
    """Pede um "ok" ao Claude Code no Haiku, pela conta da pessoa (sem chave de API)."""
    if not claude_instalado():
        return False, ("O Claude Code não está instalado. Instale (claude.com/claude-code), "
                       "rode 'claude' uma vez no terminal para entrar na sua conta e teste de novo.")
    from cerebro import claude_code
    try:
        r = rodar([claude_code._cli(), "-p", "--model", "haiku", "--tools", "",
                   "--no-session-persistence", "--strict-mcp-config", "--",
                   "Responda só a palavra ok."],
                  capture_output=True, text=True, timeout=90, env=claude_code.ambiente(),
                  stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, "O Claude Code demorou demais para responder."
    except OSError as e:
        return False, f"Não consegui abrir o Claude Code ({e.strerror})."
    saida = (r.stdout or "").strip().lower()
    if r.returncode == 0 and "ok" in saida:
        return True, "Sua assinatura do Claude respondeu."
    erro = ((r.stderr or "") + " " + (r.stdout or "")).lower()
    if "login" in erro or "log in" in erro or "auth" in erro:
        return False, "Falta entrar na sua conta: rode 'claude' no terminal uma vez e faça login."
    return False, "O Claude Code não respondeu. Rode 'claude' no terminal para ver o que houve."


def testar_openai(valor: str) -> tuple[bool, str]:
    from cerebro import provedores
    return provedores.testar_chave("openai", valor)


def testar_gemini(valor: str) -> tuple[bool, str]:
    from cerebro import provedores
    return provedores.testar_chave("gemini", valor)


TESTES_CHAVES = {CHAVE_ANTHROPIC: "anthropic", CHAVE_GROQ: "groq", CHAVE_OPENAI: "openai",
                 CHAVE_GEMINI: "gemini"}


def codex_instalado() -> bool:
    from cerebro import codex
    return codex.instalado()


def testar_chatgpt(rodar=subprocess.run) -> tuple[bool, str]:
    from cerebro import codex
    return codex.testar(rodar)


# ------------------------------------------------------------------ escolhas
def _pref_cerebro() -> dict:
    from config import preferencias
    v = preferencias.extra("cerebro")
    return v if isinstance(v, dict) else {}


def cerebro() -> str:
    modo = _pref_cerebro().get("modo")
    return modo if modo in MODOS and modo not in EM_BREVE else "chaves"


def provedor_cerebro() -> str:
    """No modo "chaves": qual IA (anthropic, openai, gemini, groq). Nos outros: anthropic."""
    from cerebro import provedores
    p = _pref_cerebro().get("provedor")
    if cerebro() != "chaves":
        return provedores.PADRAO
    return p if p in provedores.CEREBROS else provedores.PADRAO


def assinatura() -> str:
    """No modo "assinatura": claude (Claude Code) ou chatgpt (Codex CLI)."""
    a = _pref_cerebro().get("assinatura")
    return a if a in ASSINATURAS else "claude"


def definir_cerebro(modo: str, provedor: str | None = None, assinatura_: str | None = None) -> None:
    from cerebro import provedores
    from config import preferencias
    if modo not in MODOS:
        raise ValueError(modo)
    if modo in EM_BREVE:
        raise ValueError("ainda não disponível")
    atual = _pref_cerebro()
    dados = {"modo": modo,
             "provedor": provedor or atual.get("provedor") or provedores.PADRAO,
             "assinatura": assinatura_ or atual.get("assinatura") or "claude"}
    if dados["provedor"] not in provedores.CEREBROS or dados["assinatura"] not in ASSINATURAS:
        raise ValueError("provedor desconhecido")
    preferencias.salvar_extra("cerebro", dados)


def chave_do_cerebro() -> str:
    from cerebro import provedores
    return provedores.CEREBROS[provedor_cerebro()].chave


def ouvido() -> str:
    from config import preferencias
    v = preferencias.extra("ouvido")
    return v if v in OUVIDOS else "groq"


def definir_ouvido(qual: str) -> None:
    from config import preferencias
    if qual not in OUVIDOS:
        raise ValueError(qual)
    preferencias.salvar_extra("ouvido", qual)


def voz_provedor() -> str:
    from config import preferencias
    v = preferencias.extra("voz_provedor")
    return v if v in VOZES_PROVEDORES else "edge"


def voz_openai() -> str:
    from config import ajustes, preferencias
    v = preferencias.extra("voz_openai")
    return v if v in ajustes.VOZES_OPENAI else next(iter(ajustes.VOZES_OPENAI))


def definir_voz(provedor: str, voz: str | None = None) -> None:
    """provedor: edge | piper | openai; voz: a voz do Edge ou da OpenAI (a Piper tem uma só)."""
    from config import ajustes, preferencias
    if provedor not in VOZES_PROVEDORES:
        raise ValueError(provedor)
    preferencias.salvar_extra("voz_provedor", provedor)
    if provedor == "edge" and voz in VOZES:
        preferencias.salvar_extra("voz", voz)
    elif provedor == "openai" and voz in ajustes.VOZES_OPENAI:
        preferencias.salvar_extra("voz_openai", voz)


def local_instalado(modulo: str) -> bool:
    """faster_whisper / piper instalados (sem importar: é pesado)."""
    import importlib.util
    try:
        return importlib.util.find_spec(modulo) is not None
    except (ImportError, ValueError):
        return False


def piper_pronta() -> bool:
    from voz import provedores as vp
    return vp.piper_pronta()


def resumo_partes() -> dict:
    """Texto curto de cada parte para os Ajustes: {"cerebro", "ouvido", "voz"} -> (nome, quem paga)."""
    from cerebro import provedores
    if cerebro() == "assinatura":
        nome, paga = provedores.ASSINATURAS[assinatura()]
        cer = (f"Assinatura do {nome}", "Não paga nada a mais: " + paga.split(". ", 1)[1].lower())
    else:
        info = provedores.CEREBROS[provedor_cerebro()]
        cer = (info.nome + " · " + provedores.modelo(info.id), info.quem_paga)
    o = OUVIDOS[ouvido()]
    v = VOZES_PROVEDORES[voz_provedor()]
    return {"cerebro": cer, "ouvido": (o[0], o[1]), "voz": (v[0], v[1])}


def perfil() -> dict:
    """{"nome", "nascimento", "idade", "cidade", "respostas"} gravado pelo configurador.
    Com a data de nascimento, a idade é recalculada a cada leitura (nunca fica velha)."""
    from config import preferencias
    v = preferencias.extra("perfil")
    if not isinstance(v, dict):
        return {"nome": "", "cidade": ""}
    v = dict(v)
    idade = idade_em(v.get("nascimento"))
    if idade is not None:
        v["idade"] = idade
    return v


def ler_data(texto: str):
    """"14/03/2012" (ou 14-03-2012, ou 2012-03-14) -> date. None se não for uma data de verdade."""
    import datetime as dt
    t = (texto or "").strip().replace("-", "/").replace(".", "/")
    for fmt in ("%d/%m/%Y", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    return None


def idade_em(nascimento, hoje=None) -> int | None:
    import datetime as dt
    d = nascimento if isinstance(nascimento, dt.date) else ler_data(nascimento or "")
    if d is None:
        return None
    hoje = hoje or dt.date.today()
    return hoje.year - d.year - ((hoje.month, hoje.day) < (d.month, d.day))


_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
          "setembro", "outubro", "novembro", "dezembro")


def sobre_idade(p: dict | None = None, hoje=None) -> str:
    """Uma linha para o prompt: aniversário e idade de hoje (e o parabéns, se for o dia)."""
    import datetime as dt
    p = perfil() if p is None else p
    d = ler_data(p.get("nascimento") or "")
    if d is None:
        return ""
    hoje = hoje or dt.date.today()
    nome = p.get("nome") or "a pessoa"
    idade = idade_em(d, hoje)
    if (hoje.month, hoje.day) == (d.month, d.day) or \
            (d.month == 2 and d.day == 29 and (hoje.month, hoje.day) == (3, 1)
             and not (hoje.year % 4 == 0 and (hoje.year % 100 or hoje.year % 400 == 0))):
        return (f"HOJE é aniversário de {nome}: fez {idade} anos. Na primeira conversa de hoje, "
                f"dê parabéns curto (\"agora você fez {idade} anos\"), uma vez só.")
    return f"{nome} tem {idade} anos; faz aniversário em {d.day} de {_MESES[d.month - 1]}."


def voz_atual() -> str:
    from config import preferencias
    v = preferencias.extra("voz")
    return v if v in VOZES else next(iter(VOZES))


# ------------------------------------------------------------------ termos de uso
TERMOS_VERSAO = "2026-12-07"           # mudou o texto em site/termos.html: muda aqui também


def termos_aceitos() -> bool:
    from config import preferencias
    t = preferencias.extra("termos")
    return isinstance(t, dict) and t.get("versao") == TERMOS_VERSAO


def aceitar_termos() -> None:
    import datetime as dt
    from config import preferencias
    preferencias.salvar_extra("termos", {"versao": TERMOS_VERSAO,
                                         "quando": dt.datetime.now().isoformat(timespec="seconds")})


def configurado() -> bool:
    """O configurador já foi concluído? Instalação antiga (já com chave no .env) conta como sim."""
    from config import preferencias
    if preferencias.extra("configurado"):
        return True
    return tem_chave(CHAVE_ANTHROPIC)


def faltando(modo: str, so: str | None = None) -> list[str]:
    """O que ainda falta para o modo escolhido funcionar (texto curto para a tela).

    so: "cerebro" confere só o cérebro; "ouvido"/"voz" só essa parte; None confere tudo.
    """
    from cerebro import provedores
    falta = []
    if so in (None, "cerebro"):
        if modo == "chaves":
            info = provedores.CEREBROS[provedor_cerebro()]
            if not tem_chave(info.chave):
                falta.append(("a chave da " if info.a == "a" else "a chave do ") + info.empresa)
        if modo == "plano" and not tem_chave(CHAVE_PLANO):
            falta.append("entrar na sua conta do plano")
        if modo == "assinatura" and assinatura() == "claude" and not claude_instalado():
            falta.append("instalar o Claude Code")
        if modo == "assinatura" and assinatura() == "chatgpt" and not codex_instalado():
            falta.append("instalar o Codex CLI")
    if so in (None, "ouvido"):
        o = ouvido()
        if o == "groq" and modo == "plano":
            pass                                   # no plano, o Atlas ouve pelo servidor dele
        elif o == "groq" and not tem_chave(CHAVE_GROQ):
            falta.append("a chave do Groq (para ouvir)")
        elif o == "openai" and not tem_chave(CHAVE_OPENAI) and "a chave da OpenAI" not in falta:
            falta.append("a chave da OpenAI (para ouvir)")
        elif o == "local" and not local_instalado("faster_whisper"):
            falta.append("instalar o ouvido local (faster-whisper)")
    if so in (None, "voz"):
        if voz_provedor() == "openai" and not tem_chave(CHAVE_OPENAI) and \
                not any("OpenAI" in f for f in falta):
            falta.append("a chave da OpenAI (para falar)")
        elif voz_provedor() == "piper" and not piper_pronta():
            falta.append("instalar a voz Piper")
    return falta


def concluir(nome: str, cidade: str, modo: str, voz: str, idade: int | None = None,
             respostas: dict | None = None, nascimento: str | None = None) -> None:
    from config import preferencias
    definir_cerebro(modo)
    dados = {"nome": nome.strip()[:40], "cidade": cidade.strip()[:60]}
    d = ler_data(nascimento or "")
    if d is not None:
        dados["nascimento"] = d.isoformat()
        idade = idade_em(d)
    if idade:
        dados["idade"] = int(idade)
    if respostas:
        dados["respostas"] = respostas
    preferencias.salvar_extra("perfil", dados)
    if voz in VOZES:
        preferencias.salvar_extra("voz", voz)
    preferencias.salvar_extra("configurado", True)


def fatos_do_perfil(p: dict | None = None) -> list[str]:
    """O que o configurador ficou sabendo, em frases curtas para a memória (perfil.md)."""
    p = perfil() if p is None else p
    r = p.get("respostas") or {}
    fatos = []
    if p.get("nome"):
        fatos.append(f"Quer ser chamado de {p['nome']}")
    d = ler_data(p.get("nascimento") or "")
    if d is not None:                         # a idade sai da data (não fica velha na memória)
        fatos.append(f"Faz aniversário em {d.day} de {_MESES[d.month - 1]} (nasceu em {d.year})")
    elif p.get("idade"):
        fatos.append(f"Tem {p['idade']} anos (contou no configurador)")
    if p.get("cidade"):
        fatos.append(f"Mora em {p['cidade']}")
    if r.get("estuda") is True:
        onde = r.get("onde_estuda") or ""
        ano = r.get("ano") or ""
        letivo = r.get("ano_letivo")          # o ano do calendário em que ele contou a série
        fatos.append("Estuda" + (f" em {onde}" if onde else "") + (f", {ano}" if ano else "")
                     + (f" (em {letivo})" if ano and letivo else ""))
    elif r.get("estuda") is False:
        fatos.append("Não estuda")
    if r.get("trabalha") is True:
        fatos.append("Trabalha" + (f" com {r['trabalho']}" if r.get("trabalho") else ""))
    elif r.get("trabalha") is False:
        fatos.append("Não trabalha")
    if r.get("gostos"):
        fatos.append("Gosta de " + ", ".join(g.lower() for g in r["gostos"]))
    if r.get("quer"):
        fatos.append("Quer usar o Atlas para " + ", ".join(q.lower() for q in r["quer"]))
    return fatos


def lembrar_perfil() -> int:
    """Grava os fatos do configurador no perfil da memória (sem repetir o que já tem)."""
    from memoria import memoria
    ops = [{"arquivo": "perfil.md", "acao": "adicionar", "fato": f} for f in fatos_do_perfil()]
    return memoria.aplicar(ops) if ops else 0
