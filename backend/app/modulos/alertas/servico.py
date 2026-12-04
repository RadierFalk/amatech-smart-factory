"""Alertas: as situações abertas da fábrica, conferidas a cada consulta do sino (a tela consulta a cada 30 s).

`sincronizar` compara o que está aberto agora com os alertas ativos: cria os que faltam, atualiza o detalhe dos que
mudaram (ex.: o estoque) e resolve os que deixaram de existir. Assim todo caminho que muda os dados (telas, máquinas,
migração) é coberto sem gatilho em cada operação, e "parada há mais de 30 min" funciona com o passar do tempo.

| Tipo                 | Situação                                                   | Quem recebe                       |
|----------------------|------------------------------------------------------------|-----------------------------------|
| CHAMADO_ABERTO       | OS aberta (ninguém assumiu) com prioridade alta ou crítica | Técnico, Supervisor, Administrador|
| PARADA_SEM_TECNICO   | Máquina parada há mais de 30 min com a OS ainda na fila    | Supervisor, Administrador         |
| ESTOQUE_INSUFICIENTE | Estoque menor que o que falta entregar nos pedidos abertos | Almoxarife, Supervisor, Adm.      |
| OCORRENCIA_CRITICA   | Ocorrência crítica dos últimos 7 dias ainda não resolvida  | Inspetor, Supervisor, Adm.        |
"""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import insert, select, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.rbac import Perfil
from app.modulos.alertas.modelos import Alerta, AlertaLido
from app.modulos.manutencao.constantes import Prioridade, StatusChamado, StatusEquipamento
from app.modulos.manutencao.modelos import Chamado, Peca, PlanoPreventiva
from app.modulos.qualidade.constantes import (
    ROTULOS_STATUS,
    Classificacao,
    DisposicaoOcorrencia,
    StatusAcao5W2H,
    StatusOcorrencia,
    StatusPlanoAcao,
)
from app.modulos.qualidade.modelos import Acao5W2H, Ocorrencia, PlanoAcao
from app.modulos.rastreabilidade.constantes import SOLICITACAO_ABERTA, MotivoSolicitacao, StatusOP
from app.modulos.rastreabilidade.modelos import Componente, OrdemProducao, Solicitacao
from app.modulos.usuarios.modelos import Usuario

P = Perfil
MINUTOS_SEM_TECNICO = 30
DIAS_OCORRENCIA_CRITICA = 7
HORAS_RESOLVIDOS_VISIVEIS = 24
PRIORIDADES_ALERTA = (Prioridade.ALTA.value, Prioridade.CRITICA.value)
ROTULO_PRIORIDADE = {Prioridade.ALTA.value: "alta", Prioridade.CRITICA.value: "crítica"}


@dataclass
class Situacao:
    tipo: str
    modulo: str
    titulo: str
    detalhe: str
    link: str
    perfis: tuple[Perfil, ...]


def _hora(instante: datetime) -> str:
    return tempo.utc(instante).astimezone(tempo.FUSO_FABRICA).strftime("%d/%m %H:%M")


