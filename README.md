# Cypher Queries — Spotify no Neo4j

Projeto para importar automaticamente um dataset do Kaggle para o Neo4j e
explorar suas conexões com consultas Cypher.

Fonte: [Spotify Tracks Dataset, de Maharshi Pandya](https://www.kaggle.com/datasets/maharshipandya/-spotify-tracks-dataset).

## Estado atual

Repositório Git inicializado na branch `main`. O importador ainda está em fase
de planejamento: não há download, carga no banco ou queries implementadas.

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

## Proposta para o importador

Usar Python para coordenar quatro etapas:

1. **Baixar:** obter o dataset com `kagglehub`, biblioteca oficial do Kaggle,
   e manter os arquivos fora do Git. Identificador da origem:
   `maharshipandya/-spotify-tracks-dataset`.
2. **Inspecionar:** conferir o cabeçalho e produzir um relatório com total de
   linhas, IDs de faixa distintos, campos ausentes, duplicidades e valores
   conflitantes para o mesmo ID. Registrar versão da origem quando disponível
   e SHA-256 do CSV para identificar exatamente o arquivo utilizado.
3. **Preparar:** ler o CSV com o módulo `csv` do Python, converter números e
   booleanos, separar os artistas por `;` e validar campos obrigatórios.
   Preservar grafia e acentos dos nomes; remover apenas espaços externos.
4. **Importar:** usar o driver oficial `neo4j` para enviar lotes com parâmetros.
   Manter as queries em arquivos `.cypher`, criar restrições de unicidade e
   permitir reexecução sem duplicar entidades ou relacionamentos.

A separação permite inspecionar os dados sem precisar de uma conexão com o
Neo4j. O primeiro incremento deverá implementar download e inspeção; as regras
de carga serão fechadas a partir do relatório do CSV real.

## O que já observamos e o que falta confirmar

A [publicação do autor no Hugging Face](https://huggingface.co/datasets/maharshipandya/spotify-tracks-dataset)
exibe 114 mil linhas e colunas como `track_id`, `track_name`, `artists`,
`album_name`, `track_genre`, `popularity`, `duration_ms`, `explicit`, `energy`,
`danceability` e `tempo`. A amostra contém múltiplos artistas separados por `;`.
Essa publicação serve como referência preliminar; a importação usará o Kaggle.

O número de linhas não será tratado como número de músicas únicas. Precisamos
verificar repetições de `track_id`, possíveis associações a vários gêneros e
divergências entre registros antes de decidir como consolidá-los.

## Modelo inicial proposto

| Entidade | Identificação proposta | Informações |
| --- | --- | --- |
| Track | `track_id` | Nome, nome do álbum, popularidade, duração, conteúdo explícito e atributos de áudio |
| Artist | Nome com espaços externos removidos | Nome preservado da origem |
| Genre | Nome com espaços externos removidos | Classificação informada no dataset |

Relacionamentos propostos: Artist **PERFORMS** Track; Track **HAS_GENRE** Genre.

Esse modelo atende às quatro consultas: as colaborações são obtidas pelas
faixas compartilhadas, e os gêneros de um artista são obtidos pelas suas faixas.
As propriedades `popularity`, `energy` e `danceability` de Track devem ser
armazenadas como valores numéricos para os filtros e a ordenação da playlist.
Não é necessário armazenar um relacionamento direto de colaboração entre artistas.

O cabeçalho publicado não apresenta IDs de artistas ou álbuns. Usar o nome
como chave de artista é uma aproximação que pode juntar homônimos. Inicialmente,
`album_name` ficará como propriedade da faixa; criar uma entidade Album exige
definir uma identificação que trate álbuns de mesmo nome e coletâneas.

Ao consolidar faixas repetidas, preservar todas as associações distintas de
artistas e gêneros. A política para propriedades conflitantes será definida
após a inspeção, evitando sobrescrever valores sem critério.

## Critérios para a primeira carga

- Credenciais por configuração local, fora do versionamento e dos logs.
- Tamanho de lote configurável, com valor inicial proposto de 1.000 registros.
- Linhas inválidas reportadas com número da linha e motivo.
- Contagens separadas para linhas lidas, rejeitadas e importadas.
- Falhas de conexão ou transação devem encerrar a execução com erro explícito.
- Reexecução do mesmo arquivo deve manter as contagens de nós e relacionamentos.
- Validar a conversão de tipos, músicas com vários artistas e faixas repetidas
  em gêneros diferentes antes da carga completa.
- Validar os resultados das consultas com exemplos sintéticos: uma faixa com
  três artistas deve contar uma vez por artista; um artista com exatamente três
  gêneros deve ser incluído; a descoberta deve excluir a origem e parceiros
  diretos; a playlist deve respeitar os limites estritos e a ordem de dançabilidade.

## Organização prevista

- `src/spotify_importer/`: download, inspeção, preparação e envio ao banco.
- `queries/`: restrições, importação e consultas de análise em Cypher.
- `tests/`: pequenos exemplos sintéticos para validar as regras de importação.
- `data/`: arquivos locais do dataset, ignorados pelo Git.
- `reports/`: relatórios gerados, ignorados pelo Git.

Essas pastas serão criadas conforme a implementação. Ainda falta definir a
versão e o ambiente do Neo4j (local ou Aura) para validar compatibilidade.

## Referências técnicas

- [KaggleHub: download, cache, versões e autenticação](https://github.com/Kaggle/kagglehub).
- [Driver Python do Neo4j: recomendações para operações em lote](https://neo4j.com/docs/python-manual/current/performance/).
