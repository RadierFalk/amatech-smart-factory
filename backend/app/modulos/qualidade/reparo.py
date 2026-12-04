"""Servicos da Fase 3 (QLD): Bancada de Reparo, Solicitação de Componente (US-REP-05), Reteste, Comite MRB e 8D/5W2H."""
import json
from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.erros import ErroNegocio, NaoEncontrado
from app.modulos.dashboard.constantes import TURNOS_PADRAO
from app.modulos.dashboard.modelos import Perda, TipoPerda, Turno
from app.modulos.qualidade.constantes import (
    CausaDefeitoReparo,
    CausaRaiz6M,
    Classificacao,
    DecisaoMRBEnum,
    DisposicaoOcorrencia,
    ParecerReparo,
    ResultadoReteste,
    StatusAcao5W2H,
    StatusOcorrencia,
    StatusPlanoAcao,
)
from app.modulos.qualidade.modelos import Acao5W2H, DecisaoMRB, Estacao, LaudoReparo, Ocorrencia, PlanoAcao
from app.modulos.rastreabilidade import cadastros as ras_cadastros
from app.modulos.rastreabilidade import producao as ras_producao
from app.modulos.rastreabilidade.constantes import (
    ETAPA_APROVADO,
    ETAPA_MRB,
    ETAPA_REPARO,
    ETAPA_RETESTE,
    ETAPA_SCRAP,
    ETAPA_TRIAGEM,
    LIMITE_MAX_RETRABALHOS,
    ORDEM_LATERAL,
    MotivoSolicitacao,
    Origem,
    StatusOP,
    StatusSolicitacao,
)
from app.modulos.rastreabilidade.modelos import Componente, Etapa, Producao, Solicitacao
from app.modulos.usuarios.modelos import Usuario


def _etapa_obrigatoria(sessao: Session, nome: str) -> Etapa:
    etapa = ras_cadastros.etapa_por_nome(sessao, nome)
    if etapa is None:
        raise ErroNegocio(f"Etapa '{nome}' não cadastrada na Rastreabilidade.", status=409)
    return etapa


def _mover_producao(sessao: Session, producao: Producao, executor: Usuario, nome_etapa: str, **extra) -> None:
    etapa = _etapa_obrigatoria(sessao, nome_etapa)
    if producao.etapa_id == etapa.id:
        return
    ras_producao.avancar_etapa(
        sessao,
        producao.id,
        executor,
        etapa_id=etapa.id,
        origem=Origem.QUALIDADE,
        **extra,
    )


def _obter_ocorrencia_com_producao(sessao: Session, ocorrencia_id: int) -> tuple[Ocorrencia, Producao]:
    oc = sessao.get(Ocorrencia, ocorrencia_id)
    if oc is None or oc.oculta:
        raise NaoEncontrado(f"Ocorrência #{ocorrencia_id} não encontrada.")
    prod = oc.produto.producao
    if prod is None:
        raise ErroNegocio(
            f"Ocorrência #{ocorrencia_id} não possui produção vinculada na Rastreabilidade para movimentação.",
            status=409,
        )
    return oc, prod


def _resolver_turno_e_tipo_perda(sessao: Session, agora: datetime, nome_tipo: str) -> tuple[int, int]:
    turnos = list(sessao.scalars(select(Turno).order_by(Turno.hora_inicio)))
    if not turnos:
        turnos = [Turno(nome=nome, hora_inicio=ini, hora_fim=fim) for nome, ini, fim in TURNOS_PADRAO]
        sessao.add_all(turnos)
        sessao.flush()
    hora_local = agora.astimezone(tempo.FUSO_FABRICA).time().replace(tzinfo=None)
    turno = next((t for t in turnos if t.hora_inicio <= hora_local < t.hora_fim), None)
    if turno is None:
        turno = turnos[0] if hora_local < time(14, 0) else turnos[-1]

    tipo = sessao.scalar(select(TipoPerda).where(func.lower(TipoPerda.nome) == nome_tipo.lower()))
    if tipo is None:
        tipo = TipoPerda(nome=nome_tipo, ativo=True)
        sessao.add(tipo)
        sessao.flush()
    return turno.id, tipo.id


