# Como fazer um plugin do Atlas

Um plugin é uma pasta com dois arquivos. Ele usa só o **SDK** (`atlas_sdk`, licença MIT),
então você pode escolher a licença do seu plugin, inclusive fechada.

```
~/.atlas/plugins/dado/
├── plugin.toml
└── principal.py
```

## 1. plugin.toml

```toml
nome = "dado"                  # igual ao nome da pasta: minúsculas, números e _
versao = "1.0.0"
autor = "Seu nome"
descricao = "Rola dados para jogos."
permissoes = []                # veja a tabela abaixo
entrada = "principal:plugin"   # arquivo principal.py, objeto chamado plugin
```

| Permissão      | O que o usuário vê antes de ligar                   |
|----------------|-----------------------------------------------------|
| `internet`     | acessar a internet                                  |
| `arquivos`     | ler e mudar arquivos do computador                  |
| `microfone`    | ouvir o microfone                                   |
| `tela`         | ver o que está na tela                              |
| `controlar_pc` | controlar o computador (teclado, mouse, programas)  |

Peça só o que usa. Se uma versão nova pedir uma permissão a mais, o Atlas pergunta de novo.

## 2. principal.py

```python
import random
from atlas_sdk import Plugin, Resultado

plugin = Plugin()

# Uma ferramenta: o Haiku decide quando usar, pela descrição. Não existe frase fixa.
@plugin.ferramenta(
    descricao="Rola um dado. Use quando pedirem para jogar um dado ou tirar a sorte.",
    parametros={"lados": {"type": "integer", "minimum": 2, "maximum": 100}},
    nivel="livre")             # "livre", "avisa" (faz e conta) ou "confirma" (pergunta antes)
def rolar_dado(lados: int = 6) -> Resultado:
    n = random.randint(1, lados)
    plugin.mostrar(f"🎲 {n}")                    # aparece na ilha
    plugin.config.salvar(ultima=n)               # guarda em config.json, na pasta do plugin
    return Resultado(True, f"Deu {n}.")          # frase curta: o Atlas fala isso

# Eventos: "acordou", "dormiu", "falou" (texto=...), "chegada"
@plugin.ao("chegada")
def bem_vindo(**dados):
    plugin.mostrar("Bem-vindo de volta!")

# Filtros: mudam o "prompt" do Haiku ou os "texto"s que o Atlas mostra e fala
@plugin.filtro("texto")
def sem_mudar(texto: str) -> str:
    return texto
```

O que mais o `plugin` tem:

- `plugin.pasta`: uma pasta só do plugin (`~/.atlas/plugins_dados/<nome>/`) para guardar o que quiser.
- `plugin.config.ler("chave", padrao)` e `plugin.config.salvar(chave=valor)`.
- `@plugin.ao_ligar` e `@plugin.ao_desligar`: para abrir e fechar coisas (threads, conexões).
- `plugin.permissoes`: as permissões que o usuário aceitou.
- `plugin.avisar("Vai chover daqui a pouco.")`: mostra na ilha **e o Atlas fala** a frase
  (espera a conversa atual acabar). Só para o que importa: o Atlas não deve falar demais.
- `plugin.usuario`: `{"nome": ..., "cidade": ...}` do perfil (vazio se ainda não perguntou).

## 3. Configurações (o app monta a tela sozinho)

No `plugin.toml`, cada `[[configuracoes]]` vira um campo no botão **Configurar** do cartão
do plugin (app do Atlas → Plugins). Os valores ficam em `preferencias.json` →
`plugins.<nome>.config`.

```toml
[[configuracoes]]
chave = "unidade"                 # minúsculas, números e _
tipo = "escolha"                  # escolha, liga_desliga, texto, numero, hora, login
titulo = "Unidade"
ajuda = "Como mostrar a temperatura."
opcoes = [{valor = "c", titulo = "Celsius"}, {valor = "f", titulo = "Fahrenheit"}]
padrao = "c"

[[configuracoes]]
chave = "dias"
tipo = "numero"
minimo = 1
maximo = 7
padrao = 3
```

