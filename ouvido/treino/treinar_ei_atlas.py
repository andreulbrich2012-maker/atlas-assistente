"""Treina o modelo próprio "Ei, Atlas" no openWakeWord, aqui no PC (sem Colab).

Como funciona:
  1. Gera falas de "Ei, Atlas" com ~20 vozes do Edge TTS (português, espanhol, italiano e
     multilíngues), com ritmo e tom variados.
  2. Gera falas que NÃO são "Ei, Atlas" (frases_negativas.txt), com as mesmas vozes.
  3. Bagunça o áudio como um microfone de verdade: eco de sala, ruído, volume, timbre.
  4. Transforma tudo nas características do openWakeWord (16 × 96 por janela de 1,28 s).
  5. Treina uma rede pequena contra essas falas + ~450 h de áudio geral (ACAV100M).
  6. Mede: quantos "Ei, Atlas" de vozes que ele nunca ouviu ele pega, e quantos alarmes
     falsos por hora dá em 11 h de áudio comum. Salva o melhor em modelos/ei_atlas.onnx.

Roda no ambiente de treino (com PyTorch), separado do Atlas:
  ~/.atlas/treino-palavra/.venv/bin/python ouvido/treino/treinar_ei_atlas.py
Gravações suas (opcional, melhora muito): ~/.atlas/treino-palavra/minhas/*.wav (16 kHz mono).
"""
import os
import asyncio
import random
import subprocess
import sys
import time
import wave
from pathlib import Path

import edge_tts
import numpy as np
import torch

# leve para o PC: no máximo 3 núcleos (o treino já derrubou o PC usando todos)
NUCLEOS = int(os.environ.get("ATLAS_NUCLEOS", 2))   # poucos núcleos: o PC esquenta fácil
torch.set_num_threads(NUCLEOS)
from openwakeword.utils import AudioFeatures
from scipy.signal import butter, fftconvolve, sosfilt

RAIZ = Path(__file__).resolve().parents[2]
PASTA = Path.home() / ".atlas" / "treino-palavra"
DADOS = PASTA / "dados"
# ATLAS_PALAVRA=jarvis treina o "Ei, Jarvis" do tema Jarvis (cache e arquivo próprios)
PALAVRA = os.environ.get("ATLAS_PALAVRA", "atlas")
CACHE = PASTA / ("cache" if PALAVRA == "atlas" else f"cache_{PALAVRA}")
SAIDA = RAIZ / "modelos" / f"ei_{PALAVRA}.onnx"
T = 16000
JANELA = 32000                     # 2,0 s → 16 janelas de características

VOZES_TREINO = [
    "pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural",
    "pt-PT-RaquelNeural", "es-ES-AlvaroNeural", "es-ES-ElviraNeural", "es-ES-XimenaNeural",
    "es-MX-DaliaNeural", "es-MX-JorgeNeural", "it-IT-DiegoNeural", "it-IT-ElsaNeural",
    "it-IT-GiuseppeMultilingualNeural", "it-IT-IsabellaNeural", "en-US-AvaMultilingualNeural",
    "en-US-BrianMultilingualNeural", "en-US-EmmaMultilingualNeural", "ko-KR-HyunsuMultilingualNeural",
]
VOZES_TESTE = ["pt-PT-DuarteNeural", "en-US-AndrewMultilingualNeural", "en-AU-WilliamMultilingualNeural"]
TEXTOS = {
    "atlas": ["Ei, Atlas.", "Ei, Atlas!", "Ei Atlas?", "Ei, Átlas.", "Ei... Atlas."],
    # do jeito que se fala no Brasil e do jeito em inglês
    "jarvis": ["Ei, Jarvis.", "Ei, Jarvis!", "Ei Jarvis?", "Ei, Djárvis.", "Hey, Jarvis.",
               "Hey Jarvis!", "Ei... Jarvis."],
}[PALAVRA]
RITMOS = ["-25%", "-15%", "-5%", "+0%", "+10%", "+20%"]
TONS = ["-20Hz", "-10Hz", "+0Hz", "+8Hz", "+16Hz"]

rng = np.random.default_rng(7)
random.seed(7)


# ---------------- 1-2. síntese ----------------
async def _sintetizar(texto, voz, ritmo, tom, sem):
    async with sem:
        for tentativa in range(3):
            try:
                mp3 = bytearray()
                async for p in edge_tts.Communicate(texto, voz, rate=ritmo, pitch=tom).stream():
                    if p["type"] == "audio":
                        mp3.extend(p["data"])
                pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "s16le",
                                      "-ac", "1", "-ar", str(T), "pipe:1"],
                                     input=bytes(mp3), capture_output=True, check=True).stdout
                return aparar(np.frombuffer(pcm, np.int16))
            except Exception:
                await asyncio.sleep(1 + tentativa)
        return None


