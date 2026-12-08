# Monitor Notícias

Aplicação local para coletar notícias de fontes cadastradas, extrair o conteúdo,
validar relevância, eliminar duplicidades, revisar resultados e exportar os dados.
A interface administrativa é uma aplicação web responsiva em HTML5, CSS3 e
JavaScript puro, servida por uma API FastAPI.

Para implantação no Ubuntu com Docker, PostgreSQL exclusivo e migração dos dados
existentes, consulte o [guia de deploy](docs/DEPLOY_UBUNTU.md).

O navegador não contém regras de negócio. Coleta, extração, normalização,
validação, deduplicação, persistência, agendamento, consulta e exportação continuam
sob responsabilidade dos módulos Python existentes.

## Fluxo preservado

1. As fontes ativas fornecem URLs por página, RSS ou sitemap.
2. O coletor registra URLs novas e ignora as já conhecidas.
3. O extrator baixa e transforma cada página em texto estruturado.
4. Os validadores aplicam os municípios, temas e palavras-chave cadastrados.
5. O serviço de deduplicação evita notícias repetidas.
6. Notícias relevantes ficam disponíveis para revisão, consulta e exportação.
7. Execuções manuais e agendadas são registradas no histórico e nos logs.

A correspondência entre a interface anterior e a aplicação web está registrada na
[matriz de equivalência funcional](docs/MATRIZ_EQUIVALENCIA.md).

## Arquitetura

```text
Navegador (HTML/CSS/JavaScript)
             |
             v
FastAPI: validação HTTP, autenticação, arquivos e respostas
             |
             v
Serviços Python existentes
   |         |          |          |
coletores  validadores  SQLite/PostgreSQL  exportadores/agendador
```

Componentes principais:

- `web_server.py`: ponto de entrada local do servidor Uvicorn.
- `web/`: aplicação FastAPI, rotas, schemas e dependências HTTP.
- `templates/`: documentos HTML servidos pela aplicação.
- `static/`: CSS, JavaScript e recursos visuais, sem etapa de compilação.
- `services/`: regras e orquestração do domínio.
- `database/`: modelos, sessões e repositórios SQLAlchemy, com SQLite ou PostgreSQL.
- `crawler/`: descoberta, download e extração das páginas.
- `validators/`: normalização e critérios de relevância.
- `config/`: fontes iniciais e configurações do monitoramento.
- `cli/`: acesso às operações por linha de comando.

## Requisitos

- Windows 10/11 com PowerShell, ambiente principal deste projeto.
- Python 3.11 ou superior. O interpretador local detectado durante a migração foi
  Python 3.14.6.
- Acesso à rede para instalar dependências e consultar as fontes externas.
- Git é recomendado para versionamento, mas não é necessário para executar.

Confirme o Python disponível:

```powershell
py --version
```

O banco é SQLite e não exige a instalação de um servidor separado.

## Instalação no Windows

Na raiz do projeto, crie o ambiente virtual e instale as dependências:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Se o comando `py -3.11` não estiver disponível, use um executável Python 3.11 ou
superior, por exemplo `python -m venv .venv`.

Crie a configuração local a partir do modelo:

```powershell
Copy-Item .env.example .env
```

O arquivo `.env` contém configuração local e credenciais. Ele não deve ser
adicionado ao Git. Nunca publique hashes, chaves de sessão ou valores reais desse
arquivo.

## Configuração do `.env`

Os valores abaixo correspondem ao modelo `.env.example`. Ajuste-os sem renomear as
variáveis.

### Banco de dados

| Variável | Finalidade |
| --- | --- |
| `DATABASE_URL` | URL SQLAlchemy. O padrão `sqlite:///monitor_noticias.db` usa o banco existente na raiz. |
| `SQLITE_TIMEOUT_SECONDS` | Tempo de espera por bloqueios do SQLite antes de informar erro. |

Não aponte testes ou experiências destrutivas para o banco principal.

### Rede, coleta e extração

| Variável | Finalidade |
| --- | --- |
| `REQUEST_TIMEOUT` | Timeout, em segundos, para requisições às fontes. |
| `REQUEST_SLEEP_SECONDS` | Intervalo entre requisições para reduzir carga nas fontes. |
| `USER_AGENT` | Identificação HTTP enviada pelo coletor. |
| `REQUEST_TRUST_ENV` | Permite que `requests` utilize proxy e certificados definidos no ambiente. |
| `REQUEST_FORCE_IPV4` | Prioriza IPv4 quando habilitado. |
| `MAX_LINKS_PER_SOURCE` | Máximo de links aceitos por fonte em uma coleta. |
| `MAX_DISCOVERY_PAGES_PER_SOURCE` | Máximo de páginas percorridas para descobrir links. |
| `MAX_EXTRACTIONS_PER_RUN` | Limite padrão de extrações por rodada. |
| `MIN_ARTICLE_TEXT_LENGTH` | Comprimento mínimo para aceitar um texto como artigo. |
| `NEWS_MIN_PUBLICATION_DATE` | Data mínima de publicação no formato `AAAA-MM-DD`. |

