"""Registro do executor: junta as ferramentas, confere permissão, executa, verifica e audita.

Regra de ouro: a IA decide, o executor faz. O Haiku só pede ferramentas desta lista;
nunca há comando livre no terminal.

Uso:
    registro = Registro()                       # pasta de dados = config.ajustes.DADOS
    registro.para_api()                         # lista de tools para a API da Anthropic
    registro.executar("mudar_volume", {"acao": "subir"})
    registro.executar("desligar_pc", {}, confirmado=True)
"""
import importlib
import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from executor.contrato import Ferramenta, Nivel, Resultado

log = logging.getLogger("atlas.executor")

# Módulos que podem ter uma lista FERRAMENTAS. Se algum não existir, é só pulado.
MODULOS = [
    "executor.ferramentas.sistema",
    "executor.ferramentas.midia",
    # audio, apps, janelas, web e tela: agora quem registra é o plugin obrigatório
    # "controle_pc" (plugins/exemplos/controle_pc); se ele não ligar, reserva do núcleo.
    # executor.ferramentas.navegador: agora quem registra é o plugin "navegador"
    "executor.ferramentas.arquivos",
    "executor.ferramentas.energia",
    "executor.ferramentas.notificar",
    "executor.ferramentas.claude_sessoes",
    "executor.ferramentas.claude_trabalhos",
    "executor.ferramentas.diagnostico",
    "executor.ferramentas.duet",
    # tempo.ferramentas: agora quem registra é o plugin obrigatório "lembretes"
    # (plugins/exemplos/lembretes); se ele não ligar, o núcleo registra estas de reserva.
    # tempo.manha e hud.chegada.ferramentas: agora do plugin obrigatório "rotinas"
    # (plugins/exemplos/rotinas); tempo.noite fica só com marcar_ferias.
    "tempo.email_noite",
    "tempo.noite",
    "memoria.ferramentas",
    "vigia.pc",
    "hud.ferramentas",
    # xadrez, festa e amizade: agora dos plugins oficiais "xadrez", "festa" e "amizade"
    "hud.miniapps.mapinha.ferramentas",
    # hud.noticias.ferramentas: agora do plugin oficial "noticias" (plugins/exemplos/noticias)
    "hud.ilha.ferramentas",
    # celular.ferramentas e celular.notificacoes: agora do plugin "celular" (o servidor do
    # celular/relógio continua no núcleo); tv.ferramentas: agora do plugin "tv"
    # escola.ferramentas: agora quem registra é o plugin "escola" (plugins/exemplos/escola)
    "gastos.ferramentas",
    "ouvido.privado",
]

_atual = None                # o último Registro criado (o do Atlas): ferramentas chamam outras


def atual():
    """O registro em uso (para um gancho chamar outra ferramenta em tempo de execução)."""
    return _atual

PENDENTE_VALIDADE = 90.0     # segundos que um "posso?" fica esperando o sim

_TIPOS = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}