def _registrar_perda_automatica(
    sessao: Session,
    executor: Usuario,
    *,
    oc: Ocorrencia,
    prod: Producao,
    quantidade: int,
    origem: str,
    nome_tipo: str,
    observacao: str,
    componente_id: int | None = None,
    lote_insumo: str | None = None,
) -> Perda:
    agora = tempo.agora()
    turno_id, tipo_id = _resolver_turno_e_tipo_perda(sessao, agora, nome_tipo)
    perda = Perda(
        data=agora.astimezone(tempo.FUSO_FABRICA).date(),
        turno_id=turno_id,
        estacao_id=oc.estacao_id,
        modelo_id=prod.modelo_id,
        tipo_perda_id=tipo_id,
        quantidade=max(1, int(quantidade)),
        observacao=observacao,
        origem=origem,
        ocorrencia_id=oc.id,
        componente_id=componente_id,
        lote_insumo=lote_insumo,
        registrado_por_id=executor.id,
        registrado_em=agora,
    )
    sessao.add(perda)
    sessao.flush()
    return perda


# ---------------------------------------------------------------- Bancada de Reparo


def listar_laudos(
    sessao: Session,
    *,
    disposicao: DisposicaoOcorrencia | None = None,
    limite: int = 200,
) -> dict:
    """Lista laudos registrados e ocorrências elegíveis na fila de triagem/reparo/reteste."""
    consulta_laudos = select(LaudoReparo).order_by(LaudoReparo.id.desc()).limit(limite)
    laudos = list(sessao.scalars(consulta_laudos))

    fila_disposicoes = [
        DisposicaoOcorrencia.AGUARDANDO_TRIAGEM.value,
        DisposicaoOcorrencia.EM_REPARO.value,
        DisposicaoOcorrencia.AGUARDANDO_COMPONENTE.value,
        DisposicaoOcorrencia.RETRABALHADO_RETESTE.value,
        DisposicaoOcorrencia.AGUARDANDO_MRB.value,
    ]
    if disposicao is not None:
        fila_disposicoes = [disposicao.value]

    ocs = list(
        sessao.scalars(
            select(Ocorrencia)
            .where(
                Ocorrencia.oculta.is_(False),
                Ocorrencia.disposicao.in_(fila_disposicoes),
            )
            .order_by(Ocorrencia.id.desc())
            .limit(limite)
        )
    )
    return {"fila": ocs, "laudos": laudos}


def obter_laudo(sessao: Session, laudo_id: int) -> LaudoReparo:
    laudo = sessao.get(LaudoReparo, laudo_id)
    if laudo is None:
        raise NaoEncontrado(f"Laudo de reparo #{laudo_id} não encontrado.")
    return laudo


def assumir_reparo(sessao: Session, executor: Usuario, ocorrencia_id: int) -> LaudoReparo:
    """US-REP-01: Técnico de Reparo assume ocorrência da triagem e move produção para 920."""
    oc, prod = _obter_ocorrencia_com_producao(sessao, ocorrencia_id)
    if oc.disposicao in (
        DisposicaoOcorrencia.SCRAP_APROVADO.value,
        DisposicaoOcorrencia.APROVADO_RETESTE.value,
        DisposicaoOcorrencia.LIBERADO_CONCESSAO.value,
    ):
        raise ErroNegocio(f"Ocorrência #{oc.id} já foi encerrada na disposição {oc.disposicao}.", status=409)

    aberto = sessao.scalar(
        select(LaudoReparo)
        .where(LaudoReparo.ocorrencia_id == oc.id, LaudoReparo.concluido_em.is_(None))
        .order_by(LaudoReparo.id.desc())
    )
    if aberto is not None:
        if aberto.tecnico_reparo_id == executor.id:
            return aberto
        raise ErroNegocio(
            f"Ocorrência #{oc.id} já está em diagnóstico/reparo por {aberto.tecnico_reparo.nome}.",
            status=409,
        )

    _mover_producao(sessao, prod, executor, ETAPA_REPARO)
    oc.disposicao = DisposicaoOcorrencia.EM_REPARO.value
    oc.status = StatusOcorrencia.EM_ANALISE.value

    laudo = LaudoReparo(
        ocorrencia_id=oc.id,
        producao_id=prod.id,
        tecnico_reparo_id=executor.id,
        iniciado_em=tempo.agora(),
    )
    sessao.add(laudo)
    sessao.flush()
    sessao.refresh(laudo)
    return laudo


