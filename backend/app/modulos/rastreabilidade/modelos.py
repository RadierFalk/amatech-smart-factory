"""Tabelas do módulo de Rastreabilidade (schema ras). Usuários vêm de usr.usuarios.

Nomes novos em relação ao SQLite antigo (rastreabilidade/database/migracoes/001_base.sql):
produtos -> modelos (são modelos de notebook; "produto" na Qualidade é o notebook), status_producao -> etapas,
produto_componentes -> modelo_componentes, historico_passagem -> passagens,
solicitacoes_materiais -> solicitacoes, baixas_materiais -> baixas.
"""
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import tempo
from app.core.db import Base
from app.modulos.rastreabilidade.constantes import (
    MotivoSolicitacao,
    OrigemFiscal,
    StatusOP,
    StatusSolicitacao,
)
from app.modulos.usuarios.modelos import Usuario

_STATUS_SOLICITACAO = ", ".join(f"'{s.value}'" for s in StatusSolicitacao)
_STATUS_OP = ", ".join(f"'{s.value}'" for s in StatusOP)
_ORIGEM_FISCAL = ", ".join(f"'{s.value}'" for s in OrigemFiscal)
_MOTIVO_SOLICITACAO = ", ".join(f"'{s.value}'" for s in MotivoSolicitacao)


class Etapa(Base):
    __tablename__ = "etapas"
    __table_args__ = {"schema": "ras"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(50), unique=True)
    ordem: Mapped[int] = mapped_column(Integer)