class Registro:
    def __init__(self, pasta_dados: Optional[Path] = None, modulos: Optional[list] = None,
                 ferramentas: Optional[list] = None):
        """pasta_dados: onde fica o atlas.db (nos testes, uma pasta temporária).
        modulos: nomes de módulo para importar (padrão: MODULOS).
        ferramentas: lista extra de Ferramenta (útil nos testes)."""
        if pasta_dados is None:
            from config import ajustes
            pasta_dados = ajustes.DADOS
        self.pasta = Path(pasta_dados)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.banco = self.pasta / "atlas.db"
        self._trava = threading.Lock()
        self.ferramentas: dict = {}
        self.ultimo_desfazer = None          # (nome da ferramenta, função desfazer)
        self.pendente = None                 # {"nome", "argumentos", "quando"} esperando o sim
        self.ao_executar: list = []          # funções (nome, argumentos, Resultado) após executar
        self._criar_tabela()
        global _atual
        _atual = self

        for nome_modulo in (MODULOS if modulos is None else modulos):
            self._carregar_modulo(nome_modulo)
        for f in ferramentas or []:
            self.adicionar(f)
        self.adicionar(Ferramenta(
            nome="desfazer_ultima",
            descricao="Desfaz a última ação que pode ser desfeita (por exemplo, volta o volume "
                      "ou tira um arquivo da Lixeira). Use quando o usuário disser 'desfaz' ou 'volta'.",
            parametros={"type": "object", "properties": {}, "required": []},
            nivel=Nivel.LIVRE,
            funcao=self._desfazer_ultima,
        ))

    # ---------- montagem ----------

    def _carregar_modulo(self, nome_modulo: str):
        try:
            modulo = importlib.import_module(nome_modulo)
        except ModuleNotFoundError as e:
            # só ignora se o que falta é o próprio módulo (não uma dependência dele)
            if e.name and nome_modulo.startswith(e.name):
                return
            log.warning("Módulo %s não carregou: %s", nome_modulo, e)
            return
        except Exception as e:
            log.warning("Módulo %s não carregou: %s", nome_modulo, e)
            return
        for f in getattr(modulo, "FERRAMENTAS", []):
            self.adicionar(f)

    def adicionar(self, ferramenta: Ferramenta):
        if ferramenta.nome in self.ferramentas:
            log.warning("Ferramenta repetida, fica a primeira: %s", ferramenta.nome)
            return
        self.ferramentas[ferramenta.nome] = ferramenta

    def plugins_adiados(self) -> list:
        """Os plugins cujas ferramentas estão adiadas (a IA procura quando precisa)."""
        return sorted({f.tags[1] for f in self.ferramentas.values()
                       if f.adiada and len(f.tags) > 1 and f.tags[0] == "plugin"})

    def para_api(self) -> list:
        """Tools para a API, em ordem fixa (ajuda o cache). PROIBIDO nem é oferecido."""
        return [f.para_api() for nome, f in sorted(self.ferramentas.items())
                if f.nivel != Nivel.PROIBIDO]

    # ---------- execução ----------

    def executar(self, nome: str, argumentos: Optional[dict] = None,
                 confirmado: bool = False) -> Resultado:
        argumentos = dict(argumentos or {})
        inicio = time.time()
        f = self.ferramentas.get(nome)
        if f is None:
            res = Resultado(False, f"Não conheço a ferramenta {nome}.")
            self._auditar(nome, argumentos, None, confirmado, res, inicio)
            return res

        if f.nivel == Nivel.PROIBIDO:
            res = Resultado(False, "Isso eu não faço. É proibido por segurança.")
            self._auditar(nome, argumentos, f.nivel, confirmado, res, inicio)
            return res

        erro = validar(f.parametros, argumentos)
        if erro:
            res = Resultado(False, erro)
            self._auditar(nome, argumentos, f.nivel, confirmado, res, inicio)
            return res
        argumentos = {k: v for k, v in argumentos.items()
                      if k in f.parametros.get("properties", {})}

        if f.precisa_sim() and not confirmado:
            self.pendente = {"nome": nome, "argumentos": argumentos, "quando": time.time()}
            res = Resultado(False, "Ainda não fiz. Precisa da confirmação do usuário.",
                            dados={"precisa_confirmar": True})
            self._auditar(nome, argumentos, f.nivel, confirmado, res, inicio)
            return res

        res = self._rodar_com_tempo(f, argumentos)

        if res.ok and f.verificar is not None:
            try:
                res.verificado = bool(f.verificar(**argumentos, resultado=res))
            except Exception:
                log.exception("Verificação de %s falhou", nome)
                res.verificado = False
            if not res.verificado:
                log.warning("Ferramenta %s disse que deu certo, mas a verificação não confirmou", nome)

        if res.ok and res.desfazer is not None:
            self.ultimo_desfazer = (nome, res.desfazer)

        self._auditar(nome, argumentos, f.nivel, confirmado, res, inicio)
        for ouvinte in list(self.ao_executar):       # ex.: a ilha mostra "Pausei · 21:52"
            try:
                ouvinte(nome, argumentos, res)
            except Exception:
                log.exception("Ouvinte do executor falhou")
        return res

    def _rodar_com_tempo(self, f: Ferramenta, argumentos: dict) -> Resultado:
        """Roda numa thread separada; se passar do tempo máximo, desiste de esperar."""
        caixa = {}

        def alvo():
            try:
                caixa["res"] = f.funcao(**argumentos)
            except Exception as e:      # noqa: BLE001 — qualquer erro vira Resultado
                caixa["erro"] = e

        t = threading.Thread(target=alvo, name=f"ferramenta-{f.nome}", daemon=True)
        t.start()
        t.join(f.tempo_maximo)
        if t.is_alive():
            log.warning("Ferramenta %s passou de %.1f s", f.nome, f.tempo_maximo)
            return Resultado(False, "Demorou demais e eu desisti de esperar.")
        if "erro" in caixa:
            log.error("Ferramenta %s deu erro: %r", f.nome, caixa["erro"])
            return Resultado(False, mensagem_amigavel(caixa["erro"]))
        res = caixa.get("res")
        if not isinstance(res, Resultado):
            return Resultado(False, "A ferramenta respondeu de um jeito que eu não entendi.")
        return res

    def executar_pendente(self) -> Resultado:
        """Executa a ação que esperava o sim (chamar só depois que o usuário confirmou)."""
        p = self.pendente
        self.pendente = None
        if not p or time.time() - p["quando"] > PENDENTE_VALIDADE:
            return Resultado(False, "Não tinha nada esperando confirmação.")
        return self.executar(p["nome"], p["argumentos"], confirmado=True)

    def tem_pendente(self) -> bool:
        if self.pendente and time.time() - self.pendente["quando"] > PENDENTE_VALIDADE:
            self.pendente = None
        return self.pendente is not None

    def cancelar_pendente(self):
        if self.pendente:
            self._auditar(self.pendente["nome"], self.pendente["argumentos"], Nivel.CONFIRMA,
                          False, Resultado(False, "Cancelado pelo usuário."), time.time())
        self.pendente = None

    def _desfazer_ultima(self) -> Resultado:
        if not self.ultimo_desfazer:
            return Resultado(False, "Não tenho nada para desfazer.")
        nome, desfazer = self.ultimo_desfazer
        self.ultimo_desfazer = None
        try:
            res = desfazer()
        except Exception as e:      # noqa: BLE001
            return Resultado(False, mensagem_amigavel(e))
        if not isinstance(res, Resultado):
            res = Resultado(True, "Desfeito.")
        return res

    # ---------- auditoria ----------

    def _conectar(self):
        return sqlite3.connect(self.banco, timeout=5)

    def _criar_tabela(self):
        with self._trava, self._conectar() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS auditoria (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    quando      TEXT NOT NULL,
                    ferramenta  TEXT NOT NULL,
                    argumentos  TEXT,
                    nivel       TEXT,
                    confirmado  INTEGER,
                    ok          INTEGER,
                    verificado  INTEGER,
                    mensagem    TEXT,
                    duracao     REAL
                )""")

    def _auditar(self, nome, argumentos, nivel, confirmado, res: Resultado, inicio: float):
        try:
            with self._trava, self._conectar() as con:
                con.execute(
                    "INSERT INTO auditoria (quando, ferramenta, argumentos, nivel, confirmado,"
                    " ok, verificado, mensagem, duracao) VALUES (?,?,?,?,?,?,?,?,?)",
                    (time.strftime("%Y-%m-%d %H:%M:%S"), nome,
                     json.dumps(argumentos, ensure_ascii=False, default=str),
                     nivel.value if nivel else None, int(confirmado), int(res.ok),
                     int(res.verificado), res.mensagem, round(time.time() - inicio, 3)))
        except Exception:
            log.exception("Não consegui gravar a auditoria")

    def ultimas_auditorias(self, quantas: int = 20) -> list:
        with self._conectar() as con:
            con.row_factory = sqlite3.Row
            linhas = con.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT ?", (quantas,))
            return [dict(l) for l in linhas]


def validar(esquema: dict, argumentos: dict) -> Optional[str]:
    """Conferência simples do JSON Schema (obrigatórios, tipos, enum, mínimo/máximo)."""
    props = esquema.get("properties", {})
    for obrig in esquema.get("required", []):
        if obrig not in argumentos or argumentos[obrig] in (None, ""):
            return f"Faltou dizer {obrig}."
    for chave, valor in argumentos.items():
        regra = props.get(chave)
        if regra is None:
            continue
        tipo = regra.get("type")
        if tipo in _TIPOS:
            if tipo in ("integer", "number") and isinstance(valor, bool):
                return f"O valor de {chave} está errado."
            if tipo == "integer" and isinstance(valor, float) and valor.is_integer():
                argumentos[chave] = valor = int(valor)
            if not isinstance(valor, _TIPOS[tipo]):
                return f"O valor de {chave} está errado."
        if "enum" in regra and valor not in regra["enum"]:
            return f"Não entendi o valor de {chave}."
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            if "minimum" in regra and valor < regra["minimum"]:
                return f"O valor de {chave} está baixo demais."
            if "maximum" in regra and valor > regra["maximum"]:
                return f"O valor de {chave} está alto demais."
    return None


def mensagem_amigavel(erro: Exception) -> str:
    if isinstance(erro, FileNotFoundError):
        return "Não achei o programa ou o arquivo necessário para isso."
    if isinstance(erro, PermissionError):
        return "Não tenho permissão para fazer isso."
    if isinstance(erro, TimeoutError):
        return "Demorou demais e eu desisti de esperar."
    return "Deu um erro e não consegui fazer isso."