| tipo           | extras                                        | valor          |
|----------------|-----------------------------------------------|----------------|
| `escolha`      | `opcoes` (textos ou `{valor, titulo}`)        | texto          |
| `liga_desliga` | —                                             | `true`/`false` |
| `texto`        | `maximo` (letras), `dica`                     | texto          |
| `numero`       | `minimo`, `maximo`, `passo`                   | número         |
| `hora`         | —                                             | `"HH:MM"`      |
| `login`        | `servico`, `token = true` e/ou `[configuracoes.oauth]` | não fica aqui (veja abaixo) |

No código:

```python
cidade = plugin.configuracao("cidade", "Curitiba")   # ou plugin.configuracoes (dict)

@plugin.ao_mudar_configuracoes
def mudou(novas: dict):          # o usuário salvou no app: o Atlas avisa em até 3 s
    ...
```

## 4. Login (Spotify, Google...)

Um campo `login` mostra **Entrar pelo navegador** (OAuth) e/ou **Cole o token aqui**:

```toml
[[configuracoes]]
chave = "conta"
tipo = "login"
titulo = "Sua conta do Spotify"
servico = "spotify"
[configuracoes.oauth]
autorizar = "https://accounts.spotify.com/authorize"
token_url = "https://accounts.spotify.com/api/token"
cliente_id = "o id público do seu app"     # nunca um segredo: o Atlas usa PKCE
escopos = ["user-read-playback-state"]
```

O navegador do sistema abre a página do serviço; ele volta para `http://127.0.0.1:<porta livre>/`
e o Atlas troca o código pelo token. No serviço, cadastre o redirect `http://127.0.0.1`.
Com `token = true`, a pessoa também pode colar um token.

```python
tok = plugin.token("spotify")    # None se não entrou; renova sozinho se o serviço deu refresh
```

O token fica **só no PC**, em `~/.atlas/plugins_tokens.json` com permissão 600: nunca no
`preferencias.json`, nunca no git, nunca no log. Não escreva o token em log nem na ilha.

## 5. Plugin MCP (sem código)

