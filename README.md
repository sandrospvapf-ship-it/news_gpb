# Monitor Notícias

Projeto Python para monitoramento de notícias regionais e fontes oficiais de órgãos públicos.

O objetivo do sistema é coletar URLs de notícias, extrair o texto das matérias e salvar apenas conteúdos que atendam simultaneamente a dois critérios:

- contenham pelo menos um município monitorado;
- contenham pelo menos uma palavra-chave temática monitorada.

O projeto esta na Fase 8. A base estrutural, as configuracoes iniciais, a camada de banco de dados, o coletor de links, o extrator de texto, o validador de relevancia, o salvamento enriquecido das noticias relevantes e a interface administrativa em Streamlit estao preparados, mas ainda nao ha agendamento automatico, autenticacao, Google API ou integracoes com redes sociais.

## Requisitos

- Windows
- Python 3.11 ou superior
- Visual Studio Code

## Criar Ambiente Virtual No Windows

Entre na pasta do projeto:

```powershell
cd monitor_noticias
```

Crie e ative o ambiente virtual:

```powershell
python -m venv .venv
.venv\Scripts\activate
```

## Instalar Dependências

```powershell
pip install -r requirements.txt
```

## Configurar O `.env`

Copie o arquivo de exemplo:

```powershell
copy .env.example .env
```

Edite o arquivo `.env` se quiser alterar o banco, timeout das requisições, intervalo entre requisições, nível de log ou user agent.

Em redes que anunciam IPv6 sem conectividade funcional, mantenha
`REQUEST_FORCE_IPV4=true`. Essa opcao evita que cada requisicao aguarde os
enderecos IPv6 expirarem antes de tentar IPv4.

Variáveis disponíveis:

- `DATABASE_URL`
- `REQUEST_TIMEOUT`
- `REQUEST_SLEEP_SECONDS`
- `LOG_LEVEL`
- `USER_AGENT`
- `MAX_LINKS_PER_SOURCE`
- `MAX_EXTRACTIONS_PER_RUN`
- `MIN_ARTICLE_TEXT_LENGTH`
- `NEWS_MIN_PUBLICATION_DATE`
- `REQUEST_TRUST_ENV`

Por padrao, o sistema processa noticias a partir de `01/06/2026`.
Para alterar esse corte temporal, ajuste no `.env`:

```env
NEWS_MIN_PUBLICATION_DATE=2026-06-01
```

Noticias com data de publicacao conhecida anterior a essa data sao ignoradas durante a coleta/extracao/validacao. Quando a fonte informar datas em RSS, sitemap ou JSON do gov.br, os itens mais recentes sao priorizados.

## Inicializar O Banco

O banco usa SQLAlchemy e, por padrão, SQLite:

```powershell
python app.py
```

Esse comando cria as tabelas e cadastra fontes, municípios, temas e palavras-chave iniciais, evitando duplicação em execuções posteriores.

## Executar O Teste Inicial

Com o ambiente virtual ativo e as dependências instaladas:

```powershell
python app.py
```

A saída esperada informa os totais do banco, fontes, municípios, temas, palavras-chave, URLs processadas e notícias salvas, finalizando com:

```text
Fase 8 - Interface administrativa disponivel.
```

## Fase 1

Nesta fase foram implementados:

- configuração de fontes, municípios e palavras-chave;
- conexão com banco via SQLAlchemy;
- modelos iniciais;
- criação das tabelas;
- carga inicial das fontes monitoradas;
- `app.py` simples para validar que o projeto carrega corretamente.

As próximas fases poderão implementar coleta de links, RSS, sitemap, download de páginas, extração de artigos, validação textual, deduplicação, relatórios, interface Streamlit e agendamento.

## Fase 2 — Banco de dados

Nesta fase foi aprimorada a camada de persistência com SQLAlchemy e SQLite por padrão.

Tabelas criadas:

- `fontes`
- `urls_processadas`
- `noticias`

