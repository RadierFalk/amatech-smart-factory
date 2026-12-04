"""Rotas do módulo de Rastreabilidade (/api/ras).

Permissões por persona conforme matriz RBAC industrial do PIM.
"""
import secrets
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select

from app.core.config import obter_configuracao
from app.core.deps import SessaoDep, UsuarioAtual, exigir_modulo, exigir_perfis
from app.core.rbac import Modulo, Perfil, tem_acesso
from app.modulos.auditoria.registro import definir_usuario
from app.modulos.dashboard.modelos import Turno
from app.modulos.rastreabilidade import cadastros, materiais, ordens, producao, relatorios
from app.modulos.rastreabilidade.constantes import ESTOQUE_CRITICO, StatusSolicitacao
from app.modulos.rastreabilidade.esquemas import (
    AvancarEtapa,
    BaixaCriar,
    BaixaEntrada,
    BaixaSaida,
    BaixarSolicitacaoEntrada,
    CTBResposta,
    ConsumoSaida,
    ComponenteAlterar,
    ComponenteCriar,
    ComponenteSaida,
    EtapaEntrada,
    EtapaSaida,
    KittingEntrada,
    MaquinaStatus,
    ModeloAlterar,
    ModeloCriar,
    ModeloSaida,
    NaoConformidadeEntrada,
    NaoConformidadeSaida,
    OpcoesSaida,
    OrdemProducaoCriar,
    OrdemProducaoSaida,
    PassagemSaida,
    PedidoReposicaoSaida,
    PermissoesRas,
    SolicitarListaSaida,
    ProducaoAlterar,
    ProducaoCriar,
    ProducaoDetalhe,
    ProducaoSaida,
    RecusarSolicitacaoEntrada,
    SolicitacaoAlterar,
    SolicitacaoCriar,
    SolicitacaoSaida,
)
from app.modulos.usuarios.modelos import Usuario

P = Perfil
PRODUCAO = (P.LIDER, P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR)
AVANCAR_ETAPA = (P.LIDER, P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR)
GESTAO = (P.SUPERVISOR, P.ADMINISTRADOR)
MODELOS_ETAPAS = (P.ENGENHEIRO, P.SUPERVISOR, P.ADMINISTRADOR)
SOLICITAR = (P.OPERADOR, P.ALMOXARIFE, P.SUPERVISOR, P.ADMINISTRADOR)
BAIXAR = (P.ALMOXARIFE, P.ADMINISTRADOR)
COMPONENTES = (P.ALMOXARIFE, P.SUPERVISOR, P.ADMINISTRADOR)
OP_GERENCIAR = (P.PCPM, P.SUPERVISOR, P.ADMINISTRADOR)
OP_CONSULTAR = (P.PCPM, P.SUPERVISOR, P.ADMINISTRADOR, P.LIDER, P.ALMOXARIFE, P.ALIMENTADOR, P.INSPETOR)
KITTING = (P.ALMOXARIFE, P.ADMINISTRADOR)
ABASTECIMENTO = (P.ALIMENTADOR, P.LIDER, P.ADMINISTRADOR)
FAI = (P.INSPETOR, P.LIDER, P.ADMINISTRADOR)
CRIAR_PRODUCAO = (P.PCPM, P.ENGENHEIRO, P.ADMINISTRADOR)


def _pode(*perfis: Perfil):
    return Depends(exigir_perfis(*perfis))


rotas = APIRouter(prefix="/api/ras", tags=["Rastreabilidade (RAS)"],
                  dependencies=[Depends(exigir_modulo(Modulo.RASTREABILIDADE))])