Um plugin pode ser só um `plugin.toml` apontando para um servidor
[MCP](https://modelcontextprotocol.io). Quando liga, o Atlas sobe o servidor, lista as
ferramentas e entrega cada uma ao Haiku; quando desliga, derruba o servidor.

```toml
nome = "meu_mcp"
permissoes = ["internet"]          # o que o servidor faz; o usuário vê antes de ligar

[mcp]
comando = "npx"                    # stdio: um processo no PC
args = ["-y", "@algum/servidor-mcp", "{pasta}"]
# url = "https://exemplo.com/mcp"  # ou HTTP streamable (https)
# servidor = "{endereco}"          # ou "comando args"/URL colado numa configuração
# env = { CHAVE = "{token:servico}" }
# cabecalhos = { Authorization = "Bearer {token:servico}" }
prefixo = "meu_mcp"                # as ferramentas viram meu_mcp_<nome>
tempo_maximo = 30
```

Nos textos do `[mcp]` valem `{python}` (o Python do Atlas), `{pasta}` (a pasta do plugin),
`{dados}` (a pasta de dados dele), `{<chave>}` (uma configuração) e `{token:<servico>}` (um
login; cabeçalho com token vazio não é mandado).

Nível de cada ferramenta: se o nome ou a descrição falam em enviar, apagar, comprar, pagar,
publicar, transferir (ou o servidor marca `destructiveHint`), o Atlas **pergunta antes**
(`confirma`). Leitura (`readOnlyHint`, ou nomes como `get_`, `list_`, `read_`, `buscar`) é
`livre`; o resto é `avisa`.

Exemplos: `plugins/exemplos/mcp_exemplo` (servidor de teste em Python, `servidor.py`) e
`plugins/exemplos/qualquer_mcp` (o usuário cola o comando ou a URL em Configurar).

**Ponte MCP** (`plugins/exemplos/qualquer_mcp/ponte.py`): para servidores das empresas, use
`comando = "{python}"` e `args = ["{pasta}/../qualquer_mcp/ponte.py", "--dados", "{dados}",
"--servidor", URL, ...]`. Ela faz o login OAuth no navegador (registro automático RFC 7591 ou o
app da pessoa com `--cliente-id`), guarda e renova o token só no PC, aceita token colado
(`env = { ATLAS_PONTE_TOKEN = "{token:servico}" }`), junta várias contas num plugin (cada
`--servidor` começa uma; `--se "{chave}"` liga/desliga pela configuração), tem `--so-ler` e
explica os erros em português. Sem login aparece a ferramenta `<prefixo>_entrar_na_conta`.
Modelos: `notion`, `github_gitlab`, `google`, `jira_linear`, `zoom_meet` (código + MCP opcional).
Servidores locais próprios (sem oficial): `obsidian` e `apple_icloud`. Testes sem rede com o
servidor MCP + OAuth falso de `tests/mcp_falso.py`.

## 6. Para quem é, e obrigatórios

```toml
para = ["estudante", "advogado"]   # o configurador sugere o pacote certo (sugeridos_para)
obrigatorio = true                 # SÓ plugins oficiais (pasta plugins/exemplos do Atlas)
```

Obrigatório = sempre ligado (o interruptor fica travado em "Obrigatório"), mas configurável.
Num plugin de terceiros o campo é ignorado e o Atlas registra um aviso.

## 7. Testar

Copie a pasta para `~/.atlas/plugins/` e, num Python com o Atlas no caminho:

```python
from executor.registro import Registro
from plugins.carregador import Carregador

c = Carregador(Registro(modulos=[]))
print(c.lista())
print(c.ligar("dado", aceitar_permissoes=True).mensagem)
```

Os exemplos deste tutorial estão em `docs/exemplos_sdk/`: `dado` (ferramentas) e
`nome_assistente` (troca "Atlas" por "Jarvis" ou outro nome). Em `plugins/exemplos/` ficam
`mcp_exemplo` e `qualquer_mcp` (MCP) e os oficiais. Os oficiais
`clima` (Open-Meteo) e `alertas` (INMET + USGS) mostram configurações, cache, thread que vigia
sem gastar CPU (`threading.Event().wait`), `plugin.avisar` e testes com respostas gravadas
(`tests/test_plugin_clima.py`, `tests/test_plugin_alertas.py`, fixtures em `tests/fixtures/`).
Os de diversão (`jogos_voz`, `mestre_rpg`, `quiz_filmes`, `curiosidades`, `esportes`, `games`,
`visual`) mostram estado de jogo guardado na pasta de dados, filtro de prompt só quando precisa
(`mestre_rpg`), login com token colado (`games`, Steam) e respostas gravadas em
`tests/fixtures/diversao`. `amizade`, `xadrez` e `festa` mostram como um recurso do núcleo vira
plugin sem mudar nada para o Haiku: o plugin registra as mesmas `Ferramenta` do núcleo.
`lembretes` (alarmes, timers, soneca, som) e `agenda` (compromissos, aviso antes, `.ics` do
Google/Outlook/Apple só leitura) são oficiais que usam o motor de tempo do núcleo (`tempo/`):
o plugin é dono das ferramentas e das configurações, e o alarme toca mesmo se o plugin falhar.
`rotinas` (bom dia com o resumo, "vou sair" com as 3 palmas na volta, "cheguei", boa noite com
tela preta, madrugada) e `controle_pc` (apps, sites, janelas, volume, print explicado, ditar,
copiar e colar) seguem o mesmo jeito: o motor fica no núcleo e, se o plugin obrigatório não
ligar, o núcleo registra as ferramentas antigas de reserva (`RESERVAS` em `nucleo/principal.py`).
Print e área de transferência usam métodos da extensão do GNOME (`Print`, `LerArea`,
`CopiarArea`): depois de atualizar a extensão é preciso sair e entrar de novo na sessão.
Os testes do sistema ficam em `tests/test_plugins.py` e `tests/test_plugins_base.py`.

## Regras

- **Um erro no seu plugin não derruba o Atlas.** Ferramenta, evento ou filtro que dá erro é
  isolado; depois de 3 erros seguidos o plugin é desligado sozinho.
- Ligar e desligar acontece sem reiniciar o Atlas. Ao religar, o código é lido de novo.
- O nome de cada ferramenta precisa ser único (snake_case em português). Se já existir, o
  plugin não liga.
- Eventos e filtros rodam na hora: seja rápido. Para coisa demorada, use uma thread.
- Nunca guarde senha ou chave no código nem em `plugin.config`. Use um campo `login`.