def aparar(x):
    """Tira o silêncio do começo e do fim."""
    if len(x) == 0:
        return x
    env = np.convolve(np.abs(x.astype(np.float32)), np.ones(160) / 160, "same")
    ok = np.where(env > max(200, env.max() * 0.05))[0]
    return x[max(0, ok[0] - 800): ok[-1] + 800] if len(ok) else x


def gerar(nome, pedidos):
    arq = CACHE / f"{nome}.npy"
    if arq.exists():
        return list(np.load(arq, allow_pickle=True))
    print(f"Sintetizando {len(pedidos)} falas ({nome})...", flush=True)

    async def tudo():
        sem = asyncio.Semaphore(10)
        return await asyncio.gather(*[_sintetizar(*p, sem) for p in pedidos])

    clipes = [c for c in asyncio.run(tudo()) if c is not None and len(c) > 1600]
    CACHE.mkdir(parents=True, exist_ok=True)
    np.save(arq, np.array(clipes, dtype=object), allow_pickle=True)
    return clipes


def pedidos_positivos(vozes, por_voz):
    out = []
    for v in vozes:
        for _ in range(por_voz):
            out.append((random.choice(TEXTOS), v, random.choice(RITMOS), random.choice(TONS)))
    return out


# ---------------- 3. bagunçar o áudio ----------------
def ruido_colorido(n, cor):
    b = rng.normal(0, 1, n)
    if cor == "rosa":
        b = np.cumsum(b) - np.convolve(np.cumsum(b), np.ones(64) / 64, "same")
    elif cor == "marrom":
        b = np.cumsum(b)
        b -= np.convolve(b, np.ones(400) / 400, "same")
    return b / (np.std(b) + 1e-9)


def sala(rt60):
    n = int(rt60 * T)
    t = np.arange(n) / T
    r = rng.normal(0, 1, n) * np.exp(-6.9 * t / rt60)
    r[0] = 1.0
    return r / np.sqrt(np.sum(r ** 2))


PASSA_FAIXA = butter(4, [250, 3600], "bandpass", fs=T, output="sos")


def baguncar(clipe, fundos, final=True):
    x = clipe.astype(np.float32) / 32768
    f = rng.uniform(0.9, 1.1)                       # timbre/velocidade
    x = np.interp(np.arange(0, len(x) - 1, f), np.arange(len(x)), x)
    if rng.random() < 0.6:                          # eco de sala
        x = fftconvolve(x, sala(rng.uniform(0.15, 0.7)))[: len(x) + 2000]
    if rng.random() < 0.3:                          # microfone barato
        x = sosfilt(PASSA_FAIXA, x)
    x = x / (np.abs(x).max() + 1e-9) * rng.uniform(0.05, 0.9)
    jan = np.zeros(JANELA, np.float32)
    if final:                                       # a fala termina perto do fim da janela
        fim = JANELA - int(rng.uniform(0.05, 0.3) * T)
        x = x[-fim:]
    else:
        x = x[-(JANELA - 1600):]
        fim = int(rng.uniform(len(x), JANELA))
    jan[fim - len(x): fim] = x
    # ruído: colorido ou falatório de fundo
    snr = rng.uniform(3, 30)
    if rng.random() < 0.25 and fundos:
        b = sum(np.resize(random.choice(fundos), JANELA).astype(np.float32) for _ in range(3))
        b = b / (np.std(b) + 1e-9)
    else:
        b = ruido_colorido(JANELA, random.choice(["branco", "rosa", "marrom"]))
    pot = np.sqrt(np.mean(x ** 2)) + 1e-9
    jan += b * pot / (10 ** (snr / 20))
    return np.clip(jan * 32767, -32768, 32767).astype(np.int16)


def colado(clipe, frases_neg):
    """"Ei, Atlas" emendado na frase, sem pausa ("Ei Atlas abre o Chrome"): a janela termina
    0,1 a 0,4 s depois do fim da palavra, já no meio da frase seguinte. Sem isso o modelo só
    conhecia "Ei, Atlas" seguido de silêncio e não acordava com quem fala tudo de uma vez."""
    resto = random.choice(frases_neg).astype(np.float32)
    pausa = np.zeros(int(rng.uniform(0, 0.12) * T), np.float32)
    depois = int(rng.uniform(0.1, 0.4) * T)
    junto = np.concatenate([clipe.astype(np.float32), pausa, resto[:depois]])
    return baguncar(np.clip(junto, -32768, 32767).astype(np.int16), frases_neg, final=True)


def minhas_gravacoes():
    pasta = PASTA / "minhas"
    clipes = []
    for arq in sorted(pasta.glob("*.wav")) if pasta.exists() else []:
        with wave.open(str(arq)) as w:
            if w.getframerate() == T and w.getnchannels() == 1:
                clipes.append(aparar(np.frombuffer(w.readframes(w.getnframes()), np.int16)))
    return clipes


