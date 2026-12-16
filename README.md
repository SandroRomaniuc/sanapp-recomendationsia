# CineVetores — recomendador híbrido de filmes

Aplicação de demonstração que aprende com avaliações do MovieLens, cria vetores híbridos de filmes e encontra recomendações por similaridade no Qdrant. A interface e a API rodam localmente; não há login nem serviços de IA pagos. O Qdrant local exige uma chave configurada em `.env`.

## Índice

- [Visão geral](#visão-geral)
- [O que foi construído nesta versão](#o-que-foi-construído-nesta-versão)
- [Interface com clima de cinema](#interface-com-clima-de-cinema)
- [Integrações atuais](#integrações-atuais)
- [Como funciona a recomendação](#como-funciona-a-recomendação)
- [A IA por trás, passo a passo](#a-ia-por-trás-passo-a-passo)
- [Bancos e opções de armazenamento](#bancos-e-opções-de-armazenamento)
- [Requisitos](#requisitos)
- [Clonar e executar](#clonar-e-executar)
- [Parar e reiniciar](#parar-e-reiniciar)
- [Troubleshooting](#troubleshooting)
- [API HTTP](#api-http)
- [Treinar ou reconstruir o índice](#treinar-ou-reconstruir-o-índice)
- [Testes e verificações](#testes-e-verificações)
- [Configuração](#configuração)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Limitações conhecidas](#limitações-conhecidas)

## Visão geral

O CineVetores combina perfis anônimos do MovieLens com um perfil pessoal chamado **Sanapp**. Perfis MovieLens são somente para demonstração; em Sanapp, é possível pesquisar filmes, registrar notas de 1 a 5 e ver o perfil e as recomendações mudarem sem retreinar o catálogo inteiro.

```text
GroupLens / MovieLens
        │ CSV público baixado no primeiro treinamento
        ▼
scripts/train.py ── aprende fatores colaborativos e perfis de gêneros
        ├────────── grava vetores e metadados ──► Qdrant
        └────────── grava perfis MovieLens ───► data/movie-model.json
                                                     │
navegador ◄── HTML/CSS/JS ◄── server.py / API HTTP ──┤
        │                         │                  └── lê avaliações/perfil
        │                         ├── busca vetorial ◄── Qdrant
        │                         └── salva notas ─────► SQLite local
        └── pesquisa catálogo ───────► CSV MovieLens
```

## O que foi construído nesta versão

Partimos do exemplo de recomendação e o adaptamos para um catálogo de filmes. Nesta versão:

- o MovieLens fornece filmes, gêneros e avaliações públicas para treinar o modelo inicial;
- o Qdrant armazena um vetor por filme e faz a busca de filmes similares;
- os perfis de demonstração MovieLens continuam disponíveis para comparação;
- **Sanapp** é um perfil pessoal separado, que pode avaliar filmes pela interface;
- as avaliações de Sanapp ficam em SQLite, e as recomendações mudam após cada nova nota;
- o botão **Zerar Sanapp** apaga as avaliações e o perfil pessoal, sem apagar o catálogo vetorial;
- o painel de aprendizado apresenta as notas, a média pessoal, a distribuição de avaliações e os sinais por gênero;
- a interface mantém a seleção de perfil, recomendações, busca de filmes no formulário de avaliação e registro de notas;
- o visual tem clima de cinema, temas claro/escuro e um diagrama didático que destaca o reajuste do perfil Sanapp.

O foco didático é mostrar o ciclo **dados → treinamento inicial → vetores → busca → avaliação do usuário → atualização do perfil → novas recomendações**.

## Interface com clima de cinema

A interface é desktop-first e responsiva, com identidade visual inspirada em salas de cinema e alternância entre modo escuro e claro. A escolha de tema fica salva no navegador.

Com o perfil Sanapp selecionado, a tela usa duas colunas: o painel de aprendizado fica à esquerda e o destaque e as recomendações ficam à direita. Em telas menores, as colunas viram uma sequência vertical. O destaque apresenta uma recomendação do perfil selecionado. Os cartões não usam pôsteres: mostram título, gêneros, avaliação média e similaridade vetorial em um formato mais limpo. O formulário permite buscar um filme e registrar uma nota de 1 a 5. A API grava a avaliação, recalcula o vetor pessoal e retorna recomendações atualizadas. O botão **Zerar Sanapp** pede confirmação e remove somente o histórico e o perfil incremental desse usuário; os vetores dos filmes e os perfis MovieLens permanecem intactos.

O diagrama de aprendizado evidencia quatro etapas do fluxo: salvar a avaliação, atualizar o perfil, consultar filmes próximos no Qdrant e mostrar as recomendações atualizadas. A animação acompanha o resultado das chamadas reais da API, mas não transmite pesos ou gradientes do modelo. É uma representação didática: o recomendador usa fatoração de matriz e vetores híbridos, não uma rede neural literal.

O catálogo MovieLens não inclui pôsteres, sinopses, trailers ou duração; por isso, a interface não carrega imagens de filmes.

## Integrações atuais

| Integração | Uso | Como se conecta |
|---|---|---|
| [MovieLens latest-small / GroupLens](https://grouplens.org/datasets/movielens/) | Fonte pública de filmes, gêneros e avaliações | O treinamento baixa o ZIP oficial por HTTPS e lê `movies.csv` e `ratings.csv`. Os arquivos ficam em `data/ml-latest-small/`. |
| Qdrant | Armazenamento e busca de vetores | Executa em Docker local, exige `QDRANT_API_KEY` e mantém CORS desabilitado. O Python chama a API REST autenticada usando a biblioteca padrão; a coleção se chama `movielens_movies`. |
| SQLite (`data/sanapp-ratings.sqlite3`) | Avaliações e perfil incremental do Sanapp | A biblioteca padrão `sqlite3` salva cada avaliação e o vetor/perfil atualizado em uma transação local; o arquivo é criado no primeiro acesso aos perfis. |
| `data/movie-model.json` | Perfis base dos usuários MovieLens | Arquivo JSON gerado pelo treinamento; o perfil pessoal Sanapp fica no SQLite. |
| API HTTP do CineVetores | Entrega a interface, perfis e recomendações | `server.py` usa o servidor HTTP da biblioteca padrão do Python; por padrão fica em `127.0.0.1:3000`. |
| Interface web | Seleção de perfil, recomendações, busca no formulário de avaliação, envio de notas e visualização do aprendizado | HTML, CSS e JavaScript sem framework. O navegador chama somente a API local; não acessa os bancos diretamente. |
| Docker Compose | Inicialização e persistência do Qdrant | `compose.yaml` inicia a imagem `qdrant/qdrant:v1.16.3` e mantém os dados em um volume Docker. |

O projeto não depende de TensorFlow, API de LLM, serviço de embeddings externo, conta de nuvem ou pacote Python de terceiros. O treinamento e o servidor usam a biblioteca padrão do Python.

## Como funciona a recomendação

O CineVetores usa duas ideias complementares:

- **Filtragem colaborativa:** encontra padrões nas avaliações de vários usuários. Usuários com padrões parecidos ajudam a identificar filmes que podem interessar a alguém.
- **Sinal de conteúdo:** usa os gêneros associados aos filmes para representar interesses como Drama, Comédia ou Ficção científica.

O sistema combina esses sinais em vetores. A IA não é o Qdrant: o treinamento aprende os fatores; o Qdrant guarda os vetores e localiza os mais próximos com eficiência.

### 1. Treinamento colaborativo do catálogo

`scripts/train.py` lê as avaliações do MovieLens e aprende vetores latentes de usuários e filmes por fatoração de matriz com descida de gradiente estocástico (SGD). O treinamento usa 32 dimensões latentes, 10 épocas, inicialização determinística e os valores de avaliação como sinal. O conjunto processado nesta versão contém 100.836 avaliações, 9.742 filmes e 610 usuários MovieLens.

Para cada par usuário-filme com uma nota conhecida, o modelo estima uma nota:

```text
nota_estimada = média_global
              + ajuste_do_usuário
              + ajuste_do_filme
              + produto_escalar(vetor_do_usuário, vetor_do_filme)
```

O produto escalar mede a compatibilidade aprendida entre os fatores do usuário e do filme. O SGD compara a estimativa com a nota real, calcula o erro e ajusta os fatores para reduzir erros futuros. A regularização evita que os valores dos fatores cresçam excessivamente.

Esse treinamento inicial é feito com o conjunto completo do MovieLens. Ele prepara os fatores colaborativos usados pelos perfis de demonstração e pelo catálogo; não acontece novamente a cada clique ou avaliação.

### 2. Sinal de conteúdo

Cada filme também é representado por seus gêneros. Por exemplo:

```text
Filme A: [Drama=1, Comédia=0, Ficção científica=0]
Filme B: [Drama=0, Comédia=1, Ficção científica=1]
```

No perfil base do MovieLens, avaliações iguais ou superiores a 4 contribuem para as preferências de gênero. Assim, avaliações de filmes de Drama fortalecem esse sinal para usuários que os avaliaram bem.

### 3. Combinação dos vetores

Os componentes colaborativo e de gêneros são normalizados separadamente e concatenados em um vetor híbrido. O peso padrão é `alpha = 0.7`: 70% para o sinal colaborativo e 30% para gêneros. Em forma simplificada:

```text
vetor_híbrido =
    concatenar(
        normalizar(vetor_colaborativo) × √0,7,
        normalizar(vetor_de_gêneros) × √0,3
    )
```

Essa escala faz com que a distância cosseno entre vetores considere a proporção definida para os dois sinais. No conjunto atual, os vetores têm 51 dimensões: 32 fatores colaborativos e uma posição para cada um dos 19 gêneros.

### 4. Indexação e busca

O treinamento recria a coleção `movielens_movies` e grava cada filme com:

- vetor híbrido;
- identificador e título;
- gêneros;
- média e quantidade de avaliações.

Na consulta, a API envia o vetor híbrido do usuário ao Qdrant e solicita os vizinhos mais próximos por distância cosseno. Um filtro exclui os filmes que o perfil já avaliou. A quantidade de resultados pode variar de 1 a 30; o padrão é 12.

O `score` retornado pelo Qdrant é uma **similaridade vetorial**, não uma probabilidade de gostar do filme nem uma previsão de nota em estrelas. A média e a quantidade de avaliações do filme são informações exibidas como contexto; não são a pontuação usada para ordenar os vizinhos.

### 5. Aprendizado incremental do Sanapp

O perfil **Sanapp** começa sem avaliações. Quando uma nota de 1 a 5 é registrada na interface:

1. A API grava ou atualiza a nota no SQLite local. Uma nova nota para o mesmo filme substitui a anterior.
2. A API busca no Qdrant os vetores dos filmes avaliados por Sanapp.
3. Recalcula o vetor pessoal: cada nota recebe peso `nota - 3`; notas 4 e 5 aproximam o perfil dos filmes/gêneros apreciados, notas 1 e 2 afastam o perfil desses sinais e a nota 3 não altera o sinal de gênero.
4. Salva a avaliação e o perfil atualizado juntos no SQLite.
5. Consulta o Qdrant novamente, exclui os filmes já avaliados e devolve as novas recomendações.

O painel **“Ensine a IA do Sanapp”** mostra o fluxo da avaliação até as recomendações atualizadas, além da contagem e da média pessoal, da distribuição visual das notas e das preferências positivas/negativas por gênero. O diagrama destaca as etapas reais da aplicação, mas não representa gradientes ou pesos internos do modelo em tempo real.

> **Não é retreinamento completo.** Os fatores colaborativos e vetores do catálogo são calculados pelo treinamento base do MovieLens. Ao avaliar um filme, somente o vetor e o perfil do usuário Sanapp são atualizados; não se recalculam os fatores globais nem se reindexam todos os filmes. Isso permite atualização imediata sem esperar pelo treinamento completo.

## A IA por trás, passo a passo

Esta demonstração usa **aprendizado de máquina clássico para recomendação**, não um chatbot ou um modelo de linguagem:

1. **Aprender com exemplos:** o treinamento processa avaliações do MovieLens e aprende vetores latentes para usuários e filmes.
2. **Descrever o conteúdo:** cada filme também tem um vetor de gêneros.
3. **Combinar sinais:** os fatores colaborativos e os gêneros formam um vetor híbrido.
4. **Guardar e consultar:** o Qdrant mantém esses vetores e busca os filmes com maior similaridade ao perfil consultado.
5. **Personalizar Sanapp:** uma avaliação nova atualiza o vetor pessoal a partir dos vetores dos filmes avaliados e de suas notas.
6. **Exibir o resultado:** a API retorna filmes vizinhos que Sanapp ainda não avaliou, e a interface atualiza gráficos e cartões.

### Exemplo didático

Imagine que Sanapp avalie:

| Filme | Gêneros | Nota | Efeito simplificado |
|---|---|---:|---|
| Filme de aventura e comédia | Aventura, Comédia | 5 | Sinal positivo para o vetor do filme e para esses gêneros. |
| Filme de drama | Drama | 1 | Sinal negativo para o vetor do filme e para Drama. |
| Filme de ficção científica | Ficção científica | 3 | Neutro para o sinal de gênero. |

O perfil combina esses sinais. O Qdrant compara o vetor resultante com os vetores do catálogo e retorna filmes próximos, retirando os três títulos avaliados. O painel mostra a distribuição das notas e os sinais médios por gênero para tornar essa adaptação observável.

> **Simplificação importante:** o perfil incremental de Sanapp é calculado a partir dos vetores de filmes já treinados; não é uma nova execução do SGD. É uma maneira simples e rápida de demonstrar personalização online. Em um recomendador de produção, seria importante validar o algoritmo com dados separados, métricas de ranking, testes A/B e tratamento de novos usuários/filmes.

## Bancos e opções de armazenamento

### Configurado e usado agora

| Componente | Banco/tecnologia | Persistência local |
|---|---|---|
| Busca de similaridade | **Qdrant** | Volume Docker `qdrant_storage` |
| Avaliações e perfil pessoal | **SQLite** (`data/sanapp-ratings.sqlite3`) | Banco local criado automaticamente no primeiro acesso ao perfil Sanapp |
| Perfis base MovieLens | **JSON** (`data/movie-model.json`) | Arquivo local, gerado pelo treinamento |
| Dados de origem | **CSV MovieLens** | Arquivos locais em `data/ml-latest-small/` |

Qdrant é o único banco vetorial conectado nesta versão. SQLite guarda as avaliações inseridas no app e o vetor pessoal do Sanapp; não substitui Qdrant na busca de similaridade. CSV e JSON são dados/artefatos locais, não bancos vetoriais.

### Como os bancos e arquivos se relacionam

Cada armazenamento tem uma responsabilidade diferente. O `movieId` do MovieLens funciona como identificador de ligação entre o catálogo, os vetores no Qdrant e as avaliações no SQLite:

```text
MovieLens CSV ── treinamento ──► Qdrant
     │                         vetores + payload dos filmes
     └────────────────────────► data/movie-model.json
                                fatores e perfis MovieLens

Avaliação no navegador ──► API server.py
                              │
                              ├── lê no Qdrant os vetores dos filmes avaliados
                              ├── lê as notas existentes no SQLite
                              ├── recalcula o perfil híbrido Sanapp
                              └── salva nota + perfil em uma transação SQLite

Perfil Sanapp ── busca por similaridade ──► Qdrant
     └── seus movieIds avaliados são excluídos dos resultados
```

No SQLite, `user_ratings` guarda as notas individuais, com chave composta por `user_id` e `movie_id`; `user_profiles` guarda o perfil derivado em JSON, identificado por `user_id`. O vetor híbrido dos filmes e seus metadados ficam no Qdrant. O arquivo JSON treinado contém os perfis de demonstração MovieLens, enquanto o CSV local fornece os títulos e gêneros usados pela interface e pela API. Esses dados não são cópias completas uns dos outros: o servidor relaciona as partes usando os IDs do catálogo.

Ao zerar o Sanapp, a aplicação apaga apenas as linhas `user_ratings` e `user_profiles` com `user_id = sanapp`. Isso reinicia as recomendações pessoais, mas preserva os vetores e metadados dos filmes no Qdrant, o modelo MovieLens em JSON e os dados de outros usuários.

### Alternativas possíveis, ainda não integradas

As opções abaixo exigiriam alterar o código, a configuração e os testes. Não basta trocar o endereço do servidor:

| Opção | Quando pode fazer sentido | Trabalho necessário |
|---|---|---|
| PostgreSQL + `pgvector` | Quando avaliações, usuários, catálogo e vetores devem ficar no mesmo banco relacional | Adicionar PostgreSQL e extensão, driver Python, tabelas/índices vetoriais e substituir operações REST de coleção, upsert e busca por SQL. |
| Chroma | Protótipos locais menores ou fluxos de busca semântica | Adicionar cliente/servidor, definir coleção e metadados e migrar indexação e busca. |
| Weaviate | Busca vetorial com recursos de esquema e filtros | Adicionar instância, cliente e configuração de classes/coleções; reimplementar consulta, filtros e indexação. |
| Milvus | Coleções vetoriais maiores ou implantação dedicada | Provisionar Milvus, configurar o SDK, coleção/índice e adaptar as operações vetoriais. |
| Pinecone | Banco vetorial gerenciado, quando serviço externo for aceitável | Criar conta/projeto, configurar chave e região, considerar rede/custos e trocar o cliente e a camada de busca. Não é usado pelo projeto atual. |

Para experimentar com custo baixo e manter tudo local, comece com Qdrant via Docker. Se a aplicação precisar de dados transacionais, múltiplos usuários reais ou implantação compartilhada, avalie PostgreSQL + `pgvector`; se a prioridade for um serviço vetorial gerenciado, avalie fornecedores como Pinecone após analisar custos, privacidade e dependência externa.

## Requisitos

- Python 3.10 ou superior;
- Node.js e npm (usados para os scripts `npm run ...`);
- Docker com Docker Compose;
- acesso à internet na primeira execução do treinamento, para baixar o MovieLens;
- porta `3000` disponível para a aplicação e `6333` para o Qdrant.

Não é necessário instalar dependências Python ou JavaScript para executar o app. `npm ci` valida/restaura o lockfile; o servidor em si é Python.

## Clonar e executar

Clone o repositório do projeto e entre na pasta:

```sh
git clone https://github.com/SandroRomaniuc/sanapp-recomendationsia.git
cd sanapp-recomendationsia
```

Na primeira execução, siga os passos abaixo para configurar o Qdrant, treinar o modelo e iniciar a aplicação. São necessários Python 3.10+, Node.js/npm, Docker Compose e acesso à internet para baixar os dados MovieLens quando ainda não estiverem disponíveis localmente.

### Opção 1: Usar variável de ambiente (Recomendado — mais seguro)

1. Gere uma chave aleatória:

   ```sh
   openssl rand -hex 32
   ```

   Copie o valor gerado.

2. Exporte como variável de ambiente (substitua `SUA_CHAVE_AQUI`):

   ```sh
   export QDRANT_API_KEY="SUA_CHAVE_AQUI"
   ```

3. Inicie o Qdrant:

   ```sh
   docker compose up -d qdrant
   docker compose ps
   ```

4. Treine o modelo (primeira vez apenas):

   ```sh
   npm run train
   ```

   Aguarde a mensagem `Treinamento concluído`. Este passo baixa o MovieLens (~50 MB) e cria os índices no Qdrant. Requer internet.

5. Inicie a aplicação:

   ```sh
   npm start
   ```

6. Abra <http://localhost:3000> no navegador. Em outro terminal, confira se a API está pronta:

   ```sh
   curl -i http://localhost:3000/api/health
   ```

   A resposta esperada é HTTP 200 com `status: ok`, `qdrant: available` e `trained: true`.

### Opção 2: Usar arquivo `.env` local

1. Crie o arquivo local de configuração, sem sobrescrever um existente:

   ```sh
   if [ ! -f .env ]; then cp .env.example .env; fi
   ```

2. Gere uma chave aleatória e configure no arquivo:

   ```sh
   openssl rand -hex 32
   # Copie o valor gerado acima e edite .env (nano .env, vim .env, etc)
   # Substitua QDRANT_API_KEY=replace-with-a-random-secret pelo valor gerado
   ```

   O `.env` é ignorado pelo Git; mantenha `.env.example` apenas com o valor de exemplo.

3. Carregue a configuração, inicie o Qdrant, treine e inicie:

   ```sh
   set -a
   . ./.env
   set +a
   docker compose up -d qdrant
   npm run train
   npm start
   ```

### Para execuções posteriores

Se os dados e índices já existem, não é necessário treinar de novo:

**Com variável de ambiente:**
```sh
export QDRANT_API_KEY="SUA_CHAVE"
docker compose up -d qdrant
npm start
```

**Com `.env`:**
```sh
set -a
. ./.env
set +a
docker compose up -d qdrant
npm start
```

## Parar e reiniciar

Para parar a aplicação, use `Ctrl+C` no terminal em que `npm start` está rodando.

Para parar o Qdrant:

```sh
docker compose stop qdrant
```

Para parar e remover o container/rede (dados persistem no volume Docker):

```sh
docker compose down
```

> **Atenção:** `npm run train` recria a coleção `movielens_movies` antes de indexá-la. Outros dados ou coleções do Qdrant não são apagados. O volume Docker permanece ao usar `docker compose down`; não remova o volume se quiser manter o índice entre reinicializações.

O comando `npm run train` é necessário na primeira configuração, após apagar o índice ou quando se quiser reconstruir o modelo/catalogo. Ele não apaga as notas do Sanapp no SQLite.

### Registrar uma avaliação de Sanapp

Na interface:

1. Selecione **Sanapp** no seletor de perfil.
2. Pesquise um filme pelo título e escolha um resultado.
3. Escolha uma nota de 1 a 5 e selecione **Avaliar e atualizar**.
4. Acompanhe as etapas de atualização, os gêneros aprendidos e as recomendações renovadas.

As avaliações e o perfil continuam disponíveis após reiniciar a aplicação. O catálogo e o Qdrant precisam ter sido treinados/indexados primeiro.

## API HTTP

### `GET /api/health`

Verifica se o Qdrant responde e se o modelo local está disponível.

```sh
curl http://localhost:3000/api/health
```

Exemplo de resposta:

```json
{
  "status": "ok",
  "qdrant": "available",
  "trained": true,
  "movieCount": 9742,
  "userCount": 610
}
```

Se o modelo ou o Qdrant não estiver disponível, retorna HTTP 503 com uma mensagem de erro.

### `GET /api/users`

Lista Sanapp e os perfis MovieLens disponíveis, com a quantidade de avaliações:

```sh
curl http://localhost:3000/api/users
```

### `GET /api/movies?q=<texto>`

Pesquisa títulos no CSV local MovieLens. O termo deve conter ao menos duas letras; no máximo 20 resultados são retornados:

```sh
curl 'http://localhost:3000/api/movies?q=toy'
```

### `POST /api/ratings`

Registra ou substitui uma nota do usuário Sanapp. O corpo deve conter o identificador do filme MovieLens e uma nota inteira de 1 a 5:

```sh
curl -X POST http://localhost:3000/api/ratings \
  -H 'Content-Type: application/json' \
  -d '{"movieId":1,"rating":5}'
```

Quando a nota é aceita, o endpoint persiste a avaliação e atualiza o perfil vetorial do Sanapp antes de responder. Se Qdrant estiver indisponível, a atualização não é confirmada no SQLite.

### `DELETE /api/ratings`

Apaga o histórico e o perfil incremental do Sanapp no SQLite. O endpoint não recebe `userId`: ele só pode zerar o usuário Sanapp e não remove o catálogo nem os vetores no Qdrant.

```sh
curl -X DELETE http://localhost:3000/api/ratings
```

A resposta informa `deletedRatings` e retorna o resumo de um perfil vazio. A interface chama esse endpoint somente depois de uma confirmação explícita.

### `GET /api/recommendations`

Parâmetros:

| Parâmetro | Obrigatório | Padrão | Regra |
|---|---:|---:|---|
| `userId` | Sim | — | `sanapp` para o perfil pessoal ou o identificador inteiro de um usuário MovieLens. |
| `limit` | Não | `12` | Número de recomendações, limitado ao intervalo de 1 a 30. |

Exemplo:

```sh
curl 'http://localhost:3000/api/recommendations?userId=1&limit=5'
curl 'http://localhost:3000/api/recommendations?userId=sanapp&limit=5'
```

Retorna `userId`, o resumo `profile` e uma lista `items`, com título, gêneros, média de avaliações, quantidade de avaliações e score de similaridade. Filmes avaliados pelo perfil são excluídos. Sanapp sem avaliações retorna uma lista vazia e pode começar pela tela de avaliação.

Respostas de erro comuns:

- HTTP 400: parâmetro ausente ou inválido;
- HTTP 404: usuário não encontrado;
- HTTP 503: modelo ausente/corrompido ou Qdrant indisponível.

## Troubleshooting

### A API não inicia ou mostra erro de conexão com Qdrant

**Problema:** `Connection refused` ou `qdrant: unavailable`

**Solução:**
1. Verifique se Qdrant está rodando:
   ```sh
   docker compose ps
   ```
   Se não estiver, inicie:
   ```sh
   docker compose up -d qdrant
   ```

2. Verifique a chave `QDRANT_API_KEY`:
   ```sh
   echo $QDRANT_API_KEY
   ```
   Se vazio, exporte novamente:
   ```sh
   export QDRANT_API_KEY="sua-chave-gerada"
   ```

3. Verifique se o container está saudável:
   ```sh
   docker compose logs qdrant
   ```

### `npm run train` falha ao baixar MovieLens

**Problema:** erro de conexão ao baixar `ml-latest-small.zip`

**Solução:**
1. Verifique a internet:
   ```sh
   curl -I https://files.grouplens.org/datasets/movielens/ml-latest-small.zip
   ```

2. Se falhar, tente baixar manualmente:
   ```sh
   wget https://files.grouplens.org/datasets/movielens/ml-latest-small.zip -O data/ml-latest-small.zip
   unzip data/ml-latest-small.zip -d data/
   npm run train
   ```

### Porta 3000 ou 6333 já está em uso

**Problema:** `Address already in use`

**Solução:**
1. Encontre o processo usando a porta:
   ```sh
   lsof -i :3000
   lsof -i :6333
   ```

2. Encerre ou redirecione para outra porta:
   ```sh
   export PORT=3001
   npm start
   ```

3. Ou use Docker Compose para redirecionar:
   ```sh
   docker compose down
   sed -i 's/6333/6334/' compose.yaml
   docker compose up -d qdrant
   ```

### Recomendações vazias ou incorretas

**Problema:** A API retorna `items: []` mesmo com filmes avaliados

**Solução:**
1. Verifique se o treinamento foi concluído:
   ```sh
   curl http://localhost:3000/api/health
   ```
   Confirme `trained: true`.

2. Limpe e retreine:
   ```sh
   docker compose down
   rm -rf data/movie-model.json
   docker compose up -d qdrant
   npm run train
   npm start
   ```

---

## Treinar ou reconstruir o índice

Com o Qdrant ativo:

```sh
npm run train
```

O comando usa os CSVs locais se já existirem; caso contrário, baixa o conjunto oficial. Ele recalcula os fatores MovieLens, substitui a coleção do projeto, indexa todos os filmes e grava os perfis base dos usuários. As avaliações e o perfil pessoal Sanapp no SQLite não são apagados. A primeira execução precisa de internet; execuções posteriores podem usar o dataset local.

## Testes e verificações

```sh
npm run build
npm test
```

- `npm run build`: verifica sintaxe/compilação dos módulos Python e JavaScript;
- `npm test`: executa testes Python para combinação de vetores, treinamento determinístico, preferências por gênero, persistência das avaliações e limpeza isolada do perfil Sanapp pela API.

Verificação manual do serviço:

```sh
curl http://localhost:3000/api/health
curl 'http://localhost:3000/api/recommendations?userId=1'
curl 'http://localhost:3000/api/recommendations?userId=sanapp'
```

## Configuração

As configurações podem ser definidas como variáveis de ambiente antes de iniciar os comandos:

| Variável | Padrão | Finalidade |
|---|---|---|
| `QDRANT_URL` | `http://127.0.0.1:6333` | URL da API REST do Qdrant, usada pelo treinamento e pela API. |
| `QDRANT_API_KEY` | Obrigatória | Chave compartilhada entre o Qdrant e os processos de treinamento e servidor; mantenha-a em `.env`, não no código. |
| `HOST` | `127.0.0.1` | Endereço de escuta do servidor web. |
| `PORT` | `3000` | Porta do servidor web. |

Exemplo Linux/macOS:

```sh
. ./.env
QDRANT_URL=http://127.0.0.1:6333 PORT=3000 npm start
```

O mapeamento padrão do Docker Compose publica o Qdrant somente em `127.0.0.1:6333`. Para uma implantação em outra máquina ou container, ajuste a URL e o endereço de rede de acordo com o ambiente; não exponha o Qdrant publicamente sem autenticação e controles de rede.

## Estrutura do projeto

```text
sanapp-recomendationsia/
├── app.js                  # Interface: perfis e cartões de recomendação
├── compose.yaml            # Serviço local Qdrant e volume persistente
├── data/
│   ├── ml-latest-small/    # CSVs baixados (gerados localmente)
│   ├── movie-model.json    # Perfis base treinados (gerado localmente)
│   └── sanapp-ratings.sqlite3 # Avaliações e perfil pessoal (gerado localmente)
├── index.html              # Página da aplicação
├── scripts/
│   ├── ratings.py          # Persistência SQLite e cálculo incremental do perfil
│   └── train.py            # Download, fatoração, criação e indexação de vetores
├── server.py               # Servidor estático e API HTTP
├── style.css               # Estilos responsivos
└── tests/
    └── test_training.py    # Testes unitários do treinamento
```

Dataset, modelo, caches Python, dependências locais e dados persistidos do Qdrant são locais e não devem ser versionados.

## Limitações conhecidas

- MovieLens é um conjunto de demonstração; seus identificadores de usuário são anônimos e não representam contas da aplicação.
- O treinamento batch recalcula os fatores colaborativos globais. As avaliações do Sanapp atualizam seu vetor pessoal incrementalmente, mas não retreinam o catálogo global.
- As avaliações do Sanapp são locais a esta instalação e não são sincronizadas entre dispositivos. SQLite não é configurado para acesso remoto ou múltiplos servidores.
- A atualização de Sanapp recalcula o vetor pessoal com os vetores dos filmes avaliados; não faz SGD global nem modifica os fatores colaborativos já treinados.
- O sinal de conteúdo atual usa somente gêneros. Sinopses, imagens e embeddings de texto não são carregados.
- Fatores colaborativos exigem avaliações existentes; usuários ou filmes novos (cold start) não têm tratamento dedicado.
- O servidor é para desenvolvimento local, não uma implantação de produção: não inclui autenticação, TLS, limitação de requisições ou observabilidade avançada.
