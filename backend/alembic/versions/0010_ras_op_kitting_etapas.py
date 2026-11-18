"""ras: ordens de producao, kitting com lote_insumo e rastreabilidade PPB/SUFRAMA

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-15
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS_OP = (
    "PLANEJADA",
    "AGUARDANDO_KITTING",
    "AGUARDANDO_ABASTECIMENTO",
    "LIBERADA_SETUP",
    "EM_PRODUCAO",
    "CONCLUIDA",
    "CANCELADA",
)

ORIGEM_FISCAL = (
    "PPB_ZFM",
    "NACIONAL",
    "IMPORTADO",
)

MOTIVO_SOLICITACAO = (
    "KITTING_OP",
    "REPOSICAO_PERDA_LINHA",
    "REPOSICAO_REPARO",
    "UNITARIA",
)


def upgrade() -> None:
    status_op_sql = ", ".join(f"'{s}'" for s in STATUS_OP)
    origem_fiscal_sql = ", ".join(f"'{o}'" for o in ORIGEM_FISCAL)
    motivo_solicitacao_sql = ", ".join(f"'{m}'" for m in MOTIVO_SOLICITACAO)

    # 1. Criar tabela ras.ordens_producao
    op.create_table(
        "ordens_producao",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("codigo_op", sa.String(50), nullable=False),
        sa.Column("modelo_id", sa.Integer(), nullable=False),
        sa.Column("quantidade_meta", sa.Integer(), nullable=False),
        sa.Column("status_op", sa.String(30), nullable=False, server_default="AGUARDANDO_KITTING"),
        sa.Column("ctb_aprovado", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("confirmado_alimentador_por_id", sa.Integer(), nullable=True),
        sa.Column("data_abastecimento", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fai_aprovado_por_id", sa.Integer(), nullable=True),
        sa.Column("data_fai", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data_planejada", sa.Date(), nullable=True),
        sa.Column("turno_id", sa.Integer(), nullable=True),
        sa.Column("criado_por_id", sa.Integer(), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ordens_producao")),
        sa.UniqueConstraint("codigo_op", name=op.f("uq_ordens_producao_codigo_op")),
        sa.ForeignKeyConstraint(["modelo_id"], ["ras.modelos.id"], name=op.f("fk_ordens_producao_modelo_id_modelos")),
        sa.ForeignKeyConstraint(
            ["confirmado_alimentador_por_id"],
            ["usr.usuarios.id"],
            name=op.f("fk_ordens_producao_confirmado_alimentador_por_id_usuarios"),
        ),
        sa.ForeignKeyConstraint(
            ["fai_aprovado_por_id"],
            ["usr.usuarios.id"],
            name=op.f("fk_ordens_producao_fai_aprovado_por_id_usuarios"),
        ),
        sa.ForeignKeyConstraint(
            ["criado_por_id"],
            ["usr.usuarios.id"],
            name=op.f("fk_ordens_producao_criado_por_id_usuarios"),
        ),
        sa.ForeignKeyConstraint(["turno_id"], ["dsh.turnos.id"], name=op.f("fk_ordens_producao_turno_id_turnos")),
        sa.CheckConstraint("codigo_op = upper(codigo_op)", name=op.f("ck_ordens_producao_codigo_maiusculo")),
        sa.CheckConstraint("quantidade_meta > 0", name=op.f("ck_ordens_producao_quantidade_positiva")),
        sa.CheckConstraint(f"status_op IN ({status_op_sql})", name=op.f("ck_ordens_producao_status_valido")),
        schema="ras",
    )
    op.create_index("ix_ordens_producao_modelo", "ordens_producao", ["modelo_id"], schema="ras")
    op.create_index("ix_ordens_producao_status", "ordens_producao", ["status_op"], schema="ras")
    op.create_index("ix_ordens_producao_criado_em", "ordens_producao", ["criado_em"], schema="ras")

    # 2. Estender ras.producoes
    op.add_column("producoes", sa.Column("ordem_producao_id", sa.Integer(), nullable=True), schema="ras")
    op.add_column("producoes", sa.Column("qtd_retrabalhos", sa.Integer(), nullable=False, server_default=sa.text("0")), schema="ras")
    op.add_column("producoes", sa.Column("aprovado_primeira_vez", sa.Boolean(), nullable=False, server_default=sa.text("true")), schema="ras")
    op.add_column("producoes", sa.Column("golden_sample", sa.Boolean(), nullable=False, server_default=sa.text("false")), schema="ras")
    op.add_column("producoes", sa.Column("estacao_atual_id", sa.Integer(), nullable=True), schema="ras")
    op.create_foreign_key(
        op.f("fk_producoes_ordem_producao_id_ordens_producao"), "producoes", "ordens_producao",
        ["ordem_producao_id"], ["id"], source_schema="ras", referent_schema="ras", ondelete="SET NULL"
    )
    op.create_foreign_key(
        op.f("fk_producoes_estacao_atual_id_estacoes"), "producoes", "estacoes",
        ["estacao_atual_id"], ["id"], source_schema="ras", referent_schema="qld", ondelete="SET NULL"
    )
    op.create_index("ix_producoes_ordem_producao", "producoes", ["ordem_producao_id"], schema="ras")
    op.create_check_constraint(op.f("ck_producoes_qtd_retrabalhos_nao_negativa"), "producoes", "qtd_retrabalhos >= 0", schema="ras")

    # 3. Estender ras.componentes
    op.add_column("componentes", sa.Column("origem_fiscal", sa.String(20), nullable=False, server_default="NACIONAL"), schema="ras")
    op.add_column("componentes", sa.Column("subconjunto_ppb", sa.Boolean(), nullable=False, server_default=sa.text("false")), schema="ras")
    op.create_check_constraint(op.f("ck_componentes_origem_fiscal_valida"), "componentes", f"origem_fiscal IN ({origem_fiscal_sql})", schema="ras")

    # 4. Estender ras.solicitacoes
    op.alter_column("solicitacoes", "producao_id", existing_type=sa.Integer(), nullable=True, schema="ras")
    op.add_column("solicitacoes", sa.Column("ordem_producao_id", sa.Integer(), nullable=True), schema="ras")
    op.add_column("solicitacoes", sa.Column("motivo_solicitacao", sa.String(30), nullable=False, server_default="UNITARIA"), schema="ras")
    op.add_column("solicitacoes", sa.Column("lote_insumo", sa.String(50), nullable=True), schema="ras")
    op.add_column("solicitacoes", sa.Column("origem_fiscal", sa.String(20), nullable=True), schema="ras")
    op.add_column("solicitacoes", sa.Column("confirmado_alimentador_por_id", sa.Integer(), nullable=True), schema="ras")
    op.add_column("solicitacoes", sa.Column("confirmado_alimentador_em", sa.DateTime(timezone=True), nullable=True), schema="ras")
    op.add_column("solicitacoes", sa.Column("motivo_recusa", sa.String(255), nullable=True), schema="ras")
    op.add_column("solicitacoes", sa.Column("ocorrencia_id", sa.Integer(), nullable=True), schema="ras")
    op.create_foreign_key(
        op.f("fk_solicitacoes_ordem_producao_id_ordens_producao"), "solicitacoes", "ordens_producao",
        ["ordem_producao_id"], ["id"], source_schema="ras", referent_schema="ras", ondelete="CASCADE"
    )
    op.create_foreign_key(
        op.f("fk_solicitacoes_confirmado_alimentador_por_id_usuarios"), "solicitacoes", "usuarios",
        ["confirmado_alimentador_por_id"], ["id"], source_schema="ras", referent_schema="usr"
    )
    op.create_foreign_key(
        op.f("fk_solicitacoes_ocorrencia_id_ocorrencias"), "solicitacoes", "ocorrencias",
        ["ocorrencia_id"], ["id"], source_schema="ras", referent_schema="qld", ondelete="SET NULL"
    )
    op.create_index("ix_solicitacoes_ordem_producao", "solicitacoes", ["ordem_producao_id"], schema="ras")
    op.create_check_constraint(op.f("ck_solicitacoes_motivo_solicitacao_valido"), "solicitacoes", f"motivo_solicitacao IN ({motivo_solicitacao_sql})", schema="ras")

    # 5. Estender ras.baixas
    op.add_column("baixas", sa.Column("lote_insumo", sa.String(50), nullable=True), schema="ras")
    op.add_column("baixas", sa.Column("origem_fiscal", sa.String(20), nullable=True), schema="ras")


def downgrade() -> None:
    # 5. Reverter ras.baixas
    op.drop_column("baixas", "origem_fiscal", schema="ras")
    op.drop_column("baixas", "lote_insumo", schema="ras")

    # 4. Reverter ras.solicitacoes
    op.drop_constraint(op.f("ck_solicitacoes_motivo_solicitacao_valido"), "solicitacoes", schema="ras", type_="check")
    op.drop_index("ix_solicitacoes_ordem_producao", "solicitacoes", schema="ras")
    op.drop_constraint(op.f("fk_solicitacoes_ocorrencia_id_ocorrencias"), "solicitacoes", schema="ras", type_="foreignkey")
    op.drop_constraint(op.f("fk_solicitacoes_confirmado_alimentador_por_id_usuarios"), "solicitacoes", schema="ras", type_="foreignkey")
    op.drop_constraint(op.f("fk_solicitacoes_ordem_producao_id_ordens_producao"), "solicitacoes", schema="ras", type_="foreignkey")
    op.drop_column("solicitacoes", "ocorrencia_id", schema="ras")
    op.drop_column("solicitacoes", "motivo_recusa", schema="ras")
    op.drop_column("solicitacoes", "confirmado_alimentador_em", schema="ras")
    op.drop_column("solicitacoes", "confirmado_alimentador_por_id", schema="ras")
    op.drop_column("solicitacoes", "origem_fiscal", schema="ras")
    op.drop_column("solicitacoes", "lote_insumo", schema="ras")
    op.drop_column("solicitacoes", "motivo_solicitacao", schema="ras")
    op.drop_column("solicitacoes", "ordem_producao_id", schema="ras")
    op.alter_column("solicitacoes", "producao_id", existing_type=sa.Integer(), nullable=False, schema="ras")

    # 3. Reverter ras.componentes
    op.drop_constraint(op.f("ck_componentes_origem_fiscal_valida"), "componentes", schema="ras", type_="check")
    op.drop_column("componentes", "subconjunto_ppb", schema="ras")
    op.drop_column("componentes", "origem_fiscal", schema="ras")

    # 2. Reverter ras.producoes
    op.drop_constraint(op.f("ck_producoes_qtd_retrabalhos_nao_negativa"), "producoes", schema="ras", type_="check")
    op.drop_index("ix_producoes_ordem_producao", "producoes", schema="ras")
    op.drop_constraint(op.f("fk_producoes_estacao_atual_id_estacoes"), "producoes", schema="ras", type_="foreignkey")
    op.drop_constraint(op.f("fk_producoes_ordem_producao_id_ordens_producao"), "producoes", schema="ras", type_="foreignkey")
    op.drop_column("producoes", "estacao_atual_id", schema="ras")
    op.drop_column("producoes", "golden_sample", schema="ras")
    op.drop_column("producoes", "aprovado_primeira_vez", schema="ras")
    op.drop_column("producoes", "qtd_retrabalhos", schema="ras")
    op.drop_column("producoes", "ordem_producao_id", schema="ras")

    # 1. Reverter ras.ordens_producao
    op.drop_index("ix_ordens_producao_criado_em", "ordens_producao", schema="ras")
    op.drop_index("ix_ordens_producao_status", "ordens_producao", schema="ras")
    op.drop_index("ix_ordens_producao_modelo", "ordens_producao", schema="ras")
    op.drop_table("ordens_producao", schema="ras")