def situacoes_abertas(sessao: Session) -> dict[str, Situacao]:
    """O que deveria ter alerta agora, por chave."""
    agora = tempo.agora()
    abertas: dict[str, Situacao] = {}

    chamados = sessao.scalars(select(Chamado).join(Chamado.equipamento)
                              .where(Chamado.status_chamado == StatusChamado.ABERTO.value))
    for c in chamados:
        tag = c.equipamento.codigo_tag
        if c.prioridade in PRIORIDADES_ALERTA:
            abertas[f"chamado:{c.id}"] = Situacao(
                "CHAMADO_ABERTO", "MNT", f"OS #{c.id} aberta: {tag}",
                f"Prioridade {ROTULO_PRIORIDADE[c.prioridade]} · {c.descricao_falha}"[:300],
                f"/manutencao/ordens/{c.id}", (P.TECNICO, P.SUPERVISOR, P.ADMINISTRADOR))
        parada_ha = agora - tempo.utc(c.data_hora_abertura)
        if c.equipamento.status_operacional == StatusEquipamento.PARADA.value and parada_ha >= timedelta(minutes=MINUTOS_SEM_TECNICO):
            abertas[f"parada:{c.id}"] = Situacao(
                "PARADA_SEM_TECNICO", "MNT", f"{tag} parada há mais de {MINUTOS_SEM_TECNICO} min sem técnico",
                f"OS #{c.id} aberta em {_hora(c.data_hora_abertura)} e ainda na fila · {c.equipamento.nome}"[:300],
                "/manutencao/fila", (P.SUPERVISOR, P.ADMINISTRADOR))

    falta: Counter = Counter()
    # Pedidos de reposição trazem material (não são demanda): ficam fora da conta.
    for s in sessao.scalars(select(Solicitacao).where(Solicitacao.status.in_([s.value for s in SOLICITACAO_ABERTA]),
                                                       Solicitacao.motivo_solicitacao != MotivoSolicitacao.REPOSICAO_ESTOQUE.value)):
        falta[s.componente_id] += max(s.quantidade - s.quantidade_baixada, 0)
    if falta:
        for comp in sessao.scalars(select(Componente).where(Componente.id.in_(list(falta)), Componente.ativo.is_(True))):
            if comp.estoque < falta[comp.id]:
                abertas[f"estoque:{comp.id}"] = Situacao(
                    "ESTOQUE_INSUFICIENTE", "RAS", f"{comp.sku} sem estoque suficiente",
                    f"{comp.estoque} em estoque para {falta[comp.id]} pedido(s) em aberto · {comp.nome}"[:300],
                    "/rastreabilidade/materiais", (P.ALMOXARIFE, P.SUPERVISOR, P.ADMINISTRADOR))

    desde = agora - timedelta(days=DIAS_OCORRENCIA_CRITICA)
    criticas = sessao.scalars(select(Ocorrencia).where(
        Ocorrencia.classificacao == Classificacao.CRITICO.value, Ocorrencia.oculta.is_(False),
        Ocorrencia.status != StatusOcorrencia.RESOLVIDA.value, Ocorrencia.ocorrida_em >= desde))
    for o in criticas:
        abertas[f"ocorrencia:{o.id}"] = Situacao(
            "OCORRENCIA_CRITICA", "QLD", f"Ocorrência crítica #{o.id}: {o.tipo_defeito.nome}",
            f"{o.produto.numero_serie} · {o.estacao.nome} · {ROTULOS_STATUS[StatusOcorrencia(o.status)]}"[:300],
            "/qualidade/historico", (P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR))

    # --- Novos alertas do fluxo integrado PIM / SUFRAMA (Fases 2-4) ---
    for op in sessao.scalars(
        select(OrdemProducao).where(
            OrdemProducao.status_op.in_([StatusOP.AGUARDANDO_KITTING.value, StatusOP.LIBERADA_SETUP.value])
        )
    ).unique():
        if op.status_op == StatusOP.AGUARDANDO_KITTING.value:
            abertas[f"op_kitting:{op.id}"] = Situacao(
                "OP_AGUARDANDO_KITTING", "RAS", f"OP {op.codigo_op} aguardando kitting",
                f"Modelo {op.modelo.codigo} · Meta {op.quantidade_meta} un · Separar kit no almoxarifado"[:300],
                "/rastreabilidade/ordens", (P.ALMOXARIFE, P.PCPM, P.SUPERVISOR, P.ADMINISTRADOR))
        elif op.status_op == StatusOP.LIBERADA_SETUP.value:
            abertas[f"op_fai:{op.id}"] = Situacao(
                "LINHA_SEM_FAI", "QLD", f"OP {op.codigo_op} aguardando FAI",
                f"Abastecimento concluído para {op.modelo.codigo} · Liberar Inspeção de Primeira Peça"[:300],
                "/rastreabilidade/ordens", (P.INSPETOR, P.ENGENHEIRO, P.LIDER, P.SUPERVISOR, P.ADMINISTRADOR))

    disps_alerta = [
        DisposicaoOcorrencia.AGUARDANDO_COMPONENTE.value,
        DisposicaoOcorrencia.RETRABALHADO_RETESTE.value,
        DisposicaoOcorrencia.AGUARDANDO_MRB.value,
    ]
    for o in sessao.scalars(
        select(Ocorrencia).where(Ocorrencia.oculta.is_(False), Ocorrencia.disposicao.in_(disps_alerta))
    ):
        if o.disposicao == DisposicaoOcorrencia.AGUARDANDO_COMPONENTE.value:
            abertas[f"reparo_comp:{o.id}"] = Situacao(
                "REPARO_AGUARDANDO_COMPONENTE", "RAS",
                f"Reparo #{o.id} aguardando componente ({o.produto.numero_serie})",
                f"Defeito: {o.tipo_defeito.nome} · Bancada aguarda baixa no almoxarifado"[:300],
                "/rastreabilidade/materiais", (P.ALMOXARIFE, P.REPARADOR, P.SUPERVISOR, P.ADMINISTRADOR))
        elif o.disposicao == DisposicaoOcorrencia.RETRABALHADO_RETESTE.value:
            abertas[f"reteste:{o.id}"] = Situacao(
                "PRODUTO_AGUARDANDO_RETESTE", "QLD",
                f"Produto {o.produto.numero_serie} aguardando reteste",
                f"Ocorrência #{o.id} ({o.tipo_defeito.nome}) retrabalhada e pronta para inspeção"[:300],
                "/qualidade/reparo", (P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR))
        elif o.disposicao == DisposicaoOcorrencia.AGUARDANDO_MRB.value:
            abertas[f"mrb:{o.id}"] = Situacao(
                "ITEM_AGUARDANDO_MRB", "QLD",
                f"Quarentena MRB: {o.produto.numero_serie}",
                f"Ocorrência #{o.id} · {o.tipo_defeito.nome} aguardando decisão de Engenharia/Qualidade"[:300],
                "/qualidade/mrb", (P.INSPETOR, P.ENGENHEIRO, P.SUPERVISOR, P.ADMINISTRADOR))

    for c in sessao.scalars(
        select(Chamado).join(Chamado.equipamento).where(Chamado.status_chamado == StatusChamado.AGUARDANDO_LIBERACAO.value)
    ):
        abertas[f"tryout:{c.id}"] = Situacao(
            "MAQUINA_AGUARDANDO_LIBERACAO", "MNT",
            f"OS #{c.id} ({c.equipamento.codigo_tag}) aguardando Try-out",
            f"Intervenção técnica concluída em {c.equipamento.nome} · Validar liberação Operação e Qualidade"[:300],
            f"/manutencao/ordens/{c.id}", (P.OPERADOR, P.LIDER, P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR))

    for p in sessao.scalars(
        select(Peca).where(Peca.ativo.is_(True), Peca.estoque_atual <= Peca.estoque_minimo)
    ):
        abertas[f"mro_baixo:{p.id}"] = Situacao(
            "ESTOQUE_MRO_BAIXO", "MNT",
            f"Estoque MRO crítico: {p.codigo_peca}",
            f"{p.estoque_atual} {p.unidade_medida} em estoque (mínimo {p.estoque_minimo}) · {p.nome}"[:300],
            "/manutencao/cadastros", (P.TECNICO, P.ALMOXARIFE, P.SUPERVISOR, P.ADMINISTRADOR))

    for pl in sessao.scalars(select(PlanoPreventiva).where(PlanoPreventiva.ativo.is_(True))).unique():
        if tempo.utc(pl.proxima_execucao_em) <= agora:
            abertas[f"prev_vencida:{pl.id}"] = Situacao(
                "PREVENTIVA_VENCIDA", "MNT",
                f"Preventiva vencida: {pl.equipamento.codigo_tag}",
                f"Plano '{pl.nome}' venceu em {_hora(pl.proxima_execucao_em)}"[:300],
                "/manutencao/preventivas", (P.TECNICO, P.SUPERVISOR, P.ADMINISTRADOR))

    for pa in sessao.scalars(
        select(PlanoAcao).where(PlanoAcao.status != StatusPlanoAcao.CONCLUIDO_EFICAZ.value)
    ).unique():
        atrasada = next(
            (
                a
                for a in pa.acoes
                if a.status != StatusAcao5W2H.CONCLUIDA.value and a.quando is not None and tempo.utc(a.quando) < agora
            ),
            None,
        )
        if atrasada is not None:
            abertas[f"plano_8d:{pa.id}"] = Situacao(
                "PLANO_ACAO_ATRASADO", "QLD",
                f"Plano 8D #{pa.id} com ação 5W2H atrasada",
                f"Ação '{atrasada.o_que}' venceu em {_hora(atrasada.quando)}"[:300],
                "/qualidade/planos-acao", (P.ENGENHEIRO, P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR))

    return abertas