def solicitar_componente_reparo(
    sessao: Session,
    executor: Usuario,
    laudo_id: int,
    *,
    componente_id: int,
    quantidade: int,
    justificativa: str,
) -> tuple[LaudoReparo, Solicitacao]:
    """US-REP-05: Técnico de Reparo solicita peça substituta ao Almoxarifado antes de concluir reparo."""
    laudo = obter_laudo(sessao, laudo_id)
    if laudo.concluido_em is not None:
        raise ErroNegocio("Este laudo de reparo já foi concluído.", status=409)
    if quantidade <= 0:
        raise ErroNegocio("Quantidade solicitada deve ser maior que zero.", status=422)
    just = (justificativa or "").strip()
    if not just:
        raise ErroNegocio("Justificativa técnica é obrigatória para solicitar componente no reparo.", status=422)

    comp = sessao.get(Componente, componente_id)
    if comp is None or not comp.ativo:
        raise ErroNegocio("Componente não encontrado ou inativo.", status=422)

    duplicada = sessao.scalar(
        select(Solicitacao.id).where(
            Solicitacao.ocorrencia_id == laudo.ocorrencia_id,
            Solicitacao.componente_id == componente_id,
            Solicitacao.motivo_solicitacao == MotivoSolicitacao.REPOSICAO_REPARO.value,
            Solicitacao.status.in_([StatusSolicitacao.PENDENTE.value, StatusSolicitacao.PARCIAL.value]),
        )
    )
    if duplicada is not None:
        raise ErroNegocio(
            f"Já existe uma solicitação em aberto (#{duplicada}) para o componente {comp.sku} nesta ocorrência.",
            status=409,
        )

    agora = tempo.agora()
    sol = Solicitacao(
        producao_id=laudo.producao_id,
        ordem_producao_id=laudo.producao.ordem_producao_id,
        componente_id=componente_id,
        quantidade=quantidade,
        status=StatusSolicitacao.PENDENTE.value,
        motivo_solicitacao=MotivoSolicitacao.REPOSICAO_REPARO.value,
        ocorrencia_id=laudo.ocorrencia_id,
        criado_por_id=executor.id,
        criada_em=agora,
    )
    sessao.add(sol)
    sessao.flush()

    laudo.solicitacao_id = sol.id
    laudo.componente_substituido_id = componente_id
    laudo.quantidade_componente = quantidade
    if just and not laudo.diagnostico_defeito:
        laudo.diagnostico_defeito = just
    laudo.ocorrencia.disposicao = DisposicaoOcorrencia.AGUARDANDO_COMPONENTE.value
    sessao.flush()
    sessao.refresh(sol)
    return laudo, sol


