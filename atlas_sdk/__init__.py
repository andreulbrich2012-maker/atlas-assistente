# SPDX-License-Identifier: MIT
"""SDK de plugins do Atlas (licença MIT, separado do núcleo GPL).

Um plugin só importa daqui; nunca do núcleo. O carregador do Atlas (plugins/carregador.py)
liga o plugin ao assistente: entrega as ferramentas ao Haiku, manda os eventos, mostra o que
o plugin pedir na ilha e dá a ele uma pasta de dados só dele.

Exemplo mínimo (arquivo principal.py dentro de ~/.atlas/plugins/dado/):

    from atlas_sdk import Plugin, Resultado

    plugin = Plugin()

    @plugin.ferramenta(descricao="Rola um dado. Use quando pedirem um número da sorte.",
                       parametros={"lados": {"type": "integer", "minimum": 2}})
    def rolar_dado(lados: int = 6) -> Resultado:
        import random
        n = random.randint(1, lados)
        plugin.mostrar(f"🎲 {n}")
        return Resultado(True, f"Deu {n}.")

    @plugin.ao("acordou")
    def oi(**dados):
        ...
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

__all__ = ["Plugin", "Resultado", "EVENTOS", "NIVEIS", "PERMISSOES", "FILTROS"]
__version__ = "0.3.0"

# O que o Atlas avisa aos plugins (plugin.ao("..."))
EVENTOS = {
    "acordou": "o Atlas foi chamado (palavra de ativação ou tecla Home)",
    "dormiu": "a conversa acabou e o Atlas voltou a esperar",
    "falou": "o Atlas falou uma frase (dados: texto=...)",
    "chegada": "o usuário voltou para casa (as 3 palmas depois do 'vou sair')",
}

# Nível de cada ferramenta, igual ao do núcleo (executor/contrato.py)
NIVEIS = ("livre", "avisa", "confirma")

# O que um plugin pode pedir no plugin.toml (permissoes = [...])
PERMISSOES = {
    "internet": "acessar a internet",
    "arquivos": "ler e mudar arquivos do computador",
    "microfone": "ouvir o microfone",
    "tela": "ver o que está na tela",
    "controlar_pc": "controlar o computador (teclado, mouse, programas)",
}

# Textos que um plugin pode transformar antes de o Atlas usar
FILTROS = {
    "prompt": "o texto de personalidade mandado ao Haiku",
    "texto": "textos mostrados ou falados pelo Atlas",
}

log = logging.getLogger("atlas.sdk")


@dataclass
class Resultado:
    """O que uma ferramenta devolve. Mesmo formato do núcleo."""
    ok: bool
    mensagem: str                          # curta, em português; o Haiku resume em voz
    dados: Any = None
    verificado: bool = False


@dataclass
class FerramentaPlugin:
    nome: str
    descricao: str
    parametros: dict                       # JSON Schema completo (type: object, ...)
    nivel: str
    funcao: Callable[..., Resultado]
    tempo_maximo: float = 10.0
    perguntar_se: Optional[str] = None     # chave liga_desliga: ligada = pede o sim antes


@dataclass
class Contexto:
    """O que o carregador entrega ao plugin quando ele é ligado."""
    nome: str
    pasta_dados: Path
    mostrar: Callable[[str], bool] = lambda texto: False
    permissoes: list = field(default_factory=list)
    configuracoes: dict = field(default_factory=dict)      # [[configuracoes]] do plugin.toml
    token: Callable[[str], Optional[str]] = lambda servico: None
    avisar: Callable[[str], bool] = lambda texto: False     # ilha + o Atlas fala a frase
    usuario: dict = field(default_factory=dict)            # {"nome", "cidade"} do perfil


class Configuracao:
    """config.json na pasta de dados do plugin."""

    def __init__(self, plugin: "Plugin"):
        self._plugin = plugin

    def _arquivo(self) -> Path:
        return self._plugin.pasta / "config.json"

    def ler(self, chave: Optional[str] = None, padrao=None):
        try:
            tudo = json.loads(self._arquivo().read_text(encoding="utf-8"))
            if not isinstance(tudo, dict):
                tudo = {}
        except Exception:
            tudo = {}
        if chave is None:
            return tudo
        return tudo.get(chave, padrao)

    def salvar(self, **mudancas) -> dict:
        tudo = self.ler()
        tudo.update(mudancas)
        destino = self._arquivo()
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.write_text(json.dumps(tudo, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(destino)
        return tudo


class Plugin:
    """O objeto central de um plugin. Crie um por plugin, no nível do módulo."""

    def __init__(self):
        self.ferramentas: list[FerramentaPlugin] = []
        self.ouvintes: dict[str, list[Callable]] = {}
        self.filtros: dict[str, list[Callable[[str], str]]] = {}
        self._ao_ligar: list[Callable] = []
        self._ao_desligar: list[Callable] = []
        self._ao_mudar: list[Callable[[dict], Any]] = []
        self._contexto: Optional[Contexto] = None
        self.config = Configuracao(self)

    # ---------- registrar coisas (no import do plugin) ----------

    def ferramenta(self, descricao: str, parametros: Optional[dict] = None,
                   obrigatorios: Optional[list] = None, nivel: str = "livre",
                   nome: Optional[str] = None, tempo_maximo: float = 10.0,
                   perguntar_se: Optional[str] = None):
        """Decorador: a função vira uma ferramenta que o Haiku pode chamar.

        parametros: as "properties" do JSON Schema ({"lados": {"type": "integer"}}) ou o
        esquema inteiro ({"type": "object", "properties": ..., "required": [...]}).
        nivel: "livre" (faz direto), "avisa" (faz e conta) ou "confirma" (pergunta antes).
        perguntar_se: chave de uma configuração liga_desliga do plugin; enquanto ela estiver
        ligada, a ferramenta pede o sim antes, como "confirma" (a pessoa escolhe nos Ajustes).
        """
        if nivel not in NIVEIS:
            raise ValueError(f"nível inválido: {nivel} (use {', '.join(NIVEIS)})")
        esquema = dict(parametros or {})
        if esquema.get("type") != "object":
            esquema = {"type": "object", "properties": esquema, "required": list(obrigatorios or [])}
        esquema.setdefault("properties", {})
        esquema.setdefault("required", [])

        def decorar(funcao):
            self.ferramentas.append(FerramentaPlugin(
                nome=nome or funcao.__name__, descricao=descricao, parametros=esquema,
                nivel=nivel, funcao=funcao, tempo_maximo=tempo_maximo,
                perguntar_se=perguntar_se))
            return funcao
        return decorar

    def ao(self, evento: str):
        """Decorador: chama a função quando o evento acontece. Ela recebe **dados."""
        if evento not in EVENTOS:
            raise ValueError(f"evento desconhecido: {evento} (use {', '.join(EVENTOS)})")

        def decorar(funcao):
            self.ouvintes.setdefault(evento, []).append(funcao)
            return funcao
        return decorar

    def filtro(self, alvo: str):
        """Decorador: a função recebe um texto e devolve o texto mudado ("prompt" ou "texto")."""
        if alvo not in FILTROS:
            raise ValueError(f"filtro desconhecido: {alvo} (use {', '.join(FILTROS)})")

        def decorar(funcao):
            self.filtros.setdefault(alvo, []).append(funcao)
            return funcao
        return decorar

    def ao_ligar(self, funcao):
        """Decorador: roda quando o plugin é ligado (já com a pasta de dados pronta)."""
        self._ao_ligar.append(funcao)
        return funcao

    def ao_desligar(self, funcao):
        """Decorador: roda quando o plugin é desligado (pare threads, feche arquivos)."""
        self._ao_desligar.append(funcao)
        return funcao

    def ao_mudar_configuracoes(self, funcao):
        """Decorador: roda quando o usuário muda as configurações no app.
        A função recebe o dicionário novo (todas as chaves, já com os padrões)."""
        self._ao_mudar.append(funcao)
        return funcao

    # ---------- usar o Atlas (depois de ligado) ----------

    @property
    def configuracoes(self) -> dict:
        """O que o usuário escolheu em "Configurar" (os [[configuracoes]] do plugin.toml)."""
        return dict(self._contexto.configuracoes) if self._contexto else {}

    def configuracao(self, chave: str, padrao=None):
        """Uma configuração ("cidade", "unidade"...). Antes de ligar, devolve o padrao."""
        return self.configuracoes.get(chave, padrao)

    def token(self, servico: str) -> Optional[str]:
        """O token de um login (campo tipo "login" com servico = ...). None se não entrou.
        Nunca escreva o token em log nem na ilha."""
        if self._contexto is None:
            return None
        try:
            return self._contexto.token(servico)
        except Exception:
            log.exception("Plugin %s: não deu para ler o login de %s", self.nome, servico)
            return None

    @property
    def ligado(self) -> bool:
        return self._contexto is not None

    @property
    def nome(self) -> str:
        return self._contexto.nome if self._contexto else ""

    @property
    def pasta(self) -> Path:
        """Pasta de dados só deste plugin (existe enquanto ele está ligado)."""
        if self._contexto is None:
            raise RuntimeError("O plugin ainda não foi ligado pelo Atlas.")
        return self._contexto.pasta_dados

    @property
    def permissoes(self) -> list:
        return list(self._contexto.permissoes) if self._contexto else []

    def mostrar(self, texto: str) -> bool:
        """Mostra um texto curto na ilha. Devolve False se a ilha não estiver ligada."""
        if self._contexto is None or not texto:
            return False
        try:
            return bool(self._contexto.mostrar(str(texto)))
        except Exception:
            log.exception("Plugin %s: não deu para mostrar na ilha", self.nome)
            return False

    def avisar(self, texto: str) -> bool:
        """Mostra na ilha E o Atlas fala a frase (espera a conversa atual acabar).
        Use só para o que importa (alerta, chuva chegando): o Atlas não deve falar demais.
        Devolve False se não deu para avisar (aí ao menos tenta mostrar na ilha)."""
        if self._contexto is None or not texto:
            return False
        try:
            return bool(self._contexto.avisar(str(texto)))
        except Exception:
            log.exception("Plugin %s: não deu para avisar", self.nome)
            return self.mostrar(texto)

    @property
    def usuario(self) -> dict:
        """O que o Atlas sabe de quem usa: {"nome": "Ana", "cidade": "Curitiba"}.
        Os campos podem vir vazios ("") se o configurador ainda não perguntou."""
        if self._contexto is None:
            return {"nome": "", "cidade": ""}
        return {"nome": "", "cidade": "", **self._contexto.usuario}

    # ---------- usado pelo carregador ----------

    def _ligar(self, contexto: Contexto):
        contexto.pasta_dados.mkdir(parents=True, exist_ok=True)
        self._contexto = contexto
        try:
            for f in self._ao_ligar:
                f()
        except Exception:
            self._contexto = None
            raise

    def _mudar_configuracoes(self, novas: dict):
        if self._contexto is None:
            return
        self._contexto.configuracoes = dict(novas)
        for f in self._ao_mudar:
            f(dict(novas))

    def _desligar(self):
        try:
            for f in self._ao_desligar:
                f()
        finally:
            self._contexto = None
