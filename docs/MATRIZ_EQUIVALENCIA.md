# Matriz de equivalência da interface

Este documento registra a auditoria da interface anterior e o mapeamento usado na migração. A referência funcional foi o código Streamlit auditado antes da remoção, hoje consultável no histórico Git: `ui/streamlit_app.py`, `ui/consulta_page.py`, `ui/scheduler_page.py`, `ui/components.py` e a página pública legada em `ui/noticias_revisadas.html`/`ui/revisadas_server.py`.

## Inventário da interface anterior

### Entrada, navegação e autenticação

- `ui/streamlit_app.py:159-190`: login opcional, formulário de usuário/senha, mensagens de configuração/credencial, `session_state` e `rerun` após autenticar.
- `ui/streamlit_app.py:192-198`: inicialização do banco protegida por `st.cache_resource`.
- `ui/streamlit_app.py:2002-2084`: ponto de entrada, nove áreas, link para a página dinâmica, submenu “Dados para coleta” e logout condicionado a `AUTH_ENABLED`.
- `ui/streamlit_app.py:103-156`: descoberta do endereço da página pública e handoff de autenticação por token.
- `ui/revisadas_server.py:287-580`: login/logout da audiência pública, cookie, listagem/detalhe por slug ou ID e ação administrativa de irrelevância.

### Dashboard

- `ui/streamlit_app.py:605-665`: 21 indicadores: fontes, fontes ativas, municípios, municípios ativos, temas, temas ativos, palavras-chave, palavras ativas, URLs pendentes/com texto/relevantes/irrelevantes/com erro, textos extraídos, notícias, revisadas, não revisadas, score médio, execuções, execuções concluídas e execuções com erro.
- No mesmo trecho: cinco distribuições/rankings — notícias por fonte, por tipo de fonte, municípios, temas e palavras-chave.

### Agendamento, execução e logs

- `ui/scheduler_page.py:186-301`: habilitação, execução ao iniciar, limites, horários, reinício diário, horário de reinício somente leitura, estado do agendador/supervisor e salvamento da configuração.
- `ui/scheduler_page.py:304-365`: execução manual sequencial com limites, captura e exibição contínua de logs e resumo/erro.
- `ui/scheduler_page.py:368-425`: histórico com limite e detalhamento por ID, métricas, erros e resumo JSON.
- `ui/scheduler_page.py:427-448`: últimas 100 linhas do log.

### Cadastros

- `ui/streamlit_app.py:667-1039`: fontes em três abas: lista editável com inclusão, edição individual e ativação/desativação, e tipos de fonte com contagens e inclusão/edição.
- `ui/streamlit_app.py:1041-1143`: cadastro de município, ativação/desativação, filtro todos/ativos/inativos e tabela editável.
- `ui/streamlit_app.py:1145-1432`: temas e palavras-chave; inclusão, edição, ativação, exclusão, filtro por tema, peso, observação e criação implícita do tema informado.

### Validação e detalhamento

- `ui/streamlit_app.py:1786-1905`: quatro abas — A validar, Notícias relevantes, Notícias irrelevantes e Pesquisar.
- `ui/streamlit_app.py:408-478`: pendentes com seleção única, revisão/irrelevância editáveis, campos informativos e detalhe abaixo da tabela.
- `ui/streamlit_app.py:261-343`: relevantes com subtítulo, URL, score, revisada e irrelevante editáveis; resultados de pesquisa em modo de leitura.
- `ui/streamlit_app.py:1538-1641`: irrelevantes com desmarcação para reclassificar e preservação do texto.
- `ui/streamlit_app.py:1643-1784`: detalhe completo, metadados, ocorrências, texto, observação, revisão e ação de irrelevância quando permitida.
- `ui/streamlit_app.py:1907-1933`: acesso direto ao detalhe por ID e atualização de revisão/observação.

### Consulta avançada e exportações