def concluir_reparo(
    sessao: Session,
    executor: Usuario,
    laudo_id: int,
    *,
    diagnostico_defeito: str,
    causa_defeito: CausaDefeitoReparo,
    acao_reparo: str,
    parecer_reparo: ParecerReparo,
    componente_substituido_id: int | None = None,
    quantidade_componente: int = 1,
    lote_insumo: str | None = None,
) -> LaudoReparo:
    """US-REP-02 / US-REP-03 / US-REP-04: Conclui laudo, valida entrega do almoxarifado e roteia para Reteste ou MRB."""
    laudo = obter_laudo(sessao, laudo_id)
    if laudo.concluido_em is not None:
        raise ErroNegocio("Este laudo de reparo já foi concluído.", status=409)

    diag = (diagnostico_defeito or "").strip()
    acao = (acao_reparo or "").strip()
    if not diag or not acao:
        raise ErroNegocio("Diagnóstico e ação executada no reparo são obrigatórios.", status=422)

    oc = laudo.ocorrencia
    prod = laudo.producao
    comp_id = componente_substituido_id or laudo.componente_substituido_id
    qtd_comp = quantidade_componente or laudo.quantidade_componente or 1
    lote_final = (lote_insumo or "").strip() or None

    if comp_id is not None:
        sol: Solicitacao | None = laudo.solicitacao
        if sol is None or sol.componente_id != comp_id:
            sol = sessao.scalar(
                select(Solicitacao)
                .where(
                    Solicitacao.ocorrencia_id == oc.id,
                    Solicitacao.componente_id == comp_id,
                    Solicitacao.motivo_solicitacao == MotivoSolicitacao.REPOSICAO_REPARO.value,
                )
                .order_by(Solicitacao.id.desc())
            )
        if sol is None:
            raise ErroNegocio(
                "Substituição de componente requer solicitação prévia ao Almoxarifado (US-REP-05).",
                status=409,
            )
        if sol.status != StatusSolicitacao.ATENDIDA.value:
            raise ErroNegocio(
                f"Não é possível concluir troca de componente enquanto a solicitação #{sol.id} "
                f"estiver com status {sol.status} no Almoxarifado.",
                status=409,
            )
        lote_final = lote_final or sol.lote_insumo
        laudo.solicitacao_id = sol.id
        laudo.componente_substituido_id = comp_id
        laudo.quantidade_componente = qtd_comp
        laudo.lote_insumo = lote_final

        comp = sessao.get(Componente, comp_id)
        nome_comp = comp.sku if comp else f"#{comp_id}"
        _registrar_perda_automatica(
            sessao,
            executor,
            oc=oc,
            prod=prod,
            quantidade=qtd_comp,
            origem="automatico_reparo",
            nome_tipo="Componente Defeituoso (Reparo)",
            observacao=f"Substituição em bancada ({nome_comp}, lote {lote_final or 'N/I'}): {diag}",
            componente_id=comp_id,
            lote_insumo=lote_final,
        )

    agora = tempo.agora()
    laudo.diagnostico_defeito = diag
    laudo.causa_defeito = causa_defeito.value
    laudo.acao_reparo = acao
    laudo.parecer_reparo = parecer_reparo.value
    laudo.concluido_em = agora
    oc.acao_realizada = acao

    if parecer_reparo == ParecerReparo.SOLICITAR_SCRAP:
        _mover_producao(sessao, prod, executor, ETAPA_MRB)
        oc.disposicao = DisposicaoOcorrencia.AGUARDANDO_MRB.value
    else:
        # ENVIAR_RETESTE: verifica limite máximo de retrabalhos (LIMITE_MAX_RETRABALHOS = 2)
        if prod.qtd_retrabalhos >= LIMITE_MAX_RETRABALHOS:
            _mover_producao(sessao, prod, executor, ETAPA_MRB)
            oc.disposicao = DisposicaoOcorrencia.AGUARDANDO_MRB.value
        else:
            prod.qtd_retrabalhos += 1
            _mover_producao(sessao, prod, executor, ETAPA_RETESTE)
            oc.disposicao = DisposicaoOcorrencia.RETRABALHADO_RETESTE.value

    sessao.flush()
    sessao.refresh(laudo)
    return laudo


def registrar_reteste(
    sessao: Session,
    executor: Usuario,
    laudo_id: int,
    *,
    resultado: ResultadoReteste,
    observacao: str = "",
    estacao_retorno_id: int | None = None,
) -> LaudoReparo:
    """US-QUA-04: Inspetor da Qualidade retesta produto na raia 930 e aprova retorno ou devolve."""
    laudo = obter_laudo(sessao, laudo_id)
    if laudo.concluido_em is None:
        raise ErroNegocio("Conclua o laudo de reparo antes de registrar o reteste.", status=409)
    if laudo.resultado_reteste is not None:
        raise ErroNegocio("O reteste deste laudo já foi registrado.", status=409)

    oc = laudo.ocorrencia
    prod = laudo.producao
    agora = tempo.agora()
    laudo.retestado_por_id = executor.id
    laudo.resultado_reteste = resultado.value
    laudo.observacao_reteste = (observacao or "").strip() or None
    laudo.retestado_em = agora

    if resultado == ResultadoReteste.APROVADO:
        _mover_producao(sessao, prod, executor, ETAPA_APROVADO)
        oc.disposicao = DisposicaoOcorrencia.APROVADO_RETESTE.value
        if estacao_retorno_id is not None:
            oc.estacao_retorno_id = estacao_retorno_id
        # Se não for ocorrência crítica com plano 8D em aberto, marca como RESOLVIDA
        plano = sessao.scalar(select(PlanoAcao).where(PlanoAcao.ocorrencia_id == oc.id))
        if plano is None or plano.status == StatusPlanoAcao.CONCLUIDO_EFICAZ.value:
            if oc.classificacao != Classificacao.CRITICO.value:
                oc.status = StatusOcorrencia.RESOLVIDA.value
    else:
        if prod.qtd_retrabalhos >= LIMITE_MAX_RETRABALHOS:
            _mover_producao(sessao, prod, executor, ETAPA_MRB)
            oc.disposicao = DisposicaoOcorrencia.AGUARDANDO_MRB.value
        else:
            _mover_producao(
                sessao,
                prod,
                executor,
                ETAPA_TRIAGEM,
                descricao_falha=(observacao or "Reprovado no reteste funcional pós-reparo"),
                motivo_reprovacao=f"Reteste Reprovado (QLD-{oc.id})",
            )
            oc.disposicao = DisposicaoOcorrencia.AGUARDANDO_TRIAGEM.value

    sessao.flush()
    sessao.refresh(laudo)
    return laudo


