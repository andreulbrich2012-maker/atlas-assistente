"""Ferramentas do celular para o Haiku: parear (QR), listar e remover aparelhos."""
import json
import logging

from executor.contrato import Ferramenta, Nivel, Resultado

log = logging.getLogger("atlas.celular")

DESLIGADO = "O servidor do celular não está ligado agora."


def conteudo_qr(codigo: str, enderecos: dict) -> str:
    dados = {"atlas": 1}
    for nome in ("lan", "tailscale"):
        if enderecos.get(nome):
            dados[nome] = enderecos[nome]
    dados["codigo"] = codigo
    return json.dumps(dados, separators=(",", ":"))


def parear_celular() -> Resultado:
    from celular.servidor import servidor_atual
    s = servidor_atual()
    if s is None:
        return Resultado(False, DESLIGADO)
    enderecos = s.urls()                       # IPs descobertos agora
    if not enderecos:
        return Resultado(False, "Não achei a rede de casa nem o Tailscale neste PC.")
    codigo = s.aparelhos.gerar_codigo()
    texto = conteudo_qr(codigo, enderecos)
    log.info("Pareamento: %s", texto)
    from celular.qr import controle_qr
    c = controle_qr()
    if c is None:
        return Resultado(True, f"Não consigo mostrar o QR, mas o código é {' '.join(codigo)}. "
                               "Vale por 5 minutos.", dados={"enderecos": enderecos})
    c.mostrar(texto, codigo)
    s.aparelhos.ao_parear[:] = [lambda _a: c.fechar()]
    return Resultado(True, "O QR está na tela; é só abrir o app do Atlas no celular e apontar "
                           "a câmera. Vale por 5 minutos.", verificado=True)


def listar_aparelhos() -> Resultado:
    from celular.servidor import servidor_atual
    s = servidor_atual()
    if s is None:
        return Resultado(False, DESLIGADO)
    lista = s.aparelhos.listar()
    if not lista:
        return Resultado(True, "Nenhum aparelho pareado.")
    nomes = ", ".join(f"{a['nome']} ({'relógio' if a['aparelho'] == 'relogio' else 'celular'})"
                      for a in lista)
    return Resultado(True, f"Aparelhos pareados: {nomes}.",
                     dados=[{k: a[k] for k in ("id", "nome", "aparelho", "visto")} for a in lista])


def remover_aparelho(nome: str) -> Resultado:
    from celular.servidor import servidor_atual
    s = servidor_atual()
    if s is None:
        return Resultado(False, DESLIGADO)
    hashes = s.aparelhos.hashes()
    fora = s.aparelhos.remover(nome)
    if not fora:
        return Resultado(False, "Não achei esse aparelho (ou tem mais de um com esse nome).")
    nomes = ", ".join(a["nome"] for a in fora)

    def desfazer():
        s.aparelhos.restaurar(fora, hashes)
        return Resultado(True, f"Voltei {nomes}.")

    return Resultado(True, f"Removi {nomes}; ele não acessa mais o Atlas.", desfazer=desfazer,
                     verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="parear_celular",
        descricao="Mostra na tela um QR para parear o celular ou o relógio do usuário com o "
                  "Atlas (app do Atlas). Use em 'parear celular', 'conectar o relógio'.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=parear_celular, tempo_maximo=8, tags=["celular"]),
    Ferramenta(
        nome="listar_aparelhos",
        descricao="Diz quais celulares e relógios estão pareados com o Atlas.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=listar_aparelhos, tempo_maximo=5, tags=["celular"]),
    Ferramenta(
        nome="remover_aparelho",
        descricao="Tira o acesso de um celular ou relógio pareado (pelo nome dele).",
        parametros={"type": "object",
                    "properties": {"nome": {"type": "string",
                                            "description": "Nome do aparelho, como aparece em listar_aparelhos."}},
                    "required": ["nome"]},
        nivel=Nivel.AVISA, funcao=remover_aparelho, tempo_maximo=5, tags=["celular"]),
]