### Servidor web

| Variável | Finalidade |
| --- | --- |
| `WEB_HOST` | Interface de rede do Uvicorn. O padrão seguro `127.0.0.1` aceita somente conexões locais. |
| `WEB_PORT` | Porta HTTP; o padrão é `8600`. |
| `WEB_MAX_REQUEST_BODY_BYTES` | Tamanho máximo aceito para corpos JSON e formulários; o padrão é `1048576` bytes. |
| `WEB_ALLOWED_ORIGINS` | Origens adicionais autorizadas para mutações, separadas por vírgula. Vazio mantém somente a mesma origem. |
| `REVISADAS_PUBLIC_URL` | Mantida para compatibilidade com `.env` anteriores; a interface consolidada usa `/noticias-revisadas` na mesma origem. |

Por padrão, `WEB_HOST=127.0.0.1` limita o acesso à própria máquina. Para
habilitar acesso pela rede local de forma explícita, use `WEB_HOST=0.0.0.0`.
A página de notícias revisadas acompanha automaticamente o mesmo endereço e porta.

### Autenticação

| Variável | Finalidade |
| --- | --- |
| `AUTH_ENABLED` | Ativa ou desativa o login. Em rede, mantenha a autenticação ativa. |
| `AUTH_USERNAME` | Usuário administrativo no formato legado de usuário único. |
| `AUTH_PASSWORD_HASH` | Hash PBKDF2 do usuário administrativo legado. Nunca use senha em texto puro. |
| `AUTH_USERS` | Configuração multiusuário opcional no formato `usuario|hash|audiencias`, com usuários separados por `;`. |
| `AUTH_SESSION_SECRET` | Segredo longo e aleatório usado para assinar sessões. |
| `AUTH_SESSION_HOURS` | Validade da sessão, em horas. |
| `AUTH_COOKIE_SECURE` | Use `true` quando o navegador acessar a aplicação exclusivamente por HTTPS; no HTTP local, mantenha `false`. |

Gere um hash sem colocar a senha no histórico do PowerShell:

```powershell
.venv\Scripts\python.exe -c "from getpass import getpass; from services.auth_service import gerar_hash_senha; print(gerar_hash_senha(getpass('Senha: ')))"
```

Gere também um segredo de sessão próprio:

```powershell
.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

O modelo padrão usa `AUTH_USERNAME` e `AUTH_PASSWORD_HASH`, deixando
`AUTH_USERS=` vazio. Para habilitar vários usuários, preencha `AUTH_USERS` com
o hash PBKDF2 real de cada conta, por exemplo:

```dotenv
AUTH_USERS=admin|HASH_REAL|streamlit,dynamic;usuario_dinamico|HASH_REAL|dynamic
```

Quando o mesmo nome de usuário aparece em `AUTH_USERS` e em `AUTH_USERNAME`, a
entrada de `AUTH_USERS` tem precedência. Portanto, não deixe hashes de exemplo
nessa variável e não espere que `AUTH_PASSWORD_HASH` substitua o hash do usuário
duplicado.

O identificador de audiência `streamlit` em `AUTH_USERS` é mantido somente como
compatibilidade com configurações administrativas existentes. A nova aplicação
aceita esse valor legado, mas não depende do pacote ou do servidor antigo.
`dynamic` identifica o acesso destinado à página de notícias revisadas. Não remova
essas audiências de um `.env` em uso sem antes revisar as permissões dos usuários.

### Agendador e supervisor

| Variável | Finalidade |
| --- | --- |
| `SCHEDULER_ENABLED` | Habilita o processo independente do agendador. |
| `SCHEDULER_TIMES` | Horários diários, separados por vírgula, no fuso `America/Sao_Paulo`. |
| `SCHEDULER_MAX_EXTRACTIONS_PER_RUN` | Limite de extrações em cada rodada agendada. |
| `SCHEDULER_MAX_VALIDATIONS_PER_RUN` | Limite de validações em cada rodada agendada. |
| `SCHEDULER_RUN_ON_START` | Executa uma rodada ao iniciar o agendador. |
| `SERVICES_RESTART_ENABLED` | Habilita o reinício preventivo diário pelo supervisor. |
| `SERVICES_RESTART_TIME` | Horário diário do reinício, no formato `HH:MM`. |

Um bloqueio entre processos impede sobreposição entre execução manual e agendada.
Quando já existe uma rodada em andamento, a nova solicitação é recusada de forma
controlada e registrada no log.

### Logs

| Variável | Finalidade |
| --- | --- |
| `LOG_LEVEL` | Nível de log, como `INFO`, `WARNING` ou `ERROR`. |
| `LOG_DIR` | Diretório dos logs; o padrão é `logs`. |
| `LOG_FILE` | Nome do log principal. |
| `LOG_MAX_BYTES` | Tamanho máximo de cada arquivo antes da rotação. |
| `LOG_BACKUP_COUNT` | Quantidade de arquivos antigos preservados pela rotação. |

## Iniciar a aplicação

A forma principal e mais simples de iniciar somente a aplicação web é:

```powershell
.venv\Scripts\python.exe web_server.py
```

Abra no navegador:

- aplicação administrativa: <http://127.0.0.1:8600>
- notícias revisadas: <http://127.0.0.1:8600/noticias-revisadas>
- verificação de saúde: <http://127.0.0.1:8600/api/health>

Interrompa o servidor no terminal com `Ctrl+C`.

O comando acima não inicia o agendador separado. Para manter servidor e agendador
ativos continuamente, use o supervisor descrito a seguir.

## Supervisor e agendador separado

O supervisor inicia o servidor web e, quando `SCHEDULER_ENABLED=true`, também inicia
`app.py --iniciar-agendador` em outro processo. Ele monitora o health check, reinicia
processos encerrados, aplica o reinício preventivo e recarrega o agendador quando a
configuração correspondente muda.

Inicie o supervisor em segundo plano:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_supervisor.ps1
```