# ---------------------------------------------------------------- Comitê MRB (Engenharia)


def listar_mrb(sessao: Session) -> dict:
    pendentes = list(
        sessao.scalars(
            select(Ocorrencia)
            .where(Ocorrencia.oculta.is_(False), Ocorrencia.disposicao == DisposicaoOcorrencia.AGUARDANDO_MRB.value)
            .order_by(Ocorrencia.id.desc())
        )
    )
    decisoes = list(sessao.scalars(select(DecisaoMRB).order_by(DecisaoMRB.id.desc()).limit(200)))
    return {"pendentes": pendentes, "decisoes": decisoes}


def decidir_mrb(
    sessao: Session,
    executor: Usuario,
    ocorrencia_id: int,
    *,
    decisao: DecisaoMRBEnum,
    justificativa_tecnica: str,
    componentes_aproveitados: list[dict[str, int]] | None = None,
) -> DecisaoMRB:
    """US-ENG-02: Comitê MRB decide Scrap (com reaproveitamento), Retorno ao Reparo ou Concessão."""
    just = (justificativa_tecnica or "").strip()
    if len(just) < 5:
        raise ErroNegocio("Informe uma justificativa técnica detalhada (mínimo 5 caracteres).", status=422)

    oc, prod = _obter_ocorrencia_com_producao(sessao, ocorrencia_id)
    if oc.disposicao != DisposicaoOcorrencia.AGUARDANDO_MRB.value:
        raise ErroNegocio(
            f"Ocorrência #{oc.id} não está em quarentena MRB (disposição atual: {oc.disposicao}).",
            status=409,
        )

    aproveitados_limpos: list[dict[str, int]] = []
    if componentes_aproveitados:
        for item in componentes_aproveitados:
            cid = int(item["componente_id"])
            qtd = int(item["quantidade"])
            if qtd <= 0:
                raise ErroNegocio("Quantidade de componente aproveitado deve ser positiva.", status=422)
            comp = sessao.get(Componente, cid, with_for_update=True, populate_existing=True)
            if comp is None:
                raise ErroNegocio(f"Componente #{cid} não encontrado para devolução ao estoque.", status=422)
            if decisao == DecisaoMRBEnum.APROVAR_SCRAP:
                comp.estoque += qtd
            aproveitados_limpos.append({"componente_id": cid, "sku": comp.sku, "quantidade": qtd})

    if decisao == DecisaoMRBEnum.APROVAR_SCRAP:
        _mover_producao(
            sessao,
            prod,
            executor,
            ETAPA_SCRAP,
            descricao_falha=oc.observacao,
            motivo_reprovacao=f"Scrap MRB: {just}",
        )
        oc.disposicao = DisposicaoOcorrencia.SCRAP_APROVADO.value
        oc.acao_realizada = f"SCRAP MRB aprovado: {just}"
        if oc.classificacao != Classificacao.CRITICO.value:
            oc.status = StatusOcorrencia.RESOLVIDA.value
        _registrar_perda_automatica(
            sessao,
            executor,
            oc=oc,
            prod=prod,
            quantidade=1,
            origem="automatico_mrb",
            nome_tipo="Scrap / Refugo MRB",
            observacao=f"Unidade {prod.numero_serie} descartada via MRB ({just}). Peças reaproveitadas: {len(aproveitados_limpos)}",
        )
    elif decisao == DecisaoMRBEnum.RETORNAR_REPARO:
        _mover_producao(sessao, prod, executor, ETAPA_REPARO)
        oc.disposicao = DisposicaoOcorrencia.EM_REPARO.value
    else:  # APROVAR_CONCESSAO
        _mover_producao(sessao, prod, executor, ETAPA_APROVADO)
        oc.disposicao = DisposicaoOcorrencia.LIBERADO_CONCESSAO.value
        oc.acao_realizada = f"Liberado sob concessão técnica MRB: {just}"
        if oc.classificacao != Classificacao.CRITICO.value:
            oc.status = StatusOcorrencia.RESOLVIDA.value

    reg = DecisaoMRB(
        ocorrencia_id=oc.id,
        producao_id=prod.id,
        engenheiro_id=executor.id,
        decisao=decisao.value,
        justificativa_tecnica=just,
        componentes_aproveitados_json=json.dumps(aproveitados_limpos),
        decidido_em=tempo.agora(),
    )
    sessao.add(reg)
    sessao.flush()
    sessao.refresh(reg)
    return reg