def _detalhe(sessao, p) -> ProducaoDetalhe:
    solicitacoes = materiais.listar_solicitacoes(sessao, producao_id=p.id)
    proxima = producao.proxima_etapa_sugerida(sessao, p)
    return ProducaoDetalhe(
        **ProducaoSaida.de(p).model_dump(),
        passagens=[PassagemSaida.de(h) for h in producao.passagens(sessao, p.id)],
        nao_conformidades=[NaoConformidadeSaida.de(n) for n in producao.nao_conformidades(sessao, p.id)],
        solicitacoes=[SolicitacaoSaida.de(s) for s in solicitacoes],
        consumos=[ConsumoSaida.de(c) for c in materiais.listar_consumos(sessao, producao_id=p.id)],
        materiais_pendentes=sum(1 for s in solicitacoes if s.status in ("PENDENTE", "PARCIAL")),
        mesmo_modelo=[ProducaoSaida.de(o) for o in producao.mesmo_modelo(sessao, p)],
        proxima_etapa_id=proxima.id if proxima else None,
    )


# ---------------------------------------------------------------- apoio


@rotas.get("/opcoes", response_model=OpcoesSaida)
def opcoes(sessao: SessaoDep, usuario: UsuarioAtual):
    perfil = Perfil(usuario.perfil)
    # Responsáveis possíveis: pessoas ativas com acesso ao módulo (sem contas de serviço).
    pessoas = sessao.scalars(select(Usuario).where(Usuario.ativo.is_(True)).order_by(Usuario.nome))
    return OpcoesSaida(
        etapas=[EtapaSaida.de(e) for e in cadastros.listar_etapas(sessao)],
        turnos=[{"id": t.id, "nome": t.nome, "hora_inicio": t.hora_inicio.strftime("%H:%M"),
                 "hora_fim": t.hora_fim.strftime("%H:%M")}
                for t in sessao.scalars(select(Turno).order_by(Turno.hora_inicio))],
        responsaveis=[{"id": u.id, "nome": u.nome, "matricula": u.matricula} for u in pessoas
                      if tem_acesso(u.perfil, Modulo.RASTREABILIDADE)],
        status_solicitacao=list(StatusSolicitacao),
        limite_estoque_critico=ESTOQUE_CRITICO,
        permissoes=PermissoesRas(
            producao=perfil in PRODUCAO, excluir_producao=perfil in GESTAO, solicitar=perfil in SOLICITAR,
            baixar=perfil in BAIXAR, componentes=perfil in COMPONENTES, modelos_etapas=perfil in MODELOS_ETAPAS,
        ),
    )


@rotas.get("/painel")
def painel(sessao: SessaoDep):
    return relatorios.painel(sessao)


@rotas.get("/relatorios/{tipo}")
def relatorio(tipo: str, sessao: SessaoDep, de: date | None = None, ate: date | None = None):
    return relatorios.gerar(sessao, tipo, de, ate)


# ---------------------------------------------------------------- cadastros


@rotas.get("/etapas", response_model=list[EtapaSaida])
def listar_etapas(sessao: SessaoDep):
    return [EtapaSaida.de(e) for e in cadastros.listar_etapas(sessao)]


@rotas.post("/etapas", response_model=EtapaSaida, status_code=status.HTTP_201_CREATED, dependencies=[_pode(*MODELOS_ETAPAS)])
def criar_etapa(dados: EtapaEntrada, sessao: SessaoDep):
    return EtapaSaida.de(cadastros.criar_etapa(sessao, **dados.model_dump()))


@rotas.put("/etapas/{etapa_id}", response_model=EtapaSaida, dependencies=[_pode(*MODELOS_ETAPAS)])
def alterar_etapa(etapa_id: int, dados: EtapaEntrada, sessao: SessaoDep):
    return EtapaSaida.de(cadastros.alterar_etapa(sessao, etapa_id, **dados.model_dump()))


