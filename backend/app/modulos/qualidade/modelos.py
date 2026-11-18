"""Tabelas do módulo de Qualidade (schema qld).

Usuários vêm de usr.usuarios e máquinas de mnt.equipamentos (a Manutenção é a dona das TAGs).
Notebooks: a Rastreabilidade é a dona (ras.producoes). Cada produto daqui é o espelho de uma produção
(`producao_id`), criado na primeira ocorrência daquele notebook. Produtos sem produção são o histórico do sistema
antigo (notebooks que só existiam na Qualidade).
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.modulos.manutencao.modelos import Equipamento
from app.modulos.qualidade.constantes import (
    CausaDefeitoReparo,
    CausaRaiz6M,
    Classificacao,
    DecisaoMRBEnum,
    DisposicaoOcorrencia,
    ParecerReparo,
    ResultadoReteste,
    SituacaoProduto,
    StatusAcao5W2H,
    StatusOcorrencia,
    StatusPlanoAcao,
)
from app.modulos.rastreabilidade.modelos import Componente, Producao, Solicitacao
from app.modulos.usuarios.modelos import Usuario


def _valores(enum) -> str:
    return ", ".join(f"'{e.value}'" for e in enum)


class Produto(Base):
    __tablename__ = "produtos"
    __table_args__ = (
        CheckConstraint("numero_serie = upper(numero_serie)", name="serie_maiuscula"),
        {"schema": "qld"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero_serie: Mapped[str] = mapped_column(String(30), unique=True)
    modelo: Mapped[str] = mapped_column(String(50))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Produção da Rastreabilidade deste notebook (1 para 1). Vazio: notebook do histórico, sem produção.
    producao_id: Mapped[int | None] = mapped_column(ForeignKey("ras.producoes.id", ondelete="SET NULL"), unique=True)

    producao: Mapped[Producao | None] = relationship(lazy="select")


class Estacao(Base):
    __tablename__ = "estacoes"
    __table_args__ = {"schema": "qld"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(60), unique=True)
    descricao: Mapped[str | None] = mapped_column(String(200))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class TipoDefeito(Base):
    __tablename__ = "tipos_defeito"
    __table_args__ = {"schema": "qld"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(60), unique=True)
    descricao: Mapped[str | None] = mapped_column(String(200))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Ocorrencia(Base):
    """Defeito apontado num notebook. Nunca é apagada: no máximo ocultada (some das listas e dos indicadores)."""

    __tablename__ = "ocorrencias"
    __table_args__ = (
        CheckConstraint(f"classificacao IN ({_valores(Classificacao)})", name="classificacao_valida"),
        CheckConstraint(f"situacao_produto IN ({_valores(SituacaoProduto)})", name="situacao_valida"),
        CheckConstraint(f"status IN ({_valores(StatusOcorrencia)})", name="status_valido"),
        CheckConstraint(f"disposicao IN ({_valores(DisposicaoOcorrencia)})", name="disposicao_valida"),
        Index("ix_ocorrencias_ocorrida_em", "ocorrida_em"),
        Index("ix_ocorrencias_status", "status"),
        {"schema": "qld"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocorrida_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    classificacao: Mapped[str] = mapped_column(String(20))
    situacao_produto: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(
        String(20), default=StatusOcorrencia.ABERTA.value, server_default=StatusOcorrencia.ABERTA.value
    )
    disposicao: Mapped[str] = mapped_column(
        String(30),
        default=DisposicaoOcorrencia.AGUARDANDO_TRIAGEM.value,
        server_default=DisposicaoOcorrencia.AGUARDANDO_TRIAGEM.value,
    )
    observacao: Mapped[str] = mapped_column(Text)
    acao_realizada: Mapped[str] = mapped_column(Text, default="", server_default="")
    oculta: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    produto_id: Mapped[int] = mapped_column(ForeignKey("qld.produtos.id"))
    estacao_id: Mapped[int] = mapped_column(ForeignKey("qld.estacoes.id"))
    estacao_retorno_id: Mapped[int | None] = mapped_column(ForeignKey("qld.estacoes.id", ondelete="SET NULL"), nullable=True)
    tipo_defeito_id: Mapped[int] = mapped_column(ForeignKey("qld.tipos_defeito.id"))
    equipamento_id: Mapped[int] = mapped_column(ForeignKey("mnt.equipamentos.id"))
    responsavel_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))

    produto: Mapped[Produto] = relationship(lazy="joined")
    estacao: Mapped[Estacao] = relationship(foreign_keys=[estacao_id], lazy="joined")
    estacao_retorno: Mapped[Estacao | None] = relationship(foreign_keys=[estacao_retorno_id], lazy="select")
    tipo_defeito: Mapped[TipoDefeito] = relationship(lazy="joined")
    equipamento: Mapped[Equipamento] = relationship(lazy="joined")
    responsavel: Mapped[Usuario] = relationship(lazy="joined")


class LaudoReparo(Base):
    """Laudo técnico de reparo e retrabalho vinculado a uma ocorrência e produção."""

    __tablename__ = "laudos_reparo"
    __table_args__ = (
        CheckConstraint(f"causa_defeito IS NULL OR causa_defeito IN ({_valores(CausaDefeitoReparo)})", name="causa_valida"),
        CheckConstraint(f"parecer_reparo IS NULL OR parecer_reparo IN ({_valores(ParecerReparo)})", name="parecer_valido"),
        CheckConstraint(
            f"resultado_reteste IS NULL OR resultado_reteste IN ({_valores(ResultadoReteste)})",
            name="resultado_reteste_valido",
        ),
        CheckConstraint("quantidade_componente > 0", name="quantidade_positiva"),
        Index("ix_laudos_reparo_ocorrencia", "ocorrencia_id"),
        Index("ix_laudos_reparo_producao", "producao_id"),
        {"schema": "qld"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocorrencia_id: Mapped[int] = mapped_column(ForeignKey("qld.ocorrencias.id"))
    producao_id: Mapped[int] = mapped_column(ForeignKey("ras.producoes.id"))
    tecnico_reparo_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    diagnostico_defeito: Mapped[str] = mapped_column(Text, default="", server_default="")
    causa_defeito: Mapped[str | None] = mapped_column(String(30), nullable=True)
    acao_reparo: Mapped[str] = mapped_column(Text, default="", server_default="")
    componente_substituido_id: Mapped[int | None] = mapped_column(ForeignKey("ras.componentes.id"), nullable=True)
    quantidade_componente: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    solicitacao_id: Mapped[int | None] = mapped_column(ForeignKey("ras.solicitacoes.id"), nullable=True)
    lote_insumo: Mapped[str | None] = mapped_column(String(50), nullable=True)
    parecer_reparo: Mapped[str | None] = mapped_column(String(30), nullable=True)
    iniciado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    concluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retestado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"), nullable=True)
    resultado_reteste: Mapped[str | None] = mapped_column(String(20), nullable=True)
    observacao_reteste: Mapped[str | None] = mapped_column(Text, nullable=True)
    retestado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ocorrencia: Mapped[Ocorrencia] = relationship(lazy="joined")
    producao: Mapped[Producao] = relationship(lazy="joined")
    tecnico_reparo: Mapped[Usuario] = relationship(foreign_keys=[tecnico_reparo_id], lazy="joined")
    componente_substituido: Mapped[Componente | None] = relationship(lazy="joined")
    solicitacao: Mapped[Solicitacao | None] = relationship(lazy="select")
    retestado_por: Mapped[Usuario | None] = relationship(foreign_keys=[retestado_por_id], lazy="joined")


class DecisaoMRB(Base):
    """Decisão do Comitê MRB (Material Review Board) sobre quarentena / scrap / concessão."""

    __tablename__ = "decisoes_mrb"
    __table_args__ = (
        CheckConstraint(f"decisao IN ({_valores(DecisaoMRBEnum)})", name="decisao_valida"),
        Index("ix_decisoes_mrb_ocorrencia", "ocorrencia_id"),
        {"schema": "qld"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocorrencia_id: Mapped[int] = mapped_column(ForeignKey("qld.ocorrencias.id"))
    producao_id: Mapped[int] = mapped_column(ForeignKey("ras.producoes.id"))
    engenheiro_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    decisao: Mapped[str] = mapped_column(String(30))
    justificativa_tecnica: Mapped[str] = mapped_column(Text)
    componentes_aproveitados_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    decidido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    ocorrencia: Mapped[Ocorrencia] = relationship(lazy="joined")
    producao: Mapped[Producao] = relationship(lazy="joined")
    engenheiro: Mapped[Usuario] = relationship(lazy="joined")


class PlanoAcao(Base):
    """Plano de Ação 8D vinculado a ocorrências críticas ou sistêmicas."""

    __tablename__ = "planos_acao"
    __table_args__ = (
        CheckConstraint(f"causa_raiz_6m IN ({_valores(CausaRaiz6M)})", name="causa_6m_valida"),
        CheckConstraint(f"status IN ({_valores(StatusPlanoAcao)})", name="status_valido"),
        {"schema": "qld"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocorrencia_id: Mapped[int] = mapped_column(ForeignKey("qld.ocorrencias.id"), unique=True)
    engenheiro_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    acao_contencao_d3: Mapped[str] = mapped_column(Text)
    causa_raiz_6m: Mapped[str] = mapped_column(String(30))
    cinco_porques: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(30), default=StatusPlanoAcao.EM_ANDAMENTO.value, server_default=StatusPlanoAcao.EM_ANDAMENTO.value
    )
    eficacia_verificada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usr.usuarios.id"), nullable=True)
    parecer_eficacia: Mapped[str | None] = mapped_column(Text, nullable=True)
    verificado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    ocorrencia: Mapped[Ocorrencia] = relationship(lazy="joined")
    engenheiro: Mapped[Usuario] = relationship(foreign_keys=[engenheiro_id], lazy="joined")
    eficacia_verificada_por: Mapped[Usuario | None] = relationship(foreign_keys=[eficacia_verificada_por_id], lazy="joined")
    acoes: Mapped[list["Acao5W2H"]] = relationship(
        back_populates="plano", cascade="all, delete-orphan", order_by="Acao5W2H.id", lazy="selectin"
    )


class Acao5W2H(Base):
    """Ação individual do método 5W2H dentro de um Plano 8D."""

    __tablename__ = "acoes_5w2h"
    __table_args__ = (
        CheckConstraint(f"status IN ({_valores(StatusAcao5W2H)})", name="status_valido"),
        {"schema": "qld"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plano_id: Mapped[int] = mapped_column(ForeignKey("qld.planos_acao.id", ondelete="CASCADE"))
    o_que: Mapped[str] = mapped_column(String(300))
    por_que: Mapped[str] = mapped_column(String(300))
    onde: Mapped[str] = mapped_column(String(160))
    quando: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quem_id: Mapped[int] = mapped_column(ForeignKey("usr.usuarios.id"))
    como: Mapped[str] = mapped_column(Text)
    quanto_custa: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"), server_default=text("0"))
    status: Mapped[str] = mapped_column(
        String(20), default=StatusAcao5W2H.PENDENTE.value, server_default=StatusAcao5W2H.PENDENTE.value
    )
    concluida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    plano: Mapped[PlanoAcao] = relationship(back_populates="acoes")
    quem: Mapped[Usuario] = relationship(lazy="joined")
