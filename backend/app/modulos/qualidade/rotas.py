"""Rotas do módulo de Qualidade (/api/qld).

Permissões por persona (matriz de qualidade/permissoes.py; o Supervisor não existia lá e ganhou
as mesmas permissões do Inspetor, porque o GES-0001 era Administrador no banco antigo da Qualidade):

| Ação                                                    | Personas                                         |
|---------------------------------------------------------|--------------------------------------------------|
| Painel, histórico, consulta                             | todas com acesso ao módulo (rbac.py)             |
| Registrar e editar ocorrência, abrir chamado na MNT     | Operador, Inspetor, Supervisor, Administrador    |
| Ocultar ocorrência                                      | Inspetor, Supervisor, Administrador              |
| Cadastros (estações, tipos de defeito)                  | Supervisor, Administrador                        |

Notebooks: vêm da Rastreabilidade (GET /notebooks). A lista de produtos (GET /produtos) é só consulta: os espelhos
das produções e o histórico do sistema antigo.
"""
from datetime import date

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import SessaoDep, UsuarioAtual, exigir_modulo, exigir_perfis
from app.core.rbac import Modulo, Perfil
from app.modulos.qualidade import indicadores, reparo, servico
from app.modulos.qualidade.constantes import (
    ROTULOS_CLASSIFICACAO,
    ROTULOS_SITUACAO,
    ROTULOS_STATUS,
    Classificacao,
    DisposicaoOcorrencia,
    SituacaoProduto,
    StatusOcorrencia,
)
from app.modulos.qualidade.esquemas import (
    Acao5W2HCriarEntrada,
    Acao5W2HStatusEntrada,
    AvisoSaida,
    ConcluirReparoEntrada,
    DecidirMRBEntrada,
    DecisaoMRBSaida,
    ItemAlterar,
    ItemCriar,
    ItemSaida,
    LaudoReparoSaida,
    MaquinaSaida,
    NotebookSaida,
    OcorrenciaEntrada,
    OcorrenciaRegistrar,
    OcorrenciaSaida,
    OcorrenciaStatusEntrada,
    OpcoesSaida,
    PainelMRBSaida,
    PainelReparoSaida,
    PermissoesQld,
    PlanoAcaoCriarEntrada,
    PlanoAcaoSaida,
    ProdutoSaida,
    RegistroSaida,
    RetesteEntrada,
    SolicitacaoReparoSaida,
    SolicitarComponenteReparoEntrada,
    VerificarEficaciaEntrada,
)
from app.modulos.qualidade.modelos import Ocorrencia

P = Perfil
REGISTRAR = (P.INSPETOR, P.LIDER, P.ENGENHEIRO, P.SUPERVISOR, P.ADMINISTRADOR)
OCULTAR = (P.INSPETOR, P.SUPERVISOR, P.ADMINISTRADOR)
CADASTROS = (P.SUPERVISOR, P.ADMINISTRADOR)
REPARO_BENCH = (P.REPARADOR, P.ENGENHEIRO, P.LIDER, P.SUPERVISOR, P.ADMINISTRADOR)
RETESTE_QLD = (P.INSPETOR, P.LIDER, P.ENGENHEIRO, P.SUPERVISOR, P.ADMINISTRADOR)
MRB_DECIDIR = (P.ENGENHEIRO, P.SUPERVISOR, P.ADMINISTRADOR)
PLANO_8D = (P.ENGENHEIRO, P.INSPETOR, P.LIDER, P.SUPERVISOR, P.ADMINISTRADOR)


def _pode(*perfis: Perfil):
    return Depends(exigir_perfis(*perfis))


rotas = APIRouter(prefix="/api/qld", tags=["Qualidade (QLD)"], dependencies=[Depends(exigir_modulo(Modulo.QUALIDADE))])


def _saida(sessao, ocorrencias: list[Ocorrencia]) -> list[OcorrenciaSaida]:
    chamados = servico.chamados_das_ocorrencias(sessao, [o.id for o in ocorrencias])
    return [OcorrenciaSaida.de(o, chamados.get(o.id)) for o in ocorrencias]


# ---------------------------------------------------------------- apoio