- `ui/consulta_page.py:84-169`: filtros de texto, fonte, município, tipo, tema, score, órgão, palavra-chave, revisão, período e limite.
- `ui/consulta_page.py:358-415`: pesquisar/limpar, quatro métricas, seis rankings, visualização em tabela ou cards, edição condicionada e estados vazios.
- `ui/consulta_page.py:316-356`: seleção para detalhe, marcar revisada, atualizar observação e modo somente leitura para irrelevantes.
- `ui/consulta_page.py:277-313`: gerar e baixar CSV, JSON e HTML dos resultados.
- `ui/streamlit_app.py:1935-1967`: exportação dedicada com os filtros simples, persistência do arquivo e download.

### Página pública de revisadas

- `ui/noticias_revisadas.html:505-880`: filtros últimos 30 dias/anteriores/todas, busca local, quatro métricas, cards, texto completo, slug direto, compartilhamento/cópia, link seguro para a fonte e ação “Irrelevante” apenas para admin.
- `ui/revisadas_server.py:199-250`: consulta pública de revisadas, última validação, detalhe por ID/slug e indicador de administrador.
- Recurso pouco evidente preservado: `auth_token` no link originado do painel autentica a audiência pública e é removido da URL por redirecionamento.

## Estado e componentes especiais auditados

| Mecanismo Streamlit | Uso anterior | Substituição |
|---|---|---|
| `st.session_state[auth_ok/auth_usuario]` | sessão administrativa | cookie HttpOnly emitido pelo backend; estado visual mínimo no cliente |
| `pagina_menu` | navegação | parâmetro `view` na URL e History API |
| `mostrar_dados_coleta` | submenu | `aria-expanded`, atributo `hidden` e estado DOM |
| `consulta_*` e `consulta_executada` | filtros/resultados | parâmetros compartilháveis na URL; execução somente quando `pesquisar=1` |
| seleção das tabelas de validação | notícia ativa | estado local JavaScript e rádio acessível |
| `st.cache_resource` | inicialização única do banco | ciclo de vida da aplicação FastAPI/serviços Python |
| `st.rerun()` | refletir gravações | nova consulta da rota e re-renderização da área atual |
| `st.data_editor` | edição tabular | controles HTML nativos na tabela e gravação explícita pela API |
| `st.download_button` | download em memória | resposta HTTP `Content-Disposition`, `Blob` e link temporário local |
| placeholders/áreas de status | operação manual | job assíncrono, polling cancelável, progresso, logs incrementais e botão bloqueado |
| `st.expander` | cards/texto completo | `<details>/<summary>` nativos |
| mensagens `success/info/warning/error` | feedback | alertas no conteúdo e toasts com `aria-live` |

## Matriz funcional

Legenda: **equivalente** significa que a interface chama a mesma lógica Python pela camada HTTP, sem reproduzir regra de negócio no navegador.

