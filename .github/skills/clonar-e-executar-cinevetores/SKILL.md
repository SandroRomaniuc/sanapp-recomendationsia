---
name: clonar-e-executar-cinevetores
description: Use quando o usuario pedir para clonar, configurar, iniciar ou validar o CineVetores neste computador.
argument-hint: "[destino-opcional]"
user-invocable: true
allowed-tools: [Read, Bash, Glob, AskUserQuestion]
metadata:
  author: SandroRomaniuc
  version: "2026.12.16"
---

# clonar-e-executar-cinevetores

Ajuda o usuário a obter uma cópia do CineVetores e executar a aplicação localmente, sem sobrescrever dados existentes nem expor segredos.

## Requisitos

- Git;
- Python 3.10 ou superior;
- Node.js e npm;
- Docker com Docker Compose;
- OpenSSL para gerar a chave local do Qdrant;
- acesso à internet na primeira preparação dos dados MovieLens.

Não instale ferramentas ou dependências sem pedido explícito. Se faltar um requisito, informe qual é e dê instruções compatíveis com o sistema operacional.

## Procedimento

1. Se o usuário pediu apenas instruções, forneça os comandos; não clone nem inicie serviços por conta própria.
2. Se ele pediu para clonar, confirme ou identifique o diretório de destino. Se o diretório já existir, não sobrescreva: inspecione-o e pergunte como prosseguir.
3. Clone o repositório do projeto:

   ```sh
   git clone https://github.com/SandroRomaniuc/sanapp-recomendationsia.git
   cd sanapp-recomendationsia
   ```

4. Verifique os requisitos e siga o README do projeto. Na primeira configuração, crie `.env` somente se ainda não existir:

   ```sh
if [ ! -e .env ]; then
  cp .env.example .env
  openssl rand -hex 32
else
  printf '%s\n' '.env já existe; preservando o arquivo.'
fi
   ```

   Oriente o usuário a colocar o valor gerado em `QDRANT_API_KEY` no `.env`, substituindo o valor de exemplo. Nunca exiba, leia em voz alta, registre em logs ou envie o conteúdo de `.env`.

5. Em um terminal POSIX, carregue as variáveis locais e inicie o Qdrant:

   ```sh
   set -a
   . ./.env
   set +a
   docker compose up -d qdrant
   ```

6. Só execute o treinamento quando esta for uma instalação nova ou o usuário pedir para reconstruir o índice. `npm run train` recria a coleção `movielens_movies`; não o execute sobre dados existentes sem confirmar com o usuário.

   ```sh
   npm run train
   ```

7. Inicie o servidor na raiz do projeto e mantenha o processo ativo enquanto o usuário testa:

   ```sh
   npm start
   ```

   Informe que a interface fica em <http://localhost:3000>. Em outro terminal, valide:

   ```sh
   curl -i http://localhost:3000/api/health
   ```

   A resposta esperada é HTTP 200 com `status: ok`, `qdrant: available` e `trained: true`. Se a verificação falhar, reporte o erro real e confira Qdrant, `.env`, treinamento e disponibilidade das portas 3000 e 6333.

## Cuidados

- Use `.env.example` como modelo; nunca substitua um `.env` existente.
- Não leia nem revele segredos do `.env`.
- Não apague volumes Docker nem dados SQLite para tentar corrigir a inicialização.
- Não treine novamente se o índice já existe, a menos que o usuário autorize a reconstrução.
- Preserve o servidor ativo quando o usuário disser que quer testar; pare-o somente quando ele pedir.