@rotas.get("/opcoes", response_model=OpcoesSaida)
def opcoes(usuario: UsuarioAtual):
    perfil = Perfil(usuario.perfil)
    return OpcoesSaida(
        classificacoes={k.value: v for k, v in ROTULOS_CLASSIFICACAO.items()},
        situacoes={k.value: v for k, v in ROTULOS_SITUACAO.items()},
        status={k.value: v for k, v in ROTULOS_STATUS.items()},
        permissoes=PermissoesQld(
            registrar=perfil in REGISTRAR,
            editar=perfil in REGISTRAR,
            ocultar=perfil in OCULTAR,
            abrir_chamado=perfil in REGISTRAR,
            cadastros=perfil in CADASTROS,
        ),
    )


@rotas.get("/maquinas", response_model=list[MaquinaSaida])
def maquinas(sessao: SessaoDep):
    return [MaquinaSaida.de(e) for e in servico.listar_maquinas(sessao)]


# ---------------------------------------------------------------- cadastros


@rotas.get("/notebooks", response_model=list[NotebookSaida])
def listar_notebooks(sessao: SessaoDep, busca: str | None = None, limite: int = Query(50, ge=1, le=200)):
    """Produções da Rastreabilidade ainda não expedidas, para escolher o notebook da ocorrência."""
    return [NotebookSaida.de(p) for p in servico.listar_notebooks(sessao, busca, limite)]


@rotas.get("/produtos", response_model=list[ProdutoSaida])
def listar_produtos(sessao: SessaoDep, incluir_inativos: bool = False):
    """Notebooks que já têm ocorrência (espelhos das produções) e os do histórico. Só consulta."""
    return [ProdutoSaida.de(p) for p in servico.listar_cadastro(sessao, "produto", incluir_inativos)]


@rotas.get("/estacoes", response_model=list[ItemSaida])
def listar_estacoes(sessao: SessaoDep, incluir_inativos: bool = False):
    return [ItemSaida.de(i) for i in servico.listar_cadastro(sessao, "estacao", incluir_inativos)]


@rotas.post("/estacoes", response_model=ItemSaida, status_code=status.HTTP_201_CREATED, dependencies=[_pode(*CADASTROS)])
def criar_estacao(dados: ItemCriar, sessao: SessaoDep):
    return ItemSaida.de(servico.criar_cadastro(sessao, "estacao", **dados.model_dump()))


@rotas.patch("/estacoes/{item_id}", response_model=ItemSaida, dependencies=[_pode(*CADASTROS)])
def alterar_estacao(item_id: int, dados: ItemAlterar, sessao: SessaoDep):
    return ItemSaida.de(servico.alterar_cadastro(sessao, "estacao", item_id, **dados.model_dump(exclude_unset=True)))


@rotas.get("/tipos-defeito", response_model=list[ItemSaida])
def listar_tipos(sessao: SessaoDep, incluir_inativos: bool = False):
    return [ItemSaida.de(i) for i in servico.listar_cadastro(sessao, "tipo_defeito", incluir_inativos)]


@rotas.post("/tipos-defeito", response_model=ItemSaida, status_code=status.HTTP_201_CREATED, dependencies=[_pode(*CADASTROS)])
def criar_tipo(dados: ItemCriar, sessao: SessaoDep):
    return ItemSaida.de(servico.criar_cadastro(sessao, "tipo_defeito", **dados.model_dump()))


@rotas.patch("/tipos-defeito/{item_id}", response_model=ItemSaida, dependencies=[_pode(*CADASTROS)])
def alterar_tipo(item_id: int, dados: ItemAlterar, sessao: SessaoDep):
    return ItemSaida.de(servico.alterar_cadastro(sessao, "tipo_defeito", item_id, **dados.model_dump(exclude_unset=True)))


# ---------------------------------------------------------------- ocorrências


@rotas.get("/ocorrencias", response_model=list[OcorrenciaSaida])
def listar_ocorrencias(
    sessao: SessaoDep,
    busca: str | None = None,
    classificacao: Classificacao | None = None,
    situacao: SituacaoProduto | None = None,
    status_ocorrencia: StatusOcorrencia | None = Query(None, alias="status"),
    estacao_id: int | None = None,
    tipo_defeito_id: int | None = None,
    equipamento_id: int | None = None,
    de: date | None = None,
    ate: date | None = None,
    limite: int = Query(500, ge=1, le=2000),
):
    ocorrencias = servico.listar(
        sessao, busca=busca, classificacao=classificacao, situacao=situacao, status=status_ocorrencia,
        estacao_id=estacao_id, tipo_defeito_id=tipo_defeito_id, equipamento_id=equipamento_id, de=de, ate=ate, limite=limite,
    )
    return _saida(sessao, ocorrencias)