def sincronizar(sessao: Session) -> None:
    """Cria, atualiza e resolve os alertas para refletirem as situações abertas agora."""
    agora = tempo.agora()
    abertas = situacoes_abertas(sessao)
    ativos = {a.chave: a for a in sessao.scalars(select(Alerta).where(Alerta.ativo.is_(True)))}
    for chave, alerta in ativos.items():
        situacao = abertas.get(chave)
        if situacao is None:
            alerta.ativo, alerta.resolvido_em = False, agora
        elif (alerta.titulo, alerta.detalhe) != (situacao.titulo, situacao.detalhe):
            alerta.titulo, alerta.detalhe = situacao.titulo, situacao.detalhe
    novos = [
        {"tipo": s.tipo, "modulo": s.modulo, "titulo": s.titulo, "detalhe": s.detalhe, "link": s.link,
         "perfis": "|".join(p.value for p in s.perfis), "chave": chave, "ativo": True, "criado_em": agora}
        for chave, s in abertas.items() if chave not in ativos
    ]
    sessao.flush()
    if novos:
        # Duas telas consultando ao mesmo tempo: o índice único (chave, só ativos) deixa entrar um alerta só.
        dialeto = postgresql if sessao.get_bind().dialect.name == "postgresql" else sqlite
        comando = dialeto.insert(Alerta).values(novos).on_conflict_do_nothing(
            index_elements=["chave"], index_where=text("ativo"))
        sessao.execute(comando)


