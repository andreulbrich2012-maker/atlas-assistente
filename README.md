# Atlas

Assistente de voz para o PC, em português do Brasil. Você chama ("Ei, Atlas", a tecla Home ou
3 palmas), fala o que quer e ele faz: abre programas e sites, toca música, marca timers,
alarmes e lembretes, mexe no navegador, manda vídeo para a TV, conversa, joga com você e
lembra do que você contou. Ele responde com voz e tem um rostinho numa "ilha" no topo da tela.

O que ele faz a mais vem de plugins (escola, notícias, e-mail, casa, TV, jogos...), que você liga
e desliga quando quiser. Todos os plugins são grátis.

## Instalar (Ubuntu)

Feito para o Ubuntu com GNOME (Wayland ou Xorg). Precisa de microfone e internet.

```bash
git clone https://github.com/andreulbrich2012-maker/atlas-assistente ~/Atlas
cd ~/Atlas && ./instalar.sh
```

O `instalar.sh` instala os programas do sistema (pede a senha do `sudo`), o Python 3.12 pelo
`uv`, as bibliotecas, a voz de reserva e deixa o Atlas ligando sozinho ao entrar no Ubuntu.

## Instalar (Windows 10 e 11, beta testing)

A versão do Windows é nova e ainda está em teste. Baixe o zip, extraia, abra a pasta no
PowerShell e rode:

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

Não pede senha de administrador. O que já funciona e o que ainda falta testar está em
[docs/windows.md](docs/windows.md).

## Instalar (Mac, beta testing)

A versão do Mac é nova e ainda está em teste (macOS 13 ou mais novo). Baixe o zip, extraia,
abra a pasta no Terminal e rode:

```bash
./instalar_mac.sh
```

Não pede senha. Na primeira vez o macOS pede as permissões de Microfone, Acessibilidade,
Monitoramento de Entrada e Gravação de Tela. O que já funciona e o que falta testar está em
[docs/mac.md](docs/mac.md).

## Primeiro uso

Na primeira vez abre o configurador ("Vamos começar"): você diz seu nome e sua idade, escolhe a
cidade, a voz, as chaves das IAs (só as das partes que for usar) e os plugins. A memória começa
vazia e fica só no seu PC, em `~/.atlas/`. As chaves ficam no `.env` (modelo em `.env.exemplo`),
que nunca vai para o Git. Tudo dá para mudar depois nos Ajustes (`./atlas.sh ajustes`).

## Usar

```bash
./atlas.sh              # liga o Atlas
./atlas.sh acordar      # o mesmo que apertar a tecla Home
./atlas.sh privado      # liga/desliga o modo privado (o mesmo que Super+Shift+M)
./atlas.sh ajustes      # janela de ajustes
./atlas.sh configurar   # abre o configurador de novo
./atlas.sh palmas       # teste das palmas
```

Acorda com a tecla Home, 3 palmas ou "Ei, Atlas" (`modelos/ei_atlas.onnx`).
O log fica em `~/.atlas/logs/atlas.log`.

Modo privado: "Atlas, para de ouvir" / "modo privado", Super+Shift+M ou o protocolo "privado"
do celular fecham o microfone (nem "Ei, Atlas", nem palmas). Volta com Home, Super+Shift+M ou
o celular, nunca por voz. Alarmes e timers continuam tocando.

Sem internet: ele avisa que está sem internet e avisa quando ela volta. Alarmes, timers,
lembretes e agenda são locais.

Gastos: tokens, minutos de transcrição, caracteres da voz e a estimativa do Claude Code ficam
por dia em `~/.atlas/gastos.json` e aparecem nos Ajustes (com limite mensal opcional). Preços em
`config/ajustes.py`. Se a API ficar sem crédito, o cérebro pode passar para o Claude Code da
assinatura (`cerebro/claude_code.py`) e volta sozinho quando a API responder.

## Plugins

Os plugins ficam em `plugins/` e são feitos com o SDK em `atlas_sdk/`. Como fazer um:
`docs/plugins.md`.

## Licença

O Atlas é software livre, sob a **GPL-3.0** (GNU General Public License, versão 3), com uma
**exceção para plugins**: plugins que usam o Atlas só pelo SDK (`atlas_sdk/`) não precisam ser
GPL e podem ter a licença que o autor quiser.

O SDK (`atlas_sdk/`) é **MIT** (veja `atlas_sdk/LICENSE`), para qualquer pessoa poder fazer
plugins sem amarras.
