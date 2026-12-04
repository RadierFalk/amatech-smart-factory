"""Módulo de Ordens de Produção (OP), Clear-to-Build (CTB), Kitting e Rastreabilidade PPB."""
from datetime import date
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.erros import ErroNegocio, NaoEncontrado
from app.modulos.dashboard.modelos import Turno
from app.modulos.rastreabilidade.cadastros import listar_etapas
from app.modulos.rastreabilidade.constantes import (
    ORDEM_LATERAL,
    PREFIXO_SERIE,
    MotivoSolicitacao,
    Origem,
    OrigemFiscal,
    StatusOP,
    StatusSolicitacao,
)
from app.modulos.rastreabilidade.modelos import (
    Componente,
    Modelo,
    OrdemProducao,
    Passagem,
    Producao,
    Solicitacao,
)
from app.modulos.usuarios.modelos import Usuario


def _modelo_ativo(sessao: Session, modelo_id: int) -> Modelo:
    m = sessao.get(Modelo, modelo_id)
    if m is None:
        raise ErroNegocio("Modelo não encontrado.", status=422)
    if not m.ativo:
        raise ErroNegocio(f"O modelo {m.nome} está inativo.", status=422)
    return m


def verificar_ctb(sessao: Session, modelo_id: int, quantidade: int) -> dict:
    """Verifica a disponibilidade de insumos da BOM (Clear-to-Build) para o modelo e quantidade especificados."""
    if quantidade <= 0:
        raise ErroNegocio("Quantidade deve ser maior que zero.", status=422)
    modelo = _modelo_ativo(sessao, modelo_id)
    if not modelo.componentes:
        return {
            "aprovado": False,
            "modelo_id": modelo.id,
            "modelo_codigo": modelo.codigo,
            "modelo_nome": modelo.nome,
            "quantidade": quantidade,
            "percentual_ppb": 0.0,
            "itens": [],
            "gargalos": ["Modelo não possui componentes cadastrados na BOM."],
        }

    itens = []
    gargalos = []
    ppb_count = 0
    total_count = len(modelo.componentes)

    for mc in modelo.componentes:
        comp = mc.componente
        needed = mc.quantidade * quantidade
        current = comp.estoque
        available = current >= needed
        deficit = max(0, needed - current)
        is_ppb = comp.subconjunto_ppb or comp.origem_fiscal == OrigemFiscal.PPB_ZFM.value
        if is_ppb:
            ppb_count += 1

        if not available:
            gargalos.append(
                f"Componente {comp.sku} ({comp.nome}): necessário {needed}, estoque atual {current} (déficit {deficit})"
            )

        itens.append({
            "componente_id": comp.id,
            "sku": comp.sku,
            "nome": comp.nome,
            "quantidade_unitaria": mc.quantidade,
            "quantidade_necessaria": needed,
            "estoque_atual": current,
            "disponivel": available,
            "deficit": deficit,
            "subconjunto_ppb": is_ppb,
            "origem_fiscal": comp.origem_fiscal,
        })

    percentual_ppb = round((ppb_count / total_count) * 100.0, 1) if total_count > 0 else 0.0
    aprovado = len(gargalos) == 0

    return {
        "aprovado": aprovado,
        "modelo_id": modelo.id,
        "modelo_codigo": modelo.codigo,
        "modelo_nome": modelo.nome,
        "quantidade": quantidade,
        "percentual_ppb": percentual_ppb,
        "itens": itens,
        "gargalos": gargalos,
    }


