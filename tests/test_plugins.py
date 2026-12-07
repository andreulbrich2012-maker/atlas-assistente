"""Testes do sistema de plugins (atlas_sdk + plugins/carregador.py).

Roda com python puro (sem pytest):  PYTHONPATH=. python tests/test_plugins.py
Também funciona com pytest.

Tudo acontece em pastas temporárias: não mexe no ~/.atlas de verdade nem na ilha.
"""
import shutil
import sys
import tempfile
import textwrap
import time
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes, preferencias                            # noqa: E402
from executor.contrato import Ferramenta, Nivel, Resultado          # noqa: E402
from executor.registro import Registro                              # noqa: E402
from plugins import carregador as mod                               # noqa: E402
from plugins.carregador import Carregador                           # noqa: E402

EXEMPLOS = RAIZ / "docs" / "exemplos_sdk"      # os exemplos do tutorial (dado, nome_assistente)
_temporarias = []


def pasta_temp() -> Path:
    p = Path(tempfile.mkdtemp(prefix="atlas_plugins_"))
    _temporarias.append(p)
    return p


class Ambiente:
    """DADOS temporário, um Registro vazio e um Carregador que guarda o que foi à ilha."""

    def __init__(self, exemplos=("dado", "nome_assistente")):
        self.base = pasta_temp()
        self._dados_antes = ajustes.DADOS
        ajustes.DADOS = self.base                  # preferencias.json vai para cá
        self.pasta_plugins = self.base / "plugins"
        self.pasta_plugins.mkdir()
        for nome in exemplos:
            shutil.copytree(EXEMPLOS / nome, self.pasta_plugins / nome)
        self.na_ilha = []
        self.registro = Registro(pasta_dados=self.base, modulos=[])
        self.carregador = self.novo_carregador()

    def novo_carregador(self) -> Carregador:
        return Carregador(self.registro, pasta_plugins=self.pasta_plugins,
                          pasta_dados=self.base / "plugins_dados",
                          mostrar=lambda t: self.na_ilha.append(t) or True)

    def plugin(self, nome: str, codigo: str, permissoes=(), entrada="principal:plugin"):
        pasta = self.pasta_plugins / nome
        pasta.mkdir()
        perms = ", ".join(f'"{p}"' for p in permissoes)
        (pasta / "plugin.toml").write_text(
            f'nome = "{nome}"\nversao = "0.1"\nautor = "teste"\ndescricao = "teste"\n'
            f'permissoes = [{perms}]\nentrada = "{entrada}"\n', encoding="utf-8")
        (pasta / "principal.py").write_text(textwrap.dedent(codigo), encoding="utf-8")
        return pasta

    def fechar(self):
        for info in list(self.carregador.plugins.values()):
            self.carregador._desligar(info)
        ajustes.DADOS = self._dados_antes


def com_ambiente(f):
    def rodar():
        amb = Ambiente()
        try:
            f(amb)
        finally:
            amb.fechar()
    rodar.__name__ = f.__name__
    return rodar


# ---------------------------------------------------------------- carregar

@com_ambiente
def test_descobre_os_exemplos(amb):
    lista = {p["nome"]: p for p in amb.carregador.lista()}
    assert set(lista) == {"dado", "nome_assistente"}
    assert lista["dado"]["estado"] == "desligado"
    assert lista["dado"]["versao"] == "1.0.0"
    assert lista["nome_assistente"]["descricao"].startswith("Troca o nome")


@com_ambiente
def test_manifesto_ruim_fica_quebrado_sem_derrubar(amb):
    (amb.pasta_plugins / "sem_toml").mkdir()
    ruim = amb.pasta_plugins / "nome_errado"
    ruim.mkdir()
    (ruim / "plugin.toml").write_text('nome = "outro"\n', encoding="utf-8")
    perm = amb.pasta_plugins / "perm_estranha"
    perm.mkdir()
    (perm / "plugin.toml").write_text('nome = "perm_estranha"\npermissoes = ["camera_secreta"]\n')
    quebrado = amb.pasta_plugins / "toml_quebrado"
    quebrado.mkdir()
    (quebrado / "plugin.toml").write_text('nome = "toml_quebrado\n')
    estados = {p["nome"]: p for p in amb.carregador.lista()}
    for nome in ("sem_toml", "nome_errado", "perm_estranha", "toml_quebrado"):
        assert estados[nome]["estado"] == "quebrado", nome
        assert estados[nome]["erro"]
        assert not amb.carregador.ligar(nome).ok
    assert amb.carregador.ligar("dado").ok            # os bons continuam funcionando


