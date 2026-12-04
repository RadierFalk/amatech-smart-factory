"""dsh: padronizar fábrica para apenas dois turnos (06h-14h e 14h-22h)

Remove turnos extras criados fora da janela produtiva (ex.: Turno Madrugada, Turno Noturno,
1º Turno (Padrão)) e garante exclusivamente os dois turnos oficiais:
- 1º turno (06:00–14:00)
- 2º turno (14:00–22:00)

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-04
"""
from collections.abc import Sequence
from datetime import datetime, time
import unicodedata

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_turnos = sa.table(
    "turnos",
    sa.column("id", sa.Integer),
    sa.column("nome", sa.String),
    sa.column("hora_inicio", sa.Time),
    sa.column("hora_fim", sa.Time),
    schema="dsh",
)
_metas = sa.table(
    "metas",
    sa.column("id", sa.Integer),
    sa.column("data", sa.Date),
    sa.column("turno_id", sa.Integer),
    sa.column("modelo_id", sa.Integer),
    schema="dsh",
)
_perdas = sa.table(
    "perdas",
    sa.column("id", sa.Integer),
    sa.column("turno_id", sa.Integer),
    schema="dsh",
)
_ordens = sa.table(
    "ordens_producao",
    sa.column("id", sa.Integer),
    sa.column("turno_id", sa.Integer),
    schema="ras",
)


def _norm(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.lower().split())


def _para_hora(valor) -> time:
    if isinstance(valor, time):
        return valor.replace(tzinfo=None)
    texto = str(valor).strip()
    for fmt in ("%H:%M:%S", "%H:%M:%S.%f", "%H:%M"):
        try:
            return datetime.strptime(texto, fmt).time()
        except ValueError:
            pass
    return datetime.strptime(texto[:8], "%H:%M:%S").time()


def _escolher_candidato(linhas, *, excluir_id: int | None, nome_exato: str, nomes_norm: set[str], ini: time, fim: time):
    disponiveis = [r for r in linhas if r.id != excluir_id]
    for criterio in (
        lambda r: r.nome == nome_exato,
        lambda r: _norm(r.nome) in nomes_norm,
        lambda r: (_para_hora(r.hora_inicio), _para_hora(r.hora_fim)) == (ini, fim),
    ):
        encontrado = next((r for r in disponiveis if criterio(r)), None)
        if encontrado is not None:
            return encontrado
    return None


def _garantir_turno(bind, candidato, nome: str, ini: time, fim: time) -> int:
    if candidato is not None:
        bind.execute(
            sa.update(_turnos).where(_turnos.c.id == candidato.id).values(nome=nome, hora_inicio=ini, hora_fim=fim)
        )
        return int(candidato.id)
    bind.execute(sa.insert(_turnos).values(nome=nome, hora_inicio=ini, hora_fim=fim))
    return int(bind.execute(sa.select(_turnos.c.id).where(_turnos.c.nome == nome)).scalar_one())


def padronizar_dois_turnos(bind) -> None:
    linhas = bind.execute(
        sa.select(_turnos.c.id, _turnos.c.nome, _turnos.c.hora_inicio, _turnos.c.hora_fim)
        .order_by(_turnos.c.hora_inicio, _turnos.c.id)
    ).fetchall()
    if not linhas:
        return

    c1 = _escolher_candidato(
        linhas,
        excluir_id=None,
        nome_exato="1º turno",
        nomes_norm={"1o turno", "1 turno", "turno 1"},
        ini=time(6, 0),
        fim=time(14, 0),
    )
    c2 = _escolher_candidato(
        linhas,
        excluir_id=c1.id if c1 is not None else None,
        nome_exato="2º turno",
        nomes_norm={"2o turno", "2 turno", "turno 2"},
        ini=time(14, 0),
        fim=time(22, 0),
    )

    id_t1 = _garantir_turno(bind, c1, "1º turno", time(6, 0), time(14, 0))
    id_t2 = _garantir_turno(bind, c2, "2º turno", time(14, 0), time(22, 0))

    extras = [r for r in linhas if r.id not in (id_t1, id_t2)]
    for extra in extras:
        target_id = id_t1 if _para_hora(extra.hora_inicio) < time(14, 0) else id_t2

        bind.execute(sa.update(_ordens).where(_ordens.c.turno_id == extra.id).values(turno_id=target_id))
        bind.execute(sa.update(_perdas).where(_perdas.c.turno_id == extra.id).values(turno_id=target_id))

        existentes = {
            (m.data, m.modelo_id)
            for m in bind.execute(
                sa.select(_metas.c.data, _metas.c.modelo_id).where(_metas.c.turno_id == target_id)
            ).fetchall()
        }
        metas_extra = bind.execute(
            sa.select(_metas.c.id, _metas.c.data, _metas.c.modelo_id).where(_metas.c.turno_id == extra.id)
        ).fetchall()
        for meta in metas_extra:
            chave = (meta.data, meta.modelo_id)
            if chave in existentes:
                bind.execute(sa.delete(_metas).where(_metas.c.id == meta.id))
            else:
                bind.execute(sa.update(_metas).where(_metas.c.id == meta.id).values(turno_id=target_id))
                existentes.add(chave)

        bind.execute(sa.delete(_turnos).where(_turnos.c.id == extra.id))


def upgrade() -> None:
    padronizar_dois_turnos(op.get_bind())


def downgrade() -> None:
    pass