| Área / recurso | Implementação HTML/JS | API / serviço Python | Estado |
|---|---|---|---|
| Login administrativo opcional | `templates/index.html`; `static/js/app.js` (`bootstrap`, `bindAuthEvents`) | `GET /api/auth/status`, `POST /api/auth/login`, `GET /api/auth/me` | ✅ Equivalente |
| Logout apenas quando autenticação está ativa | `static/js/app.js` (`bootstrap`) | `POST /api/auth/logout` | ✅ Equivalente |
| Login/logout da página pública | `templates/login.html`; `static/js/login.js`; ação Entrar/Sair em `reviewed.js` | `POST /api/auth/login` com audiência `dynamic`; `/login`; `/logout` | ✅ Equivalente |
| Handoff autenticado para revisadas | link público e backend mantém `auth_token`/cookie | `GET /noticias-revisadas[/{id|slug}]?auth_token=...` | ✅ Equivalente |
| Menu principal e submenu de cadastros | sidebar responsiva, menu móvel e `view` na URL | páginas servidas por `GET /` | ✅ Equivalente |
| Dashboard: 21 indicadores | `renderDashboard` em `static/js/app.js` | `GET /api/dashboard` → `resumo_banco` | ✅ Equivalente |
| Dashboard: 5 rankings | `rankingCard`/`renderDashboard` | `GET /api/dashboard` | ✅ Equivalente |
| Estado do agendador independente | `schedulerStatusNode` | `GET /api/agendador/status` | ✅ Equivalente |
| Estado do supervisor e serviços | `supervisorStatus` | `GET /api/agendador/status` | ✅ Equivalente |
| Configuração do agendador | formulário com checkboxes, limites e horários | `GET/PUT /api/agendador/configuracao` → configuração existente | ✅ Equivalente |
| Execução manual completa | `startManualJob`/`pollManualJob`; sem bloquear a UI | `POST /api/monitoramento/jobs`; `GET /api/monitoramento/jobs/{id}` | ✅ Equivalente |
| Log incremental da execução | visualizador com cursor `desde/proximo` | `GET /api/monitoramento/jobs/{id}/logs` | ✅ Equivalente |
| Prevenção de execução concorrente | botão ocupado + resposta 409 exibida | gerenciador Python de job com uma execução ativa | ✅ Equivalente |
| Histórico de execuções | tabela, limite, atualização e botão Abrir | `GET /api/execucoes` | ✅ Equivalente |
| Detalhe da execução, erros e resumo | dialog acessível | `GET /api/execucoes/{id}` | ✅ Equivalente |
| Logs recentes | painel monoespaçado de 100 linhas | `GET /api/logs?limite=100` | ✅ Equivalente |
| Fontes: listar/editar/incluir | aba Lista, edição tabular e aba Editar fonte | `GET/POST/PUT /api/fontes` | ✅ Equivalente |
| Fontes: ativar/desativar | controles na tabela e edição individual | `PATCH /api/fontes/{id}/status` | ✅ Equivalente |
| Tipos de fonte | aba Tipos, contagens, inclusão e edição | `GET/POST/PUT /api/tipos-fonte` | ✅ Equivalente |
| Municípios: criar/editar/filtrar | formulário, tabela e filtro todos/ativos/inativos | `GET/POST/PUT /api/municipios` | ✅ Equivalente |
| Municípios: ativar/desativar | seletor de ação e checkbox tabular | `PATCH /api/municipios/{id}/status` | ✅ Equivalente |
| Temas: criar/editar/ativar/excluir | tabela com confirmação apenas na exclusão | `GET/POST/PUT/DELETE /api/temas` | ✅ Equivalente |
| Palavras-chave: filtro e CRUD | tabela com tema, termo, peso, ativo, observação e exclusão | `GET/POST/PUT/DELETE /api/palavras-chave` | ✅ Equivalente |
| Validação: pendentes | seleção única, revisão/irrelevância, detalhe e feedback | `GET /api/validacao/pendentes`; `PATCH/POST /api/noticias/...` | ✅ Equivalente |
| Validação: detalhe pendente | metadados, resumo, texto, ocorrências, observação e ações | `GET /api/noticias/{id}`; revisão/irrelevância | ✅ Equivalente |
| Validação: relevantes editáveis | tabela de subtítulo, URL, score, revisão e irrelevância | `GET /api/validacao/relevantes`; `PATCH /api/noticias/{id}` | ✅ Equivalente |
| Validação: irrelevantes/reclassificação | desmarcar e salvar; texto original preservado | `GET /api/validacao/irrelevantes`; `POST /api/textos/{id}/reclassificar` | ✅ Equivalente |
| Validação: pesquisa simples | filtros simples, período, limite e tabela somente leitura | `GET /api/noticias` | ✅ Equivalente |
| Detalhe direto por ID | área “Detalhar notícia”, formulário e revisão/observação | `GET/PATCH /api/noticias/{id}` | ✅ Equivalente |
| Consulta avançada: filtros | formulário; filtros persistidos na URL | `GET /api/opcoes`; `GET /api/noticias` | ✅ Equivalente |
| Consulta avançada: indicadores/rankings | 4 métricas e 6 rankings | estatísticas devolvidas por `GET /api/noticias` | ✅ Equivalente |
| Consulta avançada: tabela/cards | seletor de modo, edição ou somente leitura | `GET/PATCH /api/noticias` | ✅ Equivalente |
| Consulta: detalhe/revisão/observação | seletor, texto completo destacado e duas ações separadas | `GET /api/noticias`; `PATCH /api/noticias/{id}/revisao` | ✅ Equivalente |
| Exportação nos resultados | gerar ou baixar CSV/JSON/HTML | `POST /api/exportacoes` → `services/export_service.py` | ✅ Equivalente |
| Exportação dedicada | filtros simples, formato, gerar e baixar | `POST /api/exportacoes` | ✅ Equivalente |
| Página Ajuda | fluxo e comandos CLI preservados | conteúdo estático da interface | ✅ Equivalente |
| Revisadas: recentes/anteriores/todas | botões acessíveis e filtragem local | `GET /api/noticias-revisadas` | ✅ Equivalente |
| Revisadas: busca e métricas | busca normalizada + exibidas/recentes/anteriores/total | `GET /api/noticias-revisadas` | ✅ Equivalente |
| Revisadas: cards e texto completo | cards responsivos, toggle e link HTTP(S) validado | `GET /api/noticias-revisadas` | ✅ Equivalente |
| Revisada compartilhada por slug/ID | rota direta abre e destaca o texto completo | `GET /noticias-revisadas/{slug|id}` | ✅ Equivalente |
| Compartilhar/copiar | dialog, URL canônica e Clipboard API com fallback | estado local; nenhuma regra de negócio duplicada | ✅ Equivalente |
| Revisada: marcar irrelevante como admin | botão condicionado a `admin`, confirmação e bloqueio de duplo clique | `POST /api/noticias-revisadas/{id}/irrelevante` | ✅ Equivalente |
| Erros, vazios e carregamento | alertas/toasts, skeleton de operação, `aria-busy`, botões ocupados | envelope HTTP consistente e logs do servidor | ✅ Equivalente |
| Desktop, tablet e celular | breakpoints em `app.css`, `reviewed.css` e `login.css` | sem etapa de build ou CDN | ✅ Equivalente |
| Navegação por teclado e leitores de tela | skip links, labels, foco, dialogs, ARIA e contraste | HTML5 semântico | ✅ Equivalente |

