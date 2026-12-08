from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database.db import Base
from database.models import Fonte, MunicipioMonitorado, Noticia, TextoExtraido, UrlProcessada
from services.event_grouping_service import (
    agrupar_texto, comparar_perfis, confirmar_cobertura, criar_perfil,
    detalhe_acontecimento, separar_texto,
)
from services.web_admin_service import obter_fila_validacao

TITULO = "Operação Terra Prometida apreende 20 armas em Guarapuava"
CORPO = (
    "A operação Terra Prometida foi realizada em Guarapuava contra uma organização criminosa. "
    "Os agentes cumpriram mandados em residências e apreenderam 20 armas. "
    "O delegado Carlos Almeida informou que a investigação começou após denúncias de moradores. "
    "As provas e os equipamentos foram encaminhados para perícia. Os investigados serão ouvidos pela autoridade responsável."
)
DATA = datetime(2026, 11, 10, 12)


def perfil(titulo=TITULO, corpo=CORPO, dias=0):
    return criar_perfil(SimpleNamespace(titulo=titulo, subtitulo=None, texto=corpo,
                        texto_limpo=None, data_publicacao=DATA+timedelta(days=dias)), ["guarapuava", "pato branco"])


def test_coberturas_em_datas_distintas_e_redacoes_proximas():
    resultado = comparar_perfis(perfil(), perfil(
        "Em Guarapuava, operação Terra Prometida apreende 20 armas",
        CORPO.replace("Os agentes", "Os policiais").replace("realizada", "deflagrada"), dias=3))
    assert resultado[0] == "duplicada"


def test_mesmo_assunto_e_municipio_nao_bastam():
    outro = perfil("Polícia apreende drogas em Guarapuava",
        "Uma equipe abordou um motorista no bairro Industrial e encontrou maconha no carro. "
        "O condutor de 25 anos foi levado à delegacia e o automóvel foi apreendido. " * 2)
    resultado = comparar_perfis(perfil(), outro)
    assert resultado is None or resultado[0] != "duplicada"


def test_desdobramento_judicial_nao_e_ocultado():
    resultado = comparar_perfis(perfil(), perfil("Justiça condena investigados da Operação Terra Prometida em Guarapuava"))
    assert resultado[0] == "desdobramento"


@pytest.mark.parametrize("alteracao", ["data", "quantidade", "publicacao_distante"])
def test_dados_divergentes_exigem_conferencia(alteracao):
    a = perfil(corpo=CORPO + " Fato ocorrido em 10/11/2026.")
    b = perfil(corpo=CORPO.replace("20 armas", "21 armas") + " Fato ocorrido em 11/11/2026.") if alteracao == "quantidade" else (
        perfil(corpo=CORPO + " Fato ocorrido em 12/11/2026.") if alteracao == "data" else
        perfil(corpo=CORPO.replace("Os agentes", "Os policiais"), dias=20))
    resultado = comparar_perfis(a, b)
    assert resultado is None or resultado[0] != "duplicada"


def test_rodape_nao_cria_semelhanca_de_fatos():
    a = perfil("Acidente em Pato Branco", "Um veículo atingiu uma árvore e deixou duas pessoas feridas. " * 5 + " ARTIGOS RELACIONADOS " + CORPO)
    resultado = comparar_perfis(a, perfil())
    assert resultado is None or resultado[0] != "duplicada"


def test_quantidade_nova_no_titulo_nao_e_ocultada_mesmo_com_corpo_igual():
    resultado = comparar_perfis(perfil(), perfil(TITULO.replace("20 armas", "50 armas")))
    assert resultado is None or resultado[0] != "duplicada"


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(MunicipioMonitorado(nome="Guarapuava", nome_normalizado="guarapuava", estado="PR", ativo=True))
        s.commit()
        yield s
    engine.dispose()