class Componente(Base):
    __tablename__ = "componentes"
    __table_args__ = (
        CheckConstraint("sku = upper(sku)", name="sku_maiusculo"),
        CheckConstraint("estoque >= 0", name="estoque_nao_negativo"),
        CheckConstraint(f"origem_fiscal IN ({_ORIGEM_FISCAL})", name="origem_fiscal_valida"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(50), unique=True)
    nome: Mapped[str] = mapped_column(String(100))
    estoque: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    origem_fiscal: Mapped[str] = mapped_column(
        String(20), default=OrigemFiscal.NACIONAL.value, server_default=OrigemFiscal.NACIONAL.value
    )
    subconjunto_ppb: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class Modelo(Base):
    """Modelo de notebook (ex.: AMT N14) com a lista de componentes (BOM)."""

    __tablename__ = "modelos"
    __table_args__ = (
        CheckConstraint("codigo = upper(codigo)", name="codigo_maiusculo"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(50), unique=True)
    nome: Mapped[str] = mapped_column(String(100))
    meta: Mapped[int | None] = mapped_column(Integer)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    componentes: Mapped[list["ModeloComponente"]] = relationship(
        back_populates="modelo", cascade="all, delete-orphan", lazy="selectin"
    )


class ModeloComponente(Base):
    __tablename__ = "modelo_componentes"
    __table_args__ = (
        CheckConstraint("quantidade > 0", name="quantidade_positiva"),
        {"schema": "ras"},
    )

    modelo_id: Mapped[int] = mapped_column(ForeignKey("ras.modelos.id", ondelete="CASCADE"), primary_key=True)
    componente_id: Mapped[int] = mapped_column(ForeignKey("ras.componentes.id"), primary_key=True)
    quantidade: Mapped[int] = mapped_column(Integer)

    modelo: Mapped[Modelo] = relationship(back_populates="componentes")
    componente: Mapped[Componente] = relationship(lazy="joined")


class OrdemProducao(Base):
    """Ordem de Produção (OP / Work Order) planejada pelo PCPM para um lote seriado."""

    __tablename__ = "ordens_producao"
    __table_args__ = (
        CheckConstraint("codigo_op = upper(codigo_op)", name="codigo_maiusculo"),
        CheckConstraint("quantidade_meta > 0", name="quantidade_positiva"),
        CheckConstraint(f"status_op IN ({_STATUS_OP})", name="status_valido"),
        Index("ix_ordens_producao_modelo", "modelo_id"),
        Index("ix_ordens_producao_status", "status_op"),
        Index("ix_ordens_producao_criado_em", "criado_em"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo_op: Mapped[str] = mapped_column(String(50), unique=True)
    modelo_id: Mapped[int] = mapped_column(ForeignKey("ras.modelos.id"))
    quantidade_meta: Mapped[int] = mapped_column(Integer)
    status_op: Mapped[str] = mapped_column(
        String(30), default=StatusOP.AGUARDANDO_KITTING.value, server_default=StatusOP.AGUARDANDO_KITTING.value
    )
    ctb_aprovado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    confirmado_alimentador_por_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"), nullable=True)
    data_abastecimento: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fai_aprovado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"), nullable=True)
    data_fai: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_planejada: Mapped[date | None] = mapped_column(Date, nullable=True)
    turno_id: Mapped[int | None] = mapped_column(ForeignKey("dsh.turnos.id"), nullable=True)
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=tempo.agora, server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=tempo.agora, server_default=func.now())

    @property
    def criada_em(self) -> datetime:
        return self.criado_em

    @property
    def atualizada_em(self) -> datetime:
        return self.atualizado_em

    modelo: Mapped[Modelo] = relationship(lazy="joined")
    confirmado_alimentador: Mapped[Usuario | None] = relationship(foreign_keys=[confirmado_alimentador_por_id], lazy="joined")
    fai_aprovado_por: Mapped[Usuario | None] = relationship(foreign_keys=[fai_aprovado_por_id], lazy="joined")
    criado_por: Mapped[Usuario | None] = relationship(foreign_keys=[criado_por_id], lazy="joined")
    unidades: Mapped[list["Producao"]] = relationship(back_populates="ordem_producao", lazy="selectin", order_by="Producao.id")
    solicitacoes: Mapped[list["Solicitacao"]] = relationship(back_populates="ordem_producao", lazy="selectin", order_by="Solicitacao.id")


class Producao(Base):
    """Um notebook em produção, identificado pelo número de série."""

    __tablename__ = "producoes"
    __table_args__ = (
        CheckConstraint("qtd_retrabalhos >= 0", name="qtd_retrabalhos_nao_negativa"),
        Index("ix_producoes_etapa", "etapa_id"),
        Index("ix_producoes_modelo", "modelo_id"),
        Index("ix_producoes_ordem_producao", "ordem_producao_id"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero_serie: Mapped[str] = mapped_column(String(30), unique=True)
    id_unica: Mapped[str] = mapped_column(String(50), unique=True)
    modelo_id: Mapped[int] = mapped_column(ForeignKey("ras.modelos.id"))
    etapa_id: Mapped[int] = mapped_column(ForeignKey("ras.etapas.id"))
    responsavel_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    ordem_producao_id: Mapped[int | None] = mapped_column(ForeignKey("ras.ordens_producao.id"), nullable=True)
    qtd_retrabalhos: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    aprovado_primeira_vez: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    golden_sample: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    estacao_atual_id: Mapped[int | None] = mapped_column(ForeignKey("qld.estacoes.id"), nullable=True)
    iniciada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    atualizada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    modelo: Mapped[Modelo] = relationship(lazy="joined")
    etapa: Mapped[Etapa] = relationship(lazy="joined")
    responsavel: Mapped[Usuario] = relationship(foreign_keys=[responsavel_id], lazy="joined")
    criado_por: Mapped[Usuario] = relationship(foreign_keys=[criado_por_id], lazy="joined")
    ordem_producao: Mapped[OrdemProducao | None] = relationship(back_populates="unidades", lazy="joined")


class Passagem(Base):
    """Histórico de etapas da produção (RF007): quem mudou, quando, para quem e por qual origem."""

    __tablename__ = "passagens"
    __table_args__ = (
        Index("ix_passagens_producao", "producao_id", "registrada_em"),
        Index("ix_passagens_registrada_em", "registrada_em"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producao_id: Mapped[int] = mapped_column(ForeignKey("ras.producoes.id", ondelete="CASCADE"))
    etapa_id: Mapped[int] = mapped_column(ForeignKey("ras.etapas.id"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    responsavel_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"))
    registrada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    origem: Mapped[str] = mapped_column(String(50), default="MANUAL", server_default="MANUAL")

    etapa: Mapped[Etapa] = relationship(lazy="joined")
    usuario: Mapped[Usuario] = relationship(foreign_keys=[usuario_id], lazy="joined")
    responsavel: Mapped[Usuario | None] = relationship(foreign_keys=[responsavel_id], lazy="joined")


class NaoConformidade(Base):
    __tablename__ = "nao_conformidades"
    __table_args__ = (
        Index("ix_nao_conformidades_producao", "producao_id"),
        # Reenvio de outro módulo (ex.: QLD-12 da Qualidade) não duplica a não conformidade.
        Index(
            "ux_nao_conformidades_externo",
            "origem_sistema",
            "id_externo",
            unique=True,
            postgresql_where=text("id_externo IS NOT NULL"),
            sqlite_where=text("id_externo IS NOT NULL"),
        ),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producao_id: Mapped[int] = mapped_column(ForeignKey("ras.producoes.id", ondelete="CASCADE"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    descricao_falha: Mapped[str] = mapped_column(Text)
    motivo_reprovacao: Mapped[str] = mapped_column(Text)
    registrada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    origem_sistema: Mapped[str | None] = mapped_column(String(50))
    id_externo: Mapped[str | None] = mapped_column(String(100))

    usuario: Mapped[Usuario] = relationship(lazy="joined")
    producao: Mapped[Producao] = relationship(lazy="joined")


class PedidoReposicao(Base):
    """Pedido de reposição de estoque: agrupa num só pedido os itens gerados por "Solicitar a lista do modelo".

    Os itens são solicitações com motivo REPOSICAO_ESTOQUE; receber um item soma ao estoque.
    """

    __tablename__ = "pedidos_reposicao"
    __table_args__ = (
        Index("ix_pedidos_reposicao_producao", "producao_id"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producao_id: Mapped[int | None] = mapped_column(ForeignKey("ras.producoes.id", ondelete="SET NULL"), nullable=True)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    producao: Mapped[Producao | None] = relationship(lazy="joined")
    criado_por: Mapped[Usuario] = relationship(lazy="joined")
    itens: Mapped[list["Solicitacao"]] = relationship(back_populates="pedido", lazy="selectin", order_by="Solicitacao.id")


class Solicitacao(Base):
    """Pedido de material ao almoxarifado (RF014). Com motivo REPOSICAO_ESTOQUE, é um item de PedidoReposicao."""

    __tablename__ = "solicitacoes"
    __table_args__ = (
        CheckConstraint("quantidade > 0", name="quantidade_positiva"),
        CheckConstraint(f"status IN ({_STATUS_SOLICITACAO})", name="status_valido"),
        CheckConstraint(f"motivo_solicitacao IN ({_MOTIVO_SOLICITACAO})", name="motivo_solicitacao_valido"),
        Index("ix_solicitacoes_producao", "producao_id"),
        Index("ix_solicitacoes_ordem_producao", "ordem_producao_id"),
        Index("ix_solicitacoes_status", "status"),
        Index("ix_solicitacoes_pedido", "pedido_id"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("ras.pedidos_reposicao.id", ondelete="CASCADE"), nullable=True)
    producao_id: Mapped[int | None] = mapped_column(ForeignKey("ras.producoes.id", ondelete="CASCADE"), nullable=True)
    ordem_producao_id: Mapped[int | None] = mapped_column(ForeignKey("ras.ordens_producao.id", ondelete="CASCADE"), nullable=True)
    componente_id: Mapped[int] = mapped_column(ForeignKey("ras.componentes.id"))
    quantidade: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(
        String(20), default=StatusSolicitacao.PENDENTE.value, server_default=StatusSolicitacao.PENDENTE.value
    )
    motivo_solicitacao: Mapped[str] = mapped_column(
        String(30), default=MotivoSolicitacao.UNITARIA.value, server_default=MotivoSolicitacao.UNITARIA.value
    )
    lote_insumo: Mapped[str | None] = mapped_column(String(50), nullable=True)
    origem_fiscal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    confirmado_alimentador_por_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"), nullable=True)
    confirmado_alimentador_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    motivo_recusa: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ocorrencia_id: Mapped[int | None] = mapped_column(ForeignKey("qld.ocorrencias.id", ondelete="SET NULL"), nullable=True)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    pedido: Mapped[PedidoReposicao | None] = relationship(back_populates="itens")
    producao: Mapped[Producao | None] = relationship(lazy="joined")
    ordem_producao: Mapped[OrdemProducao | None] = relationship(back_populates="solicitacoes", lazy="joined")
    componente: Mapped[Componente] = relationship(lazy="joined")
    confirmado_alimentador: Mapped[Usuario | None] = relationship(foreign_keys=[confirmado_alimentador_por_id], lazy="joined")
    criado_por: Mapped[Usuario] = relationship(foreign_keys=[criado_por_id], lazy="joined")
    baixas: Mapped[list["Baixa"]] = relationship(back_populates="solicitacao", lazy="selectin", order_by="Baixa.id")

    @property
    def quantidade_baixada(self) -> int:
        return sum(b.quantidade for b in self.baixas)

    @property
    def reposicao(self) -> bool:
        """Pedido de reposição: receber soma ao estoque. Os demais motivos entregam à linha e tiram do estoque."""
        return self.motivo_solicitacao == MotivoSolicitacao.REPOSICAO_ESTOQUE.value


class Baixa(Base):
    """Movimento que atende uma solicitação (RF015): entrada no estoque se a solicitação é de reposição,
    saída (entrega à linha) nos demais motivos."""

    __tablename__ = "baixas"
    __table_args__ = (
        CheckConstraint("quantidade > 0", name="quantidade_positiva"),
        Index("ix_baixas_solicitacao", "solicitacao_id"),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    solicitacao_id: Mapped[int] = mapped_column(ForeignKey("ras.solicitacoes.id", ondelete="CASCADE"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    quantidade: Mapped[int] = mapped_column(Integer)
    lote_insumo: Mapped[str | None] = mapped_column(String(50), nullable=True)
    origem_fiscal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    registrada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    solicitacao: Mapped[Solicitacao] = relationship(back_populates="baixas")
    usuario: Mapped[Usuario] = relationship(lazy="joined")


class Consumo(Base):
    """Consumo da lista do modelo quando a produção termina (Expedição ou Scrap): é aqui que o estoque baixa."""

    __tablename__ = "consumos"
    __table_args__ = (
        CheckConstraint("quantidade > 0", name="quantidade_positiva"),
        Index("ux_consumos_producao_componente", "producao_id", "componente_id", unique=True),
        {"schema": "ras"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producao_id: Mapped[int] = mapped_column(ForeignKey("ras.producoes.id", ondelete="CASCADE"))
    componente_id: Mapped[int] = mapped_column(ForeignKey("ras.componentes.id"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    quantidade: Mapped[int] = mapped_column(Integer)
    lote_insumo: Mapped[str | None] = mapped_column(String(50), nullable=True)
    origem_fiscal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    registrado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    producao: Mapped[Producao] = relationship(lazy="joined")
    componente: Mapped[Componente] = relationship(lazy="joined")
    usuario: Mapped[Usuario] = relationship(lazy="joined")
