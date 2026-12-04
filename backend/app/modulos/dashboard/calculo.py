"""Indicadores do painel, calculados na hora a partir dos módulos (portado de dashboard/servicos/calculadora.py).

Fórmulas (relatório da OA2, seção 2.4), as mesmas do sistema antigo:
  Atendimento da meta  = produção realizada ÷ meta × 100                       (%)
  Produtividade        = produção realizada ÷ (duração dos turnos − paradas)  (un/h)
  Índice de defeitos   = reprovados ÷ produção realizada × 100                 (%)
  Índice de retrabalho = notebooks em reprocesso ÷ produção realizada × 100    (%)
  Tempo de parada      = soma das durações das paradas                         (min)
  Perdas               = soma das quantidades perdidas, por tipo               (un)

De onde vem cada dado (antes eram cópias sincronizadas por HTTP):
  - Produção: passagens da RAS pelas etapas Aprovado (aprovada) e Reprovado (reprovada); realizada = soma das duas.
  - Retrabalho e defeitos por estação: ocorrências visíveis da QLD (retrabalho = situação Em reprocesso).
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

from sqlalchemy import func, select
from sqlalchemy.orm import Session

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
from app.modulos.manutencao.constantes import STATUS_ATIVOS, StatusChamado, StatusEquipamento
from app.modulos.manutencao.indicadores import SEM_LAUDO, downtime_efetivo, resumo
from app.modulos.manutencao.modelos import Chamado, Equipamento
from app.modulos.qualidade.constantes import (
    Classificacao,
    DisposicaoOcorrencia,
    SituacaoProduto,
    StatusOcorrencia,
)
from app.modulos.qualidade.modelos import Ocorrencia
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
    StatusSolicitacao,
)

_ETAPAS_APROVADO = (ETAPA_APROVADO, ETAPA_APROVADO_RAS)
_ETAPAS_REPROVADO = (ETAPA_REPROVADO, ETAPA_REPROVADO_RAS)
from app.modulos.rastreabilidade.modelos import (
    Baixa, Componente, Consumo, Etapa, Modelo, Passagem, Producao, Solicitacao,
)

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


def producao(sessao: Session, f: Filtro, turnos: Turnos) -> dict[tuple[date, int, int], dict[str, int]]:
    """(dia, turno, modelo) -> {aprovada, reprovada}, das passagens da RAS por Aprovado e Reprovado."""
    inicio, fim = _janela(f)
    linhas = sessao.execute(
        select(Passagem.registrada_em, Etapa.nome, Producao.modelo_id)
        .join(Etapa, Etapa.id == Passagem.etapa_id)
        .join(Producao, Producao.id == Passagem.producao_id)
        .where(Passagem.registrada_em >= inicio, Passagem.registrada_em < fim,
               Etapa.nome.in_([*_ETAPAS_APROVADO, *_ETAPAS_REPROVADO]))
    ).all()
    resultado: dict[tuple[date, int, int], dict[str, int]] = defaultdict(lambda: {"aprovada": 0, "reprovada": 0})
    for quando, etapa, modelo_id in linhas:
        dia, turno = turnos.classificar(quando)
        if turno is None or (f.turno_id and turno.id != f.turno_id) or (f.modelo_id and modelo_id != f.modelo_id):
            continue
        resultado[(dia, turno.id, modelo_id)]["aprovada" if etapa in _ETAPAS_APROVADO else "reprovada"] += 1
    return resultado


def metas(sessao: Session, f: Filtro) -> list[Meta]:
    consulta = select(Meta).where(Meta.data >= f.de, Meta.data <= f.ate)
    if f.turno_id:
        consulta = consulta.where(Meta.turno_id == f.turno_id)
    if f.modelo_id:
        consulta = consulta.where(Meta.modelo_id == f.modelo_id)
    return list(sessao.scalars(consulta))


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
    prod = producao(sessao, f, turnos)
    lista_metas = metas(sessao, f)
    ocs = ocorrencias(sessao, f, turnos)
    lista_chamados = chamados(sessao, f, turnos)
    lista_paradas = paradas(lista_chamados)
    lista_perdas = perdas(sessao, f)
    limites = {l.indicador: l for l in sessao.scalars(select(Limite))}

    aprovada = sum(v["aprovada"] for v in prod.values())
    reprovada = sum(v["reprovada"] for v in prod.values())
    realizada = aprovada + reprovada
    meta = sum(m.quantidade for m in lista_metas)
    retrabalho = sum(1 for o in ocs if o.situacao_produto == SituacaoProduto.EM_REPROCESSO)
    minutos_parada = sum(p.minutos for p in lista_paradas)
    minutos_turno = sum(turnos.por_id[t].duracao_min for (_, t) in {(d, t) for d, t, _ in prod})
    minutos_produtivos = max(minutos_turno - minutos_parada, 0)
    atendimento = _pct(realizada, meta)
    defeitos = _pct(reprovada, realizada)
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
        "indice_defeitos": {"valor": defeitos, "semaforo": semaforo(limites, Indicador.INDICE_DEFEITOS, defeitos)},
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
            "retrabalho_por_estacao": _contagem(o.estacao.nome for o in ocs
                                                if o.situacao_produto == SituacaoProduto.EM_REPROCESSO),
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
        "oee": _oee(aprovada, reprovada, realizada, atendimento, minutos_turno, minutos_produtivos),
        "qualidade_pim": _qualidade_pim(sessao, f, lista_perdas),
        "quadro_hora_a_hora": _quadro_hora_a_hora(sessao, f, turnos, lista_metas),
        "conformidade_ppb": _conformidade_ppb(sessao, f),
        "detalhamento_paradas": _detalhamento_paradas(lista_chamados, minutos_parada),
    }


def _oee(
    aprovada: int,
    reprovada: int,
    realizada: int,
    atendimento_meta: float | None,
    minutos_turno: int,
    minutos_produtivos: int,
) -> dict[str, Any]:
    disponibilidade = _pct(minutos_produtivos, minutos_turno)
    performance = round(min(100.0, atendimento_meta), 1) if atendimento_meta is not None else None
    qualidade = _pct(aprovada, realizada)
    if disponibilidade is not None and performance is not None and qualidade is not None:
        oee_pct = round((disponibilidade / 100.0) * (performance / 100.0) * (qualidade / 100.0) * 100.0, 1)
    else:
        oee_pct = None
    return {
        "oee_pct": oee_pct,
        "disponibilidade_pct": disponibilidade,
        "performance_pct": performance,
        "qualidade_pct": qualidade,
        "unidades_boas": aprovada,
        "unidades_reprovadas": reprovada,
    }


def _qualidade_pim(sessao: Session, f: Filtro, lista_perdas: list[Perda]) -> dict[str, Any]:
    inicio, fim = _janela(f)
    consulta = select(Producao).where(Producao.iniciada_em >= inicio, Producao.iniciada_em < fim)
    if f.modelo_id:
        consulta = consulta.where(Producao.modelo_id == f.modelo_id)
    prods = list(sessao.scalars(consulta).unique())

    unidades_avaliadas = len(prods)
    fpy_aprovadas = sum(1 for p in prods if p.aprovado_primeira_vez)
    reprocessadas = sum(1 for p in prods if not p.aprovado_primeira_vez or p.qtd_retrabalhos > 0)
    em_reparo = sum(
        1 for p in prods if p.etapa and p.etapa.nome in (ETAPA_TRIAGEM, ETAPA_REPARO, ETAPA_RETESTE)
    )
    em_quarentena_mrb = sum(1 for p in prods if p.etapa and p.etapa.nome == ETAPA_MRB)
    scrap = sum(1 for p in prods if p.etapa and p.etapa.nome == ETAPA_SCRAP)
    perdas_automaticas = sum(
        p.quantidade for p in lista_perdas if p.origem in ("automatico_reparo", "automatico_mrb")
    )
    perdas_manuais = sum(p.quantidade for p in lista_perdas if p.origem not in ("automatico_reparo", "automatico_mrb"))

    return {
        "unidades_avaliadas": unidades_avaliadas,
        "fpy_aprovadas": fpy_aprovadas,
        "fpy_pct": _pct(fpy_aprovadas, unidades_avaliadas),
        "reprocessadas": reprocessadas,
        "retrabalho_pct": _pct(reprocessadas, unidades_avaliadas),
        "scrap": scrap,
        "scrap_pct": _pct(scrap, unidades_avaliadas),
        "em_reparo": em_reparo,
        "em_quarentena_mrb": em_quarentena_mrb,
        "perdas_automaticas": perdas_automaticas,
        "perdas_manuais": perdas_manuais,
    }


def _quadro_hora_a_hora(
    sessao: Session, f: Filtro, turnos: Turnos, lista_metas: list[Meta]
) -> list[dict[str, Any]]:
    inicio, fim = _janela(f)
    consulta = (
        select(Passagem.registrada_em, Etapa.nome, Producao.modelo_id)
        .join(Etapa, Etapa.id == Passagem.etapa_id)
        .join(Producao, Producao.id == Passagem.producao_id)
        .where(
            Etapa.nome.in_([*_ETAPAS_APROVADO, *_ETAPAS_REPROVADO]),
            Passagem.registrada_em >= inicio,
            Passagem.registrada_em < fim,
        )
    )
    if f.modelo_id:
        consulta = consulta.where(Producao.modelo_id == f.modelo_id)

    por_hora: dict[int, dict[str, int]] = defaultdict(lambda: {"aprovada": 0, "reprovada": 0})
    turno_hora: dict[int, str] = {}
    for quando, etapa_nome, _ in sessao.execute(consulta):
        _, turno = turnos.classificar(quando)
        if f.turno_id and (turno is None or turno.id != f.turno_id):
            continue
        hora = tempo.utc(quando).astimezone(tempo.FUSO_FABRICA).hour
        chave = "aprovada" if etapa_nome in _ETAPAS_APROVADO else "reprovada"
        por_hora[hora][chave] += 1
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

    consulta_prods = select(Producao).where(Producao.iniciada_em >= inicio, Producao.iniciada_em < fim)
    if f.modelo_id:
        consulta_prods = consulta_prods.where(Producao.modelo_id == f.modelo_id)
    prods = list(sessao.scalars(consulta_prods).unique())

    unidades_ns_ativo = len(prods)
    unidades_com_ns_e_pcb = sum(1 for p in prods if p.id_unica and p.numero_serie and p.ordem_producao_id is not None)
    unidades_expedidas = sum(1 for p in prods if p.etapa and p.etapa.nome == ETAPA_FINAL)
    total_baixas = sum(por_origem.values())

    return {
        "ppb_zfm": por_origem.get(OrigemFiscal.PPB_ZFM.value, 0),
        "nacional": por_origem.get(OrigemFiscal.NACIONAL.value, 0),
        "importado": por_origem.get(OrigemFiscal.IMPORTADO.value, 0),
        "total_baixas": total_baixas,
        "unidades_ns_ativo": unidades_ns_ativo,
        "unidades_conformes_ltai": unidades_com_ns_e_pcb,
        "unidades_expedidas": unidades_expedidas,
        "rastreabilidade_completa_pct": _pct(unidades_com_ns_e_pcb, unidades_ns_ativo) if unidades_ns_ativo else 100.0,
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


def _linhas_producao(prod, lista_metas: list[Meta], turnos: Turnos, modelos: dict[int, str]) -> list[dict[str, Any]]:
    """Uma linha por dia, turno e modelo com produção ou meta, da mais recente para a mais antiga."""
    meta_por_chave: Counter = Counter()
    for m in lista_metas:
        meta_por_chave[(m.data, m.turno_id, m.modelo_id)] += m.quantidade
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
