"""Tabelas do banco de dados."""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.domain import Etapa, Nivel, StatusAprovacao, StatusEvento, StatusTarefa, TipoFonte


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Oportunidade(Timestamped, Base):
    """Pessoa ou empresa com potencial de relacionamento comercial."""

    __tablename__ = "oportunidades"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))
    tipo: Mapped[str] = mapped_column(String(20), default="pessoa")  # pessoa | empresa
    organizacao: Mapped[str | None] = mapped_column(String(200))
    cargo: Mapped[str | None] = mapped_column(String(200))
    setor: Mapped[str | None] = mapped_column(String(120))
    cidade: Mapped[str | None] = mapped_column(String(120))
    cnpj: Mapped[str | None] = mapped_column(String(14), index=True)

    # Origem da informação
    fonte_tipo: Mapped[str] = mapped_column(String(30), default=TipoFonte.MANUAL)
    fonte_nome: Mapped[str | None] = mapped_column(String(200))
    fonte_url: Mapped[str | None] = mapped_column(String(500))
    identificada_em: Mapped[date] = mapped_column(Date, default=date.today)

    # Análise
    contexto: Mapped[str | None] = mapped_column(Text)
    fatos: Mapped[str | None] = mapped_column(Text)  # fatos confirmados na fonte
    hipoteses: Mapped[str | None] = mapped_column(Text)  # hipóteses a validar em conversa
    justificativa: Mapped[str | None] = mapped_column(Text)
    servicos: Mapped[list] = mapped_column(JSON, default=list)
    prioridade: Mapped[str] = mapped_column(String(10), default=Nivel.MEDIA)
    pontuacao: Mapped[int] = mapped_column(Integer, default=0)
    confianca: Mapped[str] = mapped_column(String(10), default=Nivel.MEDIA)
    abordagem: Mapped[str | None] = mapped_column(Text)
    analise_origem: Mapped[str | None] = mapped_column(String(20))  # regras | ia | manual

    # Acompanhamento
    etapa: Mapped[str] = mapped_column(String(30), default=Etapa.IDENTIFICADA)
    proxima_acao: Mapped[str | None] = mapped_column(Text)
    proxima_acao_data: Mapped[date | None] = mapped_column(Date)
    canais: Mapped[str | None] = mapped_column(Text)  # canais profissionais públicos (site, LinkedIn...)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    notas: Mapped[str | None] = mapped_column(Text)

    chave: Mapped[str | None] = mapped_column(String(300), unique=True)  # evita duplicidade
    dados_brutos: Mapped[dict | None] = mapped_column(JSON)

    interacoes: Mapped[list["Interacao"]] = relationship(
        back_populates="oportunidade", cascade="all, delete-orphan", order_by="Interacao.data.desc()"
    )
    tarefas: Mapped[list["Tarefa"]] = relationship(back_populates="oportunidade")
    aprovacoes: Mapped[list["Aprovacao"]] = relationship(
        back_populates="oportunidade", cascade="all, delete-orphan"
    )


class Interacao(Base):
    """Histórico de contatos e acontecimentos com uma oportunidade."""

    __tablename__ = "interacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    oportunidade_id: Mapped[int] = mapped_column(ForeignKey("oportunidades.id", ondelete="CASCADE"))
    data: Mapped[date] = mapped_column(Date, default=date.today)
    canal: Mapped[str | None] = mapped_column(String(50))
    resumo: Mapped[str] = mapped_column(Text)
    resultado: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    oportunidade: Mapped[Oportunidade] = relationship(back_populates="interacoes")


class Evento(Timestamped, Base):
    """Evento, palestra ou encontro de networking."""

    __tablename__ = "eventos"

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(300))
    organizador: Mapped[str | None] = mapped_column(String(200))
    inicio: Mapped[datetime | None] = mapped_column(DateTime)
    fim: Mapped[datetime | None] = mapped_column(DateTime)
    local: Mapped[str | None] = mapped_column(String(300))
    cidade: Mapped[str | None] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(500))
    fonte: Mapped[str | None] = mapped_column(String(120))
    descricao: Mapped[str | None] = mapped_column(Text)
    publico: Mapped[str | None] = mapped_column(Text)  # perfil de público esperado
    relevancia: Mapped[int] = mapped_column(Integer, default=0)
    justificativa: Mapped[str | None] = mapped_column(Text)
    objetivo: Mapped[str | None] = mapped_column(Text)  # objetivo de networking
    plano: Mapped[str | None] = mapped_column(Text)  # sugestões de execução
    status: Mapped[str] = mapped_column(String(20), default=StatusEvento.SUGERIDO)
    chave: Mapped[str | None] = mapped_column(String(300), unique=True)

    tarefas: Mapped[list["Tarefa"]] = relationship(back_populates="evento")


