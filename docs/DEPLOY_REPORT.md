# Relatório de implantação — 08/12/2026

- Aplicação: **http://192.168.3.51:8150**.
- Servidor: Ubuntu, usuário de administração `dpf`.
- Diretório: `/home/dpf/monitor_noticias`; projeto Compose `monitor_noticias`.
- Aplicação em Python 3.12.16, executada como UID/GID 10001; PostgreSQL 17.12
  exclusivo, sem publicar a porta 5432. Ambos os contêineres saudáveis.
- Web e agendador ativos após reinício do contêiner. Docker habilitado para
  iniciar com o host; serviços configurados com `restart: unless-stopped`.
- Login e permissões existentes preservados; credenciais do banco exclusivas.

## Migração conferida

As 12 tabelas tiveram contagem e SHA-256 do conteúdo normalizado idênticos entre
o backup SQLite definitivo e o PostgreSQL, antes de iniciar a aplicação.

| Tabela | Registros |
| --- | ---: |
| execucoes_monitoramento | 1.182 |
| fontes | 29 |
| municipios_monitorados | 42 |
| temas_monitorados | 5 |
| tipos_fonte | 3 |
| palavras_chave_monitoradas | 289 |
| urls_processadas | 60.683 |
| textos_extraidos | 59.429 |
| noticias | 552 |
| publicacoes_acontecimentos | 1 |
| vinculos_acontecimentos | 130 |
| ocorrencias_termos_noticias | 8.076 |

IDs, relacionamentos, datas, revisões e agrupamentos foram preservados. As
sequências dos IDs foram ajustadas. Campos de autor acima de 255 caracteres
foram preservados com o tipo `Text`. As seis exportações anteriores também
foram copiadas para `exports/` no servidor.

## Validação

- 61 testes aprovados no Ubuntu, incluindo integração real com PostgreSQL:
  dados, sequências, destino preenchido, rollback, login, revisão, filtros,
  exportações e execução manual com histórico.
- HTTP pela rede local: `/api/health` retornou 200 e banco `ok`.
- Verificação da aplicação implantada: autenticação, páginas, arquivos estáticos,
  dashboard, notícias, revisadas, histórico e estado do agendador.
- Alteração de agendamento pela API recarregou o processo com o novo valor;
  a configuração original foi restaurada e persistiu após reinício.
- Backup PostgreSQL restaurado em um banco temporário; contagens e hashes das
  12 tabelas conferidos novamente. Banco temporário removido após a validação.

## Backups e operação

- SQLite original preservado em `monitor_noticias.db` no computador local.
- Backup local definitivo: `backups/monitor_noticias_final_20261208_114438.db`.
- Snapshot de migração no servidor: `backups/final.db` e `backups/final.db.gz`.
- Dump PostgreSQL validado: `backups/postgres_20261208_114928.dump` no servidor.
- Relatório com hashes: `deploy/runtime/migration-report.json` no servidor.
- Novos backups: `sh scripts/backup_postgres.sh`, executado no diretório do projeto.

O monitoramento local foi parado sem execuções em andamento, e
`SCHEDULER_ENABLED=false` foi mantido no `.env` local. O atalho Windows foi
preservado como `MonitorNoticias-Supervisor.lnk.disabled` na pasta Inicializar.
Somente o servidor deve continuar coletando.

O servidor usa os horários `01:00,07:00,08:00,09:30,11:00,13:00,15:00,18:30,22:00`,
limites de 100 extrações/validações por rodada e fuso `America/Sao_Paulo`.
Backups recorrentes não foram agendados. Consulte o [guia operacional](DEPLOY_UBUNTU.md)
para atualização, restauração e reversão.
