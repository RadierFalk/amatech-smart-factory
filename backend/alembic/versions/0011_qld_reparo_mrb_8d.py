"""qld/dsh: bancada de reparo, reteste, comite MRB, planos 8D/5W2H e perdas automaticas

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-15
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DISPOSICOES = (
    "AGUARDANDO_TRIAGEM",
    "EM_REPARO",
    "AGUARDANDO_COMPONENTE",
    "RETRABALHADO_RETESTE",
    "AGUARDANDO_MRB",
    "SCRAP_APROVADO",
    "LIBERADO_CONCESSAO",
    "APROVADO_RETESTE",
)
CAUSAS_DEFEITO_REPARO = (
    "PROCESSO_MONTAGEM",
    "COMPONENTE_DEFEITUOSO",
    "FALHA_MAQUINA",
    "DANO_IRRECUPERAVEL",
)
PARECERES_REPARO = ("ENVIAR_RETESTE", "SOLICITAR_SCRAP")
RESULTADOS_RETESTE = ("APROVADO", "REPROVADO")
DECISOES_MRB = ("APROVAR_SCRAP", "RETORNAR_REPARO", "APROVAR_CONCESSAO")
CAUSAS_6M = ("METODO", "MAQUINA", "MATERIAL", "MAO_DE_OBRA", "MEDIDA", "MEIO_AMBIENTE")
STATUS_PLANO = ("ABERTO", "EM_ANDAMENTO", "AGUARDANDO_VERIFICACAO", "CONCLUIDO_EFICAZ", "INEFICAZ_REABERTO")
STATUS_5W2H = ("PENDENTE", "EM_EXECUCAO", "CONCLUIDA")
ORIGENS_PERDA = ("manual", "csv", "automatico_reparo", "automatico_mrb")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    # 1. Estender qld.ocorrencias
    op.alter_column("ocorrencias", "acao_realizada", existing_type=sa.Text(), server_default="", schema="qld")
    op.add_column(
        "ocorrencias",
        sa.Column("disposicao", sa.String(30), nullable=False, server_default="AGUARDANDO_TRIAGEM"),
        schema="qld",
    )
    op.add_column("ocorrencias", sa.Column("estacao_retorno_id", sa.Integer(), nullable=True), schema="qld")
    op.create_foreign_key(
        op.f("fk_ocorrencias_estacao_retorno_id_estacoes"),
        "ocorrencias",
        "estacoes",
        ["estacao_retorno_id"],
        ["id"],
        source_schema="qld",
        referent_schema="qld",
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_ocorrencias_disposicao_valida"),
        "ocorrencias",
        f"disposicao IN ({_in(DISPOSICOES)})",
        schema="qld",
    )

    # 2. Tabela qld.laudos_reparo
    op.create_table(
        "laudos_reparo",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ocorrencia_id", sa.Integer(), nullable=False),
        sa.Column("producao_id", sa.Integer(), nullable=False),
        sa.Column("tecnico_reparo_id", sa.Integer(), nullable=False),
        sa.Column("diagnostico_defeito", sa.Text(), nullable=False, server_default=""),
        sa.Column("causa_defeito", sa.String(30), nullable=True),
        sa.Column("acao_reparo", sa.Text(), nullable=False, server_default=""),
        sa.Column("componente_substituido_id", sa.Integer(), nullable=True),
        sa.Column("quantidade_componente", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("solicitacao_id", sa.Integer(), nullable=True),
        sa.Column("lote_insumo", sa.String(50), nullable=True),
        sa.Column("parecer_reparo", sa.String(30), nullable=True),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("concluido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retestado_por_id", sa.Integer(), nullable=True),
        sa.Column("resultado_reteste", sa.String(20), nullable=True),
        sa.Column("observacao_reteste", sa.Text(), nullable=True),
        sa.Column("retestado_em", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_laudos_reparo")),
        sa.ForeignKeyConstraint(["ocorrencia_id"], ["qld.ocorrencias.id"], name=op.f("fk_laudos_reparo_ocorrencia_id_ocorrencias")),
        sa.ForeignKeyConstraint(["producao_id"], ["ras.producoes.id"], name=op.f("fk_laudos_reparo_producao_id_producoes")),
        sa.ForeignKeyConstraint(["tecnico_reparo_id"], ["usr.usuarios.id"], name=op.f("fk_laudos_reparo_tecnico_reparo_id_usuarios")),
        sa.ForeignKeyConstraint(
            ["componente_substituido_id"], ["ras.componentes.id"], name=op.f("fk_laudos_reparo_componente_substituido_id_componentes")
        ),
        sa.ForeignKeyConstraint(["solicitacao_id"], ["ras.solicitacoes.id"], name=op.f("fk_laudos_reparo_solicitacao_id_solicitacoes")),
        sa.ForeignKeyConstraint(["retestado_por_id"], ["usr.usuarios.id"], name=op.f("fk_laudos_reparo_retestado_por_id_usuarios")),
        sa.CheckConstraint(
            f"causa_defeito IS NULL OR causa_defeito IN ({_in(CAUSAS_DEFEITO_REPARO)})",
            name=op.f("ck_laudos_reparo_causa_valida"),
        ),
        sa.CheckConstraint(
            f"parecer_reparo IS NULL OR parecer_reparo IN ({_in(PARECERES_REPARO)})",
            name=op.f("ck_laudos_reparo_parecer_valido"),
        ),
        sa.CheckConstraint(
            f"resultado_reteste IS NULL OR resultado_reteste IN ({_in(RESULTADOS_RETESTE)})",
            name=op.f("ck_laudos_reparo_resultado_reteste_valido"),
        ),
        sa.CheckConstraint("quantidade_componente > 0", name=op.f("ck_laudos_reparo_quantidade_positiva")),
        schema="qld",
    )
    op.create_index("ix_laudos_reparo_ocorrencia", "laudos_reparo", ["ocorrencia_id"], schema="qld")
    op.create_index("ix_laudos_reparo_producao", "laudos_reparo", ["producao_id"], schema="qld")

    # 3. Tabela qld.decisoes_mrb
    op.create_table(
        "decisoes_mrb",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ocorrencia_id", sa.Integer(), nullable=False),
        sa.Column("producao_id", sa.Integer(), nullable=False),
        sa.Column("engenheiro_id", sa.Integer(), nullable=False),
        sa.Column("decisao", sa.String(30), nullable=False),
        sa.Column("justificativa_tecnica", sa.Text(), nullable=False),
        sa.Column("componentes_aproveitados_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("decidido_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisoes_mrb")),
        sa.ForeignKeyConstraint(["ocorrencia_id"], ["qld.ocorrencias.id"], name=op.f("fk_decisoes_mrb_ocorrencia_id_ocorrencias")),
        sa.ForeignKeyConstraint(["producao_id"], ["ras.producoes.id"], name=op.f("fk_decisoes_mrb_producao_id_producoes")),
        sa.ForeignKeyConstraint(["engenheiro_id"], ["usr.usuarios.id"], name=op.f("fk_decisoes_mrb_engenheiro_id_usuarios")),
        sa.CheckConstraint(f"decisao IN ({_in(DECISOES_MRB)})", name=op.f("ck_decisoes_mrb_decisao_valida")),
        schema="qld",
    )
    op.create_index("ix_decisoes_mrb_ocorrencia", "decisoes_mrb", ["ocorrencia_id"], schema="qld")

    # 4. Tabelas qld.planos_acao e qld.acoes_5w2h
    op.create_table(
        "planos_acao",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ocorrencia_id", sa.Integer(), nullable=False),
        sa.Column("engenheiro_id", sa.Integer(), nullable=False),
        sa.Column("acao_contencao_d3", sa.Text(), nullable=False),
        sa.Column("causa_raiz_6m", sa.String(30), nullable=False),
        sa.Column("cinco_porques", sa.Text(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="EM_ANDAMENTO"),
        sa.Column("eficacia_verificada_por_id", sa.Integer(), nullable=True),
        sa.Column("parecer_eficacia", sa.Text(), nullable=True),
        sa.Column("verificado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_planos_acao")),
        sa.UniqueConstraint("ocorrencia_id", name=op.f("uq_planos_acao_ocorrencia_id")),
        sa.ForeignKeyConstraint(["ocorrencia_id"], ["qld.ocorrencias.id"], name=op.f("fk_planos_acao_ocorrencia_id_ocorrencias")),
        sa.ForeignKeyConstraint(["engenheiro_id"], ["usr.usuarios.id"], name=op.f("fk_planos_acao_engenheiro_id_usuarios")),
        sa.ForeignKeyConstraint(
            ["eficacia_verificada_por_id"], ["usr.usuarios.id"], name=op.f("fk_planos_acao_eficacia_verificada_por_id_usuarios")
        ),
        sa.CheckConstraint(f"causa_raiz_6m IN ({_in(CAUSAS_6M)})", name=op.f("ck_planos_acao_causa_6m_valida")),
        sa.CheckConstraint(f"status IN ({_in(STATUS_PLANO)})", name=op.f("ck_planos_acao_status_valido")),
        schema="qld",
    )
    op.create_table(
        "acoes_5w2h",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plano_id", sa.Integer(), nullable=False),
        sa.Column("o_que", sa.String(300), nullable=False),
        sa.Column("por_que", sa.String(300), nullable=False),
        sa.Column("onde", sa.String(160), nullable=False),
        sa.Column("quando", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quem_id", sa.Integer(), nullable=False),
        sa.Column("como", sa.Text(), nullable=False),
        sa.Column("quanto_custa", sa.Numeric(12, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDENTE"),
        sa.Column("concluida_em", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_acoes_5w2h")),
        sa.ForeignKeyConstraint(["plano_id"], ["qld.planos_acao.id"], name=op.f("fk_acoes_5w2h_plano_id_planos_acao"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["quem_id"], ["usr.usuarios.id"], name=op.f("fk_acoes_5w2h_quem_id_usuarios")),
        sa.CheckConstraint(f"status IN ({_in(STATUS_5W2H)})", name=op.f("ck_acoes_5w2h_status_valido")),
        schema="qld",
    )

    # 5. Estender dsh.perdas
    op.alter_column("perdas", "origem", existing_type=sa.String(10), type_=sa.String(30), schema="dsh")
    op.drop_constraint(op.f("ck_perdas_origem_valida"), "perdas", schema="dsh", type_="check")
    op.create_check_constraint(
        op.f("ck_perdas_origem_valida"), "perdas", f"origem IN ({_in(ORIGENS_PERDA)})", schema="dsh"
    )
    op.add_column("perdas", sa.Column("ocorrencia_id", sa.Integer(), nullable=True), schema="dsh")
    op.add_column("perdas", sa.Column("componente_id", sa.Integer(), nullable=True), schema="dsh")
    op.add_column("perdas", sa.Column("lote_insumo", sa.String(50), nullable=True), schema="dsh")
    op.create_foreign_key(
        op.f("fk_perdas_ocorrencia_id_ocorrencias"),
        "perdas",
        "ocorrencias",
        ["ocorrencia_id"],
        ["id"],
        source_schema="dsh",
        referent_schema="qld",
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_perdas_componente_id_componentes"),
        "perdas",
        "componentes",
        ["componente_id"],
        ["id"],
        source_schema="dsh",
        referent_schema="ras",
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_perdas_componente_id_componentes"), "perdas", schema="dsh", type_="foreignkey")
    op.drop_constraint(op.f("fk_perdas_ocorrencia_id_ocorrencias"), "perdas", schema="dsh", type_="foreignkey")
    op.drop_column("perdas", "lote_insumo", schema="dsh")
    op.drop_column("perdas", "componente_id", schema="dsh")
    op.drop_column("perdas", "ocorrencia_id", schema="dsh")
    op.drop_constraint(op.f("ck_perdas_origem_valida"), "perdas", schema="dsh", type_="check")
    op.create_check_constraint(op.f("ck_perdas_origem_valida"), "perdas", "origem IN ('manual', 'csv')", schema="dsh")
    op.alter_column("perdas", "origem", existing_type=sa.String(30), type_=sa.String(10), schema="dsh")

    op.drop_table("acoes_5w2h", schema="qld")
    op.drop_table("planos_acao", schema="qld")
    op.drop_table("decisoes_mrb", schema="qld")
    op.drop_table("laudos_reparo", schema="qld")

    op.drop_constraint(op.f("ck_ocorrencias_disposicao_valida"), "ocorrencias", schema="qld", type_="check")
    op.drop_constraint(op.f("fk_ocorrencias_estacao_retorno_id_estacoes"), "ocorrencias", schema="qld", type_="foreignkey")
    op.drop_column("ocorrencias", "estacao_retorno_id", schema="qld")
    op.drop_column("ocorrencias", "disposicao", schema="qld")
    op.alter_column("ocorrencias", "acao_realizada", existing_type=sa.Text(), server_default=None, schema="qld")