A tabela `fontes` armazena os sites jornalísticos e fontes oficiais monitoradas, incluindo nome, domínio, URL base, tipo de fonte, prioridade, órgão oficial e confiabilidade da fonte.

A tabela `urls_processadas` registra URLs coletadas pelo sistema e seu status de processamento. Os status iniciais são `pendente`, `processada_relevante`, `processada_irrelevante` e `erro`.

A tabela `noticias` armazena as notícias consideradas relevantes, com URL única, texto, metadados, municípios encontrados, temas encontrados, palavras-chave encontradas, hash de conteúdo e dados da fonte.

Também foram adicionados:

- repositório de operações de banco em `database/repositories.py`;
- carga inicial de fontes em `database/seed.py`;
- função `testar_conexao()` em `database/db.py`;
- função `reset_db(confirmacao=True)` para uso manual em desenvolvimento;
- serviço de deduplicação por hash;
- serviço de resumo do banco.

Para inicializar o banco e executar o teste da Fase 2:

```powershell
.venv\Scripts\activate
python app.py
```

O comando cria as tabelas, insere fontes novas se ainda não existirem, evita duplicação em execuções posteriores e imprime um resumo do banco.

## Fase 3 — Cadastro de fontes, municípios e palavras-chave

Nesta fase, municípios, temas e palavras-chave passaram a ficar cadastrados no banco de dados.

Os arquivos `config/municipios.py` e `config/palavras_chave.py` continuam existindo, mas agora servem como carga inicial para popular o banco. A inicialização evita duplicações, então executar `python app.py` várias vezes não cria registros repetidos.

Novas tabelas criadas:

- `municipios_monitorados`
- `temas_monitorados`
- `palavras_chave_monitoradas`

A tabela `municipios_monitorados` armazena os municípios de interesse, com nome normalizado, estado, status ativo/inativo e observação opcional.

A tabela `temas_monitorados` armazena os grupos temáticos usados na classificação futura das notícias.

A tabela `palavras_chave_monitoradas` armazena os termos vinculados a cada tema, com peso, status ativo/inativo e observação opcional.

Para inicializar ou atualizar a carga básica:

```powershell
python app.py
```

Comandos CLI disponíveis:

```powershell
python -m cli.cadastro_cli listar-municipios
python -m cli.cadastro_cli adicionar-municipio "Reserva do Iguaçu"
python -m cli.cadastro_cli listar-temas
python -m cli.cadastro_cli adicionar-tema "ambiental" --descricao "Crimes e ocorrências ambientais"
python -m cli.cadastro_cli adicionar-palavra "ambiental" "crime ambiental"
python -m cli.cadastro_cli listar-palavras
```

Também é possível listar apenas registros ativos:

```powershell
python -m cli.cadastro_cli listar-municipios --somente-ativos
python -m cli.cadastro_cli listar-temas --somente-ativos
python -m cli.cadastro_cli listar-palavras --somente-ativas
```

## Fase 4 — Coletor de links

Nesta fase, o sistema passou a coletar URLs candidatas a notícias nas fontes monitoradas.

O coletor ainda não extrai o texto completo das matérias, não valida município + palavra-chave e não salva registros na tabela `noticias`. Ele apenas encontra links candidatos e registra cada URL em `urls_processadas` com status `pendente`.

A coleta usa:

- páginas de entrada configuradas em `config/fontes.py`;
- RSS/feed, quando disponível;
- sitemap, quando disponível.

O sistema evita duplicação por URL. Se uma URL já existir, a data de última verificação é atualizada, sem sobrescrever status já processados como `processada_relevante` ou `processada_irrelevante`.

Antes de coletar, ative o ambiente virtual:

```powershell
.venv\Scripts\activate
```

Comandos principais:

```powershell
python app.py
python -m cli.monitor_cli coletar-links
python -m cli.monitor_cli coletar-links --fonte "CGN"
python -m cli.monitor_cli listar-pendentes --limite 20
python -m cli.monitor_cli resumo
```

Também é possível executar a coleta pelo `app.py`:

```powershell
python app.py --coletar-links
```

## Fase 5 — Extrator de texto