# ---------------- 4. características ----------------
FEAT = None


def caracteristicas(janelas):
    global FEAT
    FEAT = FEAT or AudioFeatures(inference_framework="onnx", ncpu=NUCLEOS)
    return FEAT.embed_clips(np.stack(janelas), batch_size=128, ncpu=NUCLEOS)[:, -16:, :].astype(np.float32)


def acav():
    """Características do ACAV100M (baixadas em parte): memmap (N, 16, 96) float16."""
    arq = DADOS / "acav_parcial.npy"
    with open(arq, "rb") as f:
        versao = np.lib.format.read_magic(f)
        ler = np.lib.format.read_array_header_1_0 if versao == (1, 0) else np.lib.format.read_array_header_2_0
        forma, _, tipo = ler(f)
        inicio = f.tell()
    linha = int(np.prod(forma[1:])) * np.dtype(tipo).itemsize
    n = (arq.stat().st_size - inicio) // linha
    return np.memmap(arq, dtype=tipo, mode="r", offset=inicio, shape=(n, *forma[1:]))


# ---------------- 5. rede ----------------
class Rede(torch.nn.Module):
    def __init__(self, oculta=96):
        super().__init__()
        self.f = torch.nn.Sequential(
            torch.nn.Flatten(),
            torch.nn.Linear(16 * 96, oculta), torch.nn.LayerNorm(oculta), torch.nn.ReLU(),
            torch.nn.Linear(oculta, oculta), torch.nn.LayerNorm(oculta), torch.nn.ReLU(),
            torch.nn.Linear(oculta, 1), torch.nn.Sigmoid())

    def forward(self, x):
        return self.f(x)


LIMIARES = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99]
META_FALSOS = 0.5                    # alarmes falsos por hora aceitos


def notas_validacao(modelo, validacao):
    jan = np.lib.stride_tricks.sliding_window_view(validacao, (16, 96))[:, 0]
    notas = []
    with torch.no_grad():
        for i in range(0, len(jan), 8192):
            notas.append(modelo(torch.from_numpy(np.ascontiguousarray(jan[i:i + 8192]))).numpy()[:, 0])
    return np.concatenate(notas)


def falsos_por_hora(notas, limiar, horas):
    eventos, ultimo = 0, -100
    for i in np.where(notas >= limiar)[0]:
        if i - ultimo > 12:                         # 1 s entre alarmes = 1 alarme só
            eventos += 1
        ultimo = i
    return eventos / horas


def avaliar(modelo, xt, validacao):
    """Para cada limiar: quanto pega de vozes novas e quantos alarmes falsos dá por hora.
    Devolve o melhor limiar que fica dentro da meta de alarmes falsos."""
    horas = len(validacao) * 0.08 / 3600
    nv = notas_validacao(modelo, validacao)
    with torch.no_grad():
        nt = modelo(torch.from_numpy(xt)).numpy()[:, 0]
    melhor = None
    for lim in LIMIARES:
        fph = falsos_por_hora(nv, lim, horas)
        acerto = float((nt >= lim).mean())
        if fph <= META_FALSOS and (melhor is None or acerto > melhor[1]):
            melhor = (lim, acerto, fph)
    resumo = {lim: (float((nt >= lim).mean()), falsos_por_hora(nv, lim, horas)) for lim in (0.5, 0.9, 0.98)}
    return melhor, resumo


def main():
    t0 = time.time()
    frases = [l.strip() for l in open(RAIZ / "ouvido" / "treino" / "frases_negativas.txt") if l.strip()]
    pos = gerar("positivos", pedidos_positivos(VOZES_TREINO, 70))
    pos_teste = gerar("positivos_teste", pedidos_positivos(VOZES_TESTE, 30))
    neg = gerar("negativos", [(f, v, random.choice(RITMOS), random.choice(TONS))
                              for f in frases for v in random.sample(VOZES_TREINO + VOZES_TESTE, 8)])
    meus = minhas_gravacoes()
    print(f"Falas: {len(pos)} positivas, {len(pos_teste)} de teste, {len(neg)} negativas, "
          f"{len(meus)} gravações suas", flush=True)

    feats = CACHE / f"caracteristicas_colado_{len(meus)}.npz"   # "colado": com a fala emendada
    if feats.exists():
        z = np.load(feats)
        xp, xt, xn = z["xp"], z["xt"], z["xn"]
    else:
        xp, xt, xn = extrair(pos, pos_teste, neg, meus)
        np.savez(feats, xp=xp, xt=xt, xn=xn)
    geral = acav()
    validacao = np.load(DADOS / "validacao.npy").astype(np.float32)
    print(f"Características: {len(xp)} positivas, {len(xn)} negativas próprias, "
          f"{len(geral)} janelas de áudio geral ({time.time() - t0:.0f}s)", flush=True)
    treinar(xp, xt, xn, geral, validacao, t0)