Reinicie somente o servidor web e confirme o health check:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/restart_services.ps1
```

Para iniciar o supervisor automaticamente ao entrar no Windows, instale o atalho
do usuário atual:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_supervisor_startup.ps1
```

O estado do supervisor fica em `logs/service_supervisor.status.json`. Alterações de
agendamento feitas pela interface são gravadas no `.env`; o supervisor detecta a
mudança e recarrega apenas o processo necessário.

Também é possível executar o agendador em primeiro plano, sem supervisor:

```powershell
.venv\Scripts\python.exe app.py --iniciar-agendador
```

Use `Ctrl+C` para encerrá-lo.

## Operação manual

Na aplicação web, a área **Agendamento e logs** permite:

- executar imediatamente o fluxo completo de coleta, extração e validação;
- definir limites de extração e validação;
- acompanhar o resultado e os erros da rodada;
- consultar e detalhar o histórico de execuções;
- visualizar logs recentes e o estado do supervisor;
- alterar os horários e o estado do agendador.

As demais áreas permitem administrar fontes, tipos de fonte, municípios, temas e
palavras-chave; revisar notícias; pesquisar com os filtros existentes; e produzir
as exportações CSV, JSON e HTML pelos serviços Python.

### Operações equivalentes pela CLI

Fluxo completo:

```powershell
.venv\Scripts\python.exe -m cli.monitor_cli executar-fluxo --limite-extracao 20 --limite-validacao 20
```

Etapas separadas:

```powershell
.venv\Scripts\python.exe -m cli.monitor_cli coletar-links
.venv\Scripts\python.exe -m cli.monitor_cli extrair-textos --limite 20
.venv\Scripts\python.exe -m cli.monitor_cli validar-relevancia --limite 20
```

Consulta e exportação:

```powershell
.venv\Scripts\python.exe -m cli.monitor_cli listar-noticias --limite 20
.venv\Scripts\python.exe -m cli.monitor_cli exportar-noticias --formato csv
.venv\Scripts\python.exe -m cli.monitor_cli exportar-noticias --formato json
.venv\Scripts\python.exe -m cli.monitor_cli exportar-noticias --formato html
```

Execução e histórico do agendador:

```powershell
.venv\Scripts\python.exe -m cli.scheduler_cli executar-agora --limite-extracao 20 --limite-validacao 20
.venv\Scripts\python.exe -m cli.scheduler_cli listar-execucoes --limite 20
.venv\Scripts\python.exe -m cli.scheduler_cli detalhar-execucao --id 1
```

Cadastros também estão disponíveis em `python -m cli.cadastro_cli --help`, e a lista
completa de opções de monitoramento em `python -m cli.monitor_cli --help`.

## Testes

Execute a suíte a partir da raiz:

```powershell
.venv\Scripts\python.exe -m pytest
```

Em outro sistema operacional, com o ambiente virtual ativo, o equivalente é:

```bash
python -m pytest
```