Nesta fase, o sistema passou a extrair texto das URLs com status `pendente`.

O texto extraído é salvo na tabela intermediária `textos_extraidos`. Quando a extração funciona, a URL em `urls_processadas` muda de `pendente` para `texto_extraido`. Quando falha, a URL muda para `erro` e a mensagem fica registrada no campo de erro da URL.

A validação por município e palavra-chave ainda não é feita nesta fase. O sistema ainda não salva notícias relevantes na tabela `noticias`; isso fica para a próxima fase.

O extrator usa:

- `trafilatura` como método principal;
- `readability-lxml` como fallback;
- `BeautifulSoup` como fallback final.

Comandos principais:

```powershell
.venv\Scripts\activate
python -m cli.monitor_cli coletar-links --fonte "CGN"
python -m cli.monitor_cli extrair-textos --fonte "CGN" --limite 10
python -m cli.monitor_cli listar-textos --limite 20
python -m cli.monitor_cli resumo
```

Também é possível executar a extração pelo `app.py`:

```powershell
python app.py --extrair-textos --limite 20
```

## Fase 6 — Validador de relevância

Nesta fase, o sistema passou a analisar os textos extraídos e aplicar a regra central de relevância:

```text
município monitorado encontrado + palavra-chave temática encontrada
```

Somente textos que contêm pelo menos um município monitorado ativo e pelo menos uma palavra-chave ativa vinculada a tema ativo são salvos na tabela `noticias`.

Quando a notícia é relevante, a URL em `urls_processadas` muda para `processada_relevante`. Quando não contém município ou não contém palavra-chave temática, a URL muda para `processada_irrelevante` e o motivo do descarte é salvo em `motivo_descarte`.

As listas de municípios, temas e palavras-chave vêm do banco de dados. As comparações usam texto normalizado, removendo acentos e diferenças de maiúsculas/minúsculas.

Comandos principais:

```powershell
.venv\Scripts\activate

python -m cli.monitor_cli coletar-links --fonte "CGN"
python -m cli.monitor_cli extrair-textos --fonte "CGN" --limite 10
python -m cli.monitor_cli validar-relevancia --fonte "CGN" --limite 10
python -m cli.monitor_cli listar-noticias --limite 20
python -m cli.monitor_cli resumo
```

Também é possível executar a validação pelo `app.py`:

```powershell
python app.py --validar-relevancia --limite 20
```

## Fase 7 - Salvamento das noticias relevantes

Nesta fase, as noticias relevantes passaram a ser salvas com dados enriquecidos para consulta, revisao e exportacao.

A tabela `noticias` agora armazena, alem dos campos anteriores, resumo do texto, tamanho do texto, vinculos com a URL processada e o texto extraido, quantidades de municipios/temas/palavras-chave, score de relevancia, status de revisao e observacao.

Foi criada tambem a tabela `ocorrencias_termos_noticias`, usada para registrar de forma estruturada cada municipio, tema e palavra-chave que justificou o salvamento da noticia.

As noticias podem ser consultadas por fonte, municipio, tema, palavra-chave e status de revisao. Tambem e possivel marcar uma noticia como revisada e exportar resultados em CSV ou JSON. O CSV usa `utf-8-sig` para abrir corretamente no Excel no Windows.

Comandos principais:

```powershell
.venv\Scripts\activate

python -m cli.monitor_cli coletar-links --fonte "CGN"
python -m cli.monitor_cli extrair-textos --fonte "CGN" --limite 10
python -m cli.monitor_cli validar-relevancia --fonte "CGN" --limite 10

python -m cli.monitor_cli listar-noticias --limite 20
python -m cli.monitor_cli listar-noticias --municipio "Guarapuava"
python -m cli.monitor_cli listar-noticias --tema "policial"
python -m cli.monitor_cli listar-noticias --palavra "prisão"
python -m cli.monitor_cli listar-noticias --fonte "CGN"
python -m cli.monitor_cli listar-noticias --data-inicio "2026-01-01" --data-fim "2026-12-31"
python -m cli.monitor_cli listar-noticias --nao-revisadas
python -m cli.monitor_cli detalhar-noticia --id 1
python -m cli.monitor_cli revisar-noticia --id 1 --observacao "Conferida manualmente."
python -m cli.monitor_cli exportar-noticias --formato csv
python -m cli.monitor_cli exportar-noticias --formato json
python -m cli.monitor_cli exportar-noticias --formato html
python -m cli.monitor_cli exportar-noticias --formato csv --municipio "Guarapuava"
python -m cli.monitor_cli exportar-noticias --formato json --tema "policial"
python -m cli.monitor_cli exportar-noticias --formato csv --data-inicio "2026-01-01"
python -m cli.monitor_cli resumo
```

