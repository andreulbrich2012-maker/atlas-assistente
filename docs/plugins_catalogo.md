# Catálogo de plugins do Atlas

**Meta:** 100 plugins muito bem feitos no lançamento.

**Regras do catálogo:**
- Um plugin cobre um assunto inteiro. Os serviços e opções ficam nas **configurações de dentro
  dele**, nunca em plugins separados (ex.: "Música" com Spotify, YouTube Music e rádio).
- Para entrar no pacote, o plugin precisa:
  - funcionar por voz sem frase fixa (o Haiku decide pela descrição);
  - ter `exemplos` do que falar;
  - ter teste automático;
  - não quebrar sem internet;
  - pedir só as permissões que usa.

Legenda:
- **Obrigatório:** vem ligado e não dá para desligar; só as configurações mudam.
- **Já existe:** hoje fica dentro do Atlas e precisa virar plugin.
- **MCP:** feito em cima de um servidor MCP (o padrão aberto de conectores de IA).

**O que o sistema de plugins precisa ganhar antes:**
1. `configuracoes` no `plugin.toml`. O app monta a tela sozinho: escolha, liga/desliga, texto,
   número, hora, login.
2. `obrigatorio = true`. Só vale para os plugins oficiais da pasta do Atlas.
3. `para = ["estudante", "advogado", ...]`. O configurador liga o pacote certo pelas respostas.
4. Login dentro do plugin (Spotify, Google...). Abre o navegador, a pessoa entra e o token fica
   só no PC dela.
5. **MCP:** o Atlas passa a *usar* servidores MCP (hoje ele só *oferece* as ferramentas dele ao
   Claude Code). Um plugin pode ser só um `plugin.toml` apontando para um servidor MCP; as
   ferramentas dele viram ferramentas do Haiku, com as mesmas permissões e confirmações.

---

## A. Obrigatórios (6)

| # | Plugin | O que junta |
|---|---|---|
| 1 | **Alertas** | Defesa Civil (chuva forte, enchente, vendaval, terremoto, calor), falta de luz anunciada, golpe muito espalhado |
| 2 | **Lembretes e alarmes** (já existe) | alarmes, timers com nome, lembretes com repetição, despertador com palmas |
| 3 | **Agenda do Atlas** | agenda própria no PC; sincroniza com Google, Outlook e Apple se a pessoa quiser |
| 4 | **Clima** (já existe) | agora, hoje, semana, chuva chegando, nascer e pôr do sol, lua |
| 5 | **Rotinas do dia** (já existe) | bom dia, boa noite com tela preta, "cheguei" com palmas, "vou sair", resumo da manhã |
| 6 | **Controle do PC** (já existe) | abrir apps e sites, janelas, volume, print explicado, ditar texto, área de transferência |

## B. Aparelhos (8)

| # | Plugin | O que junta |
|---|---|---|
| 7 | **Navegador do Atlas** (já existe) | Chrome só do Atlas que ele mesmo mexe: procurar, clicar, preencher (confirma antes de enviar ou comprar; nunca digita senha) |
| 8 | **TV** (já existe: Roku) | ligar, volume, abrir app, "coloca a série tal"; depois Android TV, Chromecast, LG e Samsung |
| 9 | **Celular** (já existe) | app Android: conversar com o Atlas de qualquer lugar, avisos, notificações, achar o celular |
| 10 | **Relógio** (já existe) | app Wear OS: falar com o Atlas pelo pulso, ver o próximo alarme, rotinas num toque |
| 11 | **Casa inteligente** | lâmpadas (Tuya/Smart Life), tomadas, ar-condicionado, Alexa, Home Assistant (MCP) |
| 12 | **Som e Bluetooth** | trocar fone e caixa de som, conectar Bluetooth, equalizar |
| 13 | **Impressora e scanner** | imprimir o que está na tela, escanear para PDF |
| 14 | **Câmeras** | ver a câmera da porta ou do quintal na ilha (só mostra; nunca grava sozinho) |

## C. Conectores MCP (14)

