# SPDX-License-Identifier: MIT
"""Plugin Sites simples: o Haiku escreve os textos e este plugin monta um site de uma página
(index.html, sem nada de fora: funciona sem internet e em qualquer hospedagem grátis).

O Atlas nunca publica: o site fica numa pasta do PC. Quem quiser colocar na internet ouve o
passo a passo (Netlify Drop ou GitHub Pages, ambos grátis) e faz por conta própria.
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import unicodedata
import urllib.parse
from pathlib import Path

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

# fundo, cartão, texto, destaque, texto suave
CORES = {
    "gotinha": ("#141418", "#1f1f26", "#f5f5f7", "#ffa0b4", "#a9a9b4"),
    "claro": ("#f7f7fa", "#ffffff", "#1b1b22", "#3b6fd8", "#5d5d6b"),
    "doce": ("#fff6f3", "#ffffff", "#3a2228", "#e2557a", "#7d5a63"),
    "natureza": ("#f3f7f0", "#ffffff", "#1d2b1f", "#3f9b52", "#5a6b5c"),
    "noite": ("#0d1020", "#171b33", "#eef0ff", "#8c7cff", "#a3a8c9"),
    "sol": ("#fffaf0", "#ffffff", "#2b2112", "#f08a24", "#6e5f48"),
}
TIPOS = {"pessoal": "👋", "negocio": "🏪", "portfolio": "🎨", "evento": "🎉"}
PUBLICAR = ("Para colocar na internet, de graça: abra app.netlify.com/drop no navegador e arraste "
            "a pasta do site para lá. Ou use o GitHub Pages. Eu não publico sozinho.")


def _sem_acento(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _sem_acento(texto)).strip("-")[:50].rstrip("-") or "site"


def _pasta_xdg(chave: str, padrao: str) -> Path:
    try:
        r = subprocess.run(["xdg-user-dir", chave], capture_output=True, text=True, timeout=3)
        p = Path(r.stdout.strip())
        if r.returncode == 0 and p.is_absolute() and p != Path.home():
            return p
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / padrao


def pasta_saida() -> Path:
    escolhida = (plugin.configuracao("pasta", "") or "").strip()
    pasta = (Path(escolhida).expanduser() if escolhida
             else _pasta_xdg("DOCUMENTS", "Documentos") / "Atlas" / "Sites")
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def abrir(caminho: Path):
    """Abre no navegador (os testes trocam esta função)."""
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(caminho)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def _links_contato(contato: dict) -> list[tuple[str, str]]:
    """[(texto, href)] só com o que veio; nada é inventado."""
    links = []
    zap = re.sub(r"\D", "", str(contato.get("whatsapp") or ""))
    if len(zap) >= 10:
        # 10 ou 11 dígitos = DDD + número (o DDD 55 é do RS, não é o código do país)
        links.append(("WhatsApp", "https://wa.me/" + ("55" + zap if len(zap) in (10, 11) else zap)))
    insta = str(contato.get("instagram") or "").strip().lstrip("@")
    if re.fullmatch(r"[A-Za-z0-9._]{1,30}", insta or ""):
        links.append(("Instagram", f"https://instagram.com/{insta}"))
    email = str(contato.get("email") or "").strip()
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        links.append(("E-mail", "mailto:" + email))
    endereco = str(contato.get("endereco") or "").strip()
    if endereco:
        links.append((endereco, "https://www.openstreetmap.org/search?query="
                      + urllib.parse.quote(endereco)))
    return links


def montar_html(nome: str, tipo: str, frase: str, secoes: list, contato: dict, cores: str) -> str:
    fundo, cartao, texto, destaque, suave = CORES.get(cores, CORES["claro"])
    e = html.escape
    blocos = "".join(
        f'<article><h2>{e(str(s.get("titulo") or ""))}</h2>'
        + "".join(f"<p>{e(p.strip())}</p>" for p in str(s.get("texto") or "").split("\n") if p.strip())
        + "</article>" for s in secoes)
    contatos = "".join(f'<a class="botao" href="{e(h)}" target="_blank" rel="noopener">{e(t)}</a>'
                       for t, h in _links_contato(contato or {}))
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(nome)}</title><meta name="description" content="{e(frase)}">
<style>
:root{{--fundo:{fundo};--cartao:{cartao};--texto:{texto};--destaque:{destaque};--suave:{suave}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--fundo);color:var(--texto);
font-family:system-ui,"Segoe UI",Roboto,sans-serif;line-height:1.6}}
header{{min-height:62vh;display:flex;flex-direction:column;justify-content:center;align-items:center;
text-align:center;padding:12vh 20px 8vh;background:radial-gradient(circle at 50% 0,
color-mix(in srgb,var(--destaque) 28%,var(--fundo)),var(--fundo) 70%)}}
.icone{{font-size:3rem}}h1{{font-size:clamp(2.2rem,7vw,4.2rem);margin:.2em 0;line-height:1.1}}
header p{{font-size:clamp(1.05rem,2.6vw,1.4rem);color:var(--suave);max-width:36em;margin:0}}
main{{max-width:960px;margin:0 auto;padding:0 16px 40px;display:grid;gap:18px;
grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}}
article{{background:var(--cartao);border-radius:18px;padding:24px;
box-shadow:0 6px 24px color-mix(in srgb,var(--texto) 8%,transparent)}}
h2{{margin:0 0 .4em;color:var(--destaque);font-size:1.35rem}}article p{{margin:.4em 0}}
footer{{text-align:center;padding:36px 16px 48px}}
.botao{{display:inline-block;margin:6px;padding:12px 22px;border-radius:999px;background:var(--destaque);
color:var(--fundo);font-weight:600;text-decoration:none}}.botao:hover{{filter:brightness(1.08)}}
small{{display:block;color:var(--suave);margin-top:18px}}
</style></head><body>
<header><div class="icone">{TIPOS.get(tipo, "✨")}</div><h1>{e(nome)}</h1><p>{e(frase)}</p></header>
<main>{blocos}</main>
<footer>{contatos}<small>{e(nome)}</small></footer>
</body></html>
"""