def criar_op(
    sessao: Session,
    executor: Usuario,
    *,
    modelo_id: int,
    quantidade_meta: int,
    data_planejada: date | None = None,
    turno_id: int | None = None,
    codigo_op: str | None = None,
) -> OrdemProducao:
    """Valida CTB, gera a OP em AGUARDANDO_KITTING e cria as unidades seriadas consecutivas."""
    if quantidade_meta <= 0:
        raise ErroNegocio("Quantidade meta deve ser maior que zero.", status=422)
    if turno_id is not None:
        if sessao.get(Turno, turno_id) is None:
            raise ErroNegocio("Turno não encontrado.", status=422)
        if data_planejada is None:
            raise ErroNegocio("Informe a data planejada junto com o turno: a meta da OP vale para esse dia e turno.",
                              status=422)

    ctb = verificar_ctb(sessao, modelo_id, quantidade_meta)
    if not ctb["aprovado"]:
        raise ErroNegocio(
            f"Clear-to-Build (CTB) reprovado: componentes insuficientes ({'; '.join(ctb['gargalos'])}).",
            status=409,
        )

    if not codigo_op or not codigo_op.strip():
        ano = tempo.agora().year
        contagem = sessao.scalar(
            select(func.count(OrdemProducao.id)).where(OrdemProducao.codigo_op.like(f"OP-{ano}-%"))
        ) or 0
        prox_num = contagem + 1
        while True:
            candidato = f"OP-{ano}-{prox_num:04d}"
            if not sessao.scalar(select(OrdemProducao.id).where(OrdemProducao.codigo_op == candidato)):
                codigo_op = candidato
                break
            prox_num += 1
    else:
        codigo_op = codigo_op.strip().upper()
        if sessao.scalar(select(OrdemProducao.id).where(OrdemProducao.codigo_op == codigo_op)):
            raise ErroNegocio(f"Código de OP '{codigo_op}' já existe.", status=409)

    principais = [e for e in listar_etapas(sessao) if e.ordem < ORDEM_LATERAL]
    if not principais:
        principais = listar_etapas(sessao)
    if not principais:
        raise ErroNegocio("Cadastre as etapas de produção antes de criar uma Ordem de Produção.", status=409)

    agora = tempo.agora()
    op = OrdemProducao(
        codigo_op=codigo_op,
        modelo_id=modelo_id,
        quantidade_meta=quantidade_meta,
        status_op=StatusOP.AGUARDANDO_KITTING.value,
        ctb_aprovado=True,
        data_planejada=data_planejada,
        turno_id=turno_id,
        criado_por_id=executor.id,
        criado_em=agora,
        atualizado_em=agora,
    )
    sessao.add(op)
    sessao.flush()

    # Criação das unidades seriadas sequenciais AMT-{id:06d}
    novas_producoes = []
    for _ in range(quantidade_meta):
        p = Producao(
            numero_serie=f"TMP-{uuid4().hex[:20]}",
            id_unica=f"TMP-{uuid4().hex}",
            modelo_id=modelo_id,
            etapa_id=principais[0].id,
            responsavel_id=executor.id,
            criado_por_id=executor.id,
            ordem_producao_id=op.id,
            iniciada_em=agora,
            atualizada_em=agora,
        )
        sessao.add(p)
        novas_producoes.append(p)

    sessao.flush()

    for p in novas_producoes:
        p.numero_serie = f"{PREFIXO_SERIE}-{p.id:06d}"
        p.id_unica = f"PRD-{p.numero_serie}-{agora.astimezone(tempo.FUSO_FABRICA):%Y%m%d}"
        sessao.add(
            Passagem(
                producao_id=p.id,
                etapa_id=principais[0].id,
                usuario_id=executor.id,
                responsavel_id=executor.id,
                registrada_em=agora,
                origem=Origem.MANUAL.value,
            )
        )

    # Criação das solicitações de Kitting da OP no almoxarifado
    modelo = sessao.get(Modelo, modelo_id)
    for mc in modelo.componentes:
        sessao.add(
            Solicitacao(
                ordem_producao_id=op.id,
                producao_id=None,
                componente_id=mc.componente_id,
                quantidade=mc.quantidade * quantidade_meta,
                status=StatusSolicitacao.PENDENTE.value,
                motivo_solicitacao=MotivoSolicitacao.KITTING_OP.value,
                criado_por_id=executor.id,
                criada_em=agora,
            )
        )

    sessao.flush()
    sessao.refresh(op)
    return op


def listar_ops(
    sessao: Session,
    status_op: str | None = None,
    modelo_id: int | None = None,
    limite: int = 500,
) -> list[OrdemProducao]:
    consulta = select(OrdemProducao)
    if status_op:
        consulta = consulta.where(OrdemProducao.status_op == status_op)
    if modelo_id:
        consulta = consulta.where(OrdemProducao.modelo_id == modelo_id)
    return list(sessao.scalars(consulta.order_by(OrdemProducao.id.desc()).limit(limite)))


def obter_op(sessao: Session, op_id: int) -> OrdemProducao:
    op = sessao.get(OrdemProducao, op_id)
    if op is None:
        raise NaoEncontrado("Ordem de Produção não encontrada.")
    return op