def extrair(pos, pos_teste, neg, meus):
    print("Bagunçando o áudio e extraindo características...", flush=True)
    xp = caracteristicas([baguncar(c, neg) for c in pos for _ in range(6)]
                         + [colado(c, neg) for c in pos for _ in range(3)]
                         + [baguncar(c, neg) for c in meus for _ in range(30)]
                         + [colado(c, neg) for c in meus for _ in range(10)])
    xt = caracteristicas([baguncar(c, neg) for c in pos_teste for _ in range(3)]
                         + [colado(c, neg) for c in pos_teste for _ in range(2)])
    xn = caracteristicas([baguncar(c, neg, final=False) for c in neg for _ in range(3)]
                         # pedaços de "Ei, Atlas" cortados no meio também são negativos
                         + [baguncar(c[: int(len(c) * rng.uniform(0.3, 0.6))], neg) for c in pos[:600]])
    return xp, xt, xn


def treinar(xp, xt, xn, geral, validacao, t0):
    torch.manual_seed(7)
    modelo = Rede()
    otim = torch.optim.AdamW(modelo.parameters(), lr=1e-3, weight_decay=1e-3)
    passos = int(os.environ.get("ATLAS_PASSOS", 20000))   # treinar mais: ATLAS_PASSOS=40000
    agenda = torch.optim.lr_scheduler.OneCycleLR(otim, max_lr=1e-3, total_steps=passos)
    bce = torch.nn.BCELoss(reduction="none")
    xp_t, xn_t = torch.from_numpy(xp), torch.from_numpy(xn)
    melhor = None
    for passo in range(1, passos + 1):
        ip = torch.randint(len(xp_t), (128,))
        ineg = torch.randint(len(xn_t), (128,))
        ig = np.sort(rng.integers(0, len(geral), 1024))
        x = torch.cat([xp_t[ip], xn_t[ineg], torch.from_numpy(geral[ig].astype(np.float32))])
        y = torch.cat([torch.ones(128), torch.zeros(128 + 1024)])
        peso_neg = 1 + 79 * min(1.0, passo / (passos * 0.6))   # cada vez mais rigoroso com alarme falso
        w = torch.cat([torch.ones(128), torch.full((128 + 1024,), peso_neg)])
        loss = (bce(modelo(x)[:, 0], y) * w).mean()
        otim.zero_grad()
        loss.backward()
        otim.step()
        agenda.step()
        if passo % 1000 == 0:
            modelo.eval()
            escolha, resumo = avaliar(modelo, xt, validacao)
            modelo.train()
            txt = "  ".join(f"limiar {k}: pega {a:5.1%}, {f:5.2f} falsos/h" for k, (a, f) in resumo.items())
            print(f"passo {passo:5d}  perda {loss.item():.4f}  {txt}", flush=True)
            if escolha and (melhor is None or escolha[1] > melhor[1]):
                melhor = (escolha[0], escolha[1], escolha[2], {k: v.clone() for k, v in modelo.state_dict().items()})
                print(f"   ↳ melhor até agora: limiar {escolha[0]}, pega {escolha[1]:.1%}, "
                      f"{escolha[2]:.2f} falsos/h", flush=True)

    if melhor is None:
        print(f"Nenhuma versão ficou abaixo de {META_FALSOS} alarme falso por hora. Não salvei.")
        sys.exit(1)
    limiar, acerto, fph, estado = melhor
    anterior = SAIDA.with_suffix(".json")
    if anterior.exists() and not os.environ.get("ATLAS_SUBSTITUIR"):
        import json as _json
        velho = _json.loads(anterior.read_text())
        if acerto <= velho.get("acerto_vozes_novas", 0):
            print(f"\nO novo pega {acerto:.1%}, o atual pega {velho['acerto_vozes_novas']:.1%}: "
                  "mantive o atual.")
            return
    modelo.load_state_dict(estado)
    modelo.eval()
    SAIDA.parent.mkdir(exist_ok=True)
    torch.onnx.export(modelo, torch.zeros(1, 16, 96), str(SAIDA), input_names=["input"],
                      output_names=["output"], dynamic_axes={"input": {0: "lote"}, "output": {0: "lote"}},
                      opset_version=13, dynamo=False)
    import json
    SAIDA.with_suffix(".json").write_text(json.dumps({"limiar": limiar, "acerto_vozes_novas": acerto,
                                                      "falsos_por_hora": fph}, indent=2))
    print(f"\nSalvo {SAIDA} (limiar {limiar}): pega {acerto:.1%} de vozes novas, {fph:.2f} alarmes falsos/h "
          f"({(time.time() - t0) / 60:.1f} min)")


if __name__ == "__main__":
    main()
