"""Carregador de plugins do Atlas.

Cada plugin mora em ~/.atlas/plugins/<nome>/ com um plugin.toml:

    nome = "dado"                      # igual ao nome da pasta: letras minúsculas, números e _
    versao = "1.0.0"
    autor = "Ana"
    descricao = "Rola dados para jogos."
    permissoes = []                    # internet, arquivos, microfone, tela, controlar_pc
    entrada = "principal:plugin"       # arquivo principal.py, objeto atlas_sdk.Plugin "plugin"
    para = ["estudante"]               # para quem ele serve (o configurador sugere o pacote)
    obrigatorio = true                 # só nos oficiais (plugins/exemplos): sempre ligado
    [[configuracoes]]                  # o app monta a tela "Configurar" (plugins/configuracoes.py)
    [mcp]                              # usa um servidor MCP (plugins/mcp_cliente.py)

O plugin usa só o SDK (atlas_sdk, MIT). Aqui o núcleo:
  - lê os manifestos e mostra as permissões antes de ligar;
  - liga e desliga sem reiniciar (as ferramentas entram e saem do Registro na hora);
  - isola erros: manifesto ruim, import quebrado, ferramenta, evento ou filtro que dá erro
    nunca derruba o Atlas; depois de LIMITE_ERROS erros seguidos o plugin é desligado;
  - grava em preferencias.json ("plugins") quais estão ligados e as permissões aceitas.

Uso pelo núcleo (ainda não ligado ao fluxo; veja docs/plugins.md):
    carregador = Carregador(registro)
    carregador.ligar_salvos()                 # na partida
    carregador.emitir("acordou")
    prompt = carregador.filtrar("prompt", ajustes.PERSONALIDADE)
"""
from __future__ import annotations

import importlib.util
import logging
import re
import shlex
import sys
import threading
import tomllib
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import atlas_sdk
from executor.contrato import Ferramenta, Nivel, Resultado
from plugins import configuracoes as cfg
from plugins import mcp_cliente, segredos

log = logging.getLogger("atlas.plugins")

LIMITE_ERROS = 3                 # erros seguidos até o plugin ser desligado sozinho
NOME_VALIDO = re.compile(r"[a-z][a-z0-9_]{0,39}")
_NIVEIS = {"livre": Nivel.LIVRE, "avisa": Nivel.AVISA, "confirma": Nivel.CONFIRMA}

DESLIGADO, LIGADO, QUEBRADO = "desligado", "ligado", "quebrado"


@dataclass
class InfoPlugin:
    nome: str
    pasta: Path
    versao: str = ""
    autor: str = ""
    descricao: str = ""
    permissoes: list = field(default_factory=list)
    entrada: str = "principal:plugin"
    estado: str = DESLIGADO
    erro: str = ""                                   # último erro, em português
    objeto: Optional[atlas_sdk.Plugin] = None
    ferramentas: list = field(default_factory=list)  # nomes no Registro
    erros_seguidos: int = 0
    exemplos: list = field(default_factory=list)     # o que falar para usar ("rola um d20")
    oficial: bool = False                            # veio da pasta do Atlas (plugins/exemplos)
    obrigatorio: bool = False                        # sempre ligado (só oficiais)
    para: list = field(default_factory=list)         # perfis: "estudante", "advogado"...
    configuracoes: list = field(default_factory=list)   # schema normalizado
    mcp: Optional[dict] = None                       # [mcp] do plugin.toml
    tem_codigo: bool = True                          # False = só plugin.toml com [mcp]
    avisos: list = field(default_factory=list)
    cliente_mcp: object = None
    config_entregue: Optional[dict] = None           # o que o plugin recebeu por último
    recarregado: Optional[float] = None              # último "recarregar" do app que já valeu

    def resumo(self) -> dict:
        return {"nome": self.nome, "versao": self.versao, "autor": self.autor,
                "descricao": self.descricao, "permissoes": list(self.permissoes),
                "estado": self.estado, "erro": self.erro, "ferramentas": list(self.ferramentas),
                "exemplos": list(self.exemplos), "oficial": self.oficial,
                "obrigatorio": self.obrigatorio, "para": list(self.para),
                "configuracoes": [dict(c) for c in self.configuracoes],
                "mcp": self.mcp is not None, "avisos": list(self.avisos)}


def _texto_lista(v) -> list:
    return [str(x).strip().lower() for x in v if str(x).strip()] if isinstance(v, list) else []