# ---------------------------------------------------------------- Planos de Ação 8D / 5W2H


def listar_planos_acao(sessao: Session) -> list[PlanoAcao]:
    return list(sessao.scalars(select(PlanoAcao).order_by(PlanoAcao.id.desc()).limit(200)))


def obter_plano_acao(sessao: Session, plano_id: int) -> PlanoAcao:
    plano = sessao.get(PlanoAcao, plano_id)
    if plano is None:
        raise NaoEncontrado(f"Plano de ação 8D #{plano_id} não encontrado.")
    return plano


def criar_plano_acao(
    sessao: Session,
    executor: Usuario,
    *,
    ocorrencia_id: int,
    acao_contencao_d3: str,
    causa_raiz_6m: CausaRaiz6M,
    cinco_porques: str,
) -> PlanoAcao:
    """US-ENG-03: Inicia Plano 8D (D3 Contenção + D4 6M / 5 Porquês) vinculado a uma ocorrência."""
    oc = sessao.get(Ocorrencia, ocorrencia_id)
    if oc is None or oc.oculta:
        raise NaoEncontrado(f"Ocorrência #{ocorrencia_id} não encontrada.")
    existente = sessao.scalar(select(PlanoAcao.id).where(PlanoAcao.ocorrencia_id == ocorrencia_id))
    if existente is not None:
        raise ErroNegocio(f"Ocorrência #{ocorrencia_id} já possui o Plano 8D #{existente}.", status=409)

    plano = PlanoAcao(
        ocorrencia_id=oc.id,
        engenheiro_id=executor.id,
        acao_contencao_d3=acao_contencao_d3.strip(),
        causa_raiz_6m=causa_raiz_6m.value,
        cinco_porques=cinco_porques.strip(),
        status=StatusPlanoAcao.EM_ANDAMENTO.value,
        criado_em=tempo.agora(),
    )
    sessao.add(plano)
    oc.status = StatusOcorrencia.EM_ANALISE.value
    sessao.flush()
    sessao.refresh(plano)
    return plano


