from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from database.db import Base


class TimestampMixin:
    """Campos de auditoria usados pelas tabelas principais."""

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )


class TipoFonte(TimestampMixin, Base):
    __tablename__ = "tipos_fonte"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(100), nullable=False, unique=True, index=True)
    ativo = Column(Boolean, default=True, nullable=False, index=True)


class Fonte(TimestampMixin, Base):
    __tablename__ = "fontes"
    __table_args__ = (
        UniqueConstraint("nome", "dominio", name="uq_fontes_nome_dominio"),
    )

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(255), nullable=False, index=True)
    tipo_fonte = Column(String(50), nullable=False)
    orgao = Column(String(255), nullable=True)
    dominio = Column(String(255), nullable=False, index=True)
    base_url = Column(String(500), nullable=False)
    ativo = Column(Boolean, default=True, nullable=False)
    prioridade = Column(String(50), default="normal", nullable=False)
    confiabilidade_fonte = Column(String(50), nullable=True)

    noticias = relationship(
        "Noticia",
        back_populates="fonte",
        cascade="all, delete-orphan",
    )
    textos_extraidos = relationship(
        "TextoExtraido",
        back_populates="fonte",
        cascade="all, delete-orphan",
    )
    urls_processadas = relationship(
        "UrlProcessada",
        back_populates="fonte",
        cascade="all, delete-orphan",
    )


class UrlProcessada(TimestampMixin, Base):
    __tablename__ = "urls_processadas"

    id = Column(Integer, primary_key=True, index=True)
    fonte_id = Column(Integer, ForeignKey("fontes.id"), nullable=False, index=True)
    url = Column(String(1000), nullable=False, unique=True, index=True)
    # Status: pendente, texto_extraido, processada_relevante, processada_irrelevante, erro.
    status = Column(String(50), nullable=False, index=True)
    motivo_descarte = Column(Text, nullable=True)
    data_primeira_coleta = Column(DateTime, default=datetime.utcnow, nullable=False)
    data_ultima_verificacao = Column(DateTime, default=datetime.utcnow, nullable=False)
    erro = Column(Text, nullable=True)

    fonte = relationship("Fonte", back_populates="urls_processadas")
    texto_extraido = relationship(
        "TextoExtraido",
        back_populates="url_processada",
        uselist=False,
    )
    noticia = relationship(
        "Noticia",
        back_populates="url_processada",
        uselist=False,
    )


class Noticia(TimestampMixin, Base):
    __tablename__ = "noticias"

    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String(200), nullable=True, unique=True, index=True)
    fonte_id = Column(Integer, ForeignKey("fontes.id"), nullable=False, index=True)
    url = Column(String(1000), nullable=False, unique=True, index=True)
    titulo = Column(String(500), nullable=True)
    subtitulo = Column(Text, nullable=True)
    autor = Column(Text, nullable=True)
    data_publicacao = Column(DateTime, nullable=True, index=True)
    data_coleta = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    texto = Column(Text, nullable=True)
    municipios_encontrados = Column(Text, nullable=True)
    temas_encontrados = Column(Text, nullable=True)
    palavras_chave_encontradas = Column(Text, nullable=True)
    hash_conteudo = Column(String(128), nullable=True, index=True)
    tipo_fonte = Column(String(50), nullable=True)
    orgao_oficial = Column(String(255), nullable=True)
    confiabilidade_fonte = Column(String(50), nullable=True)
    texto_resumo = Column(Text, nullable=True)
    texto_tamanho = Column(Integer, nullable=True)
    url_processada_id = Column(
        Integer,
        ForeignKey("urls_processadas.id"),
        nullable=True,
        index=True,
    )
    texto_extraido_id = Column(
        Integer,
        ForeignKey("textos_extraidos.id"),
        nullable=True,
        index=True,
    )
    quantidade_municipios = Column(Integer, default=0, nullable=False)
    quantidade_temas = Column(Integer, default=0, nullable=False)
    quantidade_palavras_chave = Column(Integer, default=0, nullable=False)
    score_relevancia = Column(Integer, default=0, nullable=False, index=True)
    revisada = Column(Boolean, default=False, nullable=False, index=True)
    observacao = Column(Text, nullable=True)

    fonte = relationship("Fonte", back_populates="noticias")
    url_processada = relationship("UrlProcessada", back_populates="noticia")
    texto_extraido = relationship("TextoExtraido", back_populates="noticia")
    ocorrencias = relationship(
        "OcorrenciaTermoNoticia",
        back_populates="noticia",
        cascade="all, delete-orphan",
    )


class TextoExtraido(TimestampMixin, Base):
    __tablename__ = "textos_extraidos"

    id = Column(Integer, primary_key=True, index=True)
    url_processada_id = Column(
        Integer,
        ForeignKey("urls_processadas.id"),
        nullable=False,
        index=True,
    )
    fonte_id = Column(Integer, ForeignKey("fontes.id"), nullable=False, index=True)
    url = Column(String(1000), nullable=False, unique=True, index=True)
    titulo = Column(String(500), nullable=True)
    subtitulo = Column(Text, nullable=True)
    autor = Column(Text, nullable=True)
    data_publicacao = Column(DateTime, nullable=True, index=True)
    texto = Column(Text, nullable=False)
    texto_limpo = Column(Text, nullable=True)
    html_tamanho = Column(Integer, nullable=True)
    texto_tamanho = Column(Integer, nullable=True)
    metodo_extracao = Column(String(50), nullable=True)
    hash_conteudo = Column(String(128), nullable=False, index=True)
    erro_extracao = Column(Text, nullable=True)

    fonte = relationship("Fonte", back_populates="textos_extraidos")
    url_processada = relationship("UrlProcessada", back_populates="texto_extraido")
    noticia = relationship(
        "Noticia",
        back_populates="texto_extraido",
        uselist=False,
    )