def ler_manifesto(pasta: Path, oficial: bool = False) -> InfoPlugin:
    """Lê <pasta>/plugin.toml. Erro no manifesto = InfoPlugin QUEBRADO com o motivo.
    oficial: a pasta é do próprio Atlas (só aí obrigatorio = true vale)."""
    info = InfoPlugin(nome=pasta.name, pasta=pasta, oficial=oficial)
    try:
        dados = tomllib.loads((pasta / "plugin.toml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        info.estado, info.erro = QUEBRADO, "Falta o plugin.toml."
        return info
    except Exception as e:      # noqa: BLE001
        info.estado, info.erro = QUEBRADO, f"O plugin.toml tem erro: {e}"
        return info

    nome = dados.get("nome")
    if nome != pasta.name or not isinstance(nome, str) or not NOME_VALIDO.fullmatch(nome):
        info.estado = QUEBRADO
        info.erro = "O nome no plugin.toml precisa ser igual ao da pasta (minúsculas, números e _)."
        return info
    info.versao = str(dados.get("versao", ""))
    info.autor = str(dados.get("autor", ""))
    info.descricao = str(dados.get("descricao", ""))
    info.entrada = str(dados.get("entrada", "principal:plugin"))
    info.para = list(dict.fromkeys(_texto_lista(dados.get("para", []))))
    if dados.get("obrigatorio") is True:
        if oficial:
            info.obrigatorio = True
        else:
            info.avisos.append("obrigatorio só vale para os plugins oficiais; ignorado.")
            log.warning("Plugin %s: obrigatorio = true ignorado (não é oficial)", info.nome)
    try:
        info.configuracoes = cfg.ler_schema(dados.get("configuracoes"))
    except cfg.ErroConfig as e:
        info.estado, info.erro = QUEBRADO, f"Configurações erradas no plugin.toml: {e}."
        return info
    mcp = dados.get("mcp")
    if mcp is not None:
        if not isinstance(mcp, dict) or not any(
                isinstance(mcp.get(k), str) and mcp[k] for k in ("comando", "url", "servidor")):
            info.estado, info.erro = QUEBRADO, "[mcp] precisa de comando, url ou servidor."
            return info
        info.mcp = dict(mcp)
        info.tem_codigo = "entrada" in dados
    ex = dados.get("exemplos", [])
    info.exemplos = [str(x) for x in ex][:5] if isinstance(ex, list) else []
    perms = dados.get("permissoes", [])
    if not isinstance(perms, list) or any(p not in atlas_sdk.PERMISSOES for p in perms):
        info.estado = QUEBRADO
        info.erro = ("Permissão desconhecida. Use só: " + ", ".join(atlas_sdk.PERMISSOES) + ".")
        return info
    info.permissoes = list(dict.fromkeys(perms))
    if info.tem_codigo and not re.fullmatch(r"[A-Za-z_][\w.]*:[A-Za-z_]\w*", info.entrada):
        info.estado, info.erro = QUEBRADO, "A entrada precisa ser 'arquivo:objeto'."
    return info


def textos_permissoes(permissoes: list) -> list:
    """Frases para mostrar antes de ligar ("acessar a internet", ...)."""
    return [atlas_sdk.PERMISSOES[p] for p in permissoes if p in atlas_sdk.PERMISSOES]


def _mostrar_na_ilha(texto: str) -> bool:
    from hud.ilha.janela import ilha_atual
    ilha = ilha_atual()
    if ilha is None:
        return False
    ilha.acao(texto)
    return True


class Carregador:
    def __init__(self, registro=None, pasta_plugins: Optional[Path] = None,
                 pasta_dados: Optional[Path] = None,
                 mostrar: Optional[Callable[[str], bool]] = None,
                 pastas_oficiais: Optional[list] = None):
        """registro: o Registro do executor (None = guarda as ferramentas só aqui).
        pasta_plugins: padrão ~/.atlas/plugins. pasta_dados: padrão ~/.atlas/plugins_dados.
        mostrar: como mostrar texto na ilha (padrão: ilha_atual().acao).
        pastas_oficiais: pastas dos plugins do Atlas (padrão: plugins/exemplos, só quando
        pasta_plugins também é o padrão)."""
        # o pacote grátis (plugins/exemplos do Atlas) aparece junto dos instalados
        if pastas_oficiais is not None:
            self.pastas_embutidas = [Path(p) for p in pastas_oficiais]
        else:
            self.pastas_embutidas = [EMBUTIDOS] if pasta_plugins is None else []
        if pasta_plugins is None or pasta_dados is None:
            from config import ajustes
            pasta_plugins = pasta_plugins or Path(ajustes.DADOS) / "plugins"
            pasta_dados = pasta_dados or Path(ajustes.DADOS) / "plugins_dados"
        self.registro = registro
        self.pasta_plugins = Path(pasta_plugins)
        self.pasta_dados = Path(pasta_dados)
        mostrar = mostrar or _mostrar_na_ilha

        def mostrar_e_marcar(texto: str) -> bool:
            import time as _t
            self.mostrou_em = _t.time()
            return mostrar(texto)
        self.mostrar = mostrar_e_marcar
        self.plugins: dict[str, InfoPlugin] = {}
        self.arquivo_estado: Optional[Path] = None   # o núcleo põe: o app lê o que está valendo
        self.mostrou_em = 0.0                         # última vez que um plugin mostrou algo
        self.avisar_voz: Optional[Callable[[str], None]] = None   # o núcleo põe: fala a frase
        self._feitas: dict[str, list] = {}           # nome do plugin -> Ferramentas que pusemos
        self._trava = threading.RLock()

    # ---------- descobrir ----------

    def descobrir(self) -> dict:
        """Relê as pastas. Plugins ligados continuam como estão."""
        with self._trava:
            achados = {}
            for raiz in [*self.pastas_embutidas, self.pasta_plugins]:
                if not raiz.is_dir():
                    continue
                oficial = raiz in self.pastas_embutidas
                for pasta in sorted(raiz.iterdir()):
                    if not pasta.is_dir() or pasta.name.startswith((".", "_")):
                        continue
                    antes = achados.get(pasta.name)
                    if not oficial and antes is not None and antes.obrigatorio:
                        log.warning("Plugin %s instalado com o nome de um obrigatório; ignorado",
                                    pasta.name)
                        continue
                    atual = self.plugins.get(pasta.name)
                    if atual is not None and atual.estado == LIGADO and atual.pasta == pasta:
                        achados[pasta.name] = atual
                    else:                  # o instalado pela pessoa vence o embutido
                        achados[pasta.name] = ler_manifesto(pasta, oficial=oficial)
            for nome, info in self.plugins.items():      # pasta sumiu com ele ligado: desliga
                if nome not in achados and info.estado == LIGADO:
                    self._desligar(info)
            self.plugins = achados
            return dict(self.plugins)

    def lista(self) -> list:
        """Resumo de cada plugin (para a central e o configurador)."""
        if not self.plugins:
            self.descobrir()
        return [i.resumo() for i in self.plugins.values()]

    def _info(self, nome: str) -> Optional[InfoPlugin]:
        if nome not in self.plugins:
            self.descobrir()
        return self.plugins.get(nome)

    def permissoes(self, nome: str) -> list:
        """O que mostrar à pessoa antes de ligar: frases das permissões pedidas."""
        info = self._info(nome)
        return textos_permissoes(info.permissoes) if info else []

    def precisa_aceitar(self, nome: str) -> list:
        """Permissões pedidas que a pessoa ainda não aceitou (vazio = pode ligar direto)."""
        info = self._info(nome)
        if info is None or info.obrigatorio:          # oficial e obrigatório: já vem aceito
            return []
        aceitas = _prefs().get(nome, {}).get("permissoes", [])
        return [p for p in info.permissoes if p not in aceitas]

    # ---------- ligar e desligar ----------

    def ligar(self, nome: str, aceitar_permissoes: bool = False) -> Resultado:
        """Liga o plugin. Se ele pede permissões novas, só liga com aceitar_permissoes=True
        (a pessoa viu a lista de permissoes(nome) e disse sim)."""
        with self._trava:
            info = self._info(nome)
            if info is None:
                return Resultado(False, f"Não achei o plugin {nome}.")
            if info.estado == LIGADO:
                return Resultado(True, f"O plugin {nome} já está ligado.")
            if info.estado == QUEBRADO and not info.objeto:
                novo = ler_manifesto(info.pasta, info.oficial)   # talvez tenham consertado
                if novo.estado == QUEBRADO:
                    info.erro = novo.erro
                    return Resultado(False, info.erro)
                self.plugins[nome] = info = novo
            faltam = self.precisa_aceitar(nome)
            if faltam and not aceitar_permissoes:
                return Resultado(False, f"O plugin {nome} pede permissão para: "
                                 + ", ".join(textos_permissoes(faltam)) + ".",
                                 dados={"precisa_aceitar": faltam})
            try:
                self._ligar(info)
            except Exception as e:      # noqa: BLE001 — plugin quebrado não derruba o Atlas
                log.exception("Plugin %s não ligou", nome)
                self._desfazer_ligacao(info)
                info.estado, info.erro = QUEBRADO, f"Não ligou: {e}"
                return Resultado(False, f"O plugin {nome} deu erro e não ligou.")
            _gravar(nome, ligado=True, permissoes=info.permissoes)
            self.salvar_estado()
            return Resultado(True, f"Plugin {nome} ligado.", verificado=True)

    def desligar(self, nome: str) -> Resultado:
        with self._trava:
            info = self.plugins.get(nome)
            if info is None:
                return Resultado(False, f"Não achei o plugin {nome}.")
            if info.obrigatorio:
                return Resultado(False, f"O plugin {nome} é obrigatório e fica sempre ligado.")
            self._desligar(info)
            _gravar(nome, ligado=False)
            self.salvar_estado()
            return Resultado(True, f"Plugin {nome} desligado.", verificado=True)

    def ligar_salvos(self) -> list:
        """Na partida: liga os que estavam ligados (com as permissões já aceitas)."""
        self.descobrir()
        ligados = []
        for nome, info in list(self.plugins.items()):
            if info.obrigatorio and info.estado != LIGADO and self.ligar(nome).ok:
                ligados.append(nome)
        for nome, estado in _prefs().items():
            if nome in ligados:
                continue
            if isinstance(estado, dict) and estado.get("ligado") and nome in self.plugins:
                if self.precisa_aceitar(nome):
                    log.warning("Plugin %s pede permissões novas; fica desligado", nome)
                    continue
                if self.ligar(nome).ok:
                    ligados.append(nome)
        return ligados

    def sincronizar(self) -> list:
        """O app de ajustes ligou ou desligou algo no preferencias.json: segue o arquivo.
        Devolve os nomes que mudaram."""
        self.descobrir()
        mudou = []
        salvos = _prefs()
        for nome, info in list(self.plugins.items()):
            quer = info.obrigatorio or bool((salvos.get(nome) or {}).get("ligado"))
            # o app pediu para recarregar (ex.: login novo): religa sem nunca aparecer desligado
            pedido = (salvos.get(nome) or {}).get("recarregar")
            if pedido and getattr(info, "recarregado", None) is None:
                info.recarregado = pedido                  # na partida já vale o login de agora
            elif quer and pedido and pedido != info.recarregado:
                info.recarregado = pedido
                if info.estado == LIGADO:
                    self._desligar(info)
                if info.estado != LIGADO:
                    info.estado = DESLIGADO
                    if self.ligar(nome).ok:
                        mudou.append(nome)
                continue
            if quer and info.estado == LIGADO and info.configuracoes:
                novas = self.config_de(nome)
                if novas != info.config_entregue:          # mudaram no app
                    if self._entregar_config(info, novas):
                        mudou.append(nome)
                    continue
            if quer and info.estado == QUEBRADO and info.configuracoes and not info.objeto \
                    and self.config_de(nome) != info.config_entregue:
                info.estado = DESLIGADO                    # talvez a configuração nova conserte
            if quer and info.estado != LIGADO and info.estado != QUEBRADO:
                if not self.precisa_aceitar(nome) and self.ligar(nome).ok:
                    mudou.append(nome)
            elif not quer and info.estado == LIGADO:
                self._desligar(info)
                mudou.append(nome)
        self.salvar_estado()
        return mudou

    # ---------- configurações, perfis e logins ----------

    def config_de(self, nome: str) -> dict:
        """Os valores das configurações (padrões + o que a pessoa salvou no app)."""
        info = self._info(nome)
        if info is None:
            return {}
        return cfg.valores(info.configuracoes, (_prefs().get(nome) or {}).get("config"))

    def salvar_config(self, nome: str, novos: dict) -> Resultado:
        """Confere e grava em preferencias.json → plugins.<nome>.config.
        Se o plugin está ligado aqui, ele é avisado na hora (no núcleo, o sincronizar avisa)."""
        with self._trava:
            info = self._info(nome)
            if info is None:
                return Resultado(False, f"Não achei o plugin {nome}.")
            certos, erros = cfg.conferir(info.configuracoes, novos)
            if erros:
                return Resultado(False, " ".join(erros.values()), dados={"erros": erros})
            valores = {**self.config_de(nome), **certos}
            _gravar_config(nome, valores)
            if info.estado == LIGADO:
                self._entregar_config(info, self.config_de(nome))
            return Resultado(True, "Configurações salvas.", verificado=True)

    def _entregar_config(self, info: InfoPlugin, novas: dict) -> bool:
        """Avisa o plugin ligado. Plugin MCP religa (o servidor pode depender da config)."""
        if info.mcp is not None:
            self._desligar(info)
            try:
                self._ligar(info)
                return True
            except Exception as e:      # noqa: BLE001
                log.warning("Plugin %s não religou com a configuração nova: %s", info.nome, e)
                self._desfazer_ligacao(info)
                info.estado, info.erro = QUEBRADO, f"Não ligou: {e}"
                info.config_entregue = novas
                return False
        info.config_entregue = dict(novas)
        try:
            info.objeto._mudar_configuracoes(novas)
        except Exception as e:      # noqa: BLE001
            self._falhou(info, "ao_mudar_configuracoes", e)
        return True

    def sugeridos_para(self, perfil) -> list:
        """Nomes dos plugins que servem para o perfil ("estudante", ou uma lista de perfis).
        Os obrigatórios não entram (já vêm ligados)."""
        if not self.plugins:
            self.descobrir()
        perfis = {perfil.strip().lower()} if isinstance(perfil, str) else set(_texto_lista(list(perfil or [])))
        return [n for n, i in self.plugins.items()
                if i.estado != QUEBRADO and not i.obrigatorio and perfis & set(i.para)]

    def _campo_login(self, info: InfoPlugin, servico: str) -> Optional[dict]:
        return next((c for c in info.configuracoes
                     if c["tipo"] == "login" and c["servico"] == servico), None)

    def token(self, nome: str, servico: str) -> Optional[str]:
        """O token de um login do plugin (só se o plugin declarou esse servico)."""
        info = self._info(nome)
        campo = self._campo_login(info, servico) if info else None
        if campo is None:
            return None
        return segredos.token(nome, servico, campo.get("oauth"))

    def guardar_token(self, nome: str, servico: str, token: str) -> Resultado:
        """A pessoa colou um token no app."""
        info = self._info(nome)
        if info is None or self._campo_login(info, servico) is None:
            return Resultado(False, "Esse plugin não tem esse login.")
        try:
            segredos.guardar(nome, servico, token)
        except ValueError:
            return Resultado(False, "Cole o token primeiro.")
        return Resultado(True, "Conectado.", verificado=True)

    def entrar(self, nome: str, servico: str, abrir=None) -> Resultado:
        """Login OAuth no navegador (bloqueia até a pessoa voltar; rode numa thread)."""
        info = self._info(nome)
        campo = self._campo_login(info, servico) if info else None
        if campo is None or not campo.get("oauth"):
            return Resultado(False, "Esse login não abre no navegador; cole o token.")
        ok, msg = segredos.entrar_oauth(nome, servico, campo["oauth"], abrir=abrir)
        return Resultado(ok, msg, verificado=ok)

    def sair(self, nome: str, servico: str) -> Resultado:
        segredos.esquecer(nome, servico)
        return Resultado(True, "Saiu da conta.")

    def salvar_estado(self):
        """Grava o que está valendo agora (o app mostra "funcionando" ou o erro)."""
        if self.arquivo_estado is None:
            return
        import json
        import time as _t
        try:
            tudo = {n: {"estado": i.estado, "erro": i.erro, "ferramentas": list(i.ferramentas)}
                    for n, i in self.plugins.items()}
            tmp = self.arquivo_estado.with_suffix(".tmp")
            tmp.write_text(json.dumps({"quando": _t.time(), "plugins": tudo}, ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(self.arquivo_estado)
        except Exception:
            log.exception("Não gravei o estado dos plugins")

    def _ligar(self, info: InfoPlugin):
        objeto = self._importar(info) if info.tem_codigo else atlas_sdk.Plugin()
        info.objeto = objeto
        info.erros_seguidos = 0
        config = self.config_de(info.nome)
        info.config_entregue = dict(config)
        novas = []
        for fp in objeto.ferramentas:
            existe = (self.registro is not None and fp.nome in self.registro.ferramentas) or \
                any(fp.nome in outro.ferramentas for outro in self.plugins.values()
                    if outro is not info)
            if existe:
                raise ValueError(f"a ferramenta {fp.nome} já existe no Atlas")
            novas.append(self._embrulhar(info, fp))
        if info.mcp is not None:
            novas += self._ligar_mcp(info, config, {f.nome for f in novas})
        objeto._ligar(atlas_sdk.Contexto(
            nome=info.nome, pasta_dados=self.pasta_dados / info.nome,
            mostrar=self.mostrar, permissoes=list(info.permissoes), configuracoes=config,
            token=lambda servico, _n=info.nome: self.token(_n, servico),
            avisar=self._avisar, usuario=_usuario()))
        for f in novas:
            f.adiada = not info.obrigatorio        # só os essenciais ficam sempre à vista
            if self.registro is not None:
                self.registro.adicionar(f)
            info.ferramentas.append(f.nome)
        self._feitas[info.nome] = novas
        info.estado, info.erro = LIGADO, ""
        log.info("Plugin %s %s ligado (%d ferramentas)", info.nome, info.versao, len(novas))

    def _avisar(self, texto: str) -> bool:
        """plugin.avisar(): mostra na ilha e pede ao núcleo para falar (sem núcleo, só a ilha)."""
        mostrou = self.mostrar(texto)
        if self.avisar_voz is None:
            return bool(mostrou)
        self.avisar_voz(texto)
        return True

    # ---------- MCP ----------

    def _resolver(self, info: InfoPlugin, config: dict, texto) -> str:
        """Troca {python}, {pasta}, {dados}, {<chave da config>} e {token:<servico>}."""
        def troca(m):
            chave = m.group(1)
            if chave == "python":
                return sys.executable
            if chave == "pasta":
                return str(info.pasta)
            if chave == "dados":
                return str(self.pasta_dados / info.nome)
            if chave.startswith("token:"):
                return self.token(info.nome, chave[6:]) or ""
            if chave in config:
                return str(config[chave])
            return m.group(0)
        return re.sub(r"\{([a-z_][a-z0-9_]*(?::[a-z0-9_]+)?)\}", troca, str(texto))

    def _ligar_mcp(self, info: InfoPlugin, config: dict, ja_tem: set) -> list:
        """Sobe o servidor MCP, faz initialize + tools/list e devolve as Ferramentas."""
        m = info.mcp
        r = lambda v: self._resolver(info, config, v)            # noqa: E731
        comando, args = r(m.get("comando", "")).strip(), [r(a) for a in m.get("args", []) or []]
        url = r(m.get("url", "")).strip()
        servidor = r(m.get("servidor", "")).strip()           # "comando args" ou URL, colado
        if servidor and not comando and not url:
            if servidor.startswith(("http://", "https://")):
                url = servidor
            else:
                partes = shlex.split(servidor)
                comando, args = partes[0], partes[1:]
        if not comando and not url:
            raise ValueError("falta o comando ou a URL do servidor MCP (veja em Configurar)")
        env = {k: r(v) for k, v in (m.get("env") or {}).items()}
        cabecalhos = {}
        for k, v in (m.get("cabecalhos") or {}).items():
            valor = r(v)
            if "{token:" in str(v) and valor.strip() in ("", "Bearer"):
                continue                         # sem login: não manda cabeçalho vazio
            cabecalhos[k] = valor
        tempo = float(m.get("tempo_maximo", 30))
        cliente = mcp_cliente.cliente(comando=comando, args=args, url=url, env=env,
                                      cwd=str(info.pasta), cabecalhos=cabecalhos, tempo=tempo)
        info.cliente_mcp = cliente
        cliente.iniciar()
        prefixo = str(m.get("prefixo") or info.nome)
        feitas, nomes = [], set(ja_tem)
        for t in cliente.listar():
            nome = _nome_ferramenta(prefixo, t["name"], nomes)
            nomes.add(nome)
            feitas.append(self._embrulhar_mcp(info, cliente, t, nome, tempo))
        log.info("Plugin %s: servidor MCP com %d ferramentas", info.nome, len(feitas))
        return feitas

    def _embrulhar_mcp(self, info: InfoPlugin, cliente, t: dict, nome: str, tempo: float) -> Ferramenta:
        original = t["name"]

        def rodar(**argumentos) -> Resultado:
            try:
                ok, texto = cliente.chamar(original, argumentos, tempo)
            except Exception as e:
                self._falhou(info, f"ferramenta {nome}", e)
                raise
            info.erros_seguidos = 0
            texto = texto[:2000] or ("Feito." if ok else "Deu erro.")
            return Resultado(ok, texto, verificado=ok)

        esquema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        esquema = {"type": "object", "properties": esquema.get("properties") or {},
                   "required": esquema.get("required") or [],
                   **{k: v for k, v in esquema.items() if k not in ("type", "properties", "required")}}
        descricao = str(t.get("description") or t.get("title") or original)[:1000]
        return Ferramenta(nome=nome, descricao=f"[{info.nome}] {descricao}", parametros=esquema,
                          nivel=nivel_mcp(original, descricao, t.get("annotations")),
                          funcao=rodar, tempo_maximo=tempo + 2, tags=["plugin", info.nome, "mcp"])

    def _desfazer_ligacao(self, info: InfoPlugin):
        """Tira tudo o que um plugin pôs no Atlas (ferramentas, módulos, servidor MCP)."""
        cliente, info.cliente_mcp = info.cliente_mcp, None
        if cliente is not None:
            try:
                cliente.fechar()
            except Exception:
                log.exception("Plugin %s: não fechei o servidor MCP", info.nome)
        if self.registro is not None:
            for f in self._feitas.get(info.nome, []):
                if self.registro.ferramentas.get(f.nome) is f:     # só tira o que é nosso
                    self.registro.ferramentas.pop(f.nome, None)
        info.ferramentas = []
        self._feitas.pop(info.nome, None)
        info.objeto = None
        prefixo = _pacote(info.nome)
        for mod in [m for m in sys.modules if m == prefixo or m.startswith(prefixo + ".")]:
            sys.modules.pop(mod, None)

    def _desligar(self, info: InfoPlugin):
        objeto = info.objeto
        if objeto is not None and objeto.ligado:
            try:
                objeto._desligar()
            except Exception:
                log.exception("Plugin %s deu erro ao desligar", info.nome)
        self._desfazer_ligacao(info)
        if info.estado == LIGADO:
            info.estado = DESLIGADO

    def _importar(self, info: InfoPlugin) -> atlas_sdk.Plugin:
        arquivo_mod, objeto = info.entrada.split(":")
        caminho = info.pasta.joinpath(*arquivo_mod.split("."))
        caminho = caminho / "__init__.py" if caminho.is_dir() else caminho.with_suffix(".py")
        if not caminho.is_file():
            raise FileNotFoundError(f"não achei {caminho.name}")
        pacote = _pacote(info.nome)
        raiz = types.ModuleType(pacote)                  # deixa o plugin usar "from . import x"
        raiz.__path__ = [str(info.pasta)]
        sys.modules[pacote] = raiz
        nome_mod = f"{pacote}.{arquivo_mod}"
        spec = importlib.util.spec_from_file_location(nome_mod, caminho)
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[nome_mod] = modulo
        spec.loader.exec_module(modulo)
        plugin = getattr(modulo, objeto, None)
        if not isinstance(plugin, atlas_sdk.Plugin):
            raise TypeError(f"{info.entrada} não é um atlas_sdk.Plugin")
        return plugin

    # ---------- isolamento de erros ----------

    def _falhou(self, info: InfoPlugin, onde: str, erro: Exception):
        info.erros_seguidos += 1
        info.erro = f"Erro em {onde}: {erro}"
        log.error("Plugin %s: erro em %s (%d seguidos): %r", info.nome, onde,
                  info.erros_seguidos, erro)
        if info.erros_seguidos >= LIMITE_ERROS and info.estado == LIGADO:
            log.warning("Plugin %s deu erro demais e foi desligado", info.nome)
            self._desligar(info)
            info.estado = QUEBRADO
            info.erro = f"Desligado depois de {LIMITE_ERROS} erros seguidos. Último: {erro}"
        self.salvar_estado()

    def _embrulhar(self, info: InfoPlugin, fp) -> Ferramenta:
        def rodar(**argumentos) -> Resultado:
            try:
                res = fp.funcao(**argumentos)
            except Exception as e:
                self._falhou(info, f"ferramenta {fp.nome}", e)
                raise                           # o Registro transforma em mensagem amigável
            info.erros_seguidos = 0
            if isinstance(res, Resultado):
                return res
            if isinstance(res, atlas_sdk.Resultado):
                return Resultado(res.ok, res.mensagem, dados=res.dados, verificado=res.verificado)
            if isinstance(res, str):
                return Resultado(True, res)
            return Resultado(False, "A ferramenta respondeu de um jeito que eu não entendi.")

        chave = getattr(fp, "perguntar_se", None)

        def opcao_ligada() -> bool:               # "perguntar antes" ligado nas configurações?
            objeto = info.objeto
            return bool(objeto.configuracao(chave, False)) if objeto is not None else True
        pedir_sim = opcao_ligada if chave else None
        return Ferramenta(nome=fp.nome, descricao=fp.descricao, parametros=fp.parametros,
                          nivel=_NIVEIS[fp.nivel], funcao=rodar, tempo_maximo=fp.tempo_maximo,
                          tags=["plugin", info.nome], pedir_sim=pedir_sim)

    # ---------- ganchos para o núcleo ----------

    def _ligados(self) -> list:
        return [i for i in list(self.plugins.values()) if i.estado == LIGADO and i.objeto]

    def emitir(self, evento: str, **dados) -> None:
        """Avisa os plugins ligados (acordou, dormiu, falou, chegada). Nunca levanta erro."""
        for info in self._ligados():
            for f in list(info.objeto.ouvintes.get(evento, [])):
                try:
                    f(**dados)
                    info.erros_seguidos = 0
                except Exception as e:      # noqa: BLE001
                    self._falhou(info, f"evento {evento}", e)
                    if info.estado != LIGADO:
                        break

    def filtrar(self, alvo: str, texto: str) -> str:
        """Passa o texto pelos filtros dos plugins ligados ("prompt" ou "texto").
        Filtro que dá erro ou devolve algo que não é texto é pulado."""
        for info in self._ligados():
            for f in list(info.objeto.filtros.get(alvo, [])):
                try:
                    novo = f(texto)
                except Exception as e:      # noqa: BLE001
                    self._falhou(info, f"filtro {alvo}", e)
                    if info.estado != LIGADO:
                        break
                    continue
                if isinstance(novo, str):
                    texto = novo
                    info.erros_seguidos = 0
        return texto


EMBUTIDOS = Path(__file__).resolve().parent / "exemplos"

# palavras que pedem "posso?" antes (nome ou descrição da ferramenta MCP)
_PERIGO = re.compile(
    r"\b(?:send|delete|remove|erase|purge|destroy|buy|purchase|pay|payment|checkout|transfer|"
    r"charge|refund|publish|post|tweet|enviar|envia|envie|mandar|manda|apagar|apaga|excluir|"
    r"exclui|remover|deletar|comprar|compra|pagar|paga|pagamento|transferir|transfere|"
    r"publicar|publica|postar|posta)(?:s|es|ed|ing|d)?\b", re.I)
_LEITURA = re.compile(r"^(get|list|read|search|find|fetch|query|describe|show|ler|listar|buscar|"
                      r"procurar|ver|mostrar|consultar)", re.I)


def nivel_mcp(nome: str, descricao: str = "", anotacoes=None) -> Nivel:
    """Nível de uma ferramenta MCP: enviar, apagar, comprar, pagar... = CONFIRMA."""
    anotacoes = anotacoes if isinstance(anotacoes, dict) else {}
    palavras = re.sub(r"[_\-]", " ", nome)
    if anotacoes.get("destructiveHint") is True or _PERIGO.search(palavras) \
            or _PERIGO.search(descricao or "") and not anotacoes.get("readOnlyHint"):
        return Nivel.CONFIRMA
    if anotacoes.get("readOnlyHint") is True or _LEITURA.match(nome):
        return Nivel.LIVRE
    return Nivel.AVISA


def _nome_ferramenta(prefixo: str, original: str, usados: set) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", f"{prefixo}_{original}".lower()).strip("_")[:60] or "mcp"
    nome, n = base, 2
    while nome in usados:
        nome, n = f"{base[:58]}_{n}", n + 1
    return nome


def ler_estado(arquivo: Path) -> dict:
    """O que o Atlas gravou com salvar_estado() ({} se ele não está rodando)."""
    import json
    try:
        return json.loads(Path(arquivo).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _pacote(nome: str) -> str:
    return f"atlas_plugins_{nome}"


def _usuario() -> dict:
    """Nome e cidade do perfil (configurador); sem cidade lá, a cidade das notícias."""
    try:
        from config import ajustes, preferencias
        perfil = preferencias.extra("perfil") or {}
        return {"nome": str(perfil.get("nome") or ajustes.nome_usuario() or ""),
                "cidade": str(perfil.get("cidade") or getattr(ajustes, "NOTICIAS_LOCAL", "") or "")}
    except Exception:
        return {"nome": "", "cidade": ""}


def _prefs() -> dict:
    from config import preferencias
    p = preferencias.extra("plugins")
    return p if isinstance(p, dict) else {}


def _gravar_config(nome: str, valores: dict):
    from config import preferencias
    tudo = dict(_prefs())
    atual = dict(tudo.get(nome) or {})
    atual["config"] = dict(valores)
    tudo[nome] = atual
    preferencias.salvar_extra("plugins", tudo)


def pedir_recarga(nome: str):
    """O app pede para o Atlas religar o plugin (o interruptor continua ligado)."""
    from config import preferencias
    import time as _t
    tudo = dict(_prefs())
    atual = dict(tudo.get(nome) or {})
    atual["recarregar"] = _t.time()
    tudo[nome] = atual
    preferencias.salvar_extra("plugins", tudo)


def _gravar(nome: str, ligado: bool, permissoes: Optional[list] = None):
    from config import preferencias
    try:
        tudo = dict(_prefs())
        atual = dict(tudo.get(nome) or {})
        atual["ligado"] = ligado
        if permissoes is not None:
            atual["permissoes"] = list(permissoes)
        tudo[nome] = atual
        preferencias.salvar_extra("plugins", tudo)
    except Exception:
        log.exception("Não consegui gravar o estado do plugin %s", nome)