def executar_kitting(
    sessao: Session,
    executor: Usuario,
    op_id: int,
    lote_insumo: str,
) -> OrdemProducao:
    """Executa o kitting da OP pelo Almoxarife: confere o estoque e vincula o lote_insumo aos itens separados.

    Não desconta o estoque: a lista do modelo baixa quando cada notebook chega à Expedição.
    """
    if not lote_insumo or not lote_insumo.strip():
        raise ErroNegocio("Lote de insumo é obrigatório para kitting.", status=422)

    op = obter_op(sessao, op_id)
    if op.status_op != StatusOP.AGUARDANDO_KITTING.value:
        raise ErroNegocio(
            f"Ordem de Produção não está aguardando kitting (status atual: {op.status_op}).",
            status=409,
        )

    agora = tempo.agora()
    lote_limpo = lote_insumo.strip()

    for sol in op.solicitacoes:
        if sol.motivo_solicitacao == MotivoSolicitacao.KITTING_OP.value:
            comp = sessao.get(Componente, sol.componente_id, with_for_update=True, populate_existing=True)
            if comp is None:
                raise ErroNegocio(f"Componente {sol.componente_id} não encontrado.", status=409)
            if comp.estoque < sol.quantidade:
                raise ErroNegocio(
                    f"Estoque insuficiente para componente {comp.sku}: disponível {comp.estoque}, necessário {sol.quantidade}.",
                    status=409,
                )
            sol.lote_insumo = lote_limpo
            sol.origem_fiscal = comp.origem_fiscal
            sol.status = StatusSolicitacao.ATENDIDA.value

    op.status_op = StatusOP.AGUARDANDO_ABASTECIMENTO.value
    op.atualizado_em = agora
    sessao.flush()
    sessao.refresh(op)
    return op


def confirmar_abastecimento(
    sessao: Session,
    executor: Usuario,
    op_id: int,
) -> OrdemProducao:
    """Alimentador confirma abastecimento físico na linha e transiciona OP para LIBERADA_SETUP."""
    op = obter_op(sessao, op_id)
    if op.status_op != StatusOP.AGUARDANDO_ABASTECIMENTO.value:
        raise ErroNegocio(
            f"Ordem de produção não está aguardando abastecimento (status atual: {op.status_op}).",
            status=409,
        )

    agora = tempo.agora()
    op.confirmado_alimentador_por_id = executor.id
    op.data_abastecimento = agora
    op.status_op = StatusOP.LIBERADA_SETUP.value
    op.atualizado_em = agora

    for sol in op.solicitacoes:
        sol.confirmado_alimentador_por_id = executor.id
        sol.confirmado_alimentador_em = agora

    sessao.flush()
    sessao.refresh(op)
    return op


def aprovar_fai(
    sessao: Session,
    executor: Usuario,
    op_id: int,
) -> OrdemProducao:
    """Inspetor/Líder aprova a primeira peça (FAI) e libera a OP para EM_PRODUCAO."""
    op = obter_op(sessao, op_id)
    if op.status_op != StatusOP.LIBERADA_SETUP.value:
        raise ErroNegocio(
            f"Ordem de produção aguarda abastecimento e setup antes do FAI (status atual: {op.status_op}).",
            status=409,
        )

    agora = tempo.agora()
    op.fai_aprovado_por_id = executor.id
    op.data_fai = agora
    op.status_op = StatusOP.EM_PRODUCAO.value
    op.atualizado_em = agora

    sessao.flush()
    sessao.refresh(op)
    return op


def concluir_op(
    sessao: Session,
    executor: Usuario,
    op_id: int,
) -> OrdemProducao:
    """PCPM/Supervisor/ADM encerra a Ordem de Produção quando finalizada."""
    op = obter_op(sessao, op_id)
    if op.status_op not in (StatusOP.EM_PRODUCAO.value, StatusOP.CONCLUIDA.value):
        raise ErroNegocio(
            f"Ordem de produção precisa estar EM_PRODUCAO para ser concluída (status atual: {op.status_op}).",
            status=409,
        )
    op.status_op = StatusOP.CONCLUIDA.value
    op.atualizado_em = tempo.agora()
    sessao.flush()
    sessao.refresh(op)
    return op