Tambem e possivel exportar pelo `app.py`:

```powershell
python app.py --exportar-noticias csv
python app.py --exportar-noticias json
```

## Visualizacao HTML de noticias revisadas

Existe uma pagina HTML dinamica para consulta simples das noticias ja revisadas.
Ela consulta o banco em tempo real, mostra por padrao as noticias dos ultimos
30 dias e permite alternar para noticias anteriores.

Execute:

```powershell
python -m ui.revisadas_server
```

Depois acesse:

```text
http://127.0.0.1:8600
```

## Fase 8 - Interface administrativa

A Fase 8 adiciona uma interface administrativa simples com Streamlit para uso visual do sistema.

Execute a partir da raiz do projeto:

```powershell
.venv\Scripts\activate
streamlit run ui/streamlit_app.py
```

Se o executavel `streamlit.exe` ficar preso no PowerShell, use a forma equivalente via Python:

```powershell
.venv\Scripts\python.exe -m streamlit run ui/streamlit_app.py --server.port 8501
```

Paginas disponiveis:

- Dashboard: resumo geral do banco, URLs, textos, noticias, revisoes e rankings simples.
- Agendamento e logs: execucao manual do fluxo completo, historico e logs.
- Validar noticias: revisao, classificacao, detalhe rapido e download em CSV/JSON.
- Dados para coleta:
  - Fontes da noticias: consulta de fontes cadastradas e ativacao/desativacao.
  - Temas e palavras-chave: cadastro e controle de temas e termos monitorados.
  - Municipios: listagem, cadastro, ativacao e desativacao.
- Painel de consulta: filtros operacionais, rankings e consulta textual.
- Exportacoes: exportacao filtrada em CSV ou JSON, mantendo copia na pasta `exports/`.
- Ajuda: resumo do fluxo e comandos principais.

A coleta nao roda automaticamente ao abrir a interface. O fluxo completo continua sendo:

1. coletar links;
2. extrair textos;
3. validar relevancia;
4. consultar ou exportar noticias.

Na interface, a execucao manual do fluxo completo fica centralizada na pagina
`Agendamento e logs`. A antiga pagina isolada de coleta manual foi removida do
menu para manter a navegacao mais limpa.

Os comandos CLI principais continuam disponiveis:

```powershell
python app.py
python -m cli.monitor_cli coletar-links --fonte "CGN"
python -m cli.monitor_cli extrair-textos --fonte "CGN" --limite 10
python -m cli.monitor_cli validar-relevancia --fonte "CGN" --limite 10
python -m cli.monitor_cli listar-noticias --limite 20
python -m cli.monitor_cli exportar-noticias --formato csv
python -m cli.monitor_cli resumo
```

## Tratamento de SSL no Windows

O coletor foi configurado para não exigir validação de certificado SSL dos sites
cadastrados. Isso evita que fontes oficiais ou regionais com cadeia de
certificados incompleta interrompam a coleta.

Na prática, o downloader usa `verify=False` nas requisições HTTPS e suprime o
aviso `InsecureRequestWarning`. Essa regra é fixa no código para as coletas do
projeto. Se ainda ocorrer algum erro TLS/SSL de conexão, ele será registrado
como erro normal da URL/fonte, e o fluxo continuará com as demais fontes e URLs.

