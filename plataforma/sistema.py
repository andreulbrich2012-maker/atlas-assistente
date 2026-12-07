"""Interface: abrir coisas, notificar, pastas, lixeira, processos, CPU/memória e rede.

Cada função só repassa para plataforma/<sistema>/sistema.py. Os testes podem trocar as
funções daqui (monkeypatch em plataforma.sistema.<nome>).
"""
from pathlib import Path

from plataforma import implementacao

_m = implementacao("sistema")


# ------------------------------------------------------------------ abrir e avisar
def abrir(alvo: str) -> bool:
    """Abre um site, arquivo, pasta ou link (claude://...) no programa padrão, sem esperar.
    False se este PC não tem como abrir."""
    return _m.abrir(alvo)


def notificar(titulo: str, texto: str = "", icone: str = "") -> bool:
    """Notificação do sistema. Nunca levanta erro nem trava (no máximo 5 s): False se não deu."""
    return _m.notificar(titulo, texto, icone)


def tem_notificacao() -> bool:
    """Este PC sabe mostrar notificações?"""
    return _m.tem_notificacao()


# ------------------------------------------------------------------ pastas
def pasta_usuario(chave: str):
    """Pasta pessoal conhecida pela chave XDG (DOCUMENTS, DOWNLOAD, PICTURES, MUSIC, VIDEOS,
    DESKTOP): o Path, ou None se o sistema não disser (quem chama usa um nome padrão)."""
    return _m.pasta_usuario(chave)


def pasta_config(app: str) -> Path:
    """Onde um app guarda a configuração: ~/.config/<app> no Linux, %APPDATA%\\<app> no Windows."""
    return _m.pasta_config(app)


# ------------------------------------------------------------------ lixeira
def lixeira_mover(caminho: Path) -> bool:
    """Manda para a Lixeira (dá para voltar). True se foi."""
    return _m.lixeira_mover(Path(caminho))


def lixeira_restaurar(original: Path) -> str:
    """Tira da Lixeira o último item que veio de `original`: "ok", "nao_achei" ou "falhou"."""
    return _m.lixeira_restaurar(Path(original))


def lixeira_esvaziar(tempo: float = 60) -> bool:
    """Esvazia a Lixeira de vez."""
    return _m.lixeira_esvaziar(tempo)


# ------------------------------------------------------------------ processos
def opcoes_destacado() -> dict:
    """Argumentos do subprocess.Popen para um processo que segue vivo sozinho (não prende o
    Atlas nem morre com ele)."""
    return _m.opcoes_destacado()


def prioridade_baixa(cmd: list, nivel: int = 10) -> list:
    """O mesmo comando rodando com prioridade baixa (nice -n nivel no Linux). No Windows a
    linha não muda: quem precisa usa opcoes_prioridade_baixa() no Popen."""
    return _m.prioridade_baixa(list(cmd), nivel)


def fila_pesada(cmd: list) -> list:
    """Coisa pesada (ffmpeg, IA local) na fila do PC: uma por vez, prioridade mínima."""
    return _m.fila_pesada(list(cmd))


def opcoes_prioridade_baixa() -> dict:
    """Argumentos do subprocess.Popen para prioridade baixa ({} no Linux, que usa o nice)."""
    return _m.opcoes_prioridade_baixa()


def nomear_processo(nome: str) -> None:
    """Nome do processo nos monitores do sistema (no Linux, "atlas" no lugar de "python")."""
    _m.nomear_processo(nome)


def pids() -> list:
    """Todos os processos que dá para ver (números)."""
    return _m.pids()


def processos_do_usuario():
    """[(pid, nome curto, caminho do executável)] deste usuário, fora o próprio Atlas."""
    return _m.processos_do_usuario()


def linha_de_comando(pid: int) -> str:
    """A linha de comando do processo, argumentos separados por espaço ("" se não deu)."""
    return _m.linha_de_comando(pid)


def pid_vivo(pid: int) -> bool:
    return _m.pid_vivo(pid)


def encerrar(pid: int) -> bool:
    """Pede para o processo fechar (ele pode salvar antes). False se ele já não existia."""
    return _m.encerrar(pid)


def travar_arquivo(arquivo) -> None:
    """Trava exclusiva num arquivo aberto (entre processos). Espera se outro tiver."""
    _m.travar_arquivo(arquivo)


def destravar_arquivo(arquivo) -> None:
    _m.destravar_arquivo(arquivo)


# ------------------------------------------------------------------ uso do PC
def cpu_tempos() -> tuple:
    """(tempo total, tempo ocioso) somado desde que ligou, em qualquer unidade: duas leituras
    dão o uso no meio."""
    return _m.cpu_tempos()


def memoria_kb() -> tuple:
    """(total, disponível) em kB."""
    return _m.memoria_kb()


def ligado_ha() -> float:
    """Segundos desde que o PC ligou."""
    return _m.ligado_ha()


def temperaturas() -> dict:
    """{zona: graus}, com "x86_pkg_temp" para o processador quando dá. {} se não dá para ler."""
    return _m.temperaturas()


# ------------------------------------------------------------------ rede e microfone
def enderecos_ipv4() -> list:
    """IPv4 das placas de rede deste PC (texto)."""
    return _m.enderecos_ipv4()


def microfone_em_uso() -> list:
    """Nomes dos programas (fora o próprio Atlas) com o microfone aberto agora. Lê só na hora
    em que é chamada; [] se não dá para saber."""
    return _m.microfone_em_uso()
