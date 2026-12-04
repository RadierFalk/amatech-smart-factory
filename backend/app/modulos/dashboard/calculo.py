"""Indicadores do painel, calculados na hora a partir dos módulos (portado de dashboard/servicos/calculadora.py).

Fórmulas (relatório da OA2, seção 2.4), as mesmas do sistema antigo:
  Atendimento da meta  = produção realizada ÷ meta × 100                       (%)
  Produtividade        = produção realizada ÷ (duração dos turnos − paradas)  (un/h)
  Índice de defeitos   = notebooks com defeito ÷ produção realizada × 100     (%)
  Índice de retrabalho = notebooks em reprocesso ÷ produção realizada × 100    (%)
  Tempo de parada      = soma das durações das paradas                         (min)
  Perdas               = soma das quantidades perdidas, por tipo               (un)

De onde vem cada dado (antes eram cópias sincronizadas por HTTP):
  - Produção, defeitos e retrabalho: passagens da RAS, cada notebook contado uma vez no período (ver
    eventos_producao). Aprovada = passou do OQC; reprovada = foi para Reprovado e não foi aprovada no período;
    realizada = aprovada + reprovada; defeitos = notebooks que foram para Reprovado; retrabalho = notebooks que
    voltaram ao fluxo depois de reprovados. Os mesmos números alimentam o OEE e o FPY.
  - Defeitos por estação e por tipo: ocorrências visíveis da QLD (onde e o que foi encontrado).
  - Paradas: chamados da MNT não cancelados, da abertura ao fim (ou até agora, se ativos); preventiva programada
    que ainda não parou a máquina não conta.
  - Metas e perdas: tabelas do próprio Dashboard.
Cada evento entra no dia e no turno da fábrica (Manaus) em que aconteceu; fora dos turnos cadastrados, fica de fora
(como no sistema antigo). O filtro de modelo não se aplica às paradas, que não têm modelo.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core import tempo
from app.core.erros import ErroNegocio
from app.modulos.dashboard.constantes import (
    ETAPA_APROVADO,
    ETAPA_REPROVADO,
    Indicador,
    Semaforo,
    Sentido,
)
from app.modulos.dashboard.modelos import Limite, Meta, Perda, Turno
from app.modulos.manutencao.constantes import STATUS_ATIVOS, StatusChamado, StatusEquipamento, StatusTPM
from app.modulos.manutencao.indicadores import SEM_LAUDO, downtime_efetivo, resumo
from app.modulos.manutencao.modelos import Chamado, ChecklistTPM, Equipamento, Peca, PlanoPreventiva
from app.modulos.qualidade.constantes import (
    Classificacao,
    ParecerReparo,
    ResultadoReteste,
    StatusAcao5W2H,
    StatusOcorrencia,
    StatusPlanoAcao,
)
from app.modulos.qualidade.modelos import DecisaoMRB, Estacao, LaudoReparo, Ocorrencia, PlanoAcao
from app.modulos.rastreabilidade.constantes import (
    ESTOQUE_CRITICO,
    ETAPA_APROVADO as ETAPA_APROVADO_RAS,
    ETAPA_FINAL,
    ETAPA_MRB,
    ETAPA_REPARO,
    ETAPA_REPROVADO as ETAPA_REPROVADO_RAS,
    ETAPA_RETESTE,
    ETAPA_SCRAP,
    ETAPA_TRIAGEM,
    ORDEM_LATERAL,
    SOLICITACAO_ABERTA,
    MotivoSolicitacao,
    OrigemFiscal,
    StatusOP,
    StatusSolicitacao,
)
from app.modulos.rastreabilidade.modelos import (
    Baixa, Componente, Consumo, Etapa, Modelo, ModeloComponente, NaoConformidade, OrdemProducao, Passagem, Producao,
    Solicitacao,
)

# "Aprovado" e "Reprovado" são as etapas do sistema antigo (dados migrados); as atuais vêm da RAS.
_ETAPAS_REPROVADO = (ETAPA_REPROVADO, ETAPA_REPROVADO_RAS)

MAX_DIAS = 366


@dataclass
class Filtro:
    de: date
    ate: date
    turno_id: int | None = None
    modelo_id: int | None = None

    def validar(self) -> None:
        if self.ate < self.de:
            raise ErroNegocio("A data final não pode ser anterior à inicial.", status=422)
        if (self.ate - self.de).days >= MAX_DIAS:
            raise ErroNegocio(f"Escolha um período de até {MAX_DIAS} dias.", status=422)


def hoje_na_fabrica() -> date:
    return tempo.agora().astimezone(tempo.FUSO_FABRICA).date()


def _janela(f: Filtro) -> tuple[datetime, datetime]:
    """Instantes UTC do início do 1º dia ao início do dia seguinte ao último (dias da fábrica)."""
    def inicio(dia: date) -> datetime:
        return tempo.utc(datetime.combine(dia, time(), tempo.FUSO_FABRICA))

    return inicio(f.de), inicio(f.ate + timedelta(days=1))


class Turnos:
    """Classifica um instante no dia e no turno da fábrica."""

    def __init__(self, sessao: Session):
        self.lista = list(sessao.scalars(select(Turno).order_by(Turno.hora_inicio)))
        self.por_id = {t.id: t for t in self.lista}

    def classificar(self, instante: datetime) -> tuple[date, Turno | None]:
        local = tempo.utc(instante).astimezone(tempo.FUSO_FABRICA)
        hora = local.time().replace(tzinfo=None)
        turno = next((t for t in self.lista if t.hora_inicio <= hora < t.hora_fim), None)
        return local.date(), turno


def _pct(parte: float, total: float) -> float | None:
    return round(parte / total * 100, 1) if total else None


def semaforo(limites: dict[str, Limite], indicador: Indicador, valor: float | None) -> str | None:
    """Verde, amarelo ou vermelho; None sem valor (ex.: sem meta, RN03) ou sem limites."""
    limite = limites.get(indicador.value)
    if limite is None or valor is None:
        return None
    verde, amarelo = limite.limite_verde, limite.limite_amarelo
    if limite.sentido == Sentido.MAIOR_MELHOR:
        return (Semaforo.VERDE if valor >= verde else Semaforo.AMARELO if valor >= amarelo else Semaforo.VERMELHO).value
    return (Semaforo.VERDE if valor <= verde else Semaforo.AMARELO if valor <= amarelo else Semaforo.VERMELHO).value


# ---------------------------------------------------------------- fontes


CONTADORES = ("aprovada", "reprovada", "com_defeito", "retrabalhada", "primeira")


@dataclass
class Evento:
    """Um notebook contado no período: o que aconteceu, quando e de que modelo."""

    tipo: str  # um dos CONTADORES
    instante: datetime
    modelo_id: int


@dataclass
class EtapasDoCalculo:
    aprovacao: set[int]   # passar do OQC (Embalagem, Expedição) = aprovado
    reprovacao: set[int]  # Reprovado (Triagem)
    fluxo: set[int]       # fluxo principal (ordem < 900): voltar a ele depois de reprovado = retrabalho
    scrap: set[int]


def _etapas(sessao: Session) -> EtapasDoCalculo:
    etapas = list(sessao.scalars(select(Etapa)))
    oqc = next((e for e in etapas if e.nome == ETAPA_APROVADO_RAS), None)
    return EtapasDoCalculo(
        aprovacao={e.id for e in etapas if e.nome == ETAPA_APROVADO or (oqc is not None and oqc.ordem < e.ordem < ORDEM_LATERAL)},
        reprovacao={e.id for e in etapas if e.nome in _ETAPAS_REPROVADO},
        fluxo={e.id for e in etapas if e.ordem < ORDEM_LATERAL},
        scrap={e.id for e in etapas if e.nome == ETAPA_SCRAP},
    )


def eventos_producao(sessao: Session, f: Filtro) -> list[Evento]:
    """Cada notebook entra uma vez só no resultado do período, pelas passagens da RAS:

    - aprovada: passou do OQC para a frente (Embalagem/Expedição) no período, mesmo que tenha sido reparado antes;
    - reprovada: foi para Reprovado (Triagem) no período e não chegou a ser aprovado nele;
    - com_defeito: foi para Reprovado no período (base do índice de defeitos);
    - retrabalhada: voltou ao fluxo principal no período depois de ter ido para Reprovado (reprocesso ou reparo);
    - primeira: aprovada sem nunca ter passado por Reprovado antes (FPY).
    Chegar no OQC não é aprovação: o notebook ainda vai ser inspecionado.
    """
    inicio, fim = _janela(f)
    et = _etapas(sessao)
    na_janela = (Passagem.registrada_em >= inicio, Passagem.registrada_em < fim)
    filtro_modelo = (Producao.modelo_id == f.modelo_id,) if f.modelo_id else ()

    aprovada: dict[int, tuple[datetime, int]] = {}
    reprovada: dict[int, tuple[datetime, int]] = {}
    for producao_id, etapa_id, quando, modelo_id in sessao.execute(
        select(Passagem.producao_id, Passagem.etapa_id, Passagem.registrada_em, Producao.modelo_id)
        .join(Producao, Producao.id == Passagem.producao_id)
        .where(*na_janela, *filtro_modelo, Passagem.etapa_id.in_(et.aprovacao | et.reprovacao))
    ):
        alvo = aprovada if etapa_id in et.aprovacao else reprovada
        if producao_id not in alvo or quando < alvo[producao_id][0]:
            alvo[producao_id] = (quando, modelo_id)

    # Voltou ao fluxo principal depois de uma passagem por Reprovado (a reprovação pode ser de antes do período).
    rep = aliased(Passagem)
    antes = or_(rep.registrada_em < Passagem.registrada_em,
                and_(rep.registrada_em == Passagem.registrada_em, rep.id < Passagem.id))
    retorno: dict[int, tuple[datetime, int]] = {}
    for producao_id, quando, modelo_id in sessao.execute(
        select(Passagem.producao_id, Passagem.registrada_em, Producao.modelo_id)
        .join(Producao, Producao.id == Passagem.producao_id)
        .where(*na_janela, *filtro_modelo, Passagem.etapa_id.in_(et.fluxo),
               exists().where(rep.producao_id == Passagem.producao_id, rep.etapa_id.in_(et.reprovacao), antes))
    ):
        if producao_id not in retorno or quando < retorno[producao_id][0]:
            retorno[producao_id] = (quando, modelo_id)

    # Primeira reprovação de cada aprovado (para saber se foi aprovado de primeira).
    primeira_reprovacao: dict[int, datetime] = dict(sessao.execute(
        select(Passagem.producao_id, func.min(Passagem.registrada_em))
        .where(Passagem.producao_id.in_(list(aprovada)), Passagem.etapa_id.in_(et.reprovacao))
        .group_by(Passagem.producao_id)
    ).all()) if aprovada else {}

    eventos: list[Evento] = []
    for producao_id, (quando, modelo_id) in aprovada.items():
        eventos.append(Evento("aprovada", quando, modelo_id))
        if producao_id not in primeira_reprovacao or primeira_reprovacao[producao_id] > quando:
            eventos.append(Evento("primeira", quando, modelo_id))
    for producao_id, (quando, modelo_id) in reprovada.items():
        eventos.append(Evento("com_defeito", quando, modelo_id))
        if producao_id not in aprovada:
            eventos.append(Evento("reprovada", quando, modelo_id))
    eventos.extend(Evento("retrabalhada", quando, modelo_id) for quando, modelo_id in retorno.values())
    return eventos


def _vazio() -> dict[str, int]:
    return dict.fromkeys(CONTADORES, 0)


def producao(sessao: Session, f: Filtro, turnos: Turnos,
             eventos: list[Evento] | None = None) -> dict[tuple[date, int, int], dict[str, int]]:
    """(dia, turno, modelo) -> contadores de eventos_producao (aprovada + reprovada = realizada)."""
    resultado: dict[tuple[date, int, int], dict[str, int]] = defaultdict(_vazio)
    for e in eventos if eventos is not None else eventos_producao(sessao, f):
        dia, turno = turnos.classificar(e.instante)
        if turno is None or (f.turno_id and turno.id != f.turno_id):
            continue
        resultado[(dia, turno.id, e.modelo_id)][e.tipo] += 1
    return resultado


def scrap(sessao: Session, f: Filtro, turnos: Turnos) -> int:
    """Notebooks que foram para Scrap no período (no turno e no modelo do filtro)."""
    inicio, fim = _janela(f)
    consulta = (select(Passagem.producao_id, func.min(Passagem.registrada_em))
                .join(Producao, Producao.id == Passagem.producao_id)
                .where(Passagem.registrada_em >= inicio, Passagem.registrada_em < fim,
                       Passagem.etapa_id.in_(_etapas(sessao).scrap))
                .group_by(Passagem.producao_id))
    if f.modelo_id:
        consulta = consulta.where(Producao.modelo_id == f.modelo_id)
    total = 0
    for _, quando in sessao.execute(consulta):
        _, turno = turnos.classificar(quando)
        if turno is not None and (not f.turno_id or turno.id == f.turno_id):
            total += 1
    return total


@dataclass
class MetaEfetiva:
    data: date
    turno_id: int
    modelo_id: int
    quantidade: int
    origem: str  # "OP" ou "manual"


def metas(sessao: Session, f: Filtro) -> list[MetaEfetiva]:
    """Meta de cada dia, turno e modelo: a soma das OPs planejadas para ele (com data e turno, não canceladas);
    sem OP planejada, vale a meta lançada à mão no Dashboard. Assim o PCP não cadastra a mesma meta duas vezes."""
    ops = (select(OrdemProducao.data_planejada, OrdemProducao.turno_id, OrdemProducao.modelo_id,
                  func.sum(OrdemProducao.quantidade_meta))
           .where(OrdemProducao.status_op != StatusOP.CANCELADA.value, OrdemProducao.data_planejada >= f.de,
                  OrdemProducao.data_planejada <= f.ate, OrdemProducao.turno_id.is_not(None))
           .group_by(OrdemProducao.data_planejada, OrdemProducao.turno_id, OrdemProducao.modelo_id))
    manuais = select(Meta).where(Meta.data >= f.de, Meta.data <= f.ate)
    if f.turno_id:
        ops = ops.where(OrdemProducao.turno_id == f.turno_id)
        manuais = manuais.where(Meta.turno_id == f.turno_id)
    if f.modelo_id:
        ops = ops.where(OrdemProducao.modelo_id == f.modelo_id)
        manuais = manuais.where(Meta.modelo_id == f.modelo_id)
    lista = [MetaEfetiva(d, t, m, int(q), "OP") for d, t, m, q in sessao.execute(ops)]
    planejadas = {(m.data, m.turno_id, m.modelo_id) for m in lista}
    lista += [MetaEfetiva(m.data, m.turno_id, m.modelo_id, m.quantidade, "manual") for m in sessao.scalars(manuais)
              if (m.data, m.turno_id, m.modelo_id) not in planejadas]
    return lista


def ocorrencias(sessao: Session, f: Filtro, turnos: Turnos) -> list[Ocorrencia]:
    """Ocorrências visíveis da QLD no período (no turno e no modelo do filtro)."""
    inicio, fim = _janela(f)
    nome_modelo = sessao.get(Modelo, f.modelo_id).nome if f.modelo_id else None
    lista = []
    for o in sessao.scalars(select(Ocorrencia).where(
        Ocorrencia.oculta.is_(False), Ocorrencia.ocorrida_em >= inicio, Ocorrencia.ocorrida_em < fim
    )):
        _, turno = turnos.classificar(o.ocorrida_em)
        if turno is None or (f.turno_id and turno.id != f.turno_id):
            continue
        if nome_modelo and o.produto.modelo.strip().lower() != nome_modelo.strip().lower():
            continue
        lista.append(o)
    return lista


@dataclass
class Parada:
    chamado: Chamado
    turno: Turno
    minutos: int


def chamados(sessao: Session, f: Filtro, turnos: Turnos) -> list[tuple[Chamado, Turno]]:
    """Chamados não cancelados abertos no período (e no turno do filtro)."""
    inicio, fim = _janela(f)
    lista = []
    for c in sessao.scalars(select(Chamado).where(
        Chamado.status_chamado != StatusChamado.CANCELADO.value,
        Chamado.data_hora_abertura >= inicio, Chamado.data_hora_abertura < fim,
    ).order_by(Chamado.data_hora_abertura)):
        _, turno = turnos.classificar(c.data_hora_abertura)
        if turno is None or (f.turno_id and turno.id != f.turno_id):
            continue
        lista.append((c, turno))
    return lista


def paradas(lista_chamados: list[tuple[Chamado, Turno]]) -> list[Parada]:
    """Os chamados que pararam a máquina (preventiva só programada não conta)."""
    agora = tempo.agora()
    lista = []
    for c, turno in lista_chamados:
        minutos = downtime_efetivo(c, agora)
        if minutos > 0:
            lista.append(Parada(c, turno, minutos))
    return lista


def paradas_em_andamento(sessao: Session) -> list[dict[str, Any]]:
    """Máquinas paradas agora (qualquer data): o aviso do painel não depende do filtro."""
    agora = tempo.agora()
    lista = []
    for c in sessao.scalars(select(Chamado).where(Chamado.status_chamado.in_(STATUS_ATIVOS))
                            .order_by(Chamado.data_hora_abertura)):
        if c.equipamento.status_operacional == StatusEquipamento.OPERACIONAL:
            continue  # preventiva programada que ainda não parou a máquina
        lista.append({
            "chamado_id": c.id, "maquina": c.equipamento.codigo_tag, "nome": c.equipamento.nome,
            "setor": c.equipamento.setor, "status_chamado": c.status_chamado, "motivo": c.descricao_falha,
            "desde": tempo.utc(c.data_hora_abertura), "minutos": downtime_efetivo(c, agora),
        })
    return lista


def perdas(sessao: Session, f: Filtro) -> list[Perda]:
    consulta = select(Perda).where(Perda.data >= f.de, Perda.data <= f.ate)
    if f.turno_id:
        consulta = consulta.where(Perda.turno_id == f.turno_id)
    if f.modelo_id:
        consulta = consulta.where(Perda.modelo_id == f.modelo_id)
    return list(sessao.scalars(consulta.order_by(Perda.data.desc(), Perda.id.desc())))


# ---------------------------------------------------------------- painel


def _contagem(valores) -> list[dict[str, Any]]:
    return [{"rotulo": r, "quantidade": n} for r, n in sorted(Counter(valores).items(), key=lambda x: (-x[1], x[0]))]


def painel(sessao: Session, f: Filtro) -> dict[str, Any]:
    f.validar()
    turnos = Turnos(sessao)
    eventos = eventos_producao(sessao, f)
    prod = producao(sessao, f, turnos, eventos)
    lista_metas = metas(sessao, f)
    ocs = ocorrencias(sessao, f, turnos)
    lista_chamados = chamados(sessao, f, turnos)
    lista_paradas = paradas(lista_chamados)
    lista_perdas = perdas(sessao, f)
    limites = {l.indicador: l for l in sessao.scalars(select(Limite))}

    total = _vazio()
    for v in prod.values():
        for chave in CONTADORES:
            total[chave] += v[chave]
    aprovada, reprovada = total["aprovada"], total["reprovada"]
    realizada = aprovada + reprovada
    com_defeito, retrabalho, primeira = total["com_defeito"], total["retrabalhada"], total["primeira"]
    meta = sum(m.quantidade for m in lista_metas)
    minutos_parada = sum(p.minutos for p in lista_paradas)
    minutos_turno = sum(turnos.por_id[t].duracao_min for (_, t) in {(d, t) for d, t, _ in prod})
    minutos_produtivos = max(minutos_turno - minutos_parada, 0)
    atendimento = _pct(realizada, meta)
    defeitos = _pct(com_defeito, realizada)
    indice_retrabalho = _pct(retrabalho, realizada)
    por_tipo = _contagem_somada((p.tipo.nome, p.quantidade) for p in lista_perdas)

    # Gráficos
    modelos = {m.id: m.nome for m in sessao.scalars(select(Modelo))}
    realizada_modelo: Counter = Counter()
    realizada_dia: Counter = Counter()
    for (dia, _, modelo_id), v in prod.items():
        realizada_modelo[modelo_id] += v["aprovada"] + v["reprovada"]
        realizada_dia[dia] += v["aprovada"] + v["reprovada"]
    meta_modelo: Counter = Counter()
    meta_dia: Counter = Counter()
    for m in lista_metas:
        meta_modelo[m.modelo_id] += m.quantidade
        meta_dia[m.data] += m.quantidade
    em_andamento = paradas_em_andamento(sessao)
    parada_turno: Counter = Counter()
    for p in lista_paradas:
        parada_turno[p.turno.nome] += p.minutos

    return {
        "periodo": {"de": f.de, "ate": f.ate},
        "producao": {"realizada": realizada, "aprovada": aprovada, "reprovada": reprovada, "meta": meta},
        "atendimento_meta": {"valor": atendimento, "semaforo": semaforo(limites, Indicador.ATENDIMENTO_META, atendimento)},
        "indice_defeitos": {"valor": defeitos, "com_defeito": com_defeito,
                            "semaforo": semaforo(limites, Indicador.INDICE_DEFEITOS, defeitos)},
        "indice_retrabalho": {"valor": indice_retrabalho, "retrabalho": retrabalho,
                              "semaforo": semaforo(limites, Indicador.INDICE_RETRABALHO, indice_retrabalho)},
        "produtividade": {
            "valor": round(realizada / (minutos_produtivos / 60), 1) if realizada and minutos_produtivos else None,
            "minutos_turno": minutos_turno, "minutos_produtivos": minutos_produtivos,
        },
        "tempo_parada": {"minutos": minutos_parada, "paradas": len(lista_paradas),
                         "em_andamento": sum(1 for p in lista_paradas if p.chamado.status_chamado in STATUS_ATIVOS)},
        "perdas": {"total": sum(p.quantidade for p in lista_perdas), "por_tipo": por_tipo},
        "graficos": {
            "producao_x_meta": [
                {"modelo": modelos[mid], "realizada": realizada_modelo[mid], "meta": meta_modelo[mid]}
                for mid in sorted(set(realizada_modelo) | set(meta_modelo), key=lambda i: modelos[i])
            ],
            "producao_por_dia": [
                {"data": (f.de + timedelta(days=i)).isoformat(), "realizada": realizada_dia[f.de + timedelta(days=i)],
                 "meta": meta_dia[f.de + timedelta(days=i)]}
                for i in range((f.ate - f.de).days + 1)
            ],
            "defeitos_por_estacao": _contagem(o.estacao.nome for o in ocs),
            "parada_por_turno": [{"rotulo": t.nome, "minutos": parada_turno[t.nome]} for t in turnos.lista
                                 if not f.turno_id or t.id == f.turno_id],
        },
        "paradas_em_andamento": em_andamento,
        "lead_time": lead_time(sessao, f, turnos, modelos),
        "em_producao": em_producao(sessao, f),
        "producao_por_turno": _linhas_producao(prod, lista_metas, turnos, modelos),
        "qualidade": _qualidade(ocs, f),
        "manutencao": _manutencao(sessao, f, turnos, lista_chamados, lista_paradas, em_andamento),
        "materiais": materiais(sessao, f),
        "ordens": ordens(sessao, f),
        "reprovacoes_por_motivo": reprovacoes_por_motivo(sessao, f, turnos),
        "bancada": bancada(sessao, f, turnos),
        "manutencao_planejada": manutencao_planejada(sessao, f, turnos),
        "reposicao": reposicao(sessao),
        "oee": _oee(primeira, realizada, atendimento, minutos_turno, minutos_produtivos),
        "qualidade_pim": _qualidade_pim(sessao, f, turnos, lista_perdas, realizada, primeira, retrabalho,
                                        indice_retrabalho),
        "quadro_hora_a_hora": _quadro_hora_a_hora(f, turnos, lista_metas, eventos),
        "conformidade_ppb": _conformidade_ppb(sessao, f),
        "detalhamento_paradas": _detalhamento_paradas(lista_chamados, minutos_parada),
    }


def _oee(
    primeira: int,
    realizada: int,
    atendimento_meta: float | None,
    minutos_turno: int,
    minutos_produtivos: int,
) -> dict[str, Any]:
    """Disponibilidade da LINHA (turno com produção menos paradas, não a das máquinas da MNT) × performance
    (atendimento da meta, até 100%) × qualidade (aprovados de primeira ÷ realizados, o mesmo que o FPY)."""
    disponibilidade = _pct(minutos_produtivos, minutos_turno)
    performance = round(min(100.0, atendimento_meta), 1) if atendimento_meta is not None else None
    qualidade = _pct(primeira, realizada)
    if disponibilidade is not None and performance is not None and qualidade is not None:
        oee_pct = round((disponibilidade / 100.0) * (performance / 100.0) * (qualidade / 100.0) * 100.0, 1)
    else:
        oee_pct = None
    return {
        "oee_pct": oee_pct,
        "disponibilidade_pct": disponibilidade,
        "performance_pct": performance,
        "qualidade_pct": qualidade,
        "unidades_boas": primeira,
        "unidades_reprovadas": realizada - primeira,
    }


def _qualidade_pim(sessao: Session, f: Filtro, turnos: Turnos, lista_perdas: list[Perda], realizada: int,
                   primeira: int, retrabalho: int, indice_retrabalho: float | None) -> dict[str, Any]:
    """FPY, retrabalho e scrap sobre os mesmos notebooks da produção realizada; reparo e MRB são o que está lá agora."""
    consulta = (select(Etapa.nome, func.count()).join(Producao, Producao.etapa_id == Etapa.id)
                .where(Etapa.nome.in_([ETAPA_TRIAGEM, ETAPA_REPARO, ETAPA_RETESTE, ETAPA_MRB]))
                .group_by(Etapa.nome))
    if f.modelo_id:
        consulta = consulta.where(Producao.modelo_id == f.modelo_id)
    agora = dict(sessao.execute(consulta).all())
    unidades_avaliadas = realizada
    fpy_aprovadas = primeira
    reprocessadas = retrabalho
    em_reparo = sum(agora.get(n, 0) for n in (ETAPA_TRIAGEM, ETAPA_REPARO, ETAPA_RETESTE))
    em_quarentena_mrb = agora.get(ETAPA_MRB, 0)
    qtd_scrap = scrap(sessao, f, turnos)
    perdas_automaticas = sum(
        p.quantidade for p in lista_perdas if p.origem in ("automatico_reparo", "automatico_mrb")
    )
    perdas_manuais = sum(p.quantidade for p in lista_perdas if p.origem not in ("automatico_reparo", "automatico_mrb"))

    return {
        "unidades_avaliadas": unidades_avaliadas,
        "fpy_aprovadas": fpy_aprovadas,
        "fpy_pct": _pct(fpy_aprovadas, unidades_avaliadas),
        "reprocessadas": reprocessadas,
        "retrabalho_pct": indice_retrabalho,
        "scrap": qtd_scrap,
        "scrap_pct": _pct(qtd_scrap, unidades_avaliadas),
        "em_reparo": em_reparo,
        "em_quarentena_mrb": em_quarentena_mrb,
        "perdas_automaticas": perdas_automaticas,
        "perdas_manuais": perdas_manuais,
    }


def _quadro_hora_a_hora(
    f: Filtro, turnos: Turnos, lista_metas: list[MetaEfetiva], eventos: list[Evento]
) -> list[dict[str, Any]]:
    por_hora: dict[int, dict[str, int]] = defaultdict(lambda: {"aprovada": 0, "reprovada": 0})
    turno_hora: dict[int, str] = {}
    for e in eventos:
        if e.tipo not in ("aprovada", "reprovada"):
            continue
        _, turno = turnos.classificar(e.instante)
        if f.turno_id and (turno is None or turno.id != f.turno_id):
            continue
        hora = tempo.utc(e.instante).astimezone(tempo.FUSO_FABRICA).hour
        por_hora[hora][e.tipo] += 1
        if turno is not None:
            turno_hora[hora] = turno.nome

    meta_total = sum(m.quantidade for m in lista_metas)
    horas_turno: list[tuple[int, str]] = []
    for t in turnos.lista:
        if f.turno_id and t.id != f.turno_id:
            continue
        h_ini = t.hora_inicio.hour
        h_fim = t.hora_fim.hour if t.hora_fim > t.hora_inicio else 24
        for h in range(h_ini, min(24, max(h_ini + 1, h_fim))):
            horas_turno.append((h, t.nome))
            turno_hora.setdefault(h, t.nome)

    horas_ordenadas = sorted(set(por_hora) | {h for h, _ in horas_turno})
    qtd_horas_meta = max(1, len(horas_turno) or len(horas_ordenadas))
    meta_hora = round(meta_total / qtd_horas_meta) if meta_total else 0

    acumulado = 0
    quadro = []
    for h in horas_ordenadas:
        aprov = por_hora[h]["aprovada"]
        reprov = por_hora[h]["reprovada"]
        real = aprov + reprov
        acumulado += real
        quadro.append(
            {
                "hora": f"{h:02d}:00",
                "turno": turno_hora.get(h, "Turno Extra"),
                "meta_hora": meta_hora,
                "realizada": real,
                "aprovada": aprov,
                "reprovada": reprov,
                "acumulado": acumulado,
            }
        )
    return quadro


def _conformidade_ppb(sessao: Session, f: Filtro) -> dict[str, Any]:
    inicio, fim = _janela(f)
    por_origem: Counter = Counter()
    for orig, total in sessao.execute(_saidas(Baixa.origem_fiscal, func.coalesce(func.sum(Baixa.quantidade), 0),
                                              inicio=inicio, fim=fim, modelo_id=f.modelo_id)
                                      .group_by(Baixa.origem_fiscal)).all():
        por_origem[orig] += int(total)
    for orig, total in sessao.execute(_consumos(Consumo.origem_fiscal, func.coalesce(func.sum(Consumo.quantidade), 0),
                                                inicio=inicio, fim=fim, modelo_id=f.modelo_id)
                                      .group_by(Consumo.origem_fiscal)).all():
        por_origem[orig] += int(total)

    # Notebooks que chegaram na Expedição no período e, deles, os com rastreabilidade completa: cada componente da
    # lista do modelo tem consumo registrado com origem fiscal (o que a prestação de contas do PPB pede).
    consulta_exp = (select(Producao.id, Producao.modelo_id)
                    .join(Passagem, Passagem.producao_id == Producao.id)
                    .join(Etapa, Etapa.id == Passagem.etapa_id)
                    .where(Etapa.nome == ETAPA_FINAL, Passagem.registrada_em >= inicio, Passagem.registrada_em < fim)
                    .distinct())
    if f.modelo_id:
        consulta_exp = consulta_exp.where(Producao.modelo_id == f.modelo_id)
    expedidos = dict(sessao.execute(consulta_exp).all())
    lista_modelo: dict[int, set[int]] = defaultdict(set)
    for modelo_id, componente_id in sessao.execute(
        select(ModeloComponente.modelo_id, ModeloComponente.componente_id)
        .where(ModeloComponente.modelo_id.in_(set(expedidos.values())))
    ):
        lista_modelo[modelo_id].add(componente_id)
    consumidos: dict[int, set[int]] = defaultdict(set)
    for producao_id, componente_id in sessao.execute(
        select(Consumo.producao_id, Consumo.componente_id)
        .where(Consumo.producao_id.in_(list(expedidos)), Consumo.origem_fiscal.is_not(None))
    ):
        consumidos[producao_id].add(componente_id)
    conformes = sum(1 for pid, mid in expedidos.items() if lista_modelo[mid] and lista_modelo[mid] <= consumidos[pid])

    return {
        "ppb_zfm": por_origem.get(OrigemFiscal.PPB_ZFM.value, 0),
        "nacional": por_origem.get(OrigemFiscal.NACIONAL.value, 0),
        "importado": por_origem.get(OrigemFiscal.IMPORTADO.value, 0),
        "total_baixas": sum(por_origem.values()),
        "unidades_expedidas": len(expedidos),
        "unidades_conformes_ltai": conformes,
        "rastreabilidade_completa_pct": _pct(conformes, len(expedidos)),
    }


def _detalhamento_paradas(lista_chamados: list[tuple[Chamado, Turno]], minutos_parada: int) -> dict[str, Any]:
    agora = tempo.agora()
    chamados_unicos = list({c.id: c for c, _ in lista_chamados}.values())
    espera_peca = sum(
        round(float(c.tempo_espera_peca_min or 0))
        + (
            tempo.minutos_entre(c.pausado_peca_em, agora)
            if c.status_chamado == StatusChamado.AGUARDANDO_PECA and c.pausado_peca_em
            else 0
        )
        for c in chamados_unicos
        if c.status_chamado != StatusChamado.CANCELADO
    )
    tryout = sum(
        tempo.minutos_entre(c.data_hora_conclusao_tecnica, c.data_hora_fim_atendimento or agora)
        for c in chamados_unicos
        if c.data_hora_conclusao_tecnica and c.status_chamado != StatusChamado.CANCELADO
    )
    reparo_tecnico = max(0, minutos_parada - espera_peca - tryout)
    return {
        "reparo_tecnico_minutos": reparo_tecnico,
        "espera_peca_minutos": espera_peca,
        "tryout_minutos": tryout,
        "preventivas_total": sum(1 for c in chamados_unicos if c.tipo_manutencao == "PREVENTIVA"),
        "corretivas_total": sum(1 for c in chamados_unicos if c.tipo_manutencao == "CORRETIVA"),
        "aguardando_liberacao_agora": sum(
            1 for c in chamados_unicos if c.status_chamado == StatusChamado.AGUARDANDO_LIBERACAO
        ),
    }


def _contagem_somada(pares) -> list[dict[str, Any]]:
    total: Counter = Counter()
    for rotulo, quantidade in pares:
        total[rotulo] += quantidade
    return [{"rotulo": r, "quantidade": n} for r, n in sorted(total.items(), key=lambda x: (-x[1], x[0]))]


def _linhas_producao(prod, lista_metas: list[MetaEfetiva], turnos: Turnos, modelos: dict[int, str]) -> list[dict[str, Any]]:
    """Uma linha por dia, turno e modelo com produção ou meta, da mais recente para a mais antiga."""
    meta_por_chave: Counter = Counter()
    origem: dict[tuple[date, int, int], str] = {}
    for m in lista_metas:
        meta_por_chave[(m.data, m.turno_id, m.modelo_id)] += m.quantidade
        origem[(m.data, m.turno_id, m.modelo_id)] = m.origem
    linhas = []
    for chave in sorted(set(prod) | set(meta_por_chave), key=lambda c: (c[0], turnos.por_id[c[1]].hora_inicio, modelos[c[2]]),
                        reverse=True):
        dia, turno_id, modelo_id = chave
        v = prod.get(chave, {"aprovada": 0, "reprovada": 0})
        realizada = v["aprovada"] + v["reprovada"]
        meta = meta_por_chave.get(chave, 0)
        linhas.append({
            "data": dia, "turno_id": turno_id, "turno": turnos.por_id[turno_id].nome, "modelo": modelos[modelo_id],
            "realizada": realizada, "aprovada": v["aprovada"], "reprovada": v["reprovada"], "meta": meta,
            "meta_origem": origem.get(chave),
            "atendimento_meta": _pct(realizada, meta),
        })
    return linhas


def historico_producao(sessao: Session, f: Filtro) -> list[dict[str, Any]]:
    """Uma linha por dia, turno e modelo, com o que foi produzido e a meta (T08 do sistema antigo)."""
    f.validar()
    turnos = Turnos(sessao)
    modelos = {m.id: m.nome for m in sessao.scalars(select(Modelo))}
    return _linhas_producao(producao(sessao, f, turnos), metas(sessao, f), turnos, modelos)


# ---------------------------------------------------------------- abas por setor


def _dia(instante: datetime) -> date:
    return tempo.utc(instante).astimezone(tempo.FUSO_FABRICA).date()


def _dias(f: Filtro) -> list[date]:
    return [f.de + timedelta(days=i) for i in range((f.ate - f.de).days + 1)]


def lead_time(sessao: Session, f: Filtro, turnos: Turnos, modelos: dict[int, str]) -> dict[str, Any]:
    """Do início da produção até a chegada na Expedição, para os notebooks expedidos no período."""
    inicio, fim = _janela(f)
    chegada: dict[int, tuple[datetime, datetime, int]] = {}
    for producao_id, quando, iniciada, modelo_id in sessao.execute(
        select(Passagem.producao_id, Passagem.registrada_em, Producao.iniciada_em, Producao.modelo_id)
        .join(Etapa, Etapa.id == Passagem.etapa_id)
        .join(Producao, Producao.id == Passagem.producao_id)
        .where(Etapa.nome == ETAPA_FINAL, Passagem.registrada_em >= inicio, Passagem.registrada_em < fim)
    ):
        if producao_id not in chegada or quando < chegada[producao_id][0]:
            chegada[producao_id] = (quando, iniciada, modelo_id)
    por_modelo: dict[int, list[int]] = defaultdict(list)
    for quando, iniciada, modelo_id in chegada.values():
        _, turno = turnos.classificar(quando)
        if (f.turno_id and (turno is None or turno.id != f.turno_id)) or (f.modelo_id and modelo_id != f.modelo_id):
            continue
        por_modelo[modelo_id].append(tempo.minutos_entre(iniciada, quando, minimo=0))
    todos = [m for lista in por_modelo.values() for m in lista]
    return {
        "minutos": round(sum(todos) / len(todos)) if todos else None,
        "expedidos": len(todos),
        "por_modelo": [{"modelo": modelos[mid], "minutos": round(sum(v) / len(v)), "expedidos": len(v)}
                       for mid, v in sorted(por_modelo.items(), key=lambda x: modelos[x[0]])],
    }


def em_producao(sessao: Session, f: Filtro) -> dict[str, Any]:
    """Notebooks ainda não expedidos, por etapa atual (agora: não depende do período)."""
    consulta = select(Producao.etapa_id, func.count()).group_by(Producao.etapa_id)
    if f.modelo_id:
        consulta = consulta.where(Producao.modelo_id == f.modelo_id)
    contagem = dict(sessao.execute(consulta).all())
    etapas = [e for e in sessao.scalars(select(Etapa).order_by(Etapa.ordem)) if e.nome != ETAPA_FINAL]
    por_etapa = [{"rotulo": e.nome, "quantidade": contagem.get(e.id, 0), "lateral": e.ordem >= ORDEM_LATERAL} for e in etapas]
    return {"total": sum(e["quantidade"] for e in por_etapa), "por_etapa": por_etapa}


def _qualidade(ocs: list[Ocorrencia], f: Filtro) -> dict[str, Any]:
    status = Counter(o.status for o in ocs)
    criticas = sorted((o for o in ocs if o.classificacao == Classificacao.CRITICO), key=lambda o: o.ocorrida_em, reverse=True)
    por_dia = Counter(_dia(o.ocorrida_em) for o in ocs)
    return {
        "ocorrencias": len(ocs),
        "abertas": status[StatusOcorrencia.ABERTA.value],
        "em_analise": status[StatusOcorrencia.EM_ANALISE.value],
        "resolvidas": status[StatusOcorrencia.RESOLVIDA.value],
        "criticas": len(criticas),
        "criticas_pendentes": sum(1 for o in criticas if o.status != StatusOcorrencia.RESOLVIDA),
        "por_tipo": _contagem(o.tipo_defeito.nome for o in ocs),
        "por_maquina": _contagem(f"{o.equipamento.codigo_tag} · {o.equipamento.nome}" for o in ocs)[:10],
        "por_dia": [{"data": d.isoformat(), "quantidade": por_dia[d]} for d in _dias(f)],
        "criticas_recentes": [
            {"id": o.id, "ocorrida_em": tempo.utc(o.ocorrida_em), "defeito": o.tipo_defeito.nome,
             "numero_serie": o.produto.numero_serie, "modelo": o.produto.modelo, "estacao": o.estacao.nome, "status": o.status}
            for o in criticas[:5]
        ],
    }


def _manutencao(sessao: Session, f: Filtro, turnos: Turnos, lista_chamados: list[tuple[Chamado, Turno]],
                lista_paradas: list[Parada], em_andamento: list[dict[str, Any]]) -> dict[str, Any]:
    """MTTR, MTBF, MTTA e disponibilidade com as fórmulas da Manutenção, sobre o tempo de turno do período
    (máquinas ativas × dias × duração dos turnos)."""
    maquinas = list(sessao.scalars(select(Equipamento).where(Equipamento.ativo.is_(True))))
    minutos_turno = sum(t.duracao_min for t in turnos.lista if not f.turno_id or t.id == f.turno_id)
    lista = [c for c, _ in lista_chamados]
    r = resumo(lista, maquinas, tempo.agora(), len(maquinas) * len(_dias(f)) * minutos_turno)
    paradas_agora = {p["maquina"] for p in em_andamento}
    setor: dict[str, dict[str, int]] = defaultdict(lambda: {"minutos": 0, "paradas": 0})
    maquina: dict[int, dict[str, Any]] = {}
    por_dia: Counter = Counter()
    for p in lista_paradas:
        e = p.chamado.equipamento
        setor[e.setor]["minutos"] += p.minutos
        setor[e.setor]["paradas"] += 1
        m = maquina.setdefault(e.id, {"maquina": e.codigo_tag, "nome": e.nome, "setor": e.setor, "minutos": 0, "paradas": 0,
                                      "parada_agora": e.codigo_tag in paradas_agora})
        m["minutos"] += p.minutos
        m["paradas"] += 1
        por_dia[_dia(p.chamado.data_hora_abertura)] += p.minutos
    return {
        "disponibilidade": r["disponibilidade_pct"] if maquinas and minutos_turno else None,
        "mttr_minutos": r["mttr_minutos"] if r["chamados_concluidos"] else None,
        "mtta_minutos": r["mtta_minutos"] if any(c.data_hora_inicio_atendimento for c in lista) else None,
        "mtbf_minutos": r["mtbf_minutos"] if r["corretivas"] else None,
        "chamados": len(lista),
        "chamados_ativos": r["chamados_abertos"] + r["chamados_em_andamento"],
        "por_setor": sorted(({"setor": s, **v} for s, v in setor.items()), key=lambda x: (-x["minutos"], x["setor"])),
        "por_maquina": sorted(maquina.values(), key=lambda x: (-x["minutos"], x["maquina"]))[:10],
        "por_dia": [{"data": d.isoformat(), "minutos": por_dia[d]} for d in _dias(f)],
        "por_causa": _contagem((c.causa_raiz or "").strip() or SEM_LAUDO for c in lista),
    }


def _saidas(*colunas, inicio, fim, modelo_id=None):
    """Entregas à linha no período (baixas de solicitações que não são reposição de estoque)."""
    consulta = (select(*colunas).join(Solicitacao, Solicitacao.id == Baixa.solicitacao_id)
                .where(Baixa.registrada_em >= inicio, Baixa.registrada_em < fim,
                       Solicitacao.motivo_solicitacao != MotivoSolicitacao.REPOSICAO_ESTOQUE.value))
    if modelo_id:
        consulta = consulta.join(Producao, Producao.id == Solicitacao.producao_id).where(Producao.modelo_id == modelo_id)
    return consulta


def _consumos(*colunas, inicio, fim, modelo_id=None):
    """Consumo da lista do modelo na Expedição, no período."""
    consulta = select(*colunas).where(Consumo.registrado_em >= inicio, Consumo.registrado_em < fim)
    if modelo_id:
        consulta = consulta.join(Producao, Producao.id == Consumo.producao_id).where(Producao.modelo_id == modelo_id)
    return consulta


def materiais(sessao: Session, f: Filtro) -> dict[str, Any]:
    """Estoque e pedidos à linha em aberto agora; saídas do estoque no período (entregas e consumo na Expedição).

    O modelo filtra pedidos e saídas (o estoque é um só). Pedidos de reposição trazem material: não contam como falta.
    """
    inicio, fim = _janela(f)
    consulta = select(Solicitacao).where(Solicitacao.status.in_([s.value for s in SOLICITACAO_ABERTA]),
                                         Solicitacao.motivo_solicitacao != MotivoSolicitacao.REPOSICAO_ESTOQUE.value)
    if f.modelo_id:
        consulta = consulta.join(Producao, Producao.id == Solicitacao.producao_id).where(Producao.modelo_id == f.modelo_id)
    abertas = list(sessao.scalars(consulta))
    falta: Counter = Counter()
    producoes: dict[int, set[int]] = defaultdict(set)
    for s in abertas:
        falta[s.componente_id] += max(s.quantidade - s.quantidade_baixada, 0)
        producoes[s.componente_id].add(s.producao_id)

    componentes = {c.id: c for c in sessao.scalars(select(Componente).where(Componente.ativo.is_(True)))}
    criticos = [c for c in componentes.values() if c.estoque <= ESTOQUE_CRITICO or c.estoque < falta[c.id]]

    qtd_entregas, unid_entregas = sessao.execute(_saidas(
        func.count(Baixa.id), func.coalesce(func.sum(Baixa.quantidade), 0),
        inicio=inicio, fim=fim, modelo_id=f.modelo_id)).one()
    qtd_consumos, unid_consumos = sessao.execute(_consumos(
        func.count(Consumo.id), func.coalesce(func.sum(Consumo.quantidade), 0),
        inicio=inicio, fim=fim, modelo_id=f.modelo_id)).one()
    qtd_baixas, unidades = qtd_entregas + qtd_consumos, int(unid_entregas) + int(unid_consumos)

    def componente(cid: int, ids: set[int]) -> dict[str, Any]:
        c = componentes.get(cid)
        return {"sku": c.sku if c else "?", "nome": c.nome if c else "", "producoes": len(ids), "quantidade": falta[cid],
                "insuficiente": bool(c) and c.estoque < falta[cid]}

    return {
        "pendentes": sum(1 for s in abertas if s.status == StatusSolicitacao.PENDENTE),
        "parciais": sum(1 for s in abertas if s.status == StatusSolicitacao.PARCIAL),
        "producoes_com_pendencia": len({s.producao_id for s in abertas}),
        "baixas": qtd_baixas,
        "unidades_baixadas": int(unidades),
        "limite_critico": ESTOQUE_CRITICO,
        "estoque_critico": [
            {"sku": c.sku, "nome": c.nome, "estoque": c.estoque, "pedido": falta[c.id], "insuficiente": c.estoque < falta[c.id]}
            for c in sorted(criticos, key=lambda c: (c.estoque >= falta[c.id], c.estoque, c.sku))
        ],
        "pendencias_por_componente": sorted((componente(cid, ids) for cid, ids in producoes.items()),
                                            key=lambda x: (-x["producoes"], x["sku"])),
    }


# ---------------------------------------------------------------- dados das outras áreas (PCP, bancada, MNT)


def _no_filtro(instante: datetime, f: Filtro, turnos: Turnos) -> bool:
    """O evento está no turno do filtro (sem filtro de turno, vale qualquer horário)."""
    if not f.turno_id:
        return True
    _, turno = turnos.classificar(instante)
    return turno is not None and turno.id == f.turno_id


OP_ATIVAS = (StatusOP.PLANEJADA, StatusOP.AGUARDANDO_KITTING, StatusOP.AGUARDANDO_ABASTECIMENTO,
             StatusOP.LIBERADA_SETUP, StatusOP.EM_PRODUCAO)


def ordens(sessao: Session, f: Filtro) -> dict[str, Any]:
    """OPs em aberto agora e as planejadas para o período, com o andamento das unidades de cada uma."""
    consulta = select(OrdemProducao).where(or_(
        OrdemProducao.status_op.in_([s.value for s in OP_ATIVAS]),
        and_(OrdemProducao.data_planejada >= f.de, OrdemProducao.data_planejada <= f.ate)))
    if f.modelo_id:
        consulta = consulta.where(OrdemProducao.modelo_id == f.modelo_id)
    lista = list(sessao.scalars(consulta.order_by(OrdemProducao.data_planejada.nulls_last(), OrdemProducao.id)).unique())
    oqc = sessao.scalar(select(Etapa.ordem).where(Etapa.nome == ETAPA_APROVADO_RAS))
    andamento: dict[int, Counter] = defaultdict(Counter)
    if lista:
        for op_id, ordem, nome, qtd in sessao.execute(
            select(Producao.ordem_producao_id, Etapa.ordem, Etapa.nome, func.count())
            .join(Etapa, Etapa.id == Producao.etapa_id)
            .where(Producao.ordem_producao_id.in_([o.id for o in lista]))
            .group_by(Producao.ordem_producao_id, Etapa.ordem, Etapa.nome)
        ):
            if nome == ETAPA_SCRAP:
                andamento[op_id]["scrap"] += qtd
            elif ordem >= ORDEM_LATERAL:
                andamento[op_id]["reparo"] += qtd
            elif oqc is not None and ordem > oqc:
                andamento[op_id]["aprovadas"] += qtd
            else:
                andamento[op_id]["em_linha"] += qtd
    nomes_turno = {t.id: t.nome for t in sessao.scalars(select(Turno))}
    status = Counter(o.status_op for o in lista if o.status_op in OP_ATIVAS)
    return {
        "abertas": sum(status.values()),
        "por_status": {s.value: status[s.value] for s in OP_ATIVAS},
        "lista": [{
            "id": o.id, "codigo": o.codigo_op, "modelo": o.modelo.nome, "status": o.status_op, "meta": o.quantidade_meta,
            "data_planejada": o.data_planejada, "turno": nomes_turno.get(o.turno_id) if o.turno_id else None,
            "aprovadas": andamento[o.id]["aprovadas"], "em_linha": andamento[o.id]["em_linha"],
            "reparo": andamento[o.id]["reparo"], "scrap": andamento[o.id]["scrap"],
            "progresso": _pct(andamento[o.id]["aprovadas"], o.quantidade_meta),
        } for o in lista[:30]],
    }


def reprovacoes_por_motivo(sessao: Session, f: Filtro, turnos: Turnos) -> list[dict[str, Any]]:
    """Pareto dos motivos das não conformidades registradas na Rastreabilidade no período."""
    inicio, fim = _janela(f)
    consulta = (select(NaoConformidade.motivo_reprovacao, NaoConformidade.registrada_em)
                .join(Producao, Producao.id == NaoConformidade.producao_id)
                .where(NaoConformidade.registrada_em >= inicio, NaoConformidade.registrada_em < fim))
    if f.modelo_id:
        consulta = consulta.where(Producao.modelo_id == f.modelo_id)
    return _contagem((motivo or "").strip() or "Sem motivo informado"
                     for motivo, quando in sessao.execute(consulta) if _no_filtro(quando, f, turnos))[:10]


def bancada(sessao: Session, f: Filtro, turnos: Turnos) -> dict[str, Any]:
    """Bancada de reparo, MRB e planos 8D/5W2H: o que foi feito no período e o que está pendente agora."""
    inicio, fim = _janela(f)
    agora = tempo.agora()

    def do_modelo(consulta, coluna_producao):
        if f.modelo_id:
            return consulta.join(Producao, Producao.id == coluna_producao).where(Producao.modelo_id == f.modelo_id)
        return consulta

    concluidos = [l for l in sessao.scalars(do_modelo(
        select(LaudoReparo).where(LaudoReparo.concluido_em >= inicio, LaudoReparo.concluido_em < fim),
        LaudoReparo.producao_id)).unique() if _no_filtro(l.concluido_em, f, turnos)]
    retestes = [l for l in sessao.scalars(do_modelo(
        select(LaudoReparo).where(LaudoReparo.retestado_em >= inicio, LaudoReparo.retestado_em < fim),
        LaudoReparo.producao_id)).unique() if _no_filtro(l.retestado_em, f, turnos)]
    pendentes = list(sessao.scalars(do_modelo(
        select(LaudoReparo).where(or_(LaudoReparo.concluido_em.is_(None),
                                      and_(LaudoReparo.resultado_reteste.is_(None),
                                           LaudoReparo.parecer_reparo == ParecerReparo.ENVIAR_RETESTE.value))),
        LaudoReparo.producao_id)).unique())
    decisoes = [d for d in sessao.scalars(do_modelo(
        select(DecisaoMRB).where(DecisaoMRB.decidido_em >= inicio, DecisaoMRB.decidido_em < fim),
        DecisaoMRB.producao_id)).unique() if _no_filtro(d.decidido_em, f, turnos)]
    consulta_mrb = (select(func.count()).select_from(Producao).join(Etapa, Etapa.id == Producao.etapa_id)
                    .where(Etapa.nome == ETAPA_MRB))
    if f.modelo_id:
        consulta_mrb = consulta_mrb.where(Producao.modelo_id == f.modelo_id)

    planos = list(sessao.scalars(select(PlanoAcao).where(PlanoAcao.status != StatusPlanoAcao.CONCLUIDO_EFICAZ.value)))
    acoes = [a for p in planos for a in p.acoes if a.status != StatusAcao5W2H.CONCLUIDA]
    atrasadas = sorted((a for a in acoes if a.quando is not None and tempo.utc(a.quando) < agora),
                       key=lambda a: tempo.utc(a.quando))
    tempos = [tempo.minutos_entre(l.iniciado_em, l.concluido_em, minimo=0) for l in concluidos]
    return {
        "reparos_concluidos": len(concluidos),
        "tempo_medio_reparo_min": round(sum(tempos) / len(tempos)) if tempos else None,
        "por_causa": _contagem(l.causa_defeito or "NAO_INFORMADA" for l in concluidos),
        "enviados_scrap": sum(1 for l in concluidos if l.parecer_reparo == ParecerReparo.SOLICITAR_SCRAP),
        "reteste_aprovados": sum(1 for l in retestes if l.resultado_reteste == ResultadoReteste.APROVADO),
        "reteste_reprovados": sum(1 for l in retestes if l.resultado_reteste == ResultadoReteste.REPROVADO),
        "na_bancada_agora": sum(1 for l in pendentes if l.concluido_em is None),
        "aguardando_reteste_agora": sum(1 for l in pendentes if l.concluido_em is not None),
        "mrb_decisoes": _contagem(d.decisao for d in decisoes),
        "mrb_aguardando_agora": sessao.scalar(consulta_mrb) or 0,
        "planos_8d_abertos": len(planos),
        "planos_8d_aguardando_verificacao": sum(1 for p in planos if p.status == StatusPlanoAcao.AGUARDANDO_VERIFICACAO),
        "acoes_5w2h_pendentes": len(acoes),
        "total_acoes_atrasadas": len(atrasadas),
        "acoes_5w2h_atrasadas": [
            {"plano_id": a.plano_id, "o_que": a.o_que, "quem": a.quem.nome, "quando": tempo.utc(a.quando),
             "dias_atraso": max((agora - tempo.utc(a.quando)).days, 0)}
            for a in atrasadas[:5]],
    }


def manutencao_planejada(sessao: Session, f: Filtro, turnos: Turnos) -> dict[str, Any]:
    """Preventivas vencidas e próximas, peças de manutenção (MRO) abaixo do mínimo e checklists TPM do período."""
    inicio, fim = _janela(f)
    agora = tempo.agora()
    planos = list(sessao.scalars(select(PlanoPreventiva).where(PlanoPreventiva.ativo.is_(True))
                                 .order_by(PlanoPreventiva.proxima_execucao_em)))
    vencidos = [p for p in planos if tempo.utc(p.proxima_execucao_em) < agora]
    proximos = [p for p in planos if agora <= tempo.utc(p.proxima_execucao_em) < agora + timedelta(days=7)]
    pecas = sorted((p for p in sessao.scalars(select(Peca).where(Peca.ativo.is_(True)))
                    if p.estoque_atual < p.estoque_minimo),
                   key=lambda p: (p.estoque_atual - p.estoque_minimo, p.codigo_peca))
    tpm = [c for c in sessao.scalars(select(ChecklistTPM).where(ChecklistTPM.registrado_em >= inicio,
                                                                ChecklistTPM.registrado_em < fim)
                                     .order_by(ChecklistTPM.registrado_em.desc()))
           if _no_filtro(c.registrado_em, f, turnos)]
    anomalias = [c for c in tpm if c.status == StatusTPM.ANOMALIA_DETECTADA]
    estacoes = {e.id: e.nome for e in sessao.scalars(select(Estacao))}
    return {
        "preventivas_ativas": len(planos),
        "preventivas_vencidas": [
            {"plano": p.nome, "maquina": p.equipamento.codigo_tag, "nome": p.equipamento.nome,
             "venceu_em": tempo.utc(p.proxima_execucao_em),
             "dias_atraso": (agora - tempo.utc(p.proxima_execucao_em)).days}
            for p in vencidos],
        "preventivas_proximos_7_dias": len(proximos),
        "pecas_abaixo_minimo": [
            {"codigo": p.codigo_peca, "nome": p.nome, "estoque": float(p.estoque_atual),
             "minimo": float(p.estoque_minimo), "unidade": p.unidade_medida} for p in pecas],
        "tpm_checklists": len(tpm),
        "tpm_anomalias": len(anomalias),
        "tpm_anomalias_recentes": [
            {"quando": tempo.utc(c.registrado_em), "estacao": estacoes.get(c.estacao_id, "?"),
             "maquina": c.equipamento.codigo_tag if c.equipamento else None, "observacao": c.observacao,
             "chamado_id": c.chamado_gerado_id} for c in anomalias[:5]],
    }


def reposicao(sessao: Session) -> dict[str, Any]:
    """Pedidos de reposição de estoque em aberto agora (trazem material: ficam fora das pendências da linha)."""
    abertas = list(sessao.scalars(select(Solicitacao).where(
        Solicitacao.status.in_([s.value for s in SOLICITACAO_ABERTA]),
        Solicitacao.motivo_solicitacao == MotivoSolicitacao.REPOSICAO_ESTOQUE.value)))
    return {
        "itens_abertos": len(abertas),
        "pedidos_abertos": len({s.pedido_id if s.pedido_id is not None else -s.id for s in abertas}),
        "unidades_pendentes": sum(max(s.quantidade - s.quantidade_baixada, 0) for s in abertas),
    }