# ---------------------------------------------------------------- ligar e desligar

@com_ambiente
def test_liga_usa_e_desliga_sem_reiniciar(amb):
    c, r = amb.carregador, amb.registro
    assert "rolar_dado" not in r.ferramentas
    res = c.ligar("dado")
    assert res.ok, res.mensagem
    assert {"rolar_dado", "ultima_rolagem"} <= set(r.ferramentas)
    assert any(t["name"] == "rolar_dado" for t in r.para_api())
    assert r.ferramentas["rolar_dado"].tags == ["plugin", "dado"]

    res = r.executar("rolar_dado", {"quantidade": 2, "lados": 20})
    assert res.ok and res.mensagem.startswith("Deu "), res.mensagem
    assert all(1 <= v <= 20 for v in res.dados["valores"])
    assert amb.na_ilha and amb.na_ilha[-1].startswith("🎲")
    assert (amb.base / "plugins_dados" / "dado" / "ultima.json").exists()   # pasta só dele
    assert r.executar("ultima_rolagem").ok
    assert preferencias.extra("plugins")["dado"]["ligado"] is True

    assert c.desligar("dado").ok
    assert "rolar_dado" not in r.ferramentas and "ultima_rolagem" not in r.ferramentas
    assert not r.executar("rolar_dado").ok
    assert c.plugins["dado"].estado == "desligado"
    assert preferencias.extra("plugins")["dado"]["ligado"] is False
    assert "desfazer_ultima" in r.ferramentas          # o resto do Atlas continua

    assert c.ligar("dado").ok                          # liga de novo, ainda sem reiniciar
    assert r.executar("ultima_rolagem").ok             # os dados ficaram guardados


@com_ambiente
def test_religar_recarrega_o_codigo_novo(amb):
    amb.plugin("versao", """
        from atlas_sdk import Plugin, Resultado
        plugin = Plugin()
        @plugin.ferramenta(descricao="versão")
        def qual_versao():
            return Resultado(True, "um")
    """)
    c, r = amb.carregador, amb.registro
    assert c.ligar("versao").ok
    assert r.executar("qual_versao").mensagem == "um"
    c.desligar("versao")
    codigo = amb.pasta_plugins / "versao" / "principal.py"
    codigo.write_text(codigo.read_text().replace('"um"', '"dois"'))
    assert c.ligar("versao").ok
    assert r.executar("qual_versao").mensagem == "dois"


@com_ambiente
def test_liga_de_novo_na_partida(amb):
    assert amb.carregador.ligar("dado").ok
    assert amb.carregador.ligar("nome_assistente").ok
    amb.carregador.desligar("nome_assistente")
    amb.carregador._desligar(amb.carregador.plugins["dado"])     # "fecha" o Atlas
    novo = amb.novo_carregador()
    amb.carregador = novo
    assert novo.ligar_salvos() == ["dado"]
    assert "rolar_dado" in amb.registro.ferramentas
    assert "mudar_nome_assistente" not in amb.registro.ferramentas


# ---------------------------------------------------------------- permissões

@com_ambiente
def test_permissoes_aparecem_antes_de_ligar(amb):
    amb.plugin("clima", """
        from atlas_sdk import Plugin
        plugin = Plugin()
    """, permissoes=["internet", "tela"])
    c = amb.carregador
    assert c.permissoes("clima") == ["acessar a internet", "ver o que está na tela"]
    res = c.ligar("clima")
    assert not res.ok and res.dados["precisa_aceitar"] == ["internet", "tela"]
    assert "internet" in res.mensagem
    assert c.plugins["clima"].estado == "desligado"
    assert c.ligar("clima", aceitar_permissoes=True).ok
    assert c.plugins["clima"].objeto.permissoes == ["internet", "tela"]
    assert c.precisa_aceitar("clima") == []
    c.desligar("clima")
    assert c.ligar("clima").ok                          # já aceitas: não pergunta de novo
    c.desligar("clima")
    toml = amb.pasta_plugins / "clima" / "plugin.toml"   # versão nova pede mais uma
    toml.write_text(toml.read_text().replace('"tela"]', '"tela", "microfone"]'))
    c.descobrir()
    assert c.precisa_aceitar("clima") == ["microfone"]
    assert not c.ligar("clima").ok