def visiveis(sessao: Session, usuario: Usuario) -> tuple[list[tuple[Alerta, bool]], int]:
    """Alertas do perfil da pessoa: os ativos e os resolvidos nas últimas 24 h, mais recentes primeiro, com o
    "já li". Devolve também quantos ativos ela ainda não leu."""
    desde = tempo.agora() - timedelta(hours=HORAS_RESOLVIDOS_VISIVEIS)
    candidatos = sessao.scalars(
        select(Alerta).where((Alerta.ativo.is_(True)) | (Alerta.resolvido_em >= desde))
        .order_by(Alerta.ativo.desc(), Alerta.criado_em.desc(), Alerta.id.desc()).limit(300))
    meus = [a for a in candidatos if usuario.perfil in a.perfis.split("|")][:50]
    lidos = set(sessao.scalars(select(AlertaLido.alerta_id).where(
        AlertaLido.usuario_id == usuario.id, AlertaLido.alerta_id.in_([a.id for a in meus]))))
    nao_lidos = sum(1 for a in meus if a.ativo and a.id not in lidos)
    return [(a, a.id in lidos) for a in meus], nao_lidos


def marcar_lidos(sessao: Session, usuario: Usuario, ids: list[int] | None) -> int:
    """Marca como lidos os alertas indicados (ou todos os visíveis). Devolve quantos foram marcados agora."""
    lista, _ = visiveis(sessao, usuario)
    alvo = [a.id for a, lido in lista if not lido and (ids is None or a.id in ids)]
    if alvo:
        agora = tempo.agora()
        sessao.execute(insert(AlertaLido), [{"alerta_id": i, "usuario_id": usuario.id, "lido_em": agora} for i in alvo])
    return len(alvo)