def adicionar_acao_5w2h(
    sessao: Session,
    *,
    plano_id: int,
    o_que: str,
    por_que: str,
    onde: str,
    quando: datetime | None,
    quem_id: int,
    como: str,
    quanto_custa: Decimal = Decimal("0"),
) -> PlanoAcao:
    plano = obter_plano_acao(sessao, plano_id)
    responsavel = sessao.get(Usuario, quem_id)
    if responsavel is None or not responsavel.ativo:
        raise ErroNegocio("Responsável pela ação 5W2H inválido ou inativo.", status=422)

    prazo = quando
    if prazo is not None:
        if prazo.tzinfo is None:
            prazo = prazo.replace(tzinfo=tempo.FUSO_FABRICA)
        prazo = tempo.utc(prazo)

    acao = Acao5W2H(
        plano_id=plano.id,
        o_que=o_que.strip(),
        por_que=por_que.strip(),
        onde=onde.strip(),
        quando=prazo,
        quem_id=quem_id,
        como=como.strip(),
        quanto_custa=quanto_custa,
        status=StatusAcao5W2H.PENDENTE.value,
    )
    sessao.add(acao)
    if plano.status == StatusPlanoAcao.CONCLUIDO_EFICAZ.value:
        plano.status = StatusPlanoAcao.EM_ANDAMENTO.value
    sessao.flush()
    sessao.refresh(plano)
    return plano


def atualizar_acao_5w2h(
    sessao: Session,
    *,
    plano_id: int,
    acao_id: int,
    novo_status: StatusAcao5W2H,
) -> PlanoAcao:
    plano = obter_plano_acao(sessao, plano_id)
    acao = next((a for a in plano.acoes if a.id == acao_id), None)
    if acao is None:
        raise NaoEncontrado(f"Ação 5W2H #{acao_id} não encontrada no Plano #{plano_id}.")
    acao.status = novo_status.value
    if novo_status == StatusAcao5W2H.CONCLUIDA:
        acao.concluida_em = tempo.agora()
    else:
        acao.concluida_em = None

    if plano.acoes and all(a.status == StatusAcao5W2H.CONCLUIDA.value for a in plano.acoes):
        plano.status = StatusPlanoAcao.AGUARDANDO_VERIFICACAO.value
    sessao.flush()
    sessao.refresh(plano)
    return plano


def verificar_eficacia_plano(
    sessao: Session,
    executor: Usuario,
    *,
    plano_id: int,
    eficaz: bool,
    parecer_eficacia: str,
) -> PlanoAcao:
    """D7/D8: Qualidade ou Engenharia valida eficácia; se eficaz e todas ações concluídas, permite resolver RNC."""
    plano = obter_plano_acao(sessao, plano_id)
    parecer = (parecer_eficacia or "").strip()
    if not parecer:
        raise ErroNegocio("Parecer de verificação de eficácia é obrigatório.", status=422)
    if eficaz and plano.acoes and any(a.status != StatusAcao5W2H.CONCLUIDA.value for a in plano.acoes):
        raise ErroNegocio("Conclua todas as ações 5W2H antes de aprovar a eficácia do Plano 8D.", status=409)

    plano.eficacia_verificada_por_id = executor.id
    plano.parecer_eficacia = parecer
    plano.verificado_em = tempo.agora()
    if eficaz:
        plano.status = StatusPlanoAcao.CONCLUIDO_EFICAZ.value
        plano.ocorrencia.status = StatusOcorrencia.RESOLVIDA.value
        if not plano.ocorrencia.acao_realizada:
            plano.ocorrencia.acao_realizada = f"Plano 8D concluído eficazmente: {parecer}"
    else:
        plano.status = StatusPlanoAcao.INEFICAZ_REABERTO.value
        plano.ocorrencia.status = StatusOcorrencia.EM_ANALISE.value
    sessao.flush()
    sessao.refresh(plano)
    return plano


def validar_fechamento_ocorrencia_critica(sessao: Session, oc: Ocorrencia, novo_status: StatusOcorrencia) -> None:
    if novo_status != StatusOcorrencia.RESOLVIDA:
        return
    plano = sessao.scalar(select(PlanoAcao).where(PlanoAcao.ocorrencia_id == oc.id))
    if plano is not None and plano.status != StatusPlanoAcao.CONCLUIDO_EFICAZ.value:
        raise ErroNegocio(
            f"Ocorrência #{oc.id} possui Plano 8D #{plano.id} com status {plano.status}. "
            "Verifique a eficácia (CONCLUIDO_EFICAZ) antes de resolver a RNC.",
            status=409,
        )
    if oc.classificacao == Classificacao.CRITICO.value and plano is None:
        raise ErroNegocio(
            f"Ocorrência crítica #{oc.id} exige abertura e conclusão eficaz de Plano de Ação 8D antes de ser marcada como RESOLVIDA.",
            status=409,
        )
