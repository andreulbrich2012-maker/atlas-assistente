"""Perguntas do quiz (lista local). Formato: categoria | pergunta | CERTA | errada | errada | errada."""

TEXTO = """
geografia|Qual é a capital da Austrália?|Camberra|Sydney|Melbourne|Perth
geografia|Qual é o maior oceano da Terra?|Pacífico|Atlântico|Índico|Ártico
geografia|Qual é o rio mais extenso que passa pelo Brasil?|Amazonas|São Francisco|Paraná|Tocantins
geografia|Em que continente fica o Egito?|África|Ásia|Europa|Oceania
geografia|Qual é a capital do Canadá?|Ottawa|Toronto|Vancouver|Montreal
geografia|Qual é o maior país do mundo em área?|Rússia|Canadá|China|Estados Unidos
geografia|Qual é a montanha mais alta do mundo?|Everest|K2|Aconcágua|Kilimanjaro
geografia|Qual é a capital da Argentina?|Buenos Aires|Córdoba|Rosário|Mendoza
geografia|Qual deserto é o maior deserto quente do mundo?|Saara|Atacama|Gobi|Kalahari
geografia|Qual país tem formato de bota?|Itália|Portugal|Grécia|Chile
geografia|Qual é a capital do Japão?|Tóquio|Quioto|Osaka|Hiroshima
geografia|Qual é a capital de Portugal?|Lisboa|Porto|Coimbra|Braga
geografia|Qual é o país mais populoso da América do Sul?|Brasil|Argentina|Colômbia|Peru
geografia|Qual é a capital da França?|Paris|Lyon|Marselha|Nice
geografia|Em que país ficam as pirâmides de Gizé?|Egito|México|Peru|Sudão
geografia|Qual é a capital da Alemanha?|Berlim|Munique|Hamburgo|Frankfurt
geografia|Qual cordilheira atravessa o oeste da América do Sul?|Andes|Alpes|Himalaia|Rochosas
brasil|Qual é a capital do Brasil?|Brasília|Rio de Janeiro|São Paulo|Salvador
brasil|Em que ano o Brasil declarou a independência?|1822|1500|1889|1808
brasil|Qual é o maior estado brasileiro em área?|Amazonas|Pará|Mato Grosso|Minas Gerais
brasil|Qual é a capital da Bahia?|Salvador|Feira de Santana|Ilhéus|Porto Seguro
brasil|Quem pintou o quadro Abaporu?|Tarsila do Amaral|Anita Malfatti|Candido Portinari|Di Cavalcanti
brasil|Quantos estados tem o Brasil, sem contar o Distrito Federal?|26|27|25|24
brasil|Qual é a capital de Pernambuco?|Recife|Olinda|Caruaru|Petrolina
brasil|Qual cidade é chamada de Cidade Maravilhosa?|Rio de Janeiro|Salvador|Florianópolis|Fortaleza
brasil|Em que ano foi proclamada a República no Brasil?|1889|1822|1888|1930
brasil|Qual é a moeda do Brasil?|Real|Cruzeiro|Peso|Escudo
brasil|Qual é a capital do Paraná?|Curitiba|Londrina|Maringá|Foz do Iguaçu
brasil|Em qual estado ficam os Lençóis Maranhenses?|Maranhão|Piauí|Ceará|Pará
brasil|Quem escreveu Dom Casmurro?|Machado de Assis|José de Alencar|Jorge Amado|Graciliano Ramos
brasil|Qual é o bioma brasileiro conhecido pelas áreas alagadas?|Pantanal|Caatinga|Cerrado|Pampa
brasil|Qual é a capital de Santa Catarina?|Florianópolis|Joinville|Blumenau|Chapecó
brasil|Qual árvore deu nome ao Brasil?|Pau-brasil|Ipê|Jacarandá|Araucária
brasil|Quem escreveu O Auto da Compadecida?|Ariano Suassuna|Nelson Rodrigues|Jorge Amado|Monteiro Lobato
brasil|Quem criou o Sítio do Picapau Amarelo?|Monteiro Lobato|Ziraldo|Mauricio de Sousa|Ruth Rocha
ciencia|Qual planeta é conhecido como planeta vermelho?|Marte|Vênus|Júpiter|Mercúrio
ciencia|Qual é o maior planeta do Sistema Solar?|Júpiter|Saturno|Netuno|Terra
ciencia|Qual é a fórmula química da água?|H2O|CO2|O2|NaCl
ciencia|Quantos ossos tem um adulto, aproximadamente?|206|150|300|412
ciencia|Que gás as plantas absorvem do ar para a fotossíntese?|Gás carbônico|Oxigênio|Nitrogênio|Hélio
ciencia|Qual é o órgão que bombeia o sangue no corpo?|Coração|Pulmão|Fígado|Rim
ciencia|A que temperatura a água ferve ao nível do mar?|100 graus Celsius|90 graus Celsius|80 graus Celsius|120 graus Celsius
ciencia|Qual planeta tem os anéis mais famosos?|Saturno|Marte|Mercúrio|Vênus
ciencia|Qual é a estrela mais próxima da Terra?|O Sol|Sirius|Alfa Centauri|Polaris
ciencia|Qual é o símbolo químico do ouro?|Au|Ag|Go|Or
ciencia|Quem propôs a teoria da relatividade?|Albert Einstein|Isaac Newton|Galileu Galilei|Nikola Tesla
ciencia|Qual é o maior órgão do corpo humano?|A pele|O fígado|O cérebro|O intestino
ciencia|Quantos planetas tem o Sistema Solar?|Oito|Nove|Sete|Dez
ciencia|Qual é o planeta mais perto do Sol?|Mercúrio|Vênus|Terra|Marte
ciencia|O que mede um termômetro?|Temperatura|Pressão|Umidade|Velocidade
ciencia|Qual é o símbolo químico do sódio?|Na|So|Sd|S
ciencia|Que parte da planta normalmente fica embaixo da terra?|Raiz|Folha|Flor|Caule
ciencia|Qual é o estado da água quando vira gelo?|Sólido|Líquido|Gasoso|Plasma
ciencia|Qual cientista é famoso pela história da maçã e da gravidade?|Isaac Newton|Charles Darwin|Marie Curie|Thomas Edison
ciencia|Qual é o satélite natural da Terra?|A Lua|Fobos|Europa|Titã
historia|Quem chegou ao Brasil em 1500?|Pedro Álvares Cabral|Cristóvão Colombo|Vasco da Gama|Fernão de Magalhães
historia|Em que ano o homem pisou na Lua pela primeira vez?|1969|1959|1975|1981
historia|Qual civilização construiu Machu Picchu?|Inca|Asteca|Maia|Olmeca
historia|Quem assinou a Lei Áurea?|Princesa Isabel|Dom Pedro II|Dom Pedro I|Getúlio Vargas
historia|Em que ano terminou a Segunda Guerra Mundial?|1945|1918|1939|1950
historia|Qual muralha famosa fica na China?|Grande Muralha|Muralha de Adriano|Muro de Berlim|Muralha de Ávila
historia|Quem pintou a Mona Lisa?|Leonardo da Vinci|Michelangelo|Rafael|Van Gogh
historia|Em que cidade ficava o Coliseu?|Roma|Atenas|Paris|Istambul
historia|Qual navio famoso afundou em 1912?|Titanic|Lusitânia|Bismarck|Mayflower
historia|Quem foi o primeiro imperador do Brasil?|Dom Pedro I|Dom Pedro II|Dom João VI|Marechal Deodoro
historia|Em que ano caiu o Muro de Berlim?|1989|1991|1979|1961
historia|Qual povo antigo construiu as pirâmides de Gizé?|Egípcios|Romanos|Gregos|Persas
historia|Quem foi o primeiro presidente do Brasil?|Deodoro da Fonseca|Floriano Peixoto|Getúlio Vargas|Prudente de Morais
historia|Qual foi o primeiro ser humano a ir ao espaço?|Yuri Gagarin|Neil Armstrong|Buzz Aldrin|John Glenn
historia|Que invenção de Gutenberg mudou a forma de fazer livros?|Prensa de tipos móveis|Papel|Lápis|Máquina de escrever
esportes|Quantos jogadores um time de futebol tem em campo?|Onze|Dez|Doze|Nove
esportes|Quantas Copas do Mundo masculinas o Brasil ganhou?|Cinco|Quatro|Seis|Três
esportes|Em que esporte se usa uma raquete e uma peteca?|Badminton|Tênis|Squash|Pingue-pongue
esportes|Quantos pontos vale uma cesta de três no basquete?|Três|Dois|Quatro|Um
esportes|De quantos em quantos anos acontecem as Olimpíadas de verão?|Quatro|Dois|Três|Cinco
esportes|Em que país nasceu o Pelé?|Brasil|Argentina|Uruguai|Portugal
esportes|Qual piloto brasileiro foi tricampeão de Fórmula 1 em 1988, 1990 e 1991?|Ayrton Senna|Nelson Piquet|Emerson Fittipaldi|Rubens Barrichello
esportes|Quantos sets no máximo tem uma partida de vôlei?|Cinco|Três|Quatro|Sete
esportes|Qual esporte tem os movimentos chamados ollie e kickflip?|Skate|Surfe|Snowboard|Patinação
esportes|Qual é o formato da bola do futebol americano?|Oval|Redonda|Quadrada|Cilíndrica
esportes|Em que esporte existe o xeque-mate?|Xadrez|Damas|Golfe|Esgrima
esportes|Quantos jogadores um time de vôlei tem em quadra?|Seis|Cinco|Sete|Quatro
esportes|Em que esporte a Rebeca Andrade brilhou nas Olimpíadas?|Ginástica artística|Natação|Atletismo|Judô
esportes|Qual é a distância de uma maratona, aproximadamente?|42 quilômetros|21 quilômetros|10 quilômetros|50 quilômetros
animais|Qual é o maior animal do mundo?|Baleia-azul|Elefante-africano|Tubarão-baleia|Girafa
animais|Quantas patas tem uma aranha?|Oito|Seis|Dez|Quatro
animais|Qual é o animal terrestre mais rápido?|Guepardo|Leão|Cavalo|Antílope
animais|O que come o panda-gigante principalmente?|Bambu|Peixe|Frutas|Insetos
animais|Qual ave não voa e vive na Antártida?|Pinguim|Avestruz|Ema|Kiwi
animais|Como se chama o filhote do cavalo?|Potro|Bezerro|Leitão|Cabrito
animais|Qual animal é conhecido como rei da selva?|Leão|Tigre|Elefante|Gorila
animais|Quantos corações tem um polvo?|Três|Um|Dois|Quatro
animais|Qual é o maior felino do mundo?|Tigre|Leão|Onça-pintada|Leopardo
animais|O morcego é um...|Mamífero|Ave|Réptil|Anfíbio
animais|Que animal brasileiro tem uma carapaça e se enrola em bola?|Tatu-bola|Tamanduá|Capivara|Preguiça
animais|Qual é o maior roedor do mundo?|Capivara|Castor|Rato-gigante|Porco-espinho
animais|Qual destes começa a vida como girino?|Sapo|Lagarto|Cobra|Tartaruga
animais|Qual animal tem o pescoço mais comprido?|Girafa|Avestruz|Camelo|Lhama
animais|O golfinho respira por...|Pulmões|Brânquias|Pele|Escamas
cultura|Quantas cores tem o arco-íris na escola?|Sete|Seis|Oito|Cinco
cultura|Quem escreveu Romeu e Julieta?|William Shakespeare|Charles Dickens|Miguel de Cervantes|Victor Hugo
cultura|Qual instrumento tem 88 teclas?|Piano|Acordeão|Órgão de boca|Teclado de computador
cultura|Em que país nasceu o samba de roda e a capoeira?|Brasil|Portugal|Cuba|Angola
cultura|Quem escreveu Dom Quixote?|Miguel de Cervantes|William Shakespeare|Dante Alighieri|Luís de Camões
cultura|Quantas notas musicais básicas existem (dó, ré, mi...)?|Sete|Cinco|Oito|Doze
cultura|Quem escreveu Os Lusíadas?|Luís de Camões|Fernando Pessoa|Eça de Queirós|José Saramago
cultura|Qual é o nome do ratinho mais famoso da Disney?|Mickey|Jerry|Speedy|Stuart
cultura|Em que cidade fica a Torre Eiffel?|Paris|Londres|Roma|Berlim
cultura|Qual destes é um personagem da Turma da Mônica?|Cebolinha|Emília|Pedrinho|Narizinho
cultura|Quantas casas tem um tabuleiro de xadrez?|64|32|81|100
cultura|Qual é o nome do bruxo protagonista dos livros de J. K. Rowling?|Harry Potter|Frodo|Percy Jackson|Gandalf
cultura|Em qual saga existem os jedi?|Star Wars|Star Trek|Duna|Matrix
cultura|Qual pintor holandês pintou A Noite Estrelada?|Van Gogh|Rembrandt|Vermeer|Monet
cultura|Quem é o encanador bigodudo mais famoso dos videogames?|Mario|Sonic|Link|Kirby
cultura|Qual é o nome do hobbit que carrega o Um Anel?|Frodo|Bilbo|Sam|Pippin
cultura|Em que cidade ficam os estúdios de cinema de Hollywood?|Los Angeles|Nova York|Chicago|Miami
cultura|Qual super-herói é o alter ego de Peter Parker?|Homem-Aranha|Batman|Super-Homem|Homem de Ferro
comida|Qual é o ingrediente principal do guacamole?|Abacate|Tomate|Pepino|Ervilha
comida|De que é feito o tradicional pão de queijo?|Polvilho e queijo|Farinha de trigo e ovo|Milho e leite|Arroz e queijo
comida|De que país vem o sushi?|Japão|China|Coreia|Tailândia
comida|Qual fruta é usada para fazer o açaí na tigela?|Açaí|Jabuticaba|Uva|Amora
comida|O que é a feijoada, basicamente?|Feijão preto com carnes|Arroz com frango|Peixe com coco|Milho cozido
comida|Qual é a fruta típica do Pará usada em sucos e sorvetes, de casca marrom?|Cupuaçu|Caju|Pitanga|Acerola
comida|De onde é a pizza originalmente?|Itália|Estados Unidos|França|Grécia
comida|O brigadeiro leva principalmente...|Leite condensado e chocolate|Coco e açúcar|Amendoim e mel|Leite e café
matematica|Quanto é sete vezes oito?|56|54|64|48
matematica|Quantos lados tem um hexágono?|Seis|Cinco|Sete|Oito
matematica|Qual é a raiz quadrada de 81?|Nove|Oito|Sete|Dez
matematica|Quanto é 15% de 200?|30|15|20|25
matematica|Quantos minutos tem uma hora e meia?|90|60|100|120
matematica|Quantos graus tem um ângulo reto?|90|45|180|360
matematica|Qual é o próximo número primo depois de 7?|11|9|10|13
matematica|Quantos segundos tem um minuto?|60|100|30|120
tecnologia|O que significa a sigla CPU?|Unidade central de processamento|Computador pessoal útil|Central de programas|Cópia de unidade
tecnologia|Quem fundou a Microsoft junto com Paul Allen?|Bill Gates|Steve Jobs|Mark Zuckerberg|Elon Musk
tecnologia|Quantos bits tem um byte?|Oito|Quatro|Dezesseis|Dez
tecnologia|Qual linguagem de programação tem nome de cobra?|Python|Java|Ruby|Go
tecnologia|O que é o Linux?|Um sistema operacional|Um navegador|Um vírus|Uma marca de celular
"""


def carregar() -> list:
    out = []
    for linha in TEXTO.strip().splitlines():
        partes = [p.strip() for p in linha.split("|")]
        if len(partes) == 6:
            out.append({"categoria": partes[0], "pergunta": partes[1], "certa": partes[2],
                        "erradas": partes[3:]})
    return out


PERGUNTAS = carregar()
