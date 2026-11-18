"""usr: registrar as 11 personas industriais do PIM

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-14
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERFIS_NOVOS = (
    "Administrador",
    "Supervisor / Gestor",
    "Analista de PCPM",
    "Almoxarife",
    "Alimentador de Linha",
    "Líder de Produção",
    "Operador de Produção",
    "Inspetor de Qualidade",
    "Técnico de Reparo",
    "Engenheiro de Processo e Qualidade",
    "Técnico de Manutenção",
)

PERFIS_ANTIGOS = (
    "Administrador",
    "Supervisor / Gestor",
    "Inspetor de Qualidade",
    "Operador de Produção",
    "Técnico de Manutenção",
    "Almoxarife",
)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_usuarios_perfil_valido"), "usuarios", schema="usr", type_="check")
    novos_sql = ", ".join(f"'{p}'" for p in PERFIS_NOVOS)
    op.create_check_constraint(
        op.f("ck_usuarios_perfil_valido"),
        "usuarios",
        f"perfil IN ({novos_sql})",
        schema="usr",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_usuarios_perfil_valido"), "usuarios", schema="usr", type_="check")
    antigos_sql = ", ".join(f"'{p}'" for p in PERFIS_ANTIGOS)
    op.create_check_constraint(
        op.f("ck_usuarios_perfil_valido"),
        "usuarios",
        f"perfil IN ({antigos_sql})",
        schema="usr",
    )
