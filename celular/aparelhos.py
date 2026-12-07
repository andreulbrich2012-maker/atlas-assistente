"""Aparelhos pareados (celular, relógio) e o código de pareamento.

Os tokens ficam em <DADOS>/aparelhos.json, guardados só como hash (sha256): quem ler o
arquivo não consegue se passar pelo celular. Remover um aparelho revoga o token na hora.

O código de pareamento tem 6 dígitos, vale 5 minutos, serve uma vez só e morre depois de
5 tentativas erradas (para ninguém ficar chutando).
"""
import hashlib
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path

log = logging.getLogger("atlas.celular")

VALIDADE_CODIGO = 5 * 60
TENTATIVAS = 5
TIPOS = ("celular", "relogio")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Aparelhos:
    def __init__(self, pasta: Path | None = None):
        if pasta is None:
            from config import ajustes
            pasta = ajustes.DADOS
        self.arquivo = Path(pasta) / "aparelhos.json"
        self._trava = threading.Lock()
        self._codigo = None          # (código, vale_até, tentativas erradas)
        self.ao_parear = []          # funções (aparelho: dict) chamadas depois de parear

    # ---------- arquivo ----------
    def _ler(self) -> list:
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
            return dados if isinstance(dados, list) else []
        except FileNotFoundError:
            return []
        except Exception:
            log.exception("aparelhos.json ilegível; começando vazio")
            return []

    def _gravar(self, lista: list):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.arquivo)

    # ---------- código de pareamento ----------
    def gerar_codigo(self) -> str:
        codigo = f"{secrets.randbelow(1_000_000):06d}"
        with self._trava:
            self._codigo = [codigo, time.time() + VALIDADE_CODIGO, 0]
        return codigo

    def codigo_ativo(self) -> bool:
        with self._trava:
            return bool(self._codigo and time.time() < self._codigo[1])

    def parear(self, codigo: str, aparelho: str, nome: str) -> str | None:
        """Confere o código; se certo, cria o aparelho e devolve o token (só desta vez)."""
        with self._trava:
            c = self._codigo
            if not c or time.time() > c[1]:
                self._codigo = None
                return None
            if not secrets.compare_digest(str(codigo).strip(), c[0]):
                c[2] += 1
                if c[2] >= TENTATIVAS:
                    log.warning("Código de pareamento errado %d vezes: cancelado", c[2])
                    self._codigo = None
                return None
            self._codigo = None          # vale uma vez só
            token = secrets.token_urlsafe(32)
            novo = {
                "id": secrets.token_hex(4),
                "nome": (nome or aparelho).strip()[:40] or aparelho,
                "aparelho": aparelho if aparelho in TIPOS else "celular",
                "token": _hash(token),
                "criado": time.strftime("%Y-%m-%d %H:%M"),
                "visto": time.strftime("%Y-%m-%d %H:%M"),
            }
            lista = self._ler()
            lista.append(novo)
            self._gravar(lista)
        log.info("Aparelho pareado: %s (%s)", novo["nome"], novo["aparelho"])
        for f in list(self.ao_parear):
            try:
                f(self.publico(novo))
            except Exception:
                log.exception("ao_parear falhou")
        return token

    # ---------- tokens ----------
    def conferir(self, token: str) -> dict | None:
        """Token válido -> o aparelho (sem o hash); senão None."""
        if not token:
            return None
        h = _hash(token)
        with self._trava:
            lista = self._ler()
            for a in lista:
                if secrets.compare_digest(a.get("token", ""), h):
                    agora = time.strftime("%Y-%m-%d %H:%M")
                    if a.get("visto") != agora:      # grava no máximo uma vez por minuto
                        a["visto"] = agora
                        self._gravar(lista)
                    return self.publico(a)
        return None

    @staticmethod
    def publico(a: dict) -> dict:
        return {k: v for k, v in a.items() if k != "token"}

    def listar(self) -> list:
        with self._trava:
            return [self.publico(a) for a in self._ler()]

    def remover(self, nome_ou_id: str) -> list:
        """Remove (revoga) os aparelhos com esse id ou nome. Devolve os removidos."""
        from executor.ferramentas._comum import normalizar
        alvo = normalizar(nome_ou_id)
        with self._trava:
            lista = self._ler()
            fora = [a for a in lista if a.get("id") == nome_ou_id.strip()
                    or normalizar(a.get("nome", "")) == alvo]
            if not fora:      # "o relógio" -> pelo tipo, se for um só
                fora = [a for a in lista if a.get("aparelho") == alvo
                        or alvo in normalizar(a.get("nome", "")).split()]
                if len(fora) > 1:
                    return []
            if fora:
                self._gravar([a for a in lista if a not in fora])
        return [self.publico(a) for a in fora]

    def restaurar(self, removidos: list, hashes: dict):
        with self._trava:
            lista = self._ler()
            for a in removidos:
                lista.append(dict(a, token=hashes[a["id"]]))
            self._gravar(lista)

    def hashes(self) -> dict:
        with self._trava:
            return {a["id"]: a["token"] for a in self._ler()}