@plugin.ferramenta(
    descricao=("Cria (ou refaz, com o mesmo nome) um site simples de uma página e abre no navegador. "
               "VOCÊ escreve os textos: uma frase de abertura e de 3 a 6 seções curtas (sobre, "
               "serviços/produtos, horários, depoimentos...). Contato só com o que a pessoa disse; "
               "nunca invente telefone, endereço ou e-mail. Não publica na internet."),
    parametros={
        "nome": {"type": "string", "description": "Nome da pessoa, loja ou evento."},
        "tipo": {"type": "string", "enum": list(TIPOS)},
        "frase": {"type": "string", "description": "Frase curta de abertura."},
        "secoes": {"type": "array", "maxItems": 10, "items": {
            "type": "object", "properties": {"titulo": {"type": "string"}, "texto": {"type": "string"}},
            "required": ["titulo", "texto"]}},
        "contato": {"type": "object", "properties": {
            "whatsapp": {"type": "string"}, "instagram": {"type": "string"},
            "email": {"type": "string"}, "endereco": {"type": "string"}}},
        "cores": {"type": "string", "enum": list(CORES)},
    },
    obrigatorios=["nome", "secoes"], nivel="avisa", tempo_maximo=20)
def criar_site(nome: str, secoes: list, tipo: str = "pessoal", frase: str = "",
               contato: dict | None = None, cores: str = "claro") -> Resultado:
    nome = (nome or "").strip()
    secoes = [s for s in (secoes or []) if isinstance(s, dict) and (s.get("titulo") or s.get("texto"))]
    if not nome or not secoes:
        return Resultado(False, "Preciso do nome do site e do que vai escrito nele.")
    pasta = pasta_saida() / _slug(nome)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / "index.html"
    if destino.exists():                                   # refazer guarda a versão de antes
        shutil.copy2(destino, pasta / "index.anterior.html")
    destino.write_text(montar_html(nome, tipo if tipo in TIPOS else "pessoal", frase or "",
                                   secoes[:10], contato or {}, cores if cores in CORES else "claro"),
                       encoding="utf-8")
    plugin.config.salvar(ultimo=str(destino))
    plugin.mostrar(f"🌐 {nome}")
    abrir(destino)
    return Resultado(True, "Pronto, o site abriu no navegador. Ele está só no seu PC; se quiser "
                           "pôr na internet, me pergunta como.", dados={"arquivo": str(destino)},
                     verificado=True)


@plugin.ferramenta(
    descricao="Explica como colocar na internet, de graça, o site criado pelo Atlas (a pessoa faz; o Atlas não publica).",
    nivel="livre")
def como_publicar_site() -> Resultado:
    ultimo = plugin.config.ler("ultimo")
    if ultimo and Path(ultimo).exists():
        abrir(Path(ultimo).parent)
        return Resultado(True, "Abri a pasta do site. " + PUBLICAR)
    return Resultado(True, PUBLICAR)