@rotas.get("/ocorrencias/{ocorrencia_id}", response_model=OcorrenciaSaida)
def obter_ocorrencia(ocorrencia_id: int, sessao: SessaoDep):
    return _saida(sessao, [servico.obter(sessao, ocorrencia_id)])[0]


@rotas.post("/ocorrencias", response_model=RegistroSaida, status_code=status.HTTP_201_CREATED, dependencies=[_pode(*REGISTRAR)])
def registrar_ocorrencia(dados: OcorrenciaRegistrar, sessao: SessaoDep, usuario: UsuarioAtual):
    """Registra a ocorrência. Com `abrir_chamado`, abre chamado na Manutenção; a recusa dela vira aviso."""
    oc, avisos = servico.registrar(sessao, usuario, dados.dados(), abrir_chamado=dados.abrir_chamado)
    return RegistroSaida(ocorrencia=_saida(sessao, [oc])[0], avisos=[AvisoSaida.de(a) for a in avisos])


@rotas.put("/ocorrencias/{ocorrencia_id}", response_model=OcorrenciaSaida, dependencies=[_pode(*REGISTRAR)])
def editar_ocorrencia(ocorrencia_id: int, dados: OcorrenciaEntrada, sessao: SessaoDep):
    return _saida(sessao, [servico.editar(sessao, ocorrencia_id, dados.dados())])[0]


@rotas.patch("/ocorrencias/{ocorrencia_id}/status", response_model=OcorrenciaSaida, dependencies=[_pode(*RETESTE_QLD)])
def atualizar_status_ocorrencia(ocorrencia_id: int, dados: OcorrenciaStatusEntrada, sessao: SessaoDep):
    oc = servico.obter(sessao, ocorrencia_id)
    reparo.validar_fechamento_ocorrencia_critica(sessao, oc, dados.status)
    oc.status = dados.status.value
    sessao.flush()
    sessao.refresh(oc)
    return _saida(sessao, [oc])[0]


@rotas.post("/ocorrencias/{ocorrencia_id}/ocultar", status_code=status.HTTP_204_NO_CONTENT, dependencies=[_pode(*OCULTAR)])
def ocultar_ocorrencia(ocorrencia_id: int, sessao: SessaoDep):
    servico.ocultar(sessao, ocorrencia_id)


@rotas.post("/ocorrencias/{ocorrencia_id}/chamado", response_model=RegistroSaida, dependencies=[_pode(*REGISTRAR)])
def abrir_chamado(ocorrencia_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    """Abre o chamado na Manutenção depois do registro (ex.: a máquina estava com outra OS ativa)."""
    oc = servico.obter(sessao, ocorrencia_id)
    aviso = servico.abrir_chamado_manutencao(sessao, oc, usuario)
    return RegistroSaida(ocorrencia=_saida(sessao, [oc])[0], avisos=[AvisoSaida.de(aviso)])


# ---------------------------------------------------------------- Fase 3: Reparo, Reteste, MRB e 8D/5W2H


@rotas.get("/reparos", response_model=PainelReparoSaida)
def listar_reparos(
    sessao: SessaoDep,
    disposicao: DisposicaoOcorrencia | None = None,
    limite: int = Query(200, ge=1, le=500),
):
    dados = reparo.listar_laudos(sessao, disposicao=disposicao, limite=limite)
    return PainelReparoSaida(
        fila=_saida(sessao, dados["fila"]),
        laudos=[LaudoReparoSaida.de(l) for l in dados["laudos"]],
    )


@rotas.post("/reparos/{ocorrencia_id}/assumir", response_model=LaudoReparoSaida, dependencies=[_pode(*REPARO_BENCH)])
def assumir_reparo(ocorrencia_id: int, sessao: SessaoDep, usuario: UsuarioAtual):
    return LaudoReparoSaida.de(reparo.assumir_reparo(sessao, usuario, ocorrencia_id))


@rotas.post(
    "/reparos/{laudo_id}/solicitar-componente",
    response_model=SolicitacaoReparoSaida,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_pode(*REPARO_BENCH)],
)
def solicitar_componente_reparo(
    laudo_id: int,
    dados: SolicitarComponenteReparoEntrada,
    sessao: SessaoDep,
    usuario: UsuarioAtual,
):
    """US-REP-05: Solicita componente substituto ao Almoxarifado vinculado ao reparo."""
    laudo, sol = reparo.solicitar_componente_reparo(
        sessao,
        usuario,
        laudo_id,
        componente_id=dados.componente_id,
        quantidade=dados.quantidade,
        justificativa=dados.justificativa,
    )
    return SolicitacaoReparoSaida(
        laudo=LaudoReparoSaida.de(laudo),
        solicitacao_id=sol.id,
        solicitacao_status=sol.status,
    )