Se a rede exigir proxy corporativo, ajuste `REQUEST_TRUST_ENV=true` e configure
`HTTP_PROXY`/`HTTPS_PROXY` no ambiente do Windows. Não coloque credenciais no
código.

## Fase 9 - Painel de consulta

A Fase 9 adiciona um painel operacional de consulta dentro da interface Streamlit.

O painel permite:

- pesquisar noticias relevantes por texto livre;
- filtrar por fonte, tipo de fonte, orgao oficial, municipio, tema, palavra-chave, periodo, score minimo e revisao;
- visualizar estatisticas dos resultados filtrados;
- visualizar rankings de fontes, municipios, temas, palavras-chave, tipos de fonte e orgaos oficiais;
- alternar os resultados entre tabela e cards;
- detalhar uma noticia selecionada;
- destacar no texto os termos encontrados e os termos pesquisados;
- marcar noticias como revisadas;
- adicionar ou atualizar observacoes;
- exportar apenas os resultados filtrados em CSV ou JSON.

Execute a interface:

```powershell
.venv\Scripts\activate
streamlit run ui/streamlit_app.py
```

Na lateral, abra a pagina `Painel de consulta`.

## Fase 10 - Agendamento e logs

A Fase 10 adiciona agendamento automatico com APScheduler, logs estruturados com rotacao e historico de execucoes no banco de dados.

O fluxo automatico executa, em sequencia:

1. coleta de links das fontes ativas;
2. extracao de textos pendentes;
3. validacao de relevancia;
4. registro do resumo da execucao;
5. registro de erros sem derrubar todo o processo.

Os logs ficam em `logs/monitor_noticias.log` por padrao e usam rotacao via `RotatingFileHandler`.
Os horarios de inicio e fim das execucoes sao gravados internamente em UTC e
exibidos no horario de Sao Paulo (`America/Sao_Paulo`) na interface e nos
comandos de historico.

Configuracao principal no `.env`:

```env
SCHEDULER_ENABLED=false
SCHEDULER_TIMES=01:00,07:00,08:00,09:30,11:00,13:00,15:00,18:30,22:00
SCHEDULER_MAX_EXTRACTIONS_PER_RUN=100
SCHEDULER_MAX_VALIDATIONS_PER_RUN=100
SCHEDULER_RUN_ON_START=false
LOG_DIR=logs
LOG_FILE=monitor_noticias.log
LOG_MAX_BYTES=5242880
LOG_BACKUP_COUNT=5
```

Para rodar uma vez, use `executar-agora`. Para manter rodando no terminal, use
`iniciar` e interrompa com `Ctrl+C`. Quando `SCHEDULER_ENABLED=true`, o supervisor
inicia o agendador como servico independente; ele nao depende de acesso ou login
na interface Streamlit.

Na interface, a pagina `Agendamento e logs` permite editar `SCHEDULER_ENABLED`,
`SCHEDULER_RUN_ON_START`, os horarios diarios do agendador, o limite de extracao
e o limite de validacao. Os horarios sao selecionados por caixas de selecao e
usam o fuso `America/Sao_Paulo`. Por padrao, ficam ativos: 01:00, 07:00, 08:00,
09:30, 11:00, 13:00, 15:00, 18:30 e 22:00.

Comandos:

```powershell
.venv\Scripts\activate

python -m cli.scheduler_cli executar-agora
python -m cli.scheduler_cli executar-agora --limite-extracao 20 --limite-validacao 20
python -m cli.scheduler_cli listar-execucoes
python -m cli.scheduler_cli listar-execucoes --limite 20
python -m cli.scheduler_cli detalhar-execucao --id 1
python -m cli.scheduler_cli iniciar

python -m cli.monitor_cli executar-fluxo --limite-extracao 20 --limite-validacao 20

python app.py --executar-fluxo --limite-extracao 20 --limite-validacao 20
python app.py --iniciar-agendador

streamlit run ui/streamlit_app.py
```