# ---------------------------------------------------------------- quebrar de propósito

@com_ambiente
def test_plugin_que_quebra_no_import_nao_derruba(amb):
    amb.plugin("bomba", """
        raise RuntimeError("explodi no import")
    """)
    amb.plugin("sem_objeto", """
        plugin = 42
    """)
    amb.plugin("sem_arquivo", "", entrada="nao_existe:plugin")
    c = amb.carregador
    for nome in ("bomba", "sem_objeto", "sem_arquivo"):
        res = c.ligar(nome)
        assert not res.ok, nome
        assert c.plugins[nome].estado == "quebrado", nome
        assert c.plugins[nome].erro.startswith("Não ligou"), c.plugins[nome].erro
        assert not any(m.startswith(f"atlas_plugins_{nome}") for m in sys.modules)
    assert c.ligar("dado").ok
    assert amb.registro.executar("rolar_dado").ok


@com_ambiente
def test_plugin_que_quebra_ao_ligar_nao_deixa_ferramenta(amb):
    amb.plugin("meio", """
        from atlas_sdk import Plugin, Resultado
        plugin = Plugin()
        @plugin.ferramenta(descricao="x")
        def ferramenta_do_meio():
            return Resultado(True, "ok")
        @plugin.ao_ligar
        def comecar():
            raise OSError("sem disco")
    """)
    c = amb.carregador
    assert not c.ligar("meio").ok
    assert "ferramenta_do_meio" not in amb.registro.ferramentas
    assert "sem disco" in c.plugins["meio"].erro


@com_ambiente
def test_ferramenta_com_nome_repetido_nao_liga(amb):
    amb.registro.adicionar(Ferramenta(
        nome="rolar_dado", descricao="do núcleo", parametros={"type": "object", "properties": {}},
        nivel=Nivel.LIVRE, funcao=lambda: Resultado(True, "núcleo")))
    res = amb.carregador.ligar("dado")
    assert not res.ok
    assert "rolar_dado" in amb.carregador.plugins["dado"].erro
    assert amb.registro.executar("rolar_dado").mensagem == "núcleo"   # o do núcleo ficou
    assert "ultima_rolagem" not in amb.registro.ferramentas


@com_ambiente
def test_ferramenta_que_quebra_vira_mensagem_e_desliga_depois_de_tres(amb):
    amb.plugin("instavel", """
        from atlas_sdk import Plugin, Resultado
        plugin = Plugin()
        desligou = []
        @plugin.ferramenta(descricao="quebra")
        def quebrar_tudo():
            raise ZeroDivisionError("1/0")
        @plugin.ao_desligar
        def tchau():
            desligou.append(True)
    """)
    c, r = amb.carregador, amb.registro
    assert c.ligar("instavel").ok
    objeto = c.plugins["instavel"].objeto
    for i in range(mod.LIMITE_ERROS):
        res = r.executar("quebrar_tudo")
        assert not res.ok and res.mensagem == "Deu um erro e não consegui fazer isso."
    info = c.plugins["instavel"]
    assert info.estado == "quebrado"
    assert "quebrar_tudo" not in r.ferramentas
    assert sys.modules.get("atlas_plugins_instavel.principal") is None
    assert "3 erros" in info.erro
    assert not objeto.ligado
    assert r.executar("desfazer_ultima").mensagem == "Não tenho nada para desfazer."
    assert c.ligar("instavel").ok                       # dá para tentar de novo