def inserir(session, *, titulo=TITULO, corpo=CORPO, dias=0, revisada=False, noticia=True, status="processada_relevante"):
    i = session.query(TextoExtraido).count()+1
    f = Fonte(nome=f"Fonte {i}", tipo_fonte="jornalistica", dominio=f"fonte{i}.test", base_url=f"https://fonte{i}.test")
    session.add(f); session.flush()
    u = UrlProcessada(fonte_id=f.id, url=f"https://fonte{i}.test/artigo", status=status)
    session.add(u); session.flush()
    t = TextoExtraido(fonte_id=f.id, url_processada_id=u.id, url=u.url, titulo=titulo,
                     texto=corpo, hash_conteudo=f"hash{i}", data_publicacao=DATA+timedelta(days=dias))
    session.add(t); session.flush()
    if noticia:
        session.add(Noticia(fonte_id=f.id, url=u.url, titulo=titulo, texto=corpo,
                           texto_extraido_id=t.id, url_processada_id=u.id, revisada=revisada))
    session.commit()
    return t


def test_fila_reune_fontes_preserva_edicoes_e_separacao(session):
    a = inserir(session)
    b = inserir(session, dias=3)
    v = agrupar_texto(session, b)
    assert v.tipo == "duplicada"
    assert v.principal_texto_id == a.id
    assert len(obter_fila_validacao(session)["items"]) == 1
    completa = obter_fila_validacao(session, incluir_coberturas=True)
    assert completa["total_noticias"] == 2
    assert completa["coberturas_agrupadas"] == 1
    assert len(completa["items"]) == 2
    detalhe = detalhe_acontecimento(session, b.id)
    assert len(detalhe["items"]) == 2
    assert {r['fonte'] for r in detalhe['items']} == {'Fonte 1', 'Fonte 2'}
    separar_texto(session, b.id)
    assert agrupar_texto(session, b).tipo == "separada"
    assert len(obter_fila_validacao(session)["items"]) == 2
    assert session.query(Noticia).filter_by(revisada=True).count() == 0
    assert session.query(TextoExtraido).count() == 2


def test_cobertura_de_revisada_fica_acessivel_sem_herdar_marcacao(session):
    inserir(session, revisada=True)
    b = inserir(session, dias=2)
    agrupar_texto(session, b)
    assert obter_fila_validacao(session)["items"] == []
    assert len(obter_fila_validacao(session, incluir_coberturas=True)["items"]) == 1
    assert session.query(Noticia).filter_by(texto_extraido_id=b.id).one().revisada is False


def test_desdobramento_fica_na_fila_e_pode_ser_confirmado(session):
    inserir(session)
    b = inserir(session, titulo="Justiça condena investigados da Operação Terra Prometida em Guarapuava", dias=15)
    assert agrupar_texto(session, b).tipo == "desdobramento"
    assert len(obter_fila_validacao(session)["items"]) == 2
    confirmar_cobertura(session, b.id)
    assert len(obter_fila_validacao(session)["items"]) == 1


def test_nao_propaga_semelhanca_por_cadeia(session):
    a = inserir(session)
    b = inserir(session, dias=1)
    c = inserir(session, dias=2)
    agrupar_texto(session, b)
    vinculo = agrupar_texto(session, c)
    assert vinculo.principal_texto_id == a.id


def test_corpo_identico_preservado_mesmo_sem_noticia(session):
    a = inserir(session)
    b = inserir(session, noticia=False, dias=2)
    agrupar_texto(session, b)
    assert len(detalhe_acontecimento(session, a.id)["items"]) == 2
    separar_texto(session, b.id)
    assert session.query(Noticia).filter_by(texto_extraido_id=b.id).one().revisada is False
    assert obter_fila_validacao(session)["total"] == 2


def test_simulacao_nao_persiste_vinculo(session):
    from database.models import VinculoAcontecimento
    inserir(session)
    b = inserir(session, dias=1)
    assert agrupar_texto(session, b, persistir=False).tipo == "duplicada"
    assert session.query(VinculoAcontecimento).count() == 0


