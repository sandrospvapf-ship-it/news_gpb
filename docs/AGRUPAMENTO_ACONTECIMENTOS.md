# Agrupamento de coberturas do mesmo acontecimento

A extração preserva cada URL, fonte, texto e data. Depois de salvar o texto,
o sistema procura coberturas anteriores. A validação repete essa tentativa
caso o agrupamento tenha falhado durante a extração. Uma falha nessa etapa
não interrompe a classificação individual.

## Comparação

- Busca publicações em uma janela de 30 dias para cada lado da data da matéria.
  Quando identifica um nome de operação, amplia a janela para 180 dias.
- Compara até 150 candidatos com maior sobreposição de termos do título;
  hashes iguais também são candidatos, independentemente da janela.
- Usa semelhança de vocabulário do título, subtítulo e primeiros 1.800 caracteres
  do corpo, além de municípios monitorados, nomes, operações, quantidades e
  datas explícitas no formato dia/mês/ano. Identidade de corpo considera o
  conteúdo completo antes de chamadas relacionadas conhecidas.
- Somente corpos idênticos ou evidências fortes de repetição são agrupados
  automaticamente. Redações muito diferentes podem passar sem vínculo.
- Datas diferentes de publicação são aceitas. Nas comparações aproximadas,
  publicações com mais de sete dias de diferença exigem uma data explícita
  coincidente para serem reunidas automaticamente; caso contrário, ficam como
  sugestão. Datas ou quantidades divergentes impedem essa reunião automática.
- Mudanças reconhecidas de etapa (investigação, denúncia, julgamento, soltura,
  defesa) produzem possíveis desdobramentos, que permanecem na fila.

É uma heurística local e conservadora, sem modelos de linguagem, embeddings,
serviços externos ou custos de API. Não compreende todas as datas em linguagem
natural nem garante reconhecer todos os desdobramentos. As regras deverão ser
calibradas com as decisões de confirmação e separação.

## Validação

Na aba **A validar**, as repetições fortes são reunidas em uma linha. Se o grupo
já tem uma notícia revisada, suas novas coberturas repetidas ficam disponíveis
pela opção **Exibir coberturas repetidas**. Sugestões e possíveis desdobramentos
continuam visíveis individualmente.

A coluna **Acontecimento** abre as fontes, datas, URLs, textos preservados e a
justificativa do vínculo. No topo do popup há duas ações para o conjunto:
**Marcar como revisada** e **Marcar como irrelevante**. Todas as notícias não
marcadas com **Separar deste acontecimento** são confirmadas como o mesmo fato
ao salvar uma dessas ações. Fechar o popup sem salvar não muda nada.

Ao revisar, é obrigatório escolher qual cobertura aparecerá na página de
notícias revisadas. Todas as incluídas são marcadas como revisadas, mas somente
a escolhida é exibida nessa página, inclusive no acesso por ID ou slug.
As demais continuam preservadas e acessíveis nas coberturas e na validação.
Na página de notícias revisadas, abaixo dos botões principais, a linha
**Mesmo fato em outras fontes** oferece botões **Ver em [fonte]** para as
coberturas confirmadas e relevantes de outras fontes. A mesma linha aparece
no link direto da notícia. Sugestões, separações e descartes são excluídos.
Ao marcar como irrelevante, todas as incluídas são retiradas das notícias e
seus textos são preservados na lista de irrelevantes. As notícias separadas
ficam fora da decisão. A separação impede o vínculo automático futuro.

O salvamento é atômico: se ocorrer uma falha, nenhuma parte da decisão é
aplicada. Se o conjunto exibido mudou desde a abertura, o sistema solicita
reabri-lo antes de salvar. A escolha da publicação fica na tabela adicional
`publicacoes_acontecimentos`, criada na inicialização normal.
Se o deduplicador antigo por hash não tiver criado uma notícia para essa URL,
a separação devolve a cobertura como notícia pendente, sem herdar revisão.

As marcações diretamente na tabela continuam individuais. A aba de relevantes,
as consultas e as exportações preservam seus registros individuais. A paginação
e a seleção em massa continuam restritas às linhas exibidas.

## Ativação e acervo

A inicialização normal cria a tabela adicional `vinculos_acontecimentos` sem
alterar as colunas ou marcações existentes. Para analisar o acervo:

```powershell
.\.venv\Scripts\python.exe -m scripts.group_existing_news
```

Para criar a tabela e persistir os vínculos do acervo existente:

```powershell
.\.venv\Scripts\python.exe -m scripts.group_existing_news --aplicar
```

O limite padrão é de 1.000 notícias, alterável com `--limite`. A simulação não
persiste vínculos nem cria tabelas. A aplicação é idempotente, preserva textos,
classificações e separações manuais. Reinicie o servidor e o agendador em uso
para carregar o código novo.