Na interface Streamlit, abra a pagina `Agendamento e logs` para visualizar a configuracao atual, executar uma rodada manual, consultar historico, detalhar execucoes e ler as ultimas linhas do log.

Em Windows, uma execucao permanente podera futuramente ser configurada no Agendador de Tarefas. Isso ainda nao e implementado nesta fase.

## Solucao de problemas SQLite no Windows

Se aparecer erro semelhante a:

```text
sqlite3.OperationalError: disk I/O error
```

verifique se ha outra instancia do Streamlit, CLI ou agendador usando o mesmo banco `monitor_noticias.db`. Feche processos duplicados e abra a interface novamente.

O projeto usa SQLite local. Para reduzir conflitos entre leitura e escrita, a conexao configura:

- caminho absoluto do banco;
- `busy_timeout`;
- `journal_mode=WAL`;
- `synchronous=NORMAL`.

A variavel abaixo controla o tempo de espera do SQLite quando o banco esta ocupado:

```env
SQLITE_TIMEOUT_SECONDS=60
```

Evite executar varias coletas manuais simultaneas. O agendador ja usa `max_instances=1` para impedir sobreposicao.

## Resumo extrativo em Python

O sistema usa um resumo extrativo simples, feito somente em Python, como resumo oficial das noticias.

Esse resumo seleciona frases do proprio texto da noticia considerando frequencia de termos, relacao com titulo/subtitulo e posicao das frases no artigo. Ele nao usa ChatGPT, IA externa, Google API ou qualquer servico de terceiros.

O campo `texto_resumo` da tabela `noticias` passa a ser preenchido por esse metodo e e usado nas telas do Streamlit, na pagina dinamica de noticias revisadas e nas exportacoes CSV/JSON/HTML.

Ao executar:

```powershell
python app.py
```

o banco tambem recalcula resumos antigos para manter o mesmo padrao em todo o sistema.

## Layout visual

A interface Streamlit usa o visual padrao do proprio Streamlit, sem aplicacao de
tema CSS customizado.

Execute com:

```powershell
streamlit run ui/streamlit_app.py
```

A pagina dinamica em `ui/noticias_revisadas.html` e independente do Streamlit e
mantem seu CSS proprio. Cada noticia revisada possui um botao de compartilhamento
que gera uma URL permanente baseada no titulo, como
`/noticias-revisadas/operacao-da-policia-federal-no-parana`. Ao abrir esse
endereco, a pagina destaca a noticia e expande automaticamente o texto completo.
Os enderecos antigos baseados no ID redirecionam para o novo formato.
O botao `Compartilhar` abre uma janela com titulo, resumo e URL clicavel. O botao
`Copiar` envia todo esse conteudo para a area de transferencia em formato adequado
para encaminhamento pelo WhatsApp.

## Supervisor e reinicio automatico dos servicos

O projeto possui um supervisor portatil em `services/supervisor_service.py`.
Ele inicia e monitora o Streamlit na porta 8502, a pagina dinamica na porta 8600
e o agendador independente. Recupera os servicos quando um processo encerra ou
deixa de responder e realiza o reinicio preventivo diario configurado no `.env`
(04:00 por padrao). Alteracoes do agendador salvas pela interface sao detectadas
e recarregadas pelo supervisor.
O supervisor nao depende do Agendador de Tarefas do Windows.

Para iniciar manualmente:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_supervisor.ps1
```

No Windows, a inicializacao automatica apos o login pode ser instalada uma vez:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install_supervisor_startup.ps1
```

O supervisor e Python e pode ser levado para outro sistema operacional. Nesse
caso, configure o mecanismo de inicializacao da plataforma (por exemplo,
`systemd`) para executar `.venv/bin/python -m services.supervisor_service`.

A pagina `Agendamento e logs` mostra a saude do supervisor, o horario do ultimo
reinicio e permite habilitar ou desabilitar o reinicio preventivo diario. Mesmo
com o reinicio diario desabilitado, a recuperacao de processos com falha continua
ativa enquanto o supervisor estiver rodando.

Para testar a mesma rotina manualmente:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/restart_services.ps1
```