class Tarefa(Timestamped, Base):
    """Atividade comercial da agenda de prospecção e networking."""

    __tablename__ = "tarefas"

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(300))
    descricao: Mapped[str | None] = mapped_column(Text)
    objetivo: Mapped[str | None] = mapped_column(Text)
    tipo: Mapped[str] = mapped_column(String(30))
    prioridade: Mapped[str] = mapped_column(String(10), default=Nivel.MEDIA)
    vencimento: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default=StatusTarefa.PENDENTE)
    concluida_em: Mapped[datetime | None] = mapped_column(DateTime)
    origem: Mapped[str] = mapped_column(String(20), default="manual")  # manual | agente | rotina
    oportunidade_id: Mapped[int | None] = mapped_column(ForeignKey("oportunidades.id", ondelete="SET NULL"))
    evento_id: Mapped[int | None] = mapped_column(ForeignKey("eventos.id", ondelete="SET NULL"))
    chave: Mapped[str | None] = mapped_column(String(300), unique=True)

    oportunidade: Mapped[Oportunidade | None] = relationship(back_populates="tarefas")
    evento: Mapped[Evento | None] = relationship(back_populates="tarefas")


class Aprovacao(Timestamped, Base):
    """Ação externa proposta pelo agente. Nunca é executada pelo sistema: só por você."""

    __tablename__ = "aprovacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    oportunidade_id: Mapped[int | None] = mapped_column(ForeignKey("oportunidades.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(30), default="mensagem")  # mensagem | conexao | inscricao | integracao
    canal: Mapped[str | None] = mapped_column(String(50))
    rascunho: Mapped[str] = mapped_column(Text)
    motivo: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default=StatusAprovacao.PENDENTE)
    decidida_em: Mapped[datetime | None] = mapped_column(DateTime)
    observacao: Mapped[str | None] = mapped_column(Text)

    oportunidade: Mapped[Oportunidade | None] = relationship(back_populates="aprovacoes")


class ItemColetado(Base):
    """Registro bruto de cada item lido das fontes (auditoria e deduplicação)."""

    __tablename__ = "itens_coletados"

    id: Mapped[int] = mapped_column(primary_key=True)
    coletor: Mapped[str] = mapped_column(String(50))
    chave: Mapped[str] = mapped_column(String(300), unique=True)
    titulo: Mapped[str | None] = mapped_column(String(500))
    url: Mapped[str | None] = mapped_column(String(500))
    publicado_em: Mapped[datetime | None] = mapped_column(DateTime)
    coletado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    dados: Mapped[dict | None] = mapped_column(JSON)
    resultado: Mapped[str | None] = mapped_column(String(30))  # oportunidade | evento | ignorado


class ExecucaoColetor(Base):
    __tablename__ = "execucoes_coletor"

    id: Mapped[int] = mapped_column(primary_key=True)
    coletor: Mapped[str] = mapped_column(String(50))
    inicio: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    fim: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="rodando")  # rodando | ok | erro
    itens_lidos: Mapped[int] = mapped_column(Integer, default=0)
    itens_novos: Mapped[int] = mapped_column(Integer, default=0)
    mensagem: Mapped[str | None] = mapped_column(Text)


class Relatorio(Base):
    __tablename__ = "relatorios"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))  # diario | semanal
    periodo_inicio: Mapped[date] = mapped_column(Date)
    periodo_fim: Mapped[date] = mapped_column(Date)
    gerado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    conteudo_md: Mapped[str] = mapped_column(Text)
    resumo: Mapped[dict | None] = mapped_column(JSON)
