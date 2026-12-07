# SPDX-License-Identifier: MIT
"""Plugin Apresentações: o Haiku escreve o conteúdo (títulos e tópicos) e este plugin monta um
arquivo HTML só, sem internet e sem nada para instalar: abre no navegador, passa com as setas
ou clicando, F = tela cheia, e Ctrl+P salva em PDF (um slide por página).
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

# fundo, fundo 2, texto, destaque, texto suave
TEMAS = {
    "gotinha": ("#141418", "#24242c", "#f5f5f7", "#ffa0b4", "#aab"),
    "claro": ("#fafafc", "#e9edf5", "#1a1a22", "#3b6fd8", "#667"),
    "oceano": ("#06283d", "#0b4f6c", "#eaf6ff", "#47c6e8", "#9cc3d5"),
    "floresta": ("#10241a", "#1f4a33", "#eef7ee", "#8fd694", "#a9c8ad"),
    "por_do_sol": ("#2b1430", "#7a2e4a", "#fff3ea", "#ffb15e", "#e3b9b0"),
}
MAX_SLIDES = 20
MAX_TOPICOS = 7


def _sem_acento(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _sem_acento(texto)).strip("-")[:50].rstrip("-") or "apresentacao"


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
             else _pasta_xdg("DOCUMENTS", "Documentos") / "Atlas" / "Apresentações")
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def abrir(caminho: Path):
    """Abre no navegador (os testes trocam esta função)."""
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(caminho)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def montar_html(titulo: str, slides: list, tema: str = "gotinha", autor: str = "") -> str:
    fundo, fundo2, texto, destaque, suave = TEMAS.get(tema, TEMAS["gotinha"])
    e = html.escape
    partes = [f'<section class="capa"><h1>{e(titulo)}</h1>'
              + (f'<p class="autor">{e(autor)}</p>' if autor else "") + "</section>"]
    for s in slides:
        topicos = "".join(f"<li>{e(str(t))}</li>" for t in (s.get("topicos") or [])[:MAX_TOPICOS])
        nota = s.get("nota") or ""
        partes.append(f'<section><h2>{e(str(s.get("titulo") or ""))}</h2>'
                      + (f"<ul>{topicos}</ul>" if topicos else "")
                      + (f'<aside class="nota">{e(nota)}</aside>' if nota else "") + "</section>")
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<style>
:root{{--fundo:{fundo};--fundo2:{fundo2};--texto:{texto};--destaque:{destaque};--suave:{suave}}}
*{{box-sizing:border-box}}html,body{{margin:0;height:100%;background:var(--fundo);color:var(--texto);
font-family:system-ui,"Cantarell","Segoe UI",sans-serif;overflow:hidden}}
section{{position:absolute;inset:0;display:none;flex-direction:column;justify-content:center;
padding:6vh 8vw;background:radial-gradient(circle at 85% 15%,var(--fundo2),var(--fundo) 60%)}}
section.ativo{{display:flex;animation:entra .35s ease-out}}
@keyframes entra{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1}}}}
h1{{font-size:clamp(2.2rem,6vw,5rem);margin:0;line-height:1.1}}
h1::after,h2::after{{content:"";display:block;width:3.5em;height:.18em;margin-top:.35em;
border-radius:1em;background:var(--destaque)}}
h2{{font-size:clamp(1.6rem,4vw,3.2rem);margin:0 0 4vh}}
ul{{margin:0;padding-left:1.2em;font-size:clamp(1.1rem,2.4vw,2rem);line-height:1.5}}
li{{margin:.25em 0}}li::marker{{color:var(--destaque)}}
.autor{{color:var(--suave);font-size:clamp(1rem,2vw,1.6rem);margin-top:3vh}}
.nota{{color:var(--suave);margin-top:4vh;font-size:clamp(.9rem,1.6vw,1.3rem)}}
#num{{position:fixed;right:2vw;bottom:2vh;color:var(--suave);font-size:1rem}}
@media print{{@page{{size:landscape;margin:0}}html,body{{overflow:visible;height:auto}}
section{{display:flex!important;position:relative;height:100vh;page-break-after:always;animation:none}}
#num{{display:none}}}}
</style></head><body>
{"".join(partes)}
<div id="num"></div>
<script>
const s=[...document.querySelectorAll('section')];let i=0;
function ir(n){{i=Math.max(0,Math.min(s.length-1,n));s.forEach((x,k)=>x.classList.toggle('ativo',k===i));
document.getElementById('num').textContent=(i+1)+' / '+s.length}}
document.addEventListener('keydown',ev=>{{if(['ArrowRight','PageDown',' ','Enter'].includes(ev.key))ir(i+1);
if(['ArrowLeft','PageUp','Backspace'].includes(ev.key))ir(i-1);if(ev.key==='Home')ir(0);
if(ev.key==='End')ir(s.length-1);if(ev.key==='f'||ev.key==='F')document.documentElement.requestFullscreen?.()}});
document.addEventListener('click',ev=>ir(ev.clientX<innerWidth/3?i-1:i+1));ir(0);
</script></body></html>
"""


@plugin.ferramenta(
    descricao=("Monta uma apresentação de slides sobre um assunto e abre no navegador. VOCÊ escreve "
               "o conteúdo: de 4 a 12 slides (o padrão é uns 6), cada um com título e 3 a 5 "
               "tópicos curtos, certos e em português simples, do jeito que a pessoa vai falar. "
               "Use também para refazer uma apresentação com o mesmo título."),
    parametros={
        "titulo": {"type": "string"},
        "slides": {"type": "array", "maxItems": MAX_SLIDES, "items": {
            "type": "object",
            "properties": {"titulo": {"type": "string"},
                           "topicos": {"type": "array", "items": {"type": "string"}},
                           "nota": {"type": "string", "description": "Frase de rodapé (opcional)."}},
            "required": ["titulo"]}},
        "tema": {"type": "string", "enum": list(TEMAS)},
        "autor": {"type": "string", "description": "Nome na capa (opcional)."},
    },
    obrigatorios=["titulo", "slides"], nivel="avisa", tempo_maximo=20)
def criar_apresentacao(titulo: str, slides: list, tema: str = "", autor: str = "") -> Resultado:
    titulo = (titulo or "").strip()
    slides = [s for s in (slides or []) if isinstance(s, dict) and (s.get("titulo") or s.get("topicos"))]
    if not titulo or not slides:
        return Resultado(False, "Preciso de um título e do conteúdo dos slides.")
    slides = slides[:MAX_SLIDES]
    tema = tema if tema in TEMAS else plugin.configuracao("tema", "gotinha")
    destino = pasta_saida() / f"{_slug(titulo)}.html"
    destino.write_text(montar_html(titulo, slides, tema, autor), encoding="utf-8")
    plugin.config.salvar(ultima=str(destino))
    plugin.mostrar(f"📊 {titulo}")
    abrir(destino)
    return Resultado(True, f"Pronto, {len(slides) + 1} slides. Passa com as setas; para PDF, "
                           "aperta Ctrl+P.", dados={"arquivo": str(destino)}, verificado=True)


@plugin.ferramenta(descricao="Abre de novo a última apresentação montada pelo Atlas.", nivel="livre")
def abrir_ultima_apresentacao() -> Resultado:
    ultima = plugin.config.ler("ultima")
    if not ultima or not Path(ultima).exists():
        return Resultado(False, "Ainda não montei nenhuma apresentação.")
    abrir(Path(ultima))
    return Resultado(True, "Abri a última apresentação.")
