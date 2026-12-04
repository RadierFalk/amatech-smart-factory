"""ras: pedidos de reposicao de estoque (agrupados) e consumo da lista do modelo na Expedicao

- ras.pedidos_reposicao: um pedido por clique em "Solicitar a lista do modelo"; os itens sao solicitacoes com
  motivo REPOSICAO_ESTOQUE (solicitacoes.pedido_id). Receber um item soma ao estoque.
- ras.consumos: o que cada notebook consumiu ao chegar a Expedicao (e aqui que o estoque baixa de fato).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-03
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MOTIVO_ANTIGO = "'KITTING_OP', 'REPOSICAO_PERDA_LINHA', 'REPOSICAO_REPARO', 'UNITARIA'"
MOTIVO_NOVO = "'KITTING_OP', 'REPOSICAO_PERDA_LINHA', 'REPOSICAO_REPARO', 'UNITARIA', 'REPOSICAO_ESTOQUE'"


def upgrade() -> None:
    # 1. Pedido de reposição (cabeçalho)
    op.create_table(
        "pedidos_reposicao",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("producao_id", sa.Integer(), nullable=True),
        sa.Column("criado_por_id", sa.Integer(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pedidos_reposicao")),
        sa.ForeignKeyConstraint(["producao_id"], ["ras.producoes.id"],
                                name=op.f("fk_pedidos_reposicao_producao_id_producoes"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["criado_por_id"], ["usr.usuarios.id"],
                                name=op.f("fk_pedidos_reposicao_criado_por_id_usuarios")),
        schema="ras",
    )
    op.create_index("ix_pedidos_reposicao_producao", "pedidos_reposicao", ["producao_id"], schema="ras")

    # 2. Itens: solicitações ligadas ao pedido, com o motivo novo
    op.add_column("solicitacoes", sa.Column("pedido_id", sa.Integer(), nullable=True), schema="ras")
    op.create_foreign_key(
        op.f("fk_solicitacoes_pedido_id_pedidos_reposicao"), "solicitacoes", "pedidos_reposicao",
        ["pedido_id"], ["id"], source_schema="ras", referent_schema="ras", ondelete="CASCADE",
    )
    op.create_index("ix_solicitacoes_pedido", "solicitacoes", ["pedido_id"], schema="ras")
    op.drop_constraint(op.f("ck_solicitacoes_motivo_solicitacao_valido"), "solicitacoes", schema="ras", type_="check")
    op.create_check_constraint(op.f("ck_solicitacoes_motivo_solicitacao_valido"), "solicitacoes",
                               f"motivo_solicitacao IN ({MOTIVO_NOVO})", schema="ras")

    # 3. Consumo na Expedição
    op.create_table(
        "consumos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("producao_id", sa.Integer(), nullable=False),
        sa.Column("componente_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("quantidade", sa.Integer(), nullable=False),
        sa.Column("lote_insumo", sa.String(50), nullable=True),
        sa.Column("origem_fiscal", sa.String(20), nullable=True),
        sa.Column("registrado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consumos")),
        sa.ForeignKeyConstraint(["producao_id"], ["ras.producoes.id"],
                                name=op.f("fk_consumos_producao_id_producoes"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["componente_id"], ["ras.componentes.id"],
                                name=op.f("fk_consumos_componente_id_componentes")),
        sa.ForeignKeyConstraint(["usuario_id"], ["usr.usuarios.id"], name=op.f("fk_consumos_usuario_id_usuarios")),
        sa.CheckConstraint("quantidade > 0", name=op.f("ck_consumos_quantidade_positiva")),
        schema="ras",
    )
    op.create_index("ux_consumos_producao_componente", "consumos", ["producao_id", "componente_id"],
                    unique=True, schema="ras")


def downgrade() -> None:
    op.drop_index("ux_consumos_producao_componente", "consumos", schema="ras")
    op.drop_table("consumos", schema="ras")

    op.execute("DELETE FROM ras.solicitacoes WHERE motivo_solicitacao = 'REPOSICAO_ESTOQUE'")
    op.drop_constraint(op.f("ck_solicitacoes_motivo_solicitacao_valido"), "solicitacoes", schema="ras", type_="check")
    op.create_check_constraint(op.f("ck_solicitacoes_motivo_solicitacao_valido"), "solicitacoes",
                               f"motivo_solicitacao IN ({MOTIVO_ANTIGO})", schema="ras")
    op.drop_index("ix_solicitacoes_pedido", "solicitacoes", schema="ras")
    op.drop_constraint(op.f("fk_solicitacoes_pedido_id_pedidos_reposicao"), "solicitacoes", schema="ras",
                       type_="foreignkey")
    op.drop_column("solicitacoes", "pedido_id", schema="ras")

    op.drop_index("ix_pedidos_reposicao_producao", "pedidos_reposicao", schema="ras")
    op.drop_table("pedidos_reposicao", schema="ras")