@rotas.delete("/etapas/{etapa_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[_pode(*MODELOS_ETAPAS)])
def excluir_etapa(etapa_id: int, sessao: SessaoDep):
    cadastros.excluir_etapa(sessao, etapa_id)


@rotas.get("/componentes", response_model=list[ComponenteSaida])
def listar_componentes(sessao: SessaoDep, incluir_inativos: bool = False):
    pendente = cadastros.pendente_por_componente(sessao)
    return [ComponenteSaida.de(c, pendente.get(c.id, 0)) for c in cadastros.listar_componentes(sessao, incluir_inativos)]


@rotas.post("/componentes", response_model=ComponenteSaida, status_code=status.HTTP_201_CREATED,
            dependencies=[_pode(*COMPONENTES)])
def criar_componente(dados: ComponenteCriar, sessao: SessaoDep):
    return ComponenteSaida.de(cadastros.criar_componente(sessao, **dados.model_dump()))


@rotas.patch("/componentes/{componente_id}", response_model=ComponenteSaida, dependencies=[_pode(*COMPONENTES)])
def alterar_componente(componente_id: int, dados: ComponenteAlterar, sessao: SessaoDep):
    c = cadastros.alterar_componente(sessao, componente_id, **dados.model_dump(exclude_unset=True))
    return ComponenteSaida.de(c, cadastros.pendente_por_componente(sessao).get(c.id, 0))


@rotas.get("/modelos", response_model=list[ModeloSaida])
def listar_modelos(sessao: SessaoDep, incluir_inativos: bool = False):
    contagem = cadastros.producoes_por_modelo(sessao)
    return [ModeloSaida.de(m, contagem.get(m.id, 0)) for m in cadastros.listar_modelos(sessao, incluir_inativos)]


@rotas.post("/modelos", response_model=ModeloSaida, status_code=status.HTTP_201_CREATED, dependencies=[_pode(*MODELOS_ETAPAS)])
def criar_modelo(dados: ModeloCriar, sessao: SessaoDep):
    m = cadastros.criar_modelo(sessao, codigo=dados.codigo, nome=dados.nome, meta=dados.meta, componentes=dados.lista())
    return ModeloSaida.de(m)


@rotas.patch("/modelos/{modelo_id}", response_model=ModeloSaida, dependencies=[_pode(*MODELOS_ETAPAS)])
def alterar_modelo(modelo_id: int, dados: ModeloAlterar, sessao: SessaoDep):
    valores = dados.model_dump(exclude_unset=True, exclude={"componentes"})
    lista = [(i.componente_id, i.quantidade) for i in dados.componentes] if dados.componentes is not None else None
    m = cadastros.alterar_modelo(sessao, modelo_id, componentes=lista, **valores)
    return ModeloSaida.de(m, cadastros.producoes_por_modelo(sessao).get(m.id, 0))


# ---------------------------------------------------------------- ordens de produção (OP / CTB)


@rotas.get("/ordens/ctb", response_model=CTBResposta, dependencies=[_pode(*OP_GERENCIAR)])
def consultar_ctb(sessao: SessaoDep, modelo_id: int, quantidade: int = Query(1, ge=1)):
    """Simulação e validação de Clear-to-Build (CTB) antes da abertura de OP (US-PCPM-01)."""
    return ordens.verificar_ctb(sessao, modelo_id=modelo_id, quantidade=quantidade)


@rotas.post("/ordens", response_model=OrdemProducaoSaida, status_code=status.HTTP_201_CREATED,
            dependencies=[_pode(*OP_GERENCIAR)])
def criar_ordem_producao(dados: OrdemProducaoCriar, sessao: SessaoDep, usuario: UsuarioAtual):
    """Criação e liberação de OP com lote serializado consecutivo e kitting (US-PCPM-02)."""
    op = ordens.criar_op(
        sessao,
        usuario,
        modelo_id=dados.modelo_id,
        quantidade_meta=dados.quantidade_meta,
        data_planejada=dados.data_planejada,
        turno_id=dados.turno_id,
        codigo_op=dados.codigo_op,
    )
    return OrdemProducaoSaida.de(op)


@rotas.get("/ordens", response_model=list[OrdemProducaoSaida], dependencies=[_pode(*OP_CONSULTAR)])
def listar_ordens_producao(
    sessao: SessaoDep,
    status_op: str | None = None,
    modelo_id: int | None = None,
    limite: int = Query(500, ge=1, le=2000),
):
    return [OrdemProducaoSaida.de(op) for op in ordens.listar_ops(sessao, status_op=status_op, modelo_id=modelo_id, limite=limite)]


@rotas.get("/ordens/{op_id}", response_model=OrdemProducaoSaida, dependencies=[_pode(*OP_CONSULTAR)])
def obter_ordem_producao(op_id: int, sessao: SessaoDep):
    return OrdemProducaoSaida.de(ordens.obter_op(sessao, op_id))


@rotas.post("/ordens/{op_id}/kitting", response_model=OrdemProducaoSaida, dependencies=[_pode(*KITTING)])
def executar_kitting(op_id: int, dados: KittingEntrada, sessao: SessaoDep, usuario: UsuarioAtual):
    """Baixar kit da OP com lote_insumo obrigatório pelo almoxarifado (US-ALM-02)."""
    op = ordens.executar_kitting(sessao, usuario, op_id=op_id, lote_insumo=dados.lote_insumo)
    return OrdemProducaoSaida.de(op)


@rotas.post("/ordens/{op_id}/confirmar-abastecimento", response_model=OrdemProducaoSaida,
            dependencies=[_pode(*ABASTECIMENTO)])
def confirmar_abastecimento(op_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    """Alimentador confirma abastecimento físico na linha e avança para LIBERADA_SETUP (US-ALI-02)."""
    op = ordens.confirmar_abastecimento(sessao, usuario, op_id=op_id)
    return OrdemProducaoSaida.de(op)


@rotas.post("/ordens/{op_id}/aprovar-fai", response_model=OrdemProducaoSaida, dependencies=[_pode(*FAI)])
def aprovar_fai(op_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    """Qualidade/Líder aprova inspeção de 1ª peça (FAI) liberando para EM_PRODUCAO (US-QUA-01)."""
    op = ordens.aprovar_fai(sessao, usuario, op_id=op_id)
    return OrdemProducaoSaida.de(op)


@rotas.post("/ordens/{op_id}/concluir", response_model=OrdemProducaoSaida, dependencies=[_pode(*OP_GERENCIAR)])
def concluir_ordem_producao(op_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    """PCPM/Gestão conclui Ordem de Produção encerrada."""
    op = ordens.concluir_op(sessao, usuario, op_id=op_id)
    return OrdemProducaoSaida.de(op)


# ---------------------------------------------------------------- produções


@rotas.get("/producoes", response_model=list[ProducaoSaida])
def listar_producoes(
    sessao: SessaoDep,
    busca: str | None = None,
    etapa_id: int | None = None,
    modelo_id: int | None = None,
    limite: int = Query(500, ge=1, le=2000),
):
    return [ProducaoSaida.de(p) for p in producao.listar(sessao, busca=busca, etapa_id=etapa_id, modelo_id=modelo_id, limite=limite)]


@rotas.get("/producoes/{producao_id}", response_model=ProducaoDetalhe)
def obter_producao(producao_id: int, sessao: SessaoDep):
    return _detalhe(sessao, producao.obter(sessao, producao_id))


@rotas.post("/producoes", response_model=ProducaoDetalhe, status_code=status.HTTP_201_CREATED,
            dependencies=[_pode(*CRIAR_PRODUCAO)])
def criar_producao(dados: ProducaoCriar, sessao: SessaoDep, usuario: UsuarioAtual):
    """Criação unitária avulsa restrita a protótipos / lotes piloto (Golden Sample) por PCPM/ENG/ADM."""
    if not dados.golden_sample:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Criação unitária avulsa restrita a protótipos / lotes piloto (Golden Sample). Informe golden_sample=True.",
        )
    return _detalhe(sessao, producao.criar(sessao, usuario, **dados.model_dump()))


@rotas.put("/producoes/{producao_id}", response_model=ProducaoDetalhe, dependencies=[_pode(*PRODUCAO)])
def alterar_producao(producao_id: int, dados: ProducaoAlterar, sessao: SessaoDep):
    return _detalhe(sessao, producao.alterar(sessao, producao_id, **dados.model_dump()))


@rotas.delete("/producoes/{producao_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[_pode(*GESTAO)])
def excluir_producao(producao_id: int, sessao: SessaoDep):
    producao.excluir(sessao, producao_id)


@rotas.post("/producoes/{producao_id}/etapa", response_model=ProducaoDetalhe, dependencies=[_pode(*AVANCAR_ETAPA)])
def avancar_etapa(producao_id: int, dados: AvancarEtapa, sessao: SessaoDep, usuario: UsuarioAtual):
    return _detalhe(sessao, producao.avancar_etapa(sessao, producao_id, usuario, **dados.model_dump()))


@rotas.post("/producoes/{producao_id}/nao-conformidades", response_model=ProducaoDetalhe,
            status_code=status.HTTP_201_CREATED, dependencies=[_pode(*PRODUCAO)])
def registrar_nao_conformidade(producao_id: int, dados: NaoConformidadeEntrada, sessao: SessaoDep, usuario: UsuarioAtual):
    producao.registrar_nao_conformidade(sessao, producao_id, usuario, **dados.model_dump())
    return _detalhe(sessao, producao.obter(sessao, producao_id))


@rotas.post("/producoes/{producao_id}/solicitar-materiais", response_model=SolicitarListaSaida,
            dependencies=[_pode(*SOLICITAR)])
def solicitar_materiais(producao_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    """Gera um único pedido de reposição com os componentes do modelo de estoque baixo ou insuficiente."""
    return materiais.solicitar_lista_do_modelo(sessao, usuario, producao_id)


# ---------------------------------------------------------------- materiais


@rotas.get("/solicitacoes", response_model=list[SolicitacaoSaida])
def listar_solicitacoes(sessao: SessaoDep, status_solicitacao: StatusSolicitacao | None = Query(None, alias="status"),
                        producao_id: int | None = None):
    return [SolicitacaoSaida.de(s) for s in materiais.listar_solicitacoes(sessao, status_solicitacao, producao_id)]


@rotas.post("/solicitacoes", response_model=SolicitacaoSaida, status_code=status.HTTP_201_CREATED,
            dependencies=[_pode(*SOLICITAR)])
def criar_solicitacao(dados: SolicitacaoCriar, sessao: SessaoDep, usuario: UsuarioAtual):
    return SolicitacaoSaida.de(materiais.criar_solicitacao(sessao, usuario, **dados.model_dump()))


@rotas.put("/solicitacoes/{solicitacao_id}", response_model=SolicitacaoSaida, dependencies=[_pode(*SOLICITAR)])
def alterar_solicitacao(solicitacao_id: int, dados: SolicitacaoAlterar, sessao: SessaoDep):
    return SolicitacaoSaida.de(materiais.alterar_solicitacao(sessao, solicitacao_id, **dados.model_dump()))


@rotas.delete("/solicitacoes/{solicitacao_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[_pode(*SOLICITAR)])
def excluir_solicitacao(solicitacao_id: int, sessao: SessaoDep):
    materiais.excluir_solicitacao(sessao, solicitacao_id)


@rotas.post("/solicitacoes/{solicitacao_id}/baixar", response_model=BaixaSaida, status_code=status.HTTP_201_CREATED,
            dependencies=[_pode(*BAIXAR)])
def baixar_solicitacao(solicitacao_id: int, dados: BaixarSolicitacaoEntrada, sessao: SessaoDep, usuario: UsuarioAtual):
    """Atender solicitação na fila de picking com lote_insumo e origem_fiscal (US-ALM-04)."""
    return BaixaSaida.de(materiais.baixar_solicitacao(
        sessao, usuario, solicitacao_id=solicitacao_id, quantidade=dados.quantidade,
        lote_insumo=dados.lote_insumo, origem_fiscal=dados.origem_fiscal,
    ))


@rotas.post("/solicitacoes/{solicitacao_id}/recusar", response_model=SolicitacaoSaida,
            dependencies=[_pode(*BAIXAR)])
def recusar_solicitacao(solicitacao_id: int, dados: RecusarSolicitacaoEntrada, sessao: SessaoDep, usuario: UsuarioAtual):
    """Recusar solicitação de insumo com motivo_recusa (US-ALM-04)."""
    return SolicitacaoSaida.de(materiais.recusar_solicitacao(
        sessao, usuario, solicitacao_id=solicitacao_id, motivo_recusa=dados.motivo_recusa
    ))


@rotas.get("/pedidos-reposicao", response_model=list[PedidoReposicaoSaida])
def listar_pedidos_reposicao(sessao: SessaoDep, abertos: bool = False):
    return [PedidoReposicaoSaida.de(p) for p in materiais.listar_pedidos(sessao, abertos=abertos)]


@rotas.get("/pedidos-reposicao/{pedido_id}", response_model=PedidoReposicaoSaida)
def obter_pedido_reposicao(pedido_id: int, sessao: SessaoDep):
    return PedidoReposicaoSaida.de(materiais.obter_pedido(sessao, pedido_id))


@rotas.post("/pedidos-reposicao/{pedido_id}/receber", response_model=PedidoReposicaoSaida,
            dependencies=[_pode(*BAIXAR)])
def receber_pedido_reposicao(pedido_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    """Recebe o saldo de todos os itens em aberto do pedido: cada item soma ao estoque."""
    return PedidoReposicaoSaida.de(materiais.receber_pedido(sessao, usuario, pedido_id))


@rotas.post("/pedidos-reposicao/{pedido_id}/cancelar", response_model=PedidoReposicaoSaida,
            dependencies=[_pode(*SOLICITAR)])
def cancelar_pedido_reposicao(pedido_id: int, sessao: SessaoDep):
    """Cancela os itens ainda não recebidos; o que já entrou no estoque fica."""
    return PedidoReposicaoSaida.de(materiais.cancelar_pedido(sessao, pedido_id))


@rotas.get("/consumos", response_model=list[ConsumoSaida])
def listar_consumos(sessao: SessaoDep, producao_id: int | None = None):
    return [ConsumoSaida.de(c) for c in materiais.listar_consumos(sessao, producao_id=producao_id)]


@rotas.get("/baixas", response_model=list[BaixaSaida])
def listar_baixas(sessao: SessaoDep):
    return [BaixaSaida.de(b) for b in materiais.listar_baixas(sessao)]


@rotas.post("/baixas", response_model=BaixaSaida, status_code=status.HTTP_201_CREATED, dependencies=[_pode(*BAIXAR)])
def criar_baixa(dados: BaixaCriar, sessao: SessaoDep, usuario: UsuarioAtual):
    return BaixaSaida.de(materiais.criar_baixa(sessao, usuario, **dados.model_dump()))


@rotas.put("/baixas/{baixa_id}", response_model=BaixaSaida, dependencies=[_pode(*BAIXAR)])
def alterar_baixa(baixa_id: int, dados: BaixaEntrada, sessao: SessaoDep):
    return BaixaSaida.de(materiais.alterar_baixa(sessao, baixa_id, **dados.model_dump()))


@rotas.delete("/baixas/{baixa_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[_pode(*BAIXAR)])
def excluir_baixa(baixa_id: int, sessao: SessaoDep):
    materiais.excluir_baixa(sessao, baixa_id)


# ---------------------------------------------------------------- máquinas (sem login, com chave)

rotas_maquinas = APIRouter(prefix="/api/ras/maquinas", tags=["Rastreabilidade (RAS)"])


@rotas_maquinas.post("/status")
def status_por_maquina(dados: MaquinaStatus, sessao: SessaoDep, x_api_key: str | None = Header(None)):
    """RF017: a máquina informa a etapa do notebook pelo número de série. Repetir a mesma etapa não grava nada."""
    cfg = obter_configuracao()
    if not x_api_key or not secrets.compare_digest(x_api_key, cfg.chave_maquinas):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Chave de API inválida.")
    servico = sessao.scalar(select(Usuario).where(Usuario.matricula == cfg.matricula_servico))
    if servico is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            f"Usuário de serviço {cfg.matricula_servico} não cadastrado (rode o seed_demo ou a migração).")
    definir_usuario(sessao, servico)  # auditoria em nome da conta de serviço
    p, alterado = producao.atualizar_por_maquina(
        sessao, servico, numero_serie=dados.numero_serie, etapa_nome=dados.etapa, maquina=dados.maquina
    )
    return {"alterado": alterado, "producao": ProducaoSaida.de(p)}