def test_sugestao_com_coberturas_nao_perde_fontes_ao_confirmar(session):
    a = inserir(session)
    b = inserir(session, titulo="Justiça condena investigados da Operação Terra Prometida em Guarapuava", dias=15)
    agrupar_texto(session, b)
    c = inserir(session, titulo=b.titulo, dias=16)
    assert agrupar_texto(session, c).principal_texto_id == b.id
    assert {r['texto_id'] for r in detalhe_acontecimento(session, b.id)['items']} == {a.id, b.id, c.id}
    confirmar_cobertura(session, b.id)
    assert obter_fila_validacao(session)['total'] == 1
    assert len(detalhe_acontecimento(session, c.id)['items']) == 3


def test_operacao_identificada_busca_publicacao_mais_antiga(session):
    inserir(session)
    b = inserir(session, titulo="Justiça condena investigados da Operação Terra Prometida em Guarapuava", dias=70)
    assert agrupar_texto(session, b).tipo == "desdobramento"


def test_fonte_descartada_nao_oculta_nova_noticia(session):
    inserir(session, status="processada_irrelevante", noticia=False)
    b = inserir(session, dias=2)
    assert agrupar_texto(session, b) is None
    assert len(obter_fila_validacao(session)["items"]) == 1


def test_grupo_detalhe_texto_inexistente(session):
    with pytest.raises(ValueError, match="nao encontrado"):
        detalhe_acontecimento(session, 9999)


def test_rotas_grupo_e_separacao(session):
    from fastapi.testclient import TestClient
    from web.app import create_app
    from web.dependencies import get_db, require_user

    a = inserir(session)
    b = inserir(session, dias=3)
    agrupar_texto(session, b)
    app = create_app(initialize_database=False)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[require_user] = lambda: "teste"
    with TestClient(app) as client:
        fila = client.get('/api/validacao/pendentes').json()['data']
        assert fila['total'] == 1
        assert fila['coberturas_agrupadas'] == 1
        assert client.get('/api/validacao/pendentes?incluir_coberturas=true').json()['data']['total'] == 2
        grupo = client.get(f'/api/textos/{a.id}/acontecimento').json()['data']
        assert len(grupo['items']) == 2
        assert client.post(f'/api/textos/{b.id}/acontecimento/separar').status_code == 200
        assert client.get('/api/validacao/pendentes').json()['data']['total'] == 2
        assert client.get('/api/textos/999999/acontecimento').status_code == 404
        assert client.post(f'/api/textos/{b.id}/acontecimento/confirmar').status_code == 400


def test_extracao_agrupa_antes_da_validacao(session, monkeypatch):
    from services import extraction_service as extracao

    a = inserir(session)
    b = inserir(session, dias=2, noticia=False, status="pendente")
    session.delete(b)
    session.commit()
    url = session.query(UrlProcessada).order_by(UrlProcessada.id.desc()).first()
    monkeypatch.setattr(extracao, 'obter_config_requisicao', lambda: {'sleep_seconds': 0})
    monkeypatch.setattr(extracao, '_url_pendente_parece_noticia', lambda _: True)
    monkeypatch.setattr(extracao, 'baixar_html', lambda _: '<article>teste</article>')
    monkeypatch.setattr(extracao, 'extrair_artigo_de_html', lambda *_: {
        'titulo': TITULO, 'texto': CORPO, 'data_publicacao': DATA+timedelta(days=2)})
    resultado = extracao.extrair_texto_url(session, url)
    assert resultado['sucesso'] is True
    assert resultado['agrupamento'] == 'duplicada'
    assert session.query(Noticia).count() == 1
    assert len(detalhe_acontecimento(session, a.id)['items']) == 2


def decidir(session, aberto, itens, acao="revisada", separados=(), representante=None):
    from services.event_grouping_service import decidir_acontecimento
    return decidir_acontecimento(session, aberto.id, acao=acao, textos_ids=[t.id for t in itens],
        separados_ids=[t.id for t in separados], representante_texto_id=representante.id if representante else None)


