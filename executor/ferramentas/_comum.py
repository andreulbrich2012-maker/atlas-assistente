"""Ajudantes que as ferramentas usam: rodar programas sem shell e normalizar texto."""
import os
import shutil
import subprocess
import unicodedata

from plataforma import sistema as plat_sistema


def tem(programa: str) -> bool:
    return shutil.which(programa) is not None


def rodar(cmd: list, tempo: float = 5.0) -> subprocess.CompletedProcess:
    """Roda um programa (lista de argumentos, nunca shell) e devolve a saída."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def abrir_destacado(cmd: list):
    """Abre um programa que continua rodando sozinho (não prende o Atlas)."""
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env=os.environ.copy(),
                     **plat_sistema.opcoes_destacado())


def normalizar(texto: str) -> str:
    """minúsculas, sem acento e sem pontuação: 'Configurações!' -> 'configuracoes'."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    texto = "".join(c if c.isalnum() else " " for c in texto)
    return " ".join(texto.split())


def numero_falado(n: float) -> str:
    """12.0 -> '12'; 12.5 -> '12,5' (vírgula, como se fala)."""
    if float(n).is_integer():
        return str(int(n))
    return f"{n:.1f}".replace(".", ",")