@com_ambiente
def test_evento_e_filtro_que_quebram_nao_derrubam(amb):
    amb.plugin("ouvinte", """
        from atlas_sdk import Plugin
        plugin = Plugin()
        recebidos = []
        @plugin.ao("acordou")
        def acordou(**dados):
            recebidos.append(("acordou", dados))
        @plugin.ao("falou")
        def falou(texto=""):
            recebidos.append(("falou", texto))
        @plugin.ao("dormiu")
        def dormiu(**dados):
            raise ValueError("dormi mal")
        @plugin.filtro("texto")
        def gritar(texto):
            if "ruim" in texto:
                raise ValueError("filtro ruim")
            return texto.upper()
    """)
    c = amb.carregador
    assert c.ligar("ouvinte").ok
    recebidos = sys.modules["atlas_plugins_ouvinte.principal"].recebidos
    c.emitir("acordou", por="home")
    c.emitir("falou", texto="Oi, Ana.")
    c.emitir("chegada")                                 # ninguém ouve: tudo bem
    assert recebidos == [("acordou", {"por": "home"}), ("falou", "Oi, Ana.")]
    assert c.filtrar("texto", "oi") == "OI"
    c.emitir("dormiu")                                  # erro fica no plugin
    assert c.plugins["ouvinte"].estado == "ligado"
    assert c.filtrar("texto", "texto ruim") == "texto ruim"    # filtro com erro é pulado
    c.emitir("dormiu")                                  # 3º erro seguido: desliga
    assert c.plugins["ouvinte"].estado == "quebrado"
    assert c.filtrar("texto", "oi") == "oi"             # desligado não filtra mais
    c.emitir("acordou")
    assert len(recebidos) == 2


# ---------------------------------------------------------------- exemplos

@com_ambiente
def test_nome_do_assistente(amb):
    c, r = amb.carregador, amb.registro
    prompt = "Você é o Atlas, o assistente de voz da Ana. Atlasinho não muda."
    assert c.filtrar("prompt", prompt) == prompt        # desligado: nada muda
    assert c.ligar("nome_assistente").ok
    assert c.filtrar("prompt", prompt) == \
        "Você é o Jarvis, o assistente de voz da Ana. Atlasinho não muda."
    assert c.filtrar("texto", "Atlas ouvindo") == "Jarvis ouvindo"
    res = r.executar("mudar_nome_assistente", {"nome": "sexta  feira"})
    assert res.ok and "Sexta feira" in res.mensagem
    assert amb.na_ilha[-1] == "Agora eu sou Sexta feira"
    assert c.filtrar("texto", "Oi, eu sou o Atlas.") == "Oi, eu sou o Sexta feira."
    assert not r.executar("mudar_nome_assistente", {"nome": "<script>"}).ok
    c.desligar("nome_assistente")
    assert c.filtrar("prompt", prompt) == prompt
    assert c.ligar("nome_assistente").ok                # o nome fica guardado
    assert c.filtrar("texto", "Atlas") == "Sexta feira"


def test_sdk_recusa_coisas_erradas():
    import atlas_sdk
    p = atlas_sdk.Plugin()
    for chamada in (lambda: p.ao("explodiu"), lambda: p.filtro("som"),
                    lambda: p.ferramenta("x", nivel="proibido")):
        try:
            chamada()
        except ValueError:
            pass
        else:
            raise AssertionError("devia recusar")
    assert not p.mostrar("oi")                          # ainda não ligado
    try:
        p.pasta
    except RuntimeError:
        pass
    else:
        raise AssertionError("pasta antes de ligar")

    @p.ferramenta("soma", parametros={"a": {"type": "integer"}}, obrigatorios=["a"])
    def somar(a):
        return atlas_sdk.Resultado(True, str(a))
    f = p.ferramentas[0]
    assert f.nome == "somar"
    assert f.parametros == {"type": "object", "properties": {"a": {"type": "integer"}},
                            "required": ["a"]}


def test_sdk_nao_importa_o_nucleo():
    """O SDK é MIT: não pode depender de nada do núcleo GPL."""
    codigo = (RAIZ / "atlas_sdk" / "__init__.py").read_text(encoding="utf-8")
    for proibido in ("executor", "config", "nucleo", "hud", "cerebro", "plugins"):
        assert f"import {proibido}" not in codigo and f"from {proibido}" not in codigo, proibido


def main():
    testes = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, f in testes:
        t0 = time.time()
        try:
            f()
            print(f"ok    {nome} ({time.time() - t0:.2f}s)")
        except Exception:
            falhas += 1
            print(f"FALHA {nome}")
            traceback.print_exc()
    for p in _temporarias:
        shutil.rmtree(p, ignore_errors=True)
    print(f"\n{len(testes) - falhas} de {len(testes)} passaram.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