def test_revisao_conjunto_confirma_sugestao_e_publica_somente_escolhida(session):
    from services.reviewed_news_service import listar_noticias_revisadas, obter_noticia_revisada
    a = inserir(session)
    b = inserir(session, titulo="Justiça condena investigados da Operação Terra Prometida em Guarapuava", dias=1)
    agrupar_texto(session, b)
    decidir(session, b, [a, b], representante=b)
    assert session.query(Noticia).filter_by(revisada=True).count() == 2
    publicadas = listar_noticias_revisadas(session)['noticias']
    assert len(publicadas) == 1
    assert publicadas[0]['url'] == b.url
    na = session.query(Noticia).filter_by(texto_extraido_id=a.id).one()
    assert obter_noticia_revisada(session, na.id) is None
    assert detalhe_acontecimento(session, b.id)['representante_texto_id'] == b.id
    assert obter_fila_validacao(session)['total'] == 0


def test_separadas_nao_recebem_decisao_e_raiz_pode_ser_separada(session):
    from services.reviewed_news_service import listar_noticias_revisadas
    a = inserir(session)
    b = inserir(session, dias=1)
    c = inserir(session, dias=2)
    agrupar_texto(session, b)
    agrupar_texto(session, c)
    decidir(session, b, [a,b,c], separados=[a], representante=c)
    assert session.query(Noticia).filter_by(texto_extraido_id=a.id).one().revisada is False
    assert agrupar_texto(session, a).tipo == 'separada'
    assert [r['url'] for r in listar_noticias_revisadas(session)['noticias']] == [c.url]
    assert obter_fila_validacao(session)['total'] == 1


def test_irrelevante_descarta_incluidas_inclusive_sem_noticia_e_preserva_textos(session):
    a = inserir(session, revisada=True)
    b = inserir(session, dias=1, noticia=False)
    c = inserir(session, dias=2)
    agrupar_texto(session, b)
    agrupar_texto(session, c)
    decidir(session, c, [a,b,c], acao='irrelevante', separados=[c])
    assert session.query(TextoExtraido).count() == 3
    assert session.query(Noticia).count() == 1
    assert a.url_processada.status == b.url_processada.status == 'processada_irrelevante'
    assert c.url_processada.status == 'processada_relevante'
    assert session.query(Noticia).one().texto_extraido_id == c.id


def test_cobertura_sem_registro_pode_ser_escolhida_e_escolha_pode_mudar(session):
    from services.reviewed_news_service import listar_noticias_revisadas
    a = inserir(session)
    b = inserir(session, noticia=False, dias=1)
    agrupar_texto(session, b)
    decidir(session, b, [a,b], representante=b)
    assert session.query(Noticia).count() == 2
    assert [r['url'] for r in listar_noticias_revisadas(session)['noticias']] == [b.url]
    decidir(session, b, [a,b], representante=a)
    assert [r['url'] for r in listar_noticias_revisadas(session)['noticias']] == [a.url]
    decidir(session, b, [a,b], acao='irrelevante')
    assert listar_noticias_revisadas(session)['total'] == 0


@pytest.mark.parametrize('erro', ['sem_escolha','escolha_separada','todas_separadas','fora_grupo','grupo_desatualizado'])
def test_decisao_invalida_nao_muda_nada(session, erro):
    a = inserir(session)
    b = inserir(session, dias=1)
    agrupar_texto(session, b)
    itens = [a,b] if erro != 'grupo_desatualizado' else [a]
    separados = [b] if erro == 'escolha_separada' else ([a,b] if erro == 'todas_separadas' else [])
    representante = None if erro == 'sem_escolha' else b
    if erro == 'fora_grupo':
        externo = inserir(session, titulo='Outro assunto', corpo='outro texto '*30, dias=80)
        separados = [externo]
    with pytest.raises(ValueError):
        decidir(session, b, itens, separados=separados, representante=representante)
    assert session.query(Noticia).filter_by(revisada=True).count() == 0
    assert a.url_processada.status == b.url_processada.status == 'processada_relevante'


def test_falha_no_meio_da_decisao_reverte_todo_conjunto(session):
    a = inserir(session)
    b = inserir(session, dias=1)
    agrupar_texto(session, b)
    # Simula uma falha ao salvar o segundo membro depois de editar o primeiro.
    from sqlalchemy import event
    from database.models import PublicacaoAcontecimento
    def falhar(*_):
        raise RuntimeError('falha simulada')
    event.listen(PublicacaoAcontecimento, 'before_insert', falhar)
    try:
        with pytest.raises(RuntimeError, match='simulada'):
            decidir(session, b, [a,b], representante=b)
    finally:
        event.remove(PublicacaoAcontecimento, 'before_insert', falhar)
    assert session.query(Noticia).filter_by(revisada=True).count() == 0
    assert session.query(PublicacaoAcontecimento).count() == 0