| # | Plugin | O que junta |
|---|---|---|
| 15 | **Google** | Gmail, Drive, Agenda, Docs, Planilhas |
| 16 | **Microsoft** | Outlook, OneDrive, Teams, Word e Excel online |
| 17 | **Apple iCloud** | agenda, lembretes, fotos, Drive |
| 18 | **Notion** | páginas, bancos de dados, "anota no Notion" |
| 19 | **GitHub e GitLab** | issues, PRs, CI, avisos |
| 20 | **Slack** | mensagens, canais, resumo do dia |
| 21 | **Dropbox e Box** | achar e mandar arquivos |
| 22 | **Figma** | ver e comentar designs |
| 23 | **Canva** | criar post, convite, apresentação |
| 24 | **Zoom e Meet** | entrar na reunião, gravar resumo |
| 25 | **Jira e Linear** | tarefas de trabalho, sprint |
| 26 | **Airtable** | tabelas e bases |
| 27 | **Obsidian** | notas locais |
| 28 | **Qualquer MCP** | a pessoa cola o endereço de um servidor MCP e ele vira plugin |

## D. Para todo mundo (20)

| # | Plugin | O que junta |
|---|---|---|
| 29 | **Música** | Spotify, YouTube Music, rádios do Brasil, podcasts, sons para focar e dormir |
| 30 | **Filmes e séries** | Netflix, Prime, Disney+, Max, Globoplay pelo navegador; "continua a série" |
| 31 | **Mensagens** | WhatsApp, Telegram e Discord: ler, resumir e responder (sempre confirma antes) |
| 32 | **E-mail** | o que chegou de importante, resumo, rascunho de resposta |
| 33 | **Tarefas** | lista própria + Todoist, Trello e Google Tarefas |
| 34 | **Notas e ideias** | ditar nota, achar nota antiga, juntar ideias |
| 35 | **Foco** | pomodoro, bloquear sites que distraem, não perturbe |
| 36 | **Notícias** (já existe) | do dia em tela cheia, da sua cidade, dos seus assuntos |
| 37 | **Tradutor** | frase, texto da tela, conversa ao vivo |
| 38 | **Contas e números** | calculadora, porcentagem, unidades, moedas, dividir a conta |
| 39 | **Documentos** | ler PDF em voz alta, resumir, achar uma informação |
| 40 | **Mapas e trânsito** | quanto tempo até um lugar, rota, onde fica |
| 41 | **Dinheiro** | gastos do mês, contas a pagar, cotações (só mostra, nunca compra) |
| 42 | **Saúde e rotina** | água, postura, alongar, sono, remédio (fica só no PC) |
| 43 | **Cozinha** | receitas com o que tem em casa, timers da receita, lista de mercado |
| 44 | **Compras** | lista, comparar preço, rastrear entrega (nunca compra sozinho) |
| 45 | **Viagem** | mala, clima do destino, documentos, fuso |
| 46 | **Fotos** | achar foto por descrição, organizar, tirar duplicadas (confirma) |
| 47 | **Manutenção do PC** | limpar espaço (confirma), atualizações, backup, temperatura |
| 48 | **Acessibilidade** | ler a tela, letras maiores, usar o PC só com a voz |

## E. Estudantes (6)

| # | Plugin | O que junta |
|---|---|---|
| 49 | **Escola** (já existe) | matérias, horário, provas, trabalhos, notas |
| 50 | **Modo estudo** (já existe) | Ultron, flashcards, quiz, mapinha, revisão espaçada |
| 51 | **Professor particular** | explica simples, matemática passo a passo |
| 52 | **Redação** | corrige no modelo do ENEM, nota por competência |
| 53 | **Idiomas** | conversar em inglês ou espanhol, pronúncia, vocabulário |
| 54 | **ENEM e vestibular** | datas, contagem, simulado, o que mais cai |

## F. Família e casa (6)

| # | Plugin | O que junta |
|---|---|---|
| 55 | **Controle dos pais** | horário de tela, sites bloqueados, relatório para os pais |
| 56 | **Rotina das crianças** | escovar dente, tarefa, hora de dormir, com estrelinhas |
| 57 | **Pets** | ração, vacina, passeio |
| 58 | **Plantas** | regar, sol, adubo |
| 59 | **Contas da casa** | luz, água, internet: vencimento e quanto subiu |
| 60 | **Histórias para dormir** | histórias inventadas na hora, com voz calma |

## G. Diversão (10)

