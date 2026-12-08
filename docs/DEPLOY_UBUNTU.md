# Implantação no Ubuntu

Endereço: **http://192.168.3.51:8150**. Projeto Compose: `monitor_noticias`.
Diretório no servidor: `/home/dpf/monitor_noticias`.

## Estrutura e configuração

O serviço `app` executa o supervisor Python, que gerencia a web e o agendador.
O serviço `db` é um PostgreSQL exclusivo, sem porta publicada, com volume
`monitor_noticias_postgres_data` e rede interna própria. A aplicação possui uma
segunda rede para consultar fontes externas. Outros projetos não são alterados.

- `deploy/runtime/.env`: configuração e autenticação da aplicação; inclui
  `DATABASE_URL=postgresql+psycopg://USUARIO:SENHA@db:5432/monitor_noticias`,
  `WEB_HOST=0.0.0.0` e `WEB_PORT=8150`.
- `deploy/postgres.env`: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`.
- `logs/` e `exports/`: arquivos persistentes, pertencentes ao UID/GID 10001.
- `backups/`: cópias SQLite, relatórios de migração e dumps PostgreSQL.

Os segredos ficam fora da imagem e do Git. `MONITOR_ENV_FILE` aponta para
`/app/runtime/.env`. O diretório inteiro é montado para permitir a substituição
atômica do arquivo pela interface. Não usar `env_file` para injetar configurações
do agendador na aplicação: processos novos devem reler o arquivo atualizado.
O login existente é preservado. A senha SSH não é a senha da aplicação.
No HTTP local, `AUTH_COOKIE_SECURE=false`; o fuso é `America/Sao_Paulo`.

## Operação e atualização

```bash
cd /home/dpf/monitor_noticias
docker compose ps
docker compose logs --tail=100 app db
curl --fail http://192.168.3.51:8150/api/health
sh scripts/backup_postgres.sh
docker compose build app
docker compose up -d app
```

Atualizar somente arquivos de código, preservando `deploy/`, `logs/`, `exports/`
e `backups/`. Evitar alterações de esquema incompatíveis sem migração explícita:
`create_all` não altera colunas de tabelas PostgreSQL existentes. Não executar
`docker compose down -v`, pois remove o volume do banco.

O Docker reinicia contêineres após reinício do host; o supervisor recupera web e
agendador. Os logs de stdout/stderr dos filhos ficam em `logs/`. O healthcheck
Docker informa indisponibilidade; o supervisor também monitora `/api/health`.

## Migração SQLite → PostgreSQL

Primeiro testar uma cópia consistente; na virada, parar todas as gravações locais
e desabilitar o atalho de inicialização automática. Criar o backup usando
`sqlite3.Connection.backup`, incluindo assim os dados ainda presentes no WAL.
Manter o SQLite original e o backup definitivo.

Com destino vazio, banco saudável e snapshot em `backups/final.db`:

```bash
docker compose up -d db
docker compose run --rm --no-deps \
  -v "$PWD/backups/final.db:/migration/source.db:ro" \
  app python -m scripts.migrate_sqlite_postgres \
  --source /migration/source.db --report /app/runtime/migration-report.json
docker compose up -d app
```

O migrador valida integridade, relacionamentos, colunas e tipos; preserva IDs e
compara SHA-256 e contagem de cada tabela antes do commit. Corrige sequências e
recusa destino populado. Qualquer falha na cópia desfaz a transação inteira.
Campos `autor` usam `Text` para preservar valores antigos acima de 255 caracteres.
Não iniciar a web ou o agendador antes da comparação: a inicialização pode
complementar cadastros e campos existentes.

## Backup, restauração e reversão

```bash
sh scripts/backup_postgres.sh
docker compose exec -T db sh -c \
  'pg_restore --list -' < backups/ARQUIVO.dump
```

Para restaurar, parar `app`, fazer backup do estado atual e restaurar primeiro
em um banco vazio separado no serviço `db`, usando `pg_restore --exit-on-error
--no-owner -U monitor_noticias -d BANCO_NOVO`. Validar o conteúdo antes de apontar
`DATABASE_URL` para ele e iniciar `app`. Não restaurar sobre bancos de outros
projetos. Copiar os backups e os arquivos de configuração para armazenamento
externo protegido; o script não agenda cópias automaticamente.

Antes de novas gravações no servidor, a reversão consiste em parar `app` e
retomar o supervisor Windows com o SQLite preservado. Após novas gravações,
reconciliar os dados antes de reativar o ambiente local. Não operar dois
agendadores ao mesmo tempo. Para voltar ao início automático no Windows,
restaurar o atalho desabilitado na virada.

## Testes com PostgreSQL

`tests/test_postgres_migration.py` usa `TEST_POSTGRES_URL` e cria schemas
temporários exclusivos; testa preservação dos dados, sequências, recusa de
destino preenchido, rollback e API com login e exportações. Sem essa variável,
os testes de integração PostgreSQL são ignorados. Nunca apontar testes comuns
para o banco principal.