def test_separacao_de_texto_sem_noticia_devolve_validacao_individual(session):
    a = inserir(session)
    b = inserir(session, dias=1, noticia=False)
    agrupar_texto(session, b)
    decidir(session, a, [a,b], separados=[b], representante=a)
    assert session.query(Noticia).filter_by(texto_extraido_id=b.id).one().revisada is False
    assert obter_fila_validacao(session)['total'] == 1


def test_endpoint_decisao_conjunto(session):
    from fastapi.testclient import TestClient
    from web.app import create_app
    from web.dependencies import get_db, require_user
    from services.reviewed_news_service import listar_noticias_revisadas
    a = inserir(session)
    b = inserir(session, dias=1, noticia=False)
    b.hash_conteudo = a.hash_conteudo
    session.commit()
    agrupar_texto(session, b)
    app = create_app(initialize_database=False)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[require_user] = lambda: 'teste'
    with TestClient(app) as client:
        url = f'/api/textos/{b.id}/acontecimento/decisao'
        base = {'textos_ids': [a.id,b.id], 'separados_ids': [], 'acao':'revisada'}
        assert client.post(url, json=base).status_code == 400
        response = client.post(url, json={**base, 'representante_texto_id': b.id})
        assert response.status_code == 200
        assert response.json()['data']['total'] == 2
        assert listar_noticias_revisadas(session)['noticias'][0]['url'] == b.url
        assert client.post(url, json={**base, 'acao':'irrelevante'}).status_code == 200
        assert session.query(Noticia).count() == 0


def test_revisadas_incluem_links_confirmados_de_outras_fontes(session):
    from services.reviewed_news_service import listar_noticias_revisadas, obter_noticia_revisada
    a = inserir(session)
    b = inserir(session, dias=1, noticia=False)
    c = inserir(session, dias=2)
    agrupar_texto(session, b)
    agrupar_texto(session, c)
    decidir(session, a, [a,b,c], representante=b)
    lista = listar_noticias_revisadas(session)['noticias']
    assert len(lista) == 1
    assert {f['url'] for f in lista[0]['outras_fontes']} == {a.url,c.url}
    assert lista[0]['outras_fontes'][0]['fonte'] == 'Fonte 1'
    detalhe = obter_noticia_revisada(session, lista[0]['id'])['noticia']
    assert detalhe['outras_fontes'] == lista[0]['outras_fontes']


def test_links_excluem_sugestoes_separadas_descartadas_e_url_insegura(session):
    from services.reviewed_news_service import listar_noticias_revisadas
    a = inserir(session, revisada=True)
    b = inserir(session, dias=1, noticia=False)
    c = inserir(session, dias=2, noticia=False)
    d = inserir(session, dias=3, noticia=False)
    e = inserir(session, dias=4, noticia=False)
    f = inserir(session, titulo='Justiça condena investigados da Operação Terra Prometida em Guarapuava', dias=5)
    for t in [b,c,d,e,f]:
        agrupar_texto(session,t)
    separar_texto(session,b.id)
    c.url_processada.status = 'processada_irrelevante'
    d.url = 'javascript:alert(1)'
    e.fonte_id = a.fonte_id
    session.commit()
    noticia = next(r for r in listar_noticias_revisadas(session)['noticias'] if r['url'] == a.url)
    assert noticia['outras_fontes'] == []


def test_links_de_cobertura_sem_registro_noticia(session):
    from services.reviewed_news_service import listar_noticias_revisadas
    a = inserir(session, revisada=True)
    b = inserir(session, dias=1, noticia=False)
    agrupar_texto(session,b)
    assert listar_noticias_revisadas(session)['noticias'][0]['outras_fontes'] == [
        {'fonte':'Fonte 2','url':b.url,'titulo':b.titulo}]