Não use o banco principal em testes que gravem dados. Testes de integração devem
definir `DATABASE_URL` para um arquivo temporário antes de importar a aplicação.

## Dados e arquivos gerados

- Banco padrão: `monitor_noticias.db`, na raiz do projeto.
- Arquivos auxiliares do SQLite: `monitor_noticias.db-wal` e
  `monitor_noticias.db-shm`, quando o modo WAL estiver ativo.
- Log principal: `logs/monitor_noticias.log`, salvo alteração no `.env`.
- Log do supervisor: `logs/service_supervisor.log`.
- Saída do servidor supervisionado: `logs/web_8600.out.log` e
  `logs/web_8600.err.log` para a porta padrão.
- Estado do supervisor: `logs/service_supervisor.status.json`.
- Trava de execução: `logs/monitoramento.lock`.
- Exportações persistidas: diretório `exports/`.

Não apague o banco, arquivos WAL/SHM, logs ou exportações durante uma execução.

## Backup seguro do SQLite ativo

Para obter uma cópia consistente sem copiar parcialmente o WAL, use a API de backup
do próprio SQLite. O comando abaixo cria um arquivo com data e hora em `backups/`:

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
$destinoBackup = "backups\monitor_noticias_$(Get-Date -Format yyyyMMdd_HHmmss).db"
.venv\Scripts\python.exe -c "import sqlite3, sys; origem = sqlite3.connect('monitor_noticias.db'); destino = sqlite3.connect(sys.argv[1]); origem.backup(destino); destino.close(); origem.close()" $destinoBackup
Write-Output "Backup criado em $destinoBackup"
```

Se optar por uma cópia comum de arquivos, primeiro pare servidor, supervisor,
agendador e CLIs. Com o banco ativo, nunca copie apenas `monitor_noticias.db`:
`-wal` e `-shm` podem conter transações ainda não consolidadas.

## Diagnóstico

### O servidor não inicia

Confirme as dependências e verifique se a porta está ocupada:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
Get-NetTCPConnection -LocalPort 8600 -State Listen -ErrorAction SilentlyContinue
```

Se `WEB_PORT` foi alterada, use a mesma porta no diagnóstico e na URL. Não encerre
um processo desconhecido sem confirmar sua identidade.

### A página não responde

Teste o endpoint sem depender do navegador:

```powershell
Invoke-WebRequest http://127.0.0.1:8600/api/health -UseBasicParsing
```

Consulte as últimas mensagens:

```powershell
Get-Content logs\web_8600.err.log -Tail 100
Get-Content logs\monitor_noticias.log -Tail 100
Get-Content logs\service_supervisor.log -Tail 100
```

Erros são exibidos pela interface e permanecem registrados nos logs; não os corrija
apagando o histórico.

### Erro de banco bloqueado

- confirme que não há dois supervisores ou agendadores ativos;
- evite iniciar simultaneamente o mesmo fluxo pela web e pela CLI;
- aguarde o término da rodada atual e consulte o histórico e os logs;
- mantenha `SQLITE_TIMEOUT_SECONDS` com valor suficiente para operações longas;
- não remova `-wal` ou `-shm` enquanto algum processo estiver usando o banco.

O bloqueio entre processos evita novas rodadas sobrepostas, mas outras ferramentas
externas ainda podem manter uma conexão SQLite aberta.

### Acesso pela rede local

1. Use `WEB_HOST=0.0.0.0`.
2. Libere a porta escolhida no Firewall do Windows somente para a rede necessária.
3. Abra `http://IP_DO_SERVIDOR:8600` no outro dispositivo.
4. Acesse também `/noticias-revisadas` pelo mesmo endereço e porta.
5. Mantenha `AUTH_ENABLED=true` e credenciais próprias.

Não exponha diretamente o Uvicorn à internet. Para acesso externo, utilize proxy
reverso com HTTPS, autenticação e regras de firewall adequadas.

### Coleta ou extração falha para uma fonte

Verifique `logs/monitor_noticias.log`, conectividade, DNS, certificado da origem,
timeout e proxy. Uma fonte indisponível não deve ser tratada apagando URLs ou
notícias existentes; corrija a configuração e execute outra rodada.

## Princípios de manutenção

- Serviços e validadores Python são a fonte única das regras de negócio.
- Rotas HTTP apenas validam entradas, chamam serviços e transformam respostas.
- JavaScript mantém somente estado visual e parâmetros de navegação.
- O esquema SQLite e os dados existentes devem ser preservados.
- Exportações continuam sendo produzidas pelos exportadores Python.
- Alterações de critérios, fontes ou cadastros devem ocorrer nos módulos e serviços
  correspondentes, não ser duplicadas no frontend.