## Contrato do frontend

- Resposta JSON normal: `{ "ok": true, "data": ... }`; respostas públicas legadas sem envelope também são aceitas pelo cliente.
- Erro: `{ "ok": false, "error": { "code": "...", "message": "...", "details": ... } }`.
- Exportação: `POST /api/exportacoes` recebe `{ formato, filtros, salvar }` e responde com o arquivo e `Content-Disposition`.
- Todos os parâmetros de URL passam por `URLSearchParams`; IDs/segmentos passam por `encodeURIComponent`.
- Dados recebidos nunca são inseridos como HTML. `textContent`/nós DOM são usados em tabelas, cards, mensagens, logs e detalhes.
- Links externos só são habilitados para URLs HTTP(S). Downloads são apenas os blobs devolvidos pela rota de exportação, sem caminho arbitrário fornecido pelo cliente.
- O `AbortSignal` da área atual é encaminhado a todas as consultas relevantes para cancelar chamadas e polling ao navegar.

## Arquivos da nova interface

- `templates/index.html`: shell administrativo e dialogs.
- `templates/reviewed.html`: página pública de notícias revisadas.
- `templates/login.html`: login isolado da audiência pública.
- `static/css/app.css`, `reviewed.css`, `login.css`: apresentação responsiva e acessível.
- `static/js/api.js`: única camada HTTP do navegador.
- `static/js/ui.js`: componentes DOM seguros e utilitários visuais.
- `static/js/app.js`: fluxos administrativos.
- `static/js/reviewed.js`: filtros, cards, compartilhamento e ação administrativa pública.
- `static/js/login.js`: autenticação da audiência pública.