class VinculoAcontecimento(TimestampMixin, Base):
    """Agrupamento reversivel; nunca substitui a classificacao editorial."""

    __tablename__ = "vinculos_acontecimentos"

    texto_id = Column(Integer, ForeignKey("textos_extraidos.id", ondelete="CASCADE"), primary_key=True)
    principal_texto_id = Column(Integer, ForeignKey("textos_extraidos.id", ondelete="CASCADE"), nullable=False, index=True)
    # duplicada, sugestao, desdobramento ou separada (decisao manual persistente).
    tipo = Column(String(30), nullable=False, index=True)
    similaridade = Column(Integer, nullable=False, default=0)
    motivo = Column(Text, nullable=False)


class PublicacaoAcontecimento(TimestampMixin, Base):
    """Escolha editorial explicita da cobertura exibida nas revisadas."""

    __tablename__ = "publicacoes_acontecimentos"
    principal_texto_id = Column(Integer, ForeignKey("textos_extraidos.id", ondelete="CASCADE"), primary_key=True)
    representante_texto_id = Column(Integer, ForeignKey("textos_extraidos.id", ondelete="CASCADE"), nullable=False)


class OcorrenciaTermoNoticia(TimestampMixin, Base):
    __tablename__ = "ocorrencias_termos_noticias"
    __table_args__ = (
        UniqueConstraint(
            "noticia_id",
            "tipo_ocorrencia",
            "termo_normalizado",
            "tema",
            "municipio",
            name="uq_ocorrencia_noticia_tipo_termo",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    noticia_id = Column(Integer, ForeignKey("noticias.id"), nullable=False, index=True)
    tipo_ocorrencia = Column(String(50), nullable=False, index=True)
    termo = Column(String(255), nullable=False)
    termo_normalizado = Column(String(255), nullable=True, index=True)
    tema = Column(String(255), nullable=True, index=True)
    municipio = Column(String(255), nullable=True, index=True)
    peso = Column(Integer, default=1, nullable=False)

    noticia = relationship("Noticia", back_populates="ocorrencias")


class ExecucaoMonitoramento(TimestampMixin, Base):
    __tablename__ = "execucoes_monitoramento"

    id = Column(Integer, primary_key=True, index=True)
    tipo_execucao = Column(String(50), nullable=False, index=True)
    status = Column(String(50), nullable=False, index=True)
    data_inicio = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    data_fim = Column(DateTime, nullable=True)
    duracao_segundos = Column(Integer, nullable=True)
    fontes_processadas = Column(Integer, default=0, nullable=False)
    links_encontrados = Column(Integer, default=0, nullable=False)
    links_novos = Column(Integer, default=0, nullable=False)
    links_existentes = Column(Integer, default=0, nullable=False)
    textos_extraidos = Column(Integer, default=0, nullable=False)
    textos_com_erro = Column(Integer, default=0, nullable=False)
    noticias_relevantes = Column(Integer, default=0, nullable=False)
    noticias_irrelevantes = Column(Integer, default=0, nullable=False)
    noticias_duplicadas = Column(Integer, default=0, nullable=False)
    erros = Column(Text, nullable=True)
    resumo_json = Column(Text, nullable=True)


class MunicipioMonitorado(TimestampMixin, Base):
    __tablename__ = "municipios_monitorados"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(255), nullable=False, index=True)
    nome_normalizado = Column(String(255), nullable=False, unique=True, index=True)
    estado = Column(String(2), default="PR", nullable=False)
    ativo = Column(Boolean, default=True, nullable=False, index=True)
    observacao = Column(Text, nullable=True)


class TemaMonitorado(TimestampMixin, Base):
    __tablename__ = "temas_monitorados"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(255), nullable=False, index=True)
    nome_normalizado = Column(String(255), nullable=False, unique=True, index=True)
    descricao = Column(Text, nullable=True)
    ativo = Column(Boolean, default=True, nullable=False, index=True)

    palavras_chave = relationship(
        "PalavraChaveMonitorada",
        back_populates="tema",
        cascade="all, delete-orphan",
    )


class PalavraChaveMonitorada(TimestampMixin, Base):
    __tablename__ = "palavras_chave_monitoradas"
    __table_args__ = (
        UniqueConstraint(
            "tema_id",
            "termo_normalizado",
            name="uq_palavras_chave_tema_termo",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tema_id = Column(
        Integer,
        ForeignKey("temas_monitorados.id"),
        nullable=False,
        index=True,
    )
    termo = Column(String(255), nullable=False, index=True)
    termo_normalizado = Column(String(255), nullable=False, index=True)
    ativo = Column(Boolean, default=True, nullable=False, index=True)
    peso = Column(Integer, default=1, nullable=False)
    observacao = Column(Text, nullable=True)

    tema = relationship("TemaMonitorado", back_populates="palavras_chave")
