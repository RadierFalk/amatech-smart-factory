"""mnt: try-out de liberacao operacional/qualidade, estoque MRO, preventivas e TPM autonomo

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-15
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS_EQUIP_ANTIGO = "'OPERACIONAL', 'EM_MANUTENCAO', 'PARADA'"
STATUS_EQUIP_NOVO = "'OPERACIONAL', 'EM_MANUTENCAO', 'PARADA', 'EM_TESTE_OPERACIONAL'"
STATUS_CHAMADO_ANTIGO = "'ABERTO', 'EM_ANDAMENTO', 'CONCLUIDO', 'CANCELADO'"
STATUS_CHAMADO_NOVO = "'ABERTO', 'EM_ANDAMENTO', 'AGUARDANDO_PECA', 'AGUARDANDO_LIBERACAO', 'CONCLUIDO', 'CANCELADO'"
STATUS_TPM = "'APROVADO', 'ANOMALIA_DETECTADA'"
ALERTA_TIPOS_ANTIGOS = "'CHAMADO_ABERTO', 'PARADA_SEM_TECNICO', 'ESTOQUE_INSUFICIENTE', 'OCORRENCIA_CRITICA'"
ALERTA_TIPOS_NOVOS = (
    "'CHAMADO_ABERTO', 'PARADA_SEM_TECNICO', 'ESTOQUE_INSUFICIENTE', 'OCORRENCIA_CRITICA', "
    "'OP_AGUARDANDO_KITTING', 'LINHA_SEM_FAI', 'REPARO_AGUARDANDO_COMPONENTE', 'PRODUTO_AGUARDANDO_RETESTE', "
    "'ITEM_AGUARDANDO_MRB', 'MAQUINA_AGUARDANDO_LIBERACAO', 'ESTOQUE_MRO_BAIXO', 'PREVENTIVA_VENCIDA', "
    "'PLANO_ACAO_ATRASADO'"
)


def upgrade() -> None:
    # 1. mnt.equipamentos: ampliar status_operacional e incluir EM_TESTE_OPERACIONAL
    op.alter_column(
        "equipamentos",
        "status_operacional",
        existing_type=sa.String(20),
        type_=sa.String(30),
        schema="mnt",
    )
    op.drop_constraint(op.f("ck_equipamentos_status_valido"), "equipamentos", schema="mnt", type_="check")
    op.create_check_constraint(
        op.f("ck_equipamentos_status_valido"),
        "equipamentos",
        f"status_operacional IN ({STATUS_EQUIP_NOVO})",
        schema="mnt",
    )

    # 2. mnt.historico_status: ampliar status_anterior / status_novo para comportar EM_TESTE_OPERACIONAL
    op.alter_column("historico_status", "status_anterior", existing_type=sa.String(20), type_=sa.String(30), schema="mnt")
    op.alter_column("historico_status", "status_novo", existing_type=sa.String(20), type_=sa.String(30), schema="mnt")
    op.drop_constraint(op.f("ck_historico_status_anterior_valido"), "historico_status", schema="mnt", type_="check")
    op.drop_constraint(op.f("ck_historico_status_novo_valido"), "historico_status", schema="mnt", type_="check")
    op.create_check_constraint(
        op.f("ck_historico_status_anterior_valido"),
        "historico_status",
        f"status_anterior IN ({STATUS_EQUIP_NOVO})",
        schema="mnt",
    )
    op.create_check_constraint(
        op.f("ck_historico_status_novo_valido"),
        "historico_status",
        f"status_novo IN ({STATUS_EQUIP_NOVO})",
        schema="mnt",
    )

    # 3. mnt.pecas: estoque MRO
    op.add_column("pecas", sa.Column("estoque_atual", sa.Numeric(10, 2), nullable=False, server_default=sa.text("100")), schema="mnt")
    op.add_column("pecas", sa.Column("estoque_minimo", sa.Numeric(10, 2), nullable=False, server_default=sa.text("5")), schema="mnt")

    # 4. mnt.chamados: status, espera de peça e sign-offs de try-out
    op.alter_column("chamados", "status_chamado", existing_type=sa.String(20), type_=sa.String(30), schema="mnt")
    op.drop_constraint(op.f("ck_chamados_status_valido"), "chamados", schema="mnt", type_="check")
    op.create_check_constraint(
        op.f("ck_chamados_status_valido"),
        "chamados",
        f"status_chamado IN ({STATUS_CHAMADO_NOVO})",
        schema="mnt",
    )
    op.drop_index("ux_chamados_uma_os_ativa", table_name="chamados", schema="mnt")
    op.create_index(
        "ux_chamados_uma_os_ativa",
        "chamados",
        ["equipamento_id"],
        unique=True,
        schema="mnt",
        postgresql_where=sa.text("status_chamado IN ('ABERTO', 'EM_ANDAMENTO', 'AGUARDANDO_PECA', 'AGUARDANDO_LIBERACAO')"),
    )
    op.add_column("chamados", sa.Column("data_hora_conclusao_tecnica", sa.DateTime(timezone=True), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("pausado_peca_em", sa.DateTime(timezone=True), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("tempo_espera_peca_min", sa.Numeric(10, 2), nullable=False, server_default=sa.text("0")), schema="mnt")
    op.add_column("chamados", sa.Column("liberado_operacao_por_id", sa.Integer(), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("liberado_operacao_em", sa.DateTime(timezone=True), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("liberado_qualidade_por_id", sa.Integer(), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("liberado_qualidade_em", sa.DateTime(timezone=True), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("observacao_liberacao", sa.Text(), nullable=True), schema="mnt")
    op.add_column("chamados", sa.Column("plano_preventiva_id", sa.Integer(), nullable=True), schema="mnt")
    op.create_foreign_key(
        op.f("fk_chamados_liberado_operacao_por_id_usuarios"),
        "chamados",
        "usuarios",
        ["liberado_operacao_por_id"],
        ["id"],
        source_schema="mnt",
        referent_schema="usr",
    )
    op.create_foreign_key(
        op.f("fk_chamados_liberado_qualidade_por_id_usuarios"),
        "chamados",
        "usuarios",
        ["liberado_qualidade_por_id"],
        ["id"],
        source_schema="mnt",
        referent_schema="usr",
    )

    # 5. mnt.planos_preventiva, mnt.plano_itens, mnt.chamado_checklist
    op.create_table(
        "planos_preventiva",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("equipamento_id", sa.Integer(), nullable=False),
        sa.Column("nome", sa.String(160), nullable=False),
        sa.Column("periodicidade_dias", sa.Integer(), nullable=False, server_default=sa.text("30")),
        sa.Column("limite_ciclos", sa.Integer(), nullable=True),
        sa.Column("ciclos_atuais", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("ultima_execucao_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("proxima_execucao_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("criado_por_id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_planos_preventiva")),
        sa.ForeignKeyConstraint(["equipamento_id"], ["mnt.equipamentos.id"], name=op.f("fk_planos_preventiva_equipamento_id_equipamentos")),
        sa.ForeignKeyConstraint(["criado_por_id"], ["usr.usuarios.id"], name=op.f("fk_planos_preventiva_criado_por_id_usuarios")),
        sa.CheckConstraint("periodicidade_dias > 0", name=op.f("ck_planos_preventiva_periodicidade_positiva")),
        schema="mnt",
    )
    op.create_foreign_key(
        op.f("fk_chamados_plano_preventiva_id_planos_preventiva"),
        "chamados",
        "planos_preventiva",
        ["plano_preventiva_id"],
        ["id"],
        source_schema="mnt",
        referent_schema="mnt",
        ondelete="SET NULL",
    )

    op.create_table(
        "plano_itens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plano_id", sa.Integer(), nullable=False),
        sa.Column("ordem", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("descricao_passo", sa.String(300), nullable=False),
        sa.Column("obrigatorio", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plano_itens")),
        sa.ForeignKeyConstraint(["plano_id"], ["mnt.planos_preventiva.id"], name=op.f("fk_plano_itens_plano_id_planos_preventiva"), ondelete="CASCADE"),
        schema="mnt",
    )

    op.create_table(
        "chamado_checklist",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chamado_id", sa.Integer(), nullable=False),
        sa.Column("plano_item_id", sa.Integer(), nullable=True),
        sa.Column("descricao_passo", sa.String(300), nullable=False),
        sa.Column("obrigatorio", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("concluido", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("observacao", sa.String(500), nullable=True),
        sa.Column("preenchido_por_id", sa.Integer(), nullable=True),
        sa.Column("preenchido_em", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chamado_checklist")),
        sa.ForeignKeyConstraint(["chamado_id"], ["mnt.chamados.id"], name=op.f("fk_chamado_checklist_chamado_id_chamados"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plano_item_id"], ["mnt.plano_itens.id"], name=op.f("fk_chamado_checklist_plano_item_id_plano_itens"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["preenchido_por_id"], ["usr.usuarios.id"], name=op.f("fk_chamado_checklist_preenchido_por_id_usuarios")),
        schema="mnt",
    )

    # 6. mnt.tpm_checklists (1º escalão autônomo ESD / 5S)
    op.create_table(
        "tpm_checklists",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("estacao_id", sa.Integer(), nullable=False),
        sa.Column("equipamento_id", sa.Integer(), nullable=True),
        sa.Column("operador_id", sa.Integer(), nullable=False),
        sa.Column("pulseira_esd_ok", sa.Boolean(), nullable=False),
        sa.Column("aterramento_bancada_ok", sa.Boolean(), nullable=False),
        sa.Column("organizacao_5s_ok", sa.Boolean(), nullable=False),
        sa.Column("instrumentos_calibrados_ok", sa.Boolean(), nullable=False),
        sa.Column("observacao", sa.String(500), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("chamado_gerado_id", sa.Integer(), nullable=True),
        sa.Column("registrado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tpm_checklists")),
        sa.ForeignKeyConstraint(["estacao_id"], ["qld.estacoes.id"], name=op.f("fk_tpm_checklists_estacao_id_estacoes")),
        sa.ForeignKeyConstraint(["equipamento_id"], ["mnt.equipamentos.id"], name=op.f("fk_tpm_checklists_equipamento_id_equipamentos")),
        sa.ForeignKeyConstraint(["operador_id"], ["usr.usuarios.id"], name=op.f("fk_tpm_checklists_operador_id_usuarios")),
        sa.ForeignKeyConstraint(["chamado_gerado_id"], ["mnt.chamados.id"], name=op.f("fk_tpm_checklists_chamado_gerado_id_chamados")),
        sa.CheckConstraint(f"status IN ({STATUS_TPM})", name=op.f("ck_tpm_checklists_status_valido")),
        schema="mnt",
    )

    # 7. usr.alertas: ampliar tipo para novos alertas PIM (Fases 2-4)
    op.alter_column("alertas", "tipo", existing_type=sa.String(30), type_=sa.String(40), schema="usr")
    op.drop_constraint(op.f("ck_alertas_tipo_valido"), "alertas", schema="usr", type_="check")
    op.create_check_constraint(
        op.f("ck_alertas_tipo_valido"), "alertas", f"tipo IN ({ALERTA_TIPOS_NOVOS})", schema="usr"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_alertas_tipo_valido"), "alertas", schema="usr", type_="check")
    op.create_check_constraint(
        op.f("ck_alertas_tipo_valido"), "alertas", f"tipo IN ({ALERTA_TIPOS_ANTIGOS})", schema="usr"
    )
    op.alter_column("alertas", "tipo", existing_type=sa.String(40), type_=sa.String(30), schema="usr")

    op.drop_table("tpm_checklists", schema="mnt")
    op.drop_table("chamado_checklist", schema="mnt")
    op.drop_table("plano_itens", schema="mnt")
    op.drop_constraint(op.f("fk_chamados_plano_preventiva_id_planos_preventiva"), "chamados", schema="mnt", type_="foreignkey")
    op.drop_table("planos_preventiva", schema="mnt")

    op.drop_constraint(op.f("fk_chamados_liberado_qualidade_por_id_usuarios"), "chamados", schema="mnt", type_="foreignkey")
    op.drop_constraint(op.f("fk_chamados_liberado_operacao_por_id_usuarios"), "chamados", schema="mnt", type_="foreignkey")
    for col in (
        "plano_preventiva_id",
        "observacao_liberacao",
        "liberado_qualidade_em",
        "liberado_qualidade_por_id",
        "liberado_operacao_em",
        "liberado_operacao_por_id",
        "tempo_espera_peca_min",
        "pausado_peca_em",
        "data_hora_conclusao_tecnica",
    ):
        op.drop_column("chamados", col, schema="mnt")

    op.drop_index("ux_chamados_uma_os_ativa", table_name="chamados", schema="mnt")
    op.create_index(
        "ux_chamados_uma_os_ativa",
        "chamados",
        ["equipamento_id"],
        unique=True,
        schema="mnt",
        postgresql_where=sa.text("status_chamado IN ('ABERTO', 'EM_ANDAMENTO')"),
    )
    op.drop_constraint(op.f("ck_chamados_status_valido"), "chamados", schema="mnt", type_="check")
    op.create_check_constraint(
        op.f("ck_chamados_status_valido"), "chamados", f"status_chamado IN ({STATUS_CHAMADO_ANTIGO})", schema="mnt"
    )
    op.alter_column("chamados", "status_chamado", existing_type=sa.String(30), type_=sa.String(20), schema="mnt")

    op.drop_column("pecas", "estoque_minimo", schema="mnt")
    op.drop_column("pecas", "estoque_atual", schema="mnt")

    op.drop_constraint(op.f("ck_historico_status_novo_valido"), "historico_status", schema="mnt", type_="check")
    op.drop_constraint(op.f("ck_historico_status_anterior_valido"), "historico_status", schema="mnt", type_="check")
    op.create_check_constraint(
        op.f("ck_historico_status_anterior_valido"), "historico_status", f"status_anterior IN ({STATUS_EQUIP_ANTIGO})", schema="mnt"
    )
    op.create_check_constraint(
        op.f("ck_historico_status_novo_valido"), "historico_status", f"status_novo IN ({STATUS_EQUIP_ANTIGO})", schema="mnt"
    )
    op.alter_column("historico_status", "status_novo", existing_type=sa.String(30), type_=sa.String(20), schema="mnt")
    op.alter_column("historico_status", "status_anterior", existing_type=sa.String(30), type_=sa.String(20), schema="mnt")

    op.drop_constraint(op.f("ck_equipamentos_status_valido"), "equipamentos", schema="mnt", type_="check")
    op.create_check_constraint(
        op.f("ck_equipamentos_status_valido"), "equipamentos", f"status_operacional IN ({STATUS_EQUIP_ANTIGO})", schema="mnt"
    )
    op.alter_column("equipamentos", "status_operacional", existing_type=sa.String(30), type_=sa.String(20), schema="mnt")