| # | Plugin | O que junta |
|---|---|---|
| 61 | **Amizade** (já existe) | o bichinho: amizade, níveis, conquistas, acessórios |
| 62 | **Jogos de voz** | forca, adivinha, trivia, charadas, par ou ímpar, sorteio, dados |
| 63 | **Mestre de RPG** | narra aventuras, rola dados, guarda as fichas |
| 64 | **Festa** (já existe) | modo festa, joguinhos, karaokê, luzes |
| 65 | **Xadrez** (já existe) | jogar por voz, níveis, explicar lances |
| 66 | **Esportes** | placar ao vivo, jogos do seu time, F1, esports |
| 67 | **Games** | Minecraft, Roblox, Steam (promoções, amigos online) |
| 68 | **Visual do bonequinho** | acessórios, temas da ilha, roupas de datas, nome (Jarvis...) |
| 69 | **Quiz de filmes e séries** | adivinha pela cena, pela música, pela frase |
| 70 | **Curiosidades e piadas** | fato do dia, piada boa (sem forçar) |

## H. Profissões (20): cada um é um "pacote de trabalho"

| # | Plugin | O que junta |
|---|---|---|
| 71 | **Advogado** | prazos em dias úteis, audiências, modelos de peças, jurisprudência com fonte |
| 72 | **Arquitetura e engenharia** | áreas, conversões, cronograma de obra, materiais |
| 73 | **Programador** | git, testes, GitHub, explicar erro da tela |
| 74 | **Professor** | plano de aula, questões, correção, chamada |
| 75 | **Vendas e pequeno negócio** | clientes, retornos, propostas, orçamento, metas |
| 76 | **Criador de conteúdo** | ideias, roteiro, thumbnail, legenda, calendário |
| 77 | **Streamer** | OBS, chat da live, cenas, alertas |
| 78 | **Consultório** | médico, dentista, psicólogo, nutricionista: agenda e retornos (nada sensível na nuvem; nunca diagnostica) |
| 79 | **Escritório e reuniões** | anotar reunião, resumo, tarefas, horário bom para todos |
| 80 | **Design e foto** | paleta, tamanhos por rede, organizar fotos |
| 81 | **Motorista e entregas** | rota, ganhos do dia, combustível, pausas |
| 82 | **Contador** | prazos de impostos, notas fiscais, clientes |
| 83 | **Corretor de imóveis** | imóveis, visitas, simulação de financiamento |
| 84 | **Jornalista e escritor** | pauta, entrevistas transcritas, revisão |
| 85 | **Músico** | afinador, metrônomo, cifras, ensaios |
| 86 | **Restaurante e cozinha profissional** | pedidos, estoque, fichas técnicas |
| 87 | **Oficina e técnicos** | mecânico, eletricista, manutenção: ordens de serviço, peças |
| 88 | **Agro** | clima da lavoura, chuva acumulada, cotações, manejo |
| 89 | **Personal e academia** | alunos, treinos, avaliação |
| 90 | **Salão e estética** | agenda de clientes, retornos, lembrete por mensagem (confirma antes) |

## I. Criar com IA (5)

| # | Plugin | O que junta |
|---|---|---|
| 91 | **Imagens** | desenho e imagem por voz, editar foto |
| 92 | **Música com IA** | criar música e jingle |
| 93 | **Apresentações** | montar slides sobre um assunto |
| 94 | **Sites simples** | página pessoal ou de negócio |
| 95 | **Vídeos curtos** | corte, legenda e trilha |

## J. Personalizar (5)

| # | Plugin | O que junta |
|---|---|---|
| 96 | **Tema do PC** | muda o tema do sistema para a paleta do personagem (só Linux) |
| 97 | **Widgets da ilha** | relógio, clima, música, contagem regressiva na ilha |
| 98 | **Vozes** | outras vozes e sotaques para o Atlas |
| 99 | **Papel de parede vivo** | fundo que muda com a hora e o clima |
| 100 | **Sons do Atlas** | sons de acordar, de pensar, de alarme |

---

## Ordem de construção
1. A base do sistema (as 5 coisas acima, com o MCP).
2. Os 6 obrigatórios.
3. Os que já existem viram plugin (navegador, TV, celular, relógio, notícias, escola...).
4. Os 14 conectores MCP (são rápidos: quase só configuração).
5. O resto em levas, no máximo 2 sessões ao mesmo tempo.
