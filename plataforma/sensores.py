"""Interface: sensores do vigia do PC (vigia/pc.py).

Sensores() tem: nucleos, temperaturas() -> {"cpu": °C, ...}, carga() -> carga de 1 min,
memoria() -> {"total_gb", "livre_gb", "usada"}, processos(espera, dormir) -> quem mais usa
[{"nome", "cpu" (% de UM núcleo), "mem_gb"}] e leitura() com tudo junto.
"""
from plataforma import implementacao

Sensores = implementacao("sensores").Sensores
