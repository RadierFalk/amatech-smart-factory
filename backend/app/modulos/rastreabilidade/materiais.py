"""Fluxo de materiais (portado de rastreabilidade/app/servicos/materiais.py).

Regras:
- RF014  Solicitação: PENDENTE (nada atendido) -> PARCIAL -> ATENDIDA; CANCELADA não muda mais de status.
- RF016  "Solicitar a lista do modelo" gera UM pedido de reposição de estoque (PedidoReposicao) com um item por
         componente que precisa de reposição: estoque projetado (estoque + reposição já pedida e não recebida)
         menor que a quantidade do modelo, ou no limite crítico (ESTOQUE_CRITICO). Pede o bastante para o estoque
         ficar acima do limite crítico depois de consumir o notebook. Sem nada a repor, nenhum pedido é criado.
- RF015  Atender uma solicitação de REPOSIÇÃO (receber) SOMA ao estoque; só não passa do saldo do item.
         Nos demais motivos (reparo, perda de linha, unitária antiga) atender é ENTREGAR à linha e TIRA do estoque,
         sem passar do saldo nem do estoque. Alterar ou excluir o movimento desfaz a diferença no estoque.
         O componente é travado (FOR UPDATE) para dois movimentos simultâneos não usarem o mesmo estoque.
- Consumo: o estoque da lista do modelo baixa quando a produção termina: o notebook chega à Expedição ou vai
         para Scrap (consumir_lista_do_modelo). Falta de estoque bloqueia essa mudança de etapa. O que já tinha saído antes desta regra (entregas unitárias da
         produção ou kitting antigo da OP) não é descontado de novo.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.erros import ErroNegocio, NaoEncontrado
from app.modulos.rastreabilidade.constantes import (
    ESTOQUE_CRITICO,
    SOLICITACAO_ABERTA,
    MotivoSolicitacao,
    StatusSolicitacao,
)
from app.modulos.rastreabilidade.modelos import Baixa, Componente, Consumo, PedidoReposicao, Producao, Solicitacao
from app.modulos.usuarios.modelos import Usuario

# ---------------------------------------------------------------- solicitações


def listar_solicitacoes(
    sessao: Session, status: StatusSolicitacao | None = None, producao_id: int | None = None, limite: int = 1000
) -> list[Solicitacao]:
    consulta = select(Solicitacao)
    if status:
        consulta = consulta.where(Solicitacao.status == status.value)
    if producao_id:
        consulta = consulta.where(Solicitacao.producao_id == producao_id)
    return list(sessao.scalars(consulta.order_by(Solicitacao.id.desc()).limit(limite)))


def obter_solicitacao(sessao: Session, solicitacao_id: int) -> Solicitacao:
    s = sessao.get(Solicitacao, solicitacao_id)
    if s is None:
        raise NaoEncontrado("Solicitação não encontrada.")
    return s


def _recalcular_status(sessao: Session, s: Solicitacao) -> None:
    if s.status == StatusSolicitacao.CANCELADA:
        return
    sessao.flush()
    sessao.refresh(s, ["baixas"])
    baixado = s.quantidade_baixada
    if baixado == 0:
        s.status = StatusSolicitacao.PENDENTE.value
    elif baixado >= s.quantidade:
        s.status = StatusSolicitacao.ATENDIDA.value
    else:
        s.status = StatusSolicitacao.PARCIAL.value


def criar_solicitacao(sessao: Session, executor: Usuario, *, producao_id: int, componente_id: int, quantidade: int) -> Solicitacao:
    if sessao.get(Producao, producao_id) is None:
        raise ErroNegocio("Produção não encontrada.", status=422)
    componente = sessao.get(Componente, componente_id)
    if componente is None or not componente.ativo:
        raise ErroNegocio("Componente não encontrado ou inativo.", status=422)
    s = Solicitacao(producao_id=producao_id, componente_id=componente_id, quantidade=quantidade,
                    status=StatusSolicitacao.PENDENTE.value, criado_por_id=executor.id, criada_em=tempo.agora())
    sessao.add(s)
    sessao.flush()
    sessao.refresh(s)
    return s


def em_reposicao_por_componente(sessao: Session) -> dict[int, int]:
    """Quantidade já pedida em reposição e ainda não recebida, por componente."""
    pedido: dict[int, int] = {}
    for s in sessao.scalars(select(Solicitacao).where(
        Solicitacao.motivo_solicitacao == MotivoSolicitacao.REPOSICAO_ESTOQUE.value,
        Solicitacao.status.in_(SOLICITACAO_ABERTA),
    )):
        pedido[s.componente_id] = pedido.get(s.componente_id, 0) + s.quantidade - s.quantidade_baixada
    return pedido


def quantidade_a_repor(estoque_projetado: int, necessario: int) -> int:
    """Quanto pedir para o estoque ficar acima do limite crítico depois de consumir `necessario` (0 = não precisa).

    Precisa repor quando o estoque projetado não cobre o necessário ou já está no limite crítico.
    """
    if estoque_projetado >= necessario and estoque_projetado > ESTOQUE_CRITICO:
        return 0
    return necessario + ESTOQUE_CRITICO + 1 - estoque_projetado


def solicitar_lista_do_modelo(sessao: Session, executor: Usuario, producao_id: int) -> dict:
    """Gera um único pedido de reposição com os componentes do modelo que estão com estoque baixo ou insuficiente."""
    producao = sessao.get(Producao, producao_id)
    if producao is None:
        raise NaoEncontrado("Produção não encontrada.")
    lista = producao.modelo.componentes
    if not lista:
        raise ErroNegocio("O modelo desta produção não tem componentes vinculados. "
                          "Vincule-os em Cadastros > Modelos.", status=409)
    a_caminho = em_reposicao_por_componente(sessao)
    itens: list[tuple[int, int]] = []
    for item in lista:
        componente = sessao.get(Componente, item.componente_id)
        if componente is None or not componente.ativo:
            continue
        repor = quantidade_a_repor(componente.estoque + a_caminho.get(componente.id, 0), item.quantidade)
        if repor:
            itens.append((componente.id, repor))
    if not itens:
        return {"pedido_id": None, "itens": 0, "com_estoque": len(lista)}
    agora = tempo.agora()
    pedido = PedidoReposicao(producao_id=producao_id, criado_por_id=executor.id, criado_em=agora)
    sessao.add(pedido)
    sessao.flush()
    for componente_id, quantidade in itens:
        sessao.add(Solicitacao(
            pedido_id=pedido.id, producao_id=producao_id, componente_id=componente_id, quantidade=quantidade,
            status=StatusSolicitacao.PENDENTE.value, motivo_solicitacao=MotivoSolicitacao.REPOSICAO_ESTOQUE.value,
            criado_por_id=executor.id, criada_em=agora,
        ))
    sessao.flush()
    return {"pedido_id": pedido.id, "itens": len(itens), "com_estoque": len(lista) - len(itens)}


# ---------------------------------------------------------------- pedidos de reposição


def listar_pedidos(sessao: Session, abertos: bool = False, limite: int = 500) -> list[PedidoReposicao]:
    pedidos = list(sessao.scalars(select(PedidoReposicao).order_by(PedidoReposicao.id.desc()).limit(limite)))
    if abertos:
        pedidos = [p for p in pedidos if any(i.status in SOLICITACAO_ABERTA for i in p.itens)]
    return pedidos


def obter_pedido(sessao: Session, pedido_id: int) -> PedidoReposicao:
    p = sessao.get(PedidoReposicao, pedido_id)
    if p is None:
        raise NaoEncontrado("Pedido de reposição não encontrado.")
    return p


def receber_pedido(sessao: Session, executor: Usuario, pedido_id: int) -> PedidoReposicao:
    """Recebe o saldo de todos os itens em aberto do pedido (cada item soma ao estoque)."""
    pedido = obter_pedido(sessao, pedido_id)
    abertos = [i for i in pedido.itens if i.status in SOLICITACAO_ABERTA]
    if not abertos:
        raise ErroNegocio("Este pedido não tem itens a receber.", status=409)
    for item in abertos:
        criar_baixa(sessao, executor, solicitacao_id=item.id, quantidade=item.quantidade - item.quantidade_baixada)
    sessao.flush()
    sessao.refresh(pedido)
    return pedido


def cancelar_pedido(sessao: Session, pedido_id: int) -> PedidoReposicao:
    """Cancela os itens ainda não recebidos; o que já foi recebido continua no estoque."""
    pedido = obter_pedido(sessao, pedido_id)
    for item in pedido.itens:
        if item.status in SOLICITACAO_ABERTA and item.quantidade_baixada == 0:
            item.status = StatusSolicitacao.CANCELADA.value
    sessao.flush()
    sessao.refresh(pedido)
    return pedido


def alterar_solicitacao(sessao: Session, solicitacao_id: int, *, quantidade: int, cancelada: bool) -> Solicitacao:
    s = obter_solicitacao(sessao, solicitacao_id)
    if quantidade < s.quantidade_baixada:
        raise ErroNegocio(f"A quantidade não pode ser menor que a já baixada ({s.quantidade_baixada}).", status=409)
    s.quantidade = quantidade
    s.status = (StatusSolicitacao.CANCELADA if cancelada else StatusSolicitacao.PENDENTE).value
    _recalcular_status(sessao, s)
    sessao.flush()
    return s


def excluir_solicitacao(sessao: Session, solicitacao_id: int) -> None:
    s = obter_solicitacao(sessao, solicitacao_id)
    if s.baixas:
        raise ErroNegocio("Esta solicitação já tem baixas. Exclua as baixas primeiro (o estoque é devolvido) "
                          "ou cancele a solicitação.", status=409)
    sessao.delete(s)
    sessao.flush()


# ---------------------------------------------------------------- baixas


def listar_baixas(sessao: Session, limite: int = 1000) -> list[Baixa]:
    return list(sessao.scalars(select(Baixa).order_by(Baixa.id.desc()).limit(limite)))


def _travar_componente(sessao: Session, componente_id: int) -> Componente:
    return sessao.get(Componente, componente_id, with_for_update=True, populate_existing=True)


def _exigir_fora_do_kitting(s: Solicitacao) -> None:
    if s.motivo_solicitacao == MotivoSolicitacao.KITTING_OP.value:
        raise ErroNegocio("Itens de kitting são separados na tela de Kitting da OP e não saem do estoque aqui: "
                          "a lista do modelo baixa quando a produção termina (Expedição ou Scrap).", status=409)


def _sinal(s: Solicitacao) -> int:
    """+1: receber reposição soma ao estoque; -1: entregar à linha tira do estoque."""
    return 1 if s.reposicao else -1


def _validar(s: Solicitacao, componente: Componente, nova: int, antiga: int = 0) -> None:
    saldo = s.quantidade - (s.quantidade_baixada - antiga)
    if nova > saldo:
        raise ErroNegocio(f"Quantidade maior que o saldo da solicitação ({saldo}).", status=409)
    if s.reposicao:
        # Diminuir um recebimento tira do estoque o que já entrou: não pode deixar o estoque negativo.
        if componente.estoque - (antiga - nova) < 0:
            raise ErroNegocio(f"O estoque de {componente.sku} ({componente.estoque}) já foi usado; "
                              f"não dá para desfazer {antiga - nova} unidade(s) deste recebimento.", status=409)
        return
    disponivel = componente.estoque + antiga
    if nova > disponivel:
        raise ErroNegocio(f"Estoque insuficiente: disponível {disponivel}, solicitado {nova}.", status=409)


def criar_baixa(
    sessao: Session,
    executor: Usuario,
    *,
    solicitacao_id: int,
    quantidade: int,
    lote_insumo: str | None = None,
    origem_fiscal: str | None = None,
) -> Baixa:
    s = obter_solicitacao(sessao, solicitacao_id)
    if s.status == StatusSolicitacao.CANCELADA.value:
        raise ErroNegocio("Esta solicitação está cancelada.", status=409)
    _exigir_fora_do_kitting(s)
    componente = _travar_componente(sessao, s.componente_id)
    _validar(s, componente, quantidade)
    fiscal = origem_fiscal or componente.origem_fiscal
    baixa = Baixa(
        solicitacao_id=s.id,
        usuario_id=executor.id,
        quantidade=quantidade,
        lote_insumo=lote_insumo or s.lote_insumo,
        origem_fiscal=fiscal,
        registrada_em=tempo.agora(),
    )
    sessao.add(baixa)
    componente.estoque += _sinal(s) * quantidade
    if lote_insumo:
        s.lote_insumo = lote_insumo
    if fiscal:
        s.origem_fiscal = fiscal
    _recalcular_status(sessao, s)
    sessao.flush()
    return baixa


def baixar_solicitacao(
    sessao: Session,
    executor: Usuario,
    *,
    solicitacao_id: int,
    quantidade: int,
    lote_insumo: str,
    origem_fiscal: str | None = None,
) -> Baixa:
    """Atende uma solicitação na fila de picking registrando lote_insumo e origem_fiscal (US-ALM-04)."""
    if not lote_insumo or not lote_insumo.strip():
        raise ErroNegocio("lote_insumo é obrigatório para rastreabilidade fiscal LTAI/SUFRAMA", status=422)
    s = obter_solicitacao(sessao, solicitacao_id)
    if s.status == StatusSolicitacao.CANCELADA.value:
        raise ErroNegocio("Esta solicitação está cancelada.", status=409)
    _exigir_fora_do_kitting(s)
    componente = _travar_componente(sessao, s.componente_id)
    _validar(s, componente, quantidade)
    lote_limpo = lote_insumo.strip()
    fiscal = origem_fiscal or componente.origem_fiscal
    baixa = Baixa(
        solicitacao_id=s.id,
        usuario_id=executor.id,
        quantidade=quantidade,
        lote_insumo=lote_limpo,
        origem_fiscal=fiscal,
        registrada_em=tempo.agora(),
    )
    sessao.add(baixa)
    componente.estoque += _sinal(s) * quantidade
    s.lote_insumo = lote_limpo
    s.origem_fiscal = fiscal
    _recalcular_status(sessao, s)
    if s.ocorrencia_id is not None and s.status == StatusSolicitacao.ATENDIDA.value:
        from app.modulos.qualidade.modelos import Ocorrencia  # noqa: PLC0415

        oc = sessao.get(Ocorrencia, s.ocorrencia_id)
        if oc is not None and oc.disposicao == "AGUARDANDO_COMPONENTE":
            oc.disposicao = "EM_REPARO"
    sessao.flush()
    return baixa


def recusar_solicitacao(
    sessao: Session,
    executor: Usuario,
    *,
    solicitacao_id: int,
    motivo_recusa: str,
) -> Solicitacao:
    """Recusa uma solicitação de material informando o motivo (US-ALM-04)."""
    if not motivo_recusa or not motivo_recusa.strip():
        raise ErroNegocio("Motivo de recusa é obrigatório.", status=422)
    s = obter_solicitacao(sessao, solicitacao_id)
    if s.status == StatusSolicitacao.CANCELADA.value:
        raise ErroNegocio("Solicitação já está cancelada.", status=409)
    if s.status == StatusSolicitacao.ATENDIDA.value or s.quantidade_baixada > 0:
        raise ErroNegocio("Não é possível recusar solicitação que já possui baixas / foi atendida.", status=409)
    s.motivo_recusa = motivo_recusa.strip()
    s.status = StatusSolicitacao.CANCELADA.value
    if s.ocorrencia_id is not None:
        from app.modulos.qualidade.modelos import Ocorrencia  # noqa: PLC0415

        oc = sessao.get(Ocorrencia, s.ocorrencia_id)
        if oc is not None and oc.disposicao == "AGUARDANDO_COMPONENTE":
            oc.disposicao = "EM_REPARO"
    sessao.flush()
    return s



def _obter_baixa(sessao: Session, baixa_id: int) -> Baixa:
    b = sessao.get(Baixa, baixa_id)
    if b is None:
        raise NaoEncontrado("Baixa não encontrada.")
    return b


def alterar_baixa(sessao: Session, baixa_id: int, *, quantidade: int) -> Baixa:
    baixa = _obter_baixa(sessao, baixa_id)
    s = baixa.solicitacao
    componente = _travar_componente(sessao, s.componente_id)
    _validar(s, componente, quantidade, baixa.quantidade)
    componente.estoque += _sinal(s) * (quantidade - baixa.quantidade)
    baixa.quantidade = quantidade
    _recalcular_status(sessao, s)
    sessao.flush()
    return baixa


def excluir_baixa(sessao: Session, baixa_id: int) -> None:
    baixa = _obter_baixa(sessao, baixa_id)
    s = baixa.solicitacao
    componente = _travar_componente(sessao, s.componente_id)
    _validar(s, componente, 0, baixa.quantidade)
    componente.estoque -= _sinal(s) * baixa.quantidade
    sessao.delete(baixa)
    _recalcular_status(sessao, s)
    sessao.flush()


# ---------------------------------------------------------------- consumo no fim da produção (Expedição ou Scrap)


def _ja_saiu_antes(sessao: Session, producao: Producao) -> dict[int, int | None]:
    """O que já saiu do estoque para este notebook antes da regra de consumo no fim da produção.

    Devolve {componente_id: quantidade}; None quer dizer "o kitting antigo da OP já tirou tudo deste componente".
    """
    saiu: dict[int, int | None] = {}
    for s in sessao.scalars(select(Solicitacao).where(
        Solicitacao.producao_id == producao.id,
        Solicitacao.motivo_solicitacao == MotivoSolicitacao.UNITARIA.value,
    )):
        if saiu.get(s.componente_id, 0) is not None:
            saiu[s.componente_id] = saiu.get(s.componente_id, 0) + s.quantidade_baixada
    if producao.ordem_producao_id is not None:
        for s in sessao.scalars(select(Solicitacao).where(
            Solicitacao.ordem_producao_id == producao.ordem_producao_id,
            Solicitacao.motivo_solicitacao == MotivoSolicitacao.KITTING_OP.value,
        )):
            if s.baixas:   # o kitting antigo debitava o estoque da OP inteira
                saiu[s.componente_id] = None
    return saiu


def _lote_do_kitting(sessao: Session, producao: Producao, componente_id: int) -> str | None:
    if producao.ordem_producao_id is None:
        return None
    return sessao.scalar(select(Solicitacao.lote_insumo).where(
        Solicitacao.ordem_producao_id == producao.ordem_producao_id,
        Solicitacao.componente_id == componente_id,
        Solicitacao.motivo_solicitacao == MotivoSolicitacao.KITTING_OP.value,
    ).limit(1))


def consumir_lista_do_modelo(
    sessao: Session, executor: Usuario, producao: Producao, etapa: str = "Expedição"
) -> list[Consumo]:
    """Baixa do estoque a lista do modelo do notebook que terminou (Expedição ou Scrap), uma vez por notebook.

    Se faltar estoque de algum componente, nada é baixado e a mudança para `etapa` é recusada com o que falta.
    """
    if sessao.scalar(select(Consumo.id).where(Consumo.producao_id == producao.id).limit(1)):
        return []
    saiu = _ja_saiu_antes(sessao, producao)
    necessidade: list[tuple[Componente, int]] = []
    for item in producao.modelo.componentes:
        anterior = saiu.get(item.componente_id, 0)
        if anterior is None:
            continue
        falta_consumir = item.quantidade - anterior
        if falta_consumir > 0:
            necessidade.append((_travar_componente(sessao, item.componente_id), falta_consumir))
    faltando = [f"{c.sku} (estoque {c.estoque}, precisa {q})" for c, q in necessidade if c.estoque < q]
    if faltando:
        raise ErroNegocio(f"Estoque insuficiente para concluir a produção ({etapa}): " + "; ".join(faltando)
                          + ". Receba a reposição em Materiais antes de continuar.", status=409)
    agora = tempo.agora()
    consumos = []
    for componente, quantidade in necessidade:
        componente.estoque -= quantidade
        consumo = Consumo(producao_id=producao.id, componente_id=componente.id, usuario_id=executor.id,
                          quantidade=quantidade, lote_insumo=_lote_do_kitting(sessao, producao, componente.id),
                          origem_fiscal=componente.origem_fiscal, registrado_em=agora)
        sessao.add(consumo)
        consumos.append(consumo)
    sessao.flush()
    return consumos


def listar_consumos(sessao: Session, producao_id: int | None = None, limite: int = 1000) -> list[Consumo]:
    consulta = select(Consumo)
    if producao_id:
        consulta = consulta.where(Consumo.producao_id == producao_id)
    return list(sessao.scalars(consulta.order_by(Consumo.id.desc()).limit(limite)))


def devolver_consumos(sessao: Session, producao_id: int) -> None:
    """Ao excluir a produção, o que ela consumiu volta ao estoque."""
    for consumo in sessao.scalars(select(Consumo).where(Consumo.producao_id == producao_id)):
        _travar_componente(sessao, consumo.componente_id).estoque += consumo.quantidade
        sessao.delete(consumo)
    sessao.flush()