@rotas.post("/reparos/{laudo_id}/concluir", response_model=LaudoReparoSaida, dependencies=[_pode(*REPARO_BENCH)])
def concluir_reparo(
    laudo_id: int,
    dados: ConcluirReparoEntrada,
    sessao: SessaoDep,
    usuario: UsuarioAtual,
):
    return LaudoReparoSaida.de(reparo.concluir_reparo(sessao, usuario, laudo_id, **dados.model_dump()))


@rotas.post("/reparos/{laudo_id}/reteste", response_model=LaudoReparoSaida, dependencies=[_pode(*RETESTE_QLD)])
def registrar_reteste(
    laudo_id: int,
    dados: RetesteEntrada,
    sessao: SessaoDep,
    usuario: UsuarioAtual,
):
    return LaudoReparoSaida.de(reparo.registrar_reteste(sessao, usuario, laudo_id, **dados.model_dump()))


@rotas.get("/mrb", response_model=PainelMRBSaida)
def listar_mrb(sessao: SessaoDep):
    dados = reparo.listar_mrb(sessao)
    return PainelMRBSaida(
        pendentes=_saida(sessao, dados["pendentes"]),
        decisoes=[DecisaoMRBSaida.de(d) for d in dados["decisoes"]],
    )


@rotas.post("/mrb/{ocorrencia_id}/decidir", response_model=DecisaoMRBSaida, dependencies=[_pode(*MRB_DECIDIR)])
def decidir_mrb(
    ocorrencia_id: int,
    dados: DecidirMRBEntrada,
    sessao: SessaoDep,
    usuario: UsuarioAtual,
):
    return DecisaoMRBSaida.de(
        reparo.decidir_mrb(
            sessao,
            usuario,
            ocorrencia_id,
            decisao=dados.decisao,
            justificativa_tecnica=dados.justificativa_tecnica,
            componentes_aproveitados=[c.model_dump() for c in dados.componentes_aproveitados],
        )
    )


@rotas.get("/planos-acao", response_model=list[PlanoAcaoSaida])
def listar_planos_acao(sessao: SessaoDep):
    return [PlanoAcaoSaida.de(p) for p in reparo.listar_planos_acao(sessao)]


@rotas.post(
    "/planos-acao",
    response_model=PlanoAcaoSaida,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_pode(*PLANO_8D)],
)
def criar_plano_acao(dados: PlanoAcaoCriarEntrada, sessao: SessaoDep, usuario: UsuarioAtual):
    return PlanoAcaoSaida.de(reparo.criar_plano_acao(sessao, usuario, **dados.model_dump()))


@rotas.post(
    "/planos-acao/{plano_id}/acoes",
    response_model=PlanoAcaoSaida,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_pode(*PLANO_8D)],
)
def adicionar_acao_5w2h(plano_id: int, dados: Acao5W2HCriarEntrada, sessao: SessaoDep):
    return PlanoAcaoSaida.de(reparo.adicionar_acao_5w2h(sessao, plano_id=plano_id, **dados.model_dump()))


@rotas.patch("/planos-acao/{plano_id}/acoes/{acao_id}", response_model=PlanoAcaoSaida, dependencies=[_pode(*PLANO_8D)])
def atualizar_acao_5w2h(plano_id: int, acao_id: int, dados: Acao5W2HStatusEntrada, sessao: SessaoDep):
    return PlanoAcaoSaida.de(reparo.atualizar_acao_5w2h(sessao, plano_id=plano_id, acao_id=acao_id, novo_status=dados.status))


@rotas.post("/planos-acao/{plano_id}/verificar-eficacia", response_model=PlanoAcaoSaida, dependencies=[_pode(*PLANO_8D)])
def verificar_eficacia(plano_id: int, dados: VerificarEficaciaEntrada, sessao: SessaoDep, usuario: UsuarioAtual):
    return PlanoAcaoSaida.de(reparo.verificar_eficacia_plano(sessao, usuario, plano_id=plano_id, **dados.model_dump()))


# ---------------------------------------------------------------- painel


@rotas.get("/indicadores")
def obter_indicadores(sessao: SessaoDep, de: date | None = None, ate: date | None = None):
    return indicadores.indicadores(sessao, de, ate)
