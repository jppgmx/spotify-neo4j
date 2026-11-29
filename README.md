# Cypher Queries — Spotify no Neo4j

Projeto para importar automaticamente um dataset do Kaggle para o Neo4j e
explorar suas conexões com consultas Cypher.

Fonte: [Spotify Tracks Dataset, de Maharshi Pandya](https://www.kaggle.com/datasets/maharshipandya/-spotify-tracks-dataset).

## Estado atual

Repositório Git inicializado na branch `main`. Download, inspeção, preparação,
carga pelo driver oficial do Neo4j e execução das quatro consultas estão
implementados no pacote `scripts.spotify_importer`, com testes automatizados.
Os arquivos Cypher de restrições, carga e análise estão em `queries/`.
O dataset do Kaggle utilizado é a versão 1.
O ambiente local está definido em `compose.yaml`, `.env.example` e
`requirements.txt`, com Neo4j Browser integrado e dependências Python para o importador.

## Consultas exigidas

As quatro consultas abaixo orientam o modelo do grafo e a preparação dos dados.
Uma colaboração será identificada pela participação de artistas distintos na
mesma faixa, conforme os créditos do dataset, sem depender de “feat” no título.

### 1. Maiores colaboradores

Encontrar os artistas com o maior número de músicas compartilhadas com outros
artistas. Contar cada faixa distinta uma única vez por artista, mesmo quando
ela tiver vários parceiros ou aparecer em mais de uma linha do CSV.

Retornar artista e quantidade de faixas em colaboração, ordenando pela maior
quantidade. A quantidade de parceiros distintos poderá aparecer como informação
complementar; o ranking principal será por faixas compartilhadas.

### 2. Ponte entre estilos

Encontrar artistas cujas músicas estejam classificadas em **3 ou mais gêneros
distintos**. Contar os gêneros associados ao conjunto de faixas de cada artista,
preservando múltiplas classificações de uma mesma faixa.

Retornar artista, quantidade de gêneros e lista dos gêneros, ordenando pela
maior quantidade.

### 3. Descoberta de artistas

Dado um artista como parâmetro, por exemplo **Anitta** ou **Coldplay**, encontrar
artistas que colaboraram com os parceiros musicais dele, mas não compartilharam
nenhuma faixa diretamente com o artista informado.

O percurso será: artista de origem → faixa → parceiro → outra faixa → candidato.
Excluir o próprio artista de origem e todos os seus colaboradores diretos.
Retornar cada candidato uma única vez, com os parceiros em comum que explicam
a descoberta. A ausência de colaboração direta será avaliada nos dados importados.

### 4. Playlist por energia

Dado um gênero como parâmetro, selecionar suas músicas com **popularidade > 80**
e **energia > 0.8**, ordenando por **dançabilidade decrescente**. Os limites são
estritos: valores iguais a 80 ou 0.8 não atendem aos filtros.

Retornar cada faixa uma única vez, com seu nome, artistas, popularidade, energia
e dançabilidade. Usar `track_id` como desempate para uma ordenação estável.

## Fluxo do importador

Usar Python para coordenar quatro etapas:

1. **Baixar:** obter o dataset com `kagglehub`, biblioteca oficial do Kaggle,
   e manter os arquivos fora do Git. Identificador da origem:
   `maharshipandya/-spotify-tracks-dataset`.
2. **Inspecionar:** conferir o cabeçalho e produzir um relatório com total de
   linhas, IDs de faixa distintos, campos ausentes, duplicidades e valores
   conflitantes para o mesmo ID. Registrar versão da origem quando disponível
   e SHA-256 do CSV para identificar exatamente o arquivo utilizado.
3. **Preparar:** consolidar as linhas válidas por `track_id`,
   converter números e booleanos, separar os artistas por `;` e preservar as
   associações distintas de artistas e gêneros. Manter grafia e acentos dos nomes,
   removendo apenas espaços externos.
4. **Importar:** usar o driver oficial `neo4j` para enviar lotes com parâmetros.
   Manter as queries em arquivos `.cypher`, criar restrições de unicidade e
   permitir reexecução sem duplicar entidades ou relacionamentos.

A inspeção não precisa de conexão com o Neo4j e não escreve no banco.
O módulo `csv` valida a estrutura dos registros, e o pandas é usado para
validar valores e calcular o perfil dos dados.

### Criação das entidades e carga no Neo4j

No Neo4j, as entidades deste projeto são nós classificados pelos rótulos
`Artist`, `Track` e `Genre`. As restrições garantem a unicidade dos identificadores
e criam índices; os nós e os relacionamentos são criados ao importar os dados.

| Arquivo Cypher | Responsabilidade |
| --- | --- |
| `queries/schema/01_track.cypher` | Unicidade de `Track.track_id` |
| `queries/schema/02_artist.cypher` | Unicidade de `Artist.name` |
| `queries/schema/03_genre.cypher` | Unicidade de `Genre.name` |
| `queries/import/upsert_tracks.cypher` | Criar ou atualizar faixas e associar artistas e gêneros |
| `queries/verify_counts.cypher` | Contar os nós e relacionamentos do modelo |

Cada arquivo contém uma instrução. O driver Python carrega o texto dos arquivos
e envia os dados como parâmetros, sem interpolar nomes de artistas ou músicas
na query. A carga usa `UNWIND` e `MERGE` para os nós e relacionamentos.

Com o banco iniciado pelo Compose e a `.venv` ativada, é possível criar somente
as restrições, preparar o CSV sem acessar o banco e executar a carga:

```bash
python -m scripts.spotify_importer schema
python -m scripts.spotify_importer load --csv data/raw/dataset.csv --dry-run --report reports/preparation.json
python -m scripts.spotify_importer load --csv data/raw/dataset.csv --batch-size 1000
python -m scripts.spotify_importer query counts
```

O comando `load` também cria as restrições automaticamente. Para baixar e
importar em uma execução, usar `python -m scripts.spotify_importer load --version 1`.

A conexão lê `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` e `NEO4J_DATABASE`
do `.env` na raiz do projeto, preservando variáveis já definidas no ambiente.
Os comandos `schema`, `load` e `query` aceitam `--env-file` para outra configuração.
`load --dry-run` não precisa de credenciais nem de banco disponível.

Toda a preparação ocorre antes da conexão: registros inválidos são rejeitados,
as demais linhas são consolidadas e conflitos sem regra impedem a escrita.
Ao usar `--csv`, o comando de carga verifica o SHA-256 contra o `source.json`
da mesma pasta, quando esse manifesto existe. A faixa recebe `source_dataset`,
`source_sha256` e, quando conhecida, `source_version`.

O relatório padrão `reports/import.json` informa registros lidos, rejeitados e
consolidados, faixas processadas, lotes confirmados e nós e relacionamentos
criados. Ele é atualizado após cada lote e indica `completed` ou `failed` ao
final. Cada lote é uma transação; uma falha pode deixar lotes anteriores
confirmados. Reexecutar a mesma carga completa os dados sem duplicar entidades
ou relacionamentos. O driver repete transações em falhas transitórias e os
contadores são atualizados apenas após a confirmação do lote.

A versão 1 foi carregada em 90 lotes, criando 119.712 nós e 236.973
relacionamentos. A segunda execução criou zero nós e zero relacionamentos,
mantendo as contagens previstas pela inspeção. Os relatórios locais dessa
verificação estão em `reports/import.json`, `reports/reimport.json` e
`reports/verification.json`, todos ignorados pelo Git.

A carga atual cria ou atualiza dados: ela não remove entidades ou associações
que deixarem de aparecer em outro arquivo. Não é uma sincronização de exclusões.
As contagens de `query counts` são globais para os rótulos e tipos do projeto.

### Executar as quatro consultas pelo driver

| Comando | Arquivo Cypher |
| --- | --- |
| `query collaborators` | `queries/analysis/01_collaborators.cypher` |
| `query genres` | `queries/analysis/02_genre_bridges.cypher` |
| `query discovery --artist Anitta` | `queries/analysis/03_discovery.cypher` |
| `query playlist --genre pop` | `queries/analysis/04_energy_playlist.cypher` |

```bash
python -m scripts.spotify_importer query collaborators --limit 10
python -m scripts.spotify_importer query genres --limit 10
python -m scripts.spotify_importer query discovery --artist Coldplay --limit 20
python -m scripts.spotify_importer query playlist --genre pop --limit 20
```

O retorno é JSON. `--limit` deve ser positivo, e nomes de artistas e gêneros
são comparados exatamente, preservando caixa e acentos. A descoberta exclui o
artista de origem e seus parceiros diretos; a playlist usa limites estritos e
ordena por dançabilidade, com `track_id` como desempate.

Os arquivos também podem ser executados no Neo4j Browser, após definir os
parâmetros `$limit`, `$artist` ou `$genre` usados em cada consulta.

As quatro consultas foram conferidas contra os dados preparados em Python.
Na versão 1, há 3.114 artistas com ao menos três gêneros, 258 candidatos de
descoberta para Anitta, 54 para Coldplay e 21 faixas na playlist de energia do
gênero `pop`. Esses números correspondem ao resultado completo, antes de `--limit`.

### Download e inspeção

Executar os comandos na raiz do repositório, com a `.venv` ativada.
Para reproduzir a inspeção realizada:

```bash
python -m scripts.spotify_importer inspect --version 1
```

Esse comando obtém o CSV pelo KaggleHub, copia para `data/raw/dataset.csv`,
registra a origem, a versão e o SHA-256 em `data/raw/source.json` e gera
`reports/inspection.json`. O cache fica em `.cache/kagglehub`, salvo se
`KAGGLEHUB_CACHE` já estiver configurado no ambiente.

Para apenas baixar, inspecionar um arquivo local sem acesso ao Kaggle ou
obter a versão mais recente, respectivamente:

```bash
python -m scripts.spotify_importer download --version 1
python -m scripts.spotify_importer inspect --csv data/raw/dataset.csv --report reports/local.json
python -m scripts.spotify_importer inspect
```

O relatório de um CSV local registra seu hash; o comando com download também
registra a versão resolvida pelo KaggleHub. Os caminhos de saída podem ser
alterados com `--data-dir` e `--report`. Arquivos baixados e relatórios ficam
fora do Git. Recursos que exigirem autenticação utilizarão a configuração
oficial do KaggleHub no ambiente local.

### Validações disponíveis

- Cabeçalho obrigatório, nomes de colunas únicos e quantidade correta de campos
  em cada registro; erros estruturais encerram o comando.
- Campos obrigatórios não vazios: `track_id`, `track_name`, `artists` e `track_genre`.
- `track_id` com 22 caracteres alfanuméricos; artistas separados por `;`, sem
  componentes vazios. Nomes literais como `NA` e `NULL` são preservados.
- Inteiros, números finitos, limites dos atributos normalizados e popularidade
  entre 0 e 100; `explicit` aceita apenas `true` ou `false`, sem distinção de caixa.
- Relatório de registros rejeitados, duplicidades e propriedades conflitantes.
  O número do registro começa em 1 após o cabeçalho; não é a linha física do
  arquivo, pois campos entre aspas podem conter quebras de linha.
- Prévia com identidades e relacionamentos distintos apenas dos registros válidos.

Registros com valores inválidos são reportados e excluídos da prévia. A inspeção
continua para mostrar o perfil completo; seu sucesso não significa ausência de
rejeições ou conflitos. Não há correção automática do CSV original.

Para verificar o código e seus testes:

```bash
python -m pytest -q
ruff check scripts tests
ruff format --check scripts tests
```

O teste de integração com o banco é opcional. Ele cria as restrições e usa dados
sintéticos em uma transação desfeita ao final, cobrindo reexecução da carga,
contagem de feats, três gêneros, descoberta e limites da playlist:

```bash
NEO4J_INTEGRATION=1 python -m pytest tests/test_neo4j_integration.py -q
```

## Ambiente Python

Usar Python 3.13 em um ambiente virtual `.venv`. As dependências diretas estão
fixadas em `requirements.txt`, incluindo as ferramentas de desenvolvimento.

| Pacote | Uso | Finalidade |
| --- | --- | --- |
| [kagglehub](https://github.com/Kaggle/kagglehub) | Execução | Baixar o dataset do Kaggle e aproveitar seu cache local |
| [neo4j](https://neo4j.com/docs/python-manual/current/install/) | Execução | Driver oficial para conectar ao banco e executar Cypher com parâmetros e transações |
| [pandas](https://pandas.pydata.org/docs/) | Análise de dados | Disponível para inspeção, limpeza e análises tabulares do dataset |
| [python-dotenv](https://bbc2.github.io/python-dotenv/) | Configuração local | Carregar o arquivo `.env` no importador, preservando variáveis já definidas no ambiente |
| [pytest](https://docs.pytest.org/en/stable/) | Desenvolvimento | Validar preparação dos dados e os resultados das quatro consultas |
| [ruff](https://docs.astral.sh/ruff/) | Desenvolvimento | Verificar e formatar o código Python |

Leitura de CSV, argumentos da linha de comando, logs e relatórios podem usar
`csv`, `argparse`, `logging`, `json`, `hashlib` e `pathlib` da biblioteca padrão.
O pandas é usado na validação, inspeção e consolidação das faixas antes da carga.

Para preparar o ambiente em um novo clone:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

Para reutilizar o ambiente em outro terminal, executar `source .venv/bin/activate`.
O diretório `.venv/` é local e não é versionado.

## Docker Compose local

Pré-requisitos: Docker Engine em execução e Docker Compose instalado.

O ambiente tem **um serviço `neo4j`**, com Neo4j Community e
**Neo4j Browser integrado**. O Browser é a interface visual para executar
Cypher e examinar os resultados como tabelas ou grafos, atendendo ao papel de
uma interface semelhante ao pgAdmin neste projeto.
[Referência do Neo4j Browser](https://neo4j.com/docs/browser/).

| Item | Configuração |
| --- | --- |
| Arquivo | `compose.yaml` na raiz do projeto |
| Imagem | `neo4j:2026.10.2`, versão explícita da edição Community documentada pelo fornecedor |
| Interface visual | `http://localhost:7474/browser/` |
| Porta HTTP | `127.0.0.1:7474:7474` |
| Porta Bolt | `127.0.0.1:7687:7687`, para a conexão do driver e do Browser |
| Persistência | Volumes nomeados `neo4j_data` em `/data` e `neo4j_logs` em `/logs` |
| Autenticação inicial | `NEO4J_AUTH` composto pelo usuário `neo4j` e a senha do `.env` |
| Verificação de saúde | Consulta autenticada simples via `cypher-shell`, com tolerância ao tempo de inicialização |
| Reinício | `unless-stopped` |

A imagem, as portas e a persistência seguem a
[documentação oficial de Docker](https://neo4j.com/docs/operations-manual/current/docker/introduction/).
As portas são publicadas somente na máquina local. As quatro consultas usam
Cypher padrão, sem dependência de APOC ou Graph Data Science.

O importador rodará inicialmente no ambiente virtual da máquina, conectado a
`bolt://localhost:7687`, com banco `neo4j`. Uma eventual execução do importador
dentro do Compose usará `bolt://neo4j:7687` e aguardará o banco ficar saudável.

O `.env.example` versionado contém `NEO4J_URI`, `NEO4J_USERNAME`,
`NEO4J_PASSWORD` e `NEO4J_DATABASE`. O usuário inicial e o banco são `neo4j`.
O `.env` real é ignorado pelo Git. O Compose lê o `.env` para
interpolação; o Python utilizará `python-dotenv` para carregar sua configuração.
O `NEO4J_AUTH` define a senha apenas na primeira inicialização de um banco vazio;
alterar essa variável não troca a senha de um banco já persistido.

Em um novo clone, copiar `.env.example` para `.env` e definir uma senha local
de pelo menos oito caracteres antes de iniciar o banco. Preservar o `.env`
quando ele já existir.

```bash
if [ ! -f .env ]; then
  cp .env.example .env
fi
# Edite NEO4J_PASSWORD no .env antes de continuar.
docker compose config --quiet
docker compose up -d --wait
docker compose ps
```

Abrir `http://localhost:7474/browser/`, conectar a `bolt://localhost:7687` e
entrar com o usuário `neo4j` e a senha do `.env`. O healthcheck executa uma
consulta autenticada pelo Bolt; a primeira inicialização pode levar alguns minutos.

Para acompanhar os logs, usando `Ctrl+C` para sair do acompanhamento:

```bash
docker compose logs -f neo4j
```

Para encerrar o ambiente mantendo os volumes:

```bash
docker compose down
```

Antes da primeira importação, verificar a persistência após recriar o contêiner
mantendo os volumes.

## Resultado da inspeção do CSV real

Origem: Kaggle, **versão 1**, arquivo `dataset.csv`, com 20.118.244 bytes.
SHA-256: `b202fa49909b2d5cef71a04b1d21243cfeb36414535f2ca9272aa646721177bd`.

| Medida | Resultado |
| --- | ---: |
| Registros | 114.000 |
| Colunas na origem | 21, incluindo um índice exportado sem nome |
| IDs de faixa distintos | 89.741 |
| IDs de faixa que aparecem em mais de um registro | 16.641 |
| Registros adicionais além da primeira ocorrência de cada ID | 24.259 |
| Duplicatas exatas além da primeira ocorrência, ignorando o índice | 450 |
| Registros válidos | 113.999 |
| Registros rejeitados | 1 |
| Faixas válidas em mais de um gênero | 16.299 |
| Faixas válidas com popularidades conflitantes | 720 |

O registro 65.901 (contando os dados após o cabeçalho), de ID
`1kR4gIb7nGxHPI3D2ifs59`, está sem artista, álbum e nome da música.
Nenhuma coluna numérica apresentou valores inválidos pelas regras atuais.
Valores zero foram preservados e contabilizados, incluindo 157 registros com
`tempo` zero; eles não serão tratados automaticamente como ausentes.

Entre os registros válidos, somente `popularity` apresenta conflito entre as
propriedades de uma mesma faixa. As diferenças em `track_genre` representam
múltiplas classificações, que devem ser preservadas como relacionamentos.

Prévia do grafo após validar os registros e eliminar repetições de identidades
e relacionamentos:

| Elemento | Quantidade |
| --- | ---: |
| Track | 89.740 |
| Artist | 29.858 |
| Genre | 114 |
| PERFORMS | 123.424 |
| HAS_GENRE | 113.549 |
| Faixas com dois ou mais artistas creditados | 22.586 |
| Artistas associados a três ou mais gêneros | 3.114 |

Anitta aparece em 47 faixas distintas, com 20 parceiros diretos; Coldplay,
em 16 faixas, com 5 parceiros diretos. Ambos podem ser usados como parâmetros
da consulta de descoberta.

O CSV reúne créditos que também incluem compositores e intérpretes de música
clássica. Por isso, “colaboração” neste projeto significa créditos compartilhados
na mesma faixa; não garante um feat comercial nem uma gravação contemporânea
entre as pessoas creditadas.

## Modelo do grafo

| Entidade | Identificação | Informações |
| --- | --- | --- |
| Track | `track_id` | Nome, nome do álbum, popularidade, duração, conteúdo explícito e atributos de áudio |
| Artist | Nome com espaços externos removidos | Nome preservado da origem |
| Genre | Nome com espaços externos removidos | Classificação informada no dataset |

Relacionamentos: Artist **PERFORMS** Track; Track **HAS_GENRE** Genre.

Esse modelo atende às quatro consultas: as colaborações são obtidas pelas
faixas compartilhadas, e os gêneros de um artista são obtidos pelas suas faixas.
As propriedades `popularity`, `energy` e `danceability` de Track devem ser
armazenadas como valores numéricos para os filtros e a ordenação da playlist.
Não é necessário armazenar um relacionamento direto de colaboração entre artistas.

O cabeçalho publicado não apresenta IDs de artistas ou álbuns. Usar o nome
como chave de artista é uma aproximação que pode juntar homônimos. Inicialmente,
`album_name` ficará como propriedade da faixa; criar uma entidade Album exige
definir uma identificação que trate álbuns de mesmo nome e coletâneas.

### Regras da carga

- Ignorar o índice exportado (`Unnamed: 0`); a identidade de Track será `track_id`.
- Rejeitar os registros inválidos com seus motivos e consolidar os válidos antes
  de enviar lotes ao banco, evitando decisões dependentes da ordem do CSV.
- Criar apenas uma associação por par artista/faixa e por par faixa/gênero.
  Cada faixa poderá pertencer a vários gêneros.
- Separar artistas por `;`, remover espaços externos e repetições no mesmo
  crédito, preservando caixa e acentos. Artist e Genre usarão a propriedade `name`.
- Em Track, preservar os nomes das colunas da origem para as propriedades,
  com números e booleanos convertidos aos tipos adequados.
- Adotar como `popularity` a maior popularidade observada para o mesmo ID nesta
  versão do dataset. Manter também `popularity_min` e `popularity_max` para
  explicitar o intervalo. Essa é uma regra de consolidação, não uma medida
  atual do Spotify nem uma inferência temporal; afeta o filtro da playlist.
- Caso surjam conflitos em outras propriedades de Track, interromper a etapa de
  preparação antes da escrita no banco e exigir uma regra explícita para resolvê-los.
- Usar restrições de unicidade para Track.track_id, Artist.name e Genre.name,
  com transações em lotes de 1.000 registros e operações que permitam reexecução.

Essas regras são aplicadas pela preparação em Python antes da carga.

## Critérios de validação da carga

- Credenciais por configuração local, fora do versionamento e dos logs.
- Tamanho de lote configurável, com valor inicial proposto de 1.000 registros.
- Registros inválidos reportados com seu número após o cabeçalho e motivo.
- Contagens separadas para linhas lidas, rejeitadas e importadas.
- Falhas de conexão ou transação devem encerrar a execução com erro explícito.
- Reexecução do mesmo arquivo deve manter as contagens de nós e relacionamentos.
- Validar a conversão de tipos, músicas com vários artistas e faixas repetidas
  em gêneros diferentes antes da carga completa.
- Validar os resultados das consultas com exemplos sintéticos: uma faixa com
  três artistas deve contar uma vez por artista; um artista com exatamente três
  gêneros deve ser incluído; a descoberta deve excluir a origem e parceiros
  diretos; a playlist deve respeitar os limites estritos e a ordem de dançabilidade.

## Organização

- `compose.yaml`: banco Neo4j com Browser integrado e volumes persistentes.
- `.env.example`: exemplo versionado da configuração local.
- `requirements.txt`: dependências diretas com versões fixas.
- `.venv/`: ambiente virtual local, ignorado pelo Git.
- `scripts/spotify_importer/`: download, validação compartilhada, inspeção,
  preparação, conexão com o banco e comandos da linha de comando.
- `queries/`: restrições, importação e consultas de análise em Cypher.
- `tests/`: exemplos sintéticos de duplicidades, créditos, gêneros, tipos inválidos,
  estrutura do CSV, integridade da origem e proteção do arquivo original.
- `data/`: arquivos locais do dataset, ignorados pelo Git.
- `reports/`: relatórios gerados, ignorados pelo Git.

O ambiente inicial é local; as consultas são testadas contra a versão do
Neo4j fixada no Compose.

## Referências técnicas

- [KaggleHub: download, cache, versões e autenticação](https://github.com/Kaggle/kagglehub).
- [Driver Python do Neo4j: recomendações para operações em lote](https://neo4j.com/docs/python-manual/current/performance/).
