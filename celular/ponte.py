"""Ponte entre o servidor do celular e o Atlas de verdade (nucleo/principal.py).

Usa o MESMO Haiku do Atlas (mesmo histórico e mesmo "posso?": um "sim" mandado pelo
celular confirma a ação pendente), o mesmo transcritor (Groq) e a mesma voz (Thalita).
A trava_conversa do Atlas impede que o celular e o microfone do PC conversem ao mesmo
tempo: se o PC está ouvindo, pensando ou falando, o celular recebe 409.
"""
import logging
import subprocess

from celular.servidor import Ocupado

log = logging.getLogger("atlas.celular")

OCUPADO = "O Atlas está conversando no PC agora. Tenta daqui a pouco."


class PonteAtlas:
    def __init__(self, atlas):
        self.atlas = atlas
        self.conversando = False
        self.humor = "neutro"

    def conversar(self, texto: str) -> dict:
        a = self.atlas
        # "mudo" = modo privado: o microfone do PC está desligado, mas o celular conversa
        if a.estado not in ("dormindo", "mudo") or not a.trava_conversa.acquire(blocking=False):
            raise Ocupado(OCUPADO)
        self.conversando = True
        try:
            log.info("Celular: %s", texto)
            frases, humor = [], None
            for frase in a.haiku.responder(texto):
                frases.append(frase)
                h = a.haiku.humor_da_frase.pop(frase, None)
                humor = humor or h
                log.info("Atlas (celular): %s", frase)
            self.humor = humor or "neutro"
            if a.ilha is not None and humor:
                a.ilha.humor(humor, 6.0)
            return {"resposta": " ".join(frases), "humor": self.humor}
        finally:
            self.conversando = False
            a.trava_conversa.release()

    def protocolo(self, nome: str) -> dict:
        """Protocolo de um toque (celular/protocolos.py): direto, sem o Haiku."""
        from celular import protocolos
        return protocolos.executar(self.atlas, nome)

    def transcrever(self, wav: bytes) -> str:
        return self.atlas.transcritor.transcrever(wav)

    def mp3(self, texto: str) -> bytes:
        from voz.thalita import TAXA_SAIDA
        pcm = self.atlas.voz._sintetizar(texto)
        return subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(TAXA_SAIDA), "-ac", "1",
             "-i", "pipe:0", "-b:a", "64k", "-f", "mp3", "pipe:1"],
            input=pcm.tobytes(), capture_output=True, check=True, timeout=30).stdout

    def estado(self) -> dict:
        a = self.atlas
        estado = "pensando" if self.conversando else a.estado
        humor, tocando = self.humor, None
        ilha = a.ilha
        if ilha is not None:
            try:
                humor = ilha.expressao()
                m = getattr(ilha, "_musica", None)
                if m and m.get("status") == "Playing":
                    from hud.ilha.dados import texto_musica
                    tocando = texto_musica(m) or None
            except Exception:
                pass
        return {"estado": estado, "humor": humor, "tocando": tocando,
                "proximo_evento": proximo_evento()}


def proximo_evento():
    try:
        from tempo import banco
        from tempo.agendador import nome_evento
        ev = banco.proximo()
        if not ev:
            return None
        return {"tipo": ev["tipo"], "quando": ev["quando"], "texto": ev.get("texto") or "",
                "nome": nome_evento(ev)}
    except Exception:
        log.exception("próximo evento")
        return None
