"""Contratos de entrada e saída da API de Rastreabilidade (/api/ras)."""
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.core import tempo
from app.modulos.rastreabilidade.constantes import (
    ESTOQUE_CRITICO,
    MotivoSolicitacao,
    OrigemFiscal,
    StatusOP,
    StatusSolicitacao,
)
from app.modulos.rastreabilidade.modelos import (
    Baixa,
    Componente,
    Consumo,
    Etapa,
    Modelo,
    NaoConformidade,
    OrdemProducao,
    Passagem,
    PedidoReposicao,
    Producao,
    Solicitacao,
)

# ---------------------------------------------------------------- entrada


class EtapaEntrada(BaseModel):
    nome: str = Field(min_length=1, max_length=50)
    ordem: int | None = Field(None, ge=0, le=999, description="Vazio: vai para o fim do fluxo principal")


class ComponenteCriar(BaseModel):
    sku: str = Field(min_length=1, max_length=50)
    nome: str = Field(min_length=1, max_length=100)
    estoque: int = Field(0, ge=0)


class ComponenteAlterar(BaseModel):
    sku: str | None = Field(None, min_length=1, max_length=50)
    nome: str | None = Field(None, min_length=1, max_length=100)
    estoque: int | None = Field(None, ge=0)
    ativo: bool | None = None


class ItemLista(BaseModel):
    componente_id: int
    quantidade: int = Field(gt=0)


class ModeloCriar(BaseModel):
    codigo: str = Field(min_length=1, max_length=50)
    nome: str = Field(min_length=1, max_length=100)
    meta: int | None = Field(None, ge=0)
    componentes: list[ItemLista] = []

    def lista(self) -> list[tuple[int, int]]:
        return [(i.componente_id, i.quantidade) for i in self.componentes]


class ModeloAlterar(BaseModel):
    codigo: str | None = Field(None, min_length=1, max_length=50)
    nome: str | None = Field(None, min_length=1, max_length=100)
    meta: int | None = Field(None, ge=0)
    ativo: bool | None = None
    componentes: list[ItemLista] | None = None


class ProducaoCriar(BaseModel):
    modelo_id: int
    responsavel_id: int | None = None
    golden_sample: bool = False


class ProducaoAlterar(BaseModel):
    modelo_id: int
    responsavel_id: int | None = None


class AvancarEtapa(BaseModel):
    etapa_id: int
    responsavel_id: int | None = None
    descricao_falha: str | None = Field(None, max_length=2000)
    motivo_reprovacao: str | None = Field(None, max_length=2000)


class NaoConformidadeEntrada(BaseModel):
    descricao_falha: str = Field(min_length=1, max_length=2000)
    motivo_reprovacao: str = Field(min_length=1, max_length=2000)


class SolicitacaoCriar(BaseModel):
    producao_id: int
    componente_id: int
    quantidade: int = Field(gt=0)


class SolicitacaoAlterar(BaseModel):
    quantidade: int = Field(gt=0)
    cancelada: bool = False


class BaixaEntrada(BaseModel):
    quantidade: int = Field(gt=0)


class BaixaCriar(BaixaEntrada):
    solicitacao_id: int


class MaquinaStatus(BaseModel):
    numero_serie: str = Field(min_length=1, max_length=30)
    etapa: str = Field(min_length=1, max_length=50, description="Nome da etapa (ex.: Em Teste, Reprovado)")
    maquina: str | None = Field(None, max_length=50)


class KittingEntrada(BaseModel):
    lote_insumo: str = Field(min_length=1, max_length=50)


class BaixarSolicitacaoEntrada(BaseModel):
    quantidade: int = Field(gt=0)
    lote_insumo: str = Field(min_length=1, max_length=50)
    origem_fiscal: str | None = Field(None, max_length=20)


class RecusarSolicitacaoEntrada(BaseModel):
    motivo_recusa: str = Field(min_length=1, max_length=255)


class OrdemProducaoCriar(BaseModel):
    modelo_id: int
    quantidade_meta: int = Field(gt=0)
    data_planejada: date | None = None
    turno_id: int | None = None
    codigo_op: str | None = Field(None, max_length=50)


# ---------------------------------------------------------------- saída


class EtapaSaida(BaseModel):
    id: int
    nome: str
    ordem: int

    @classmethod
    def de(cls, e: Etapa) -> "EtapaSaida":
        return cls(id=e.id, nome=e.nome, ordem=e.ordem)


class ComponenteSaida(BaseModel):
    id: int
    sku: str
    nome: str
    estoque: int
    ativo: bool
    estoque_critico: bool
    pendente: int = Field(description="Solicitado e ainda não baixado")

    @classmethod
    def de(cls, c: Componente, pendente: int = 0) -> "ComponenteSaida":
        return cls(id=c.id, sku=c.sku, nome=c.nome, estoque=c.estoque, ativo=c.ativo,
                   estoque_critico=c.estoque <= ESTOQUE_CRITICO, pendente=pendente)


class ItemListaSaida(BaseModel):
    componente_id: int
    sku: str
    nome: str
    estoque: int
    quantidade: int


class ModeloSaida(BaseModel):
    id: int
    codigo: str
    nome: str
    meta: int | None
    ativo: bool
    producoes: int
    componentes: list[ItemListaSaida]

    @classmethod
    def de(cls, m: Modelo, producoes: int = 0) -> "ModeloSaida":
        itens = sorted(m.componentes, key=lambda i: i.componente.nome)
        return cls(id=m.id, codigo=m.codigo, nome=m.nome, meta=m.meta, ativo=m.ativo, producoes=producoes,
                   componentes=[ItemListaSaida(componente_id=i.componente_id, sku=i.componente.sku,
                                               nome=i.componente.nome, estoque=i.componente.estoque,
                                               quantidade=i.quantidade) for i in itens])


class ProducaoSaida(BaseModel):
    id: int
    numero_serie: str
    id_unica: str
    modelo_id: int
    modelo_nome: str
    modelo_codigo: str
    etapa_id: int
    etapa_nome: str
    etapa_ordem: int
    responsavel_id: int
    responsavel_nome: str
    criado_por_nome: str
    iniciada_em: datetime
    atualizada_em: datetime
    ordem_producao_id: int | None = None
    qtd_retrabalhos: int = 0
    aprovado_primeira_vez: bool = True
    golden_sample: bool = False

    @classmethod
    def de(cls, p: Producao) -> "ProducaoSaida":
        return cls(
            id=p.id, numero_serie=p.numero_serie, id_unica=p.id_unica, modelo_id=p.modelo_id,
            modelo_nome=p.modelo.nome, modelo_codigo=p.modelo.codigo, etapa_id=p.etapa_id, etapa_nome=p.etapa.nome,
            etapa_ordem=p.etapa.ordem, responsavel_id=p.responsavel_id, responsavel_nome=p.responsavel.nome,
            criado_por_nome=p.criado_por.nome, iniciada_em=tempo.utc(p.iniciada_em), atualizada_em=tempo.utc(p.atualizada_em),
            ordem_producao_id=p.ordem_producao_id, qtd_retrabalhos=p.qtd_retrabalhos,
            aprovado_primeira_vez=p.aprovado_primeira_vez, golden_sample=p.golden_sample,
        )


class PassagemSaida(BaseModel):
    id: int
    etapa_nome: str
    usuario_nome: str
    responsavel_nome: str | None
    registrada_em: datetime
    origem: str

    @classmethod
    def de(cls, h: Passagem) -> "PassagemSaida":
        return cls(id=h.id, etapa_nome=h.etapa.nome, usuario_nome=h.usuario.nome,
                   responsavel_nome=h.responsavel.nome if h.responsavel else None,
                   registrada_em=tempo.utc(h.registrada_em), origem=h.origem)


class NaoConformidadeSaida(BaseModel):
    id: int
    descricao_falha: str
    motivo_reprovacao: str
    usuario_nome: str
    registrada_em: datetime
    origem_sistema: str | None
    id_externo: str | None

    @classmethod
    def de(cls, n: NaoConformidade) -> "NaoConformidadeSaida":
        return cls(id=n.id, descricao_falha=n.descricao_falha, motivo_reprovacao=n.motivo_reprovacao,
                   usuario_nome=n.usuario.nome, registrada_em=tempo.utc(n.registrada_em),
                   origem_sistema=n.origem_sistema, id_externo=n.id_externo)


class SolicitacaoSaida(BaseModel):
    id: int
    pedido_id: int | None = None
    producao_id: int | None = None
    numero_serie: str | None = None
    ordem_producao_id: int | None = None
    componente_id: int
    componente_nome: str
    sku: str
    estoque: int
    quantidade: int
    quantidade_baixada: int
    status: StatusSolicitacao
    motivo_solicitacao: str = MotivoSolicitacao.UNITARIA.value
    motivo_recusa: str | None = None
    lote_insumo: str | None = None
    origem_fiscal: str | None = None
    solicitante_nome: str
    criada_em: datetime

    @classmethod
    def de(cls, s: Solicitacao) -> "SolicitacaoSaida":
        return cls(
            id=s.id, pedido_id=s.pedido_id, producao_id=s.producao_id,
            numero_serie=s.producao.numero_serie if s.producao else None,
            ordem_producao_id=s.ordem_producao_id,
            componente_id=s.componente_id, componente_nome=s.componente.nome, sku=s.componente.sku,
            estoque=s.componente.estoque, quantidade=s.quantidade, quantidade_baixada=s.quantidade_baixada,
            status=s.status, motivo_solicitacao=s.motivo_solicitacao,
            motivo_recusa=getattr(s, "motivo_recusa", None),
            lote_insumo=s.lote_insumo, origem_fiscal=s.origem_fiscal,
            solicitante_nome=s.criado_por.nome, criada_em=tempo.utc(s.criada_em),
        )


class BaixaSaida(BaseModel):
    id: int
    solicitacao_id: int
    tipo: str = Field(description="ENTRADA (recebimento de reposição, soma ao estoque) ou SAIDA (entrega à linha)")
    motivo_solicitacao: str
    numero_serie: str | None = None
    componente_nome: str
    sku: str
    quantidade: int
    lote_insumo: str | None = None
    origem_fiscal: str | None = None
    usuario_nome: str
    registrada_em: datetime

    @classmethod
    def de(cls, b: Baixa) -> "BaixaSaida":
        s = b.solicitacao
        num_serie = s.producao.numero_serie if s and s.producao else None
        return cls(
            id=b.id, solicitacao_id=b.solicitacao_id, numero_serie=num_serie,
            tipo="ENTRADA" if s.reposicao else "SAIDA", motivo_solicitacao=s.motivo_solicitacao,
            componente_nome=s.componente.nome, sku=s.componente.sku, quantidade=b.quantidade,
            lote_insumo=b.lote_insumo, origem_fiscal=b.origem_fiscal,
            usuario_nome=b.usuario.nome, registrada_em=tempo.utc(b.registrada_em),
        )


class ItemCTB(BaseModel):
    componente_id: int
    sku: str
    nome: str
    quantidade_unitaria: int
    quantidade_necessaria: int
    estoque_atual: int
    disponivel: bool
    deficit: int
    subconjunto_ppb: bool
    origem_fiscal: str


class CTBResposta(BaseModel):
    aprovado: bool
    modelo_id: int
    modelo_codigo: str
    modelo_nome: str
    quantidade: int
    percentual_ppb: float
    itens: list[ItemCTB]
    gargalos: list[str] = []


class UnidadeSerialSaida(BaseModel):
    id: int
    numero_serie: str


class OrdemProducaoSaida(BaseModel):
    id: int
    codigo_op: str
    modelo_id: int
    modelo_nome: str | None = None
    modelo_codigo: str | None = None
    quantidade_meta: int
    status_op: str
    ctb_aprovado: bool
    data_planejada: date | None = None
    data_abastecimento: datetime | None = None
    confirmado_alimentador_por_id: int | None = None
    data_fai: datetime | None = None
    fai_aprovado_por_id: int | None = None
    turno_id: int | None = None
    criado_por_id: int | None = None
    unidades: list[UnidadeSerialSaida] = []
    criada_em: datetime
    atualizada_em: datetime

    @classmethod
    def de(cls, op: OrdemProducao) -> "OrdemProducaoSaida":
        dt_criada = getattr(op, "criada_em", getattr(op, "criado_em", None))
        dt_atualizada = getattr(op, "atualizada_em", getattr(op, "atualizado_em", None))
        return cls(
            id=op.id,
            codigo_op=op.codigo_op,
            modelo_id=op.modelo_id,
            modelo_nome=op.modelo.nome if op.modelo else None,
            modelo_codigo=op.modelo.codigo if op.modelo else None,
            quantidade_meta=op.quantidade_meta,
            status_op=op.status_op,
            ctb_aprovado=op.ctb_aprovado,
            data_planejada=op.data_planejada,
            data_abastecimento=tempo.utc(op.data_abastecimento) if op.data_abastecimento else None,
            confirmado_alimentador_por_id=op.confirmado_alimentador_por_id,
            data_fai=tempo.utc(op.data_fai) if op.data_fai else None,
            fai_aprovado_por_id=op.fai_aprovado_por_id,
            turno_id=op.turno_id,
            criado_por_id=op.criado_por_id,
            unidades=[UnidadeSerialSaida(id=u.id, numero_serie=u.numero_serie) for u in (op.unidades or [])],
            criada_em=tempo.utc(dt_criada) if dt_criada else tempo.agora(),
            atualizada_em=tempo.utc(dt_atualizada) if dt_atualizada else tempo.agora(),
        )


class PedidoReposicaoSaida(BaseModel):
    """Pedido de reposição de estoque com os seus itens (um por componente)."""

    id: int
    producao_id: int | None = None
    numero_serie: str | None = None
    status: StatusSolicitacao
    solicitante_nome: str
    criado_em: datetime
    itens: list[SolicitacaoSaida]

    @classmethod
    def de(cls, p: PedidoReposicao) -> "PedidoReposicaoSaida":
        return cls(id=p.id, producao_id=p.producao_id, numero_serie=p.producao.numero_serie if p.producao else None,
                   status=status_do_pedido(p), solicitante_nome=p.criado_por.nome, criado_em=tempo.utc(p.criado_em),
                   itens=[SolicitacaoSaida.de(i) for i in p.itens])


def status_do_pedido(p: PedidoReposicao) -> StatusSolicitacao:
    """Situação do pedido a partir dos itens: todos cancelados, todos recebidos, algo recebido ou nada recebido."""
    ativos = [i for i in p.itens if i.status != StatusSolicitacao.CANCELADA.value]
    if not ativos:
        return StatusSolicitacao.CANCELADA
    if all(i.status == StatusSolicitacao.ATENDIDA.value for i in ativos):
        return StatusSolicitacao.ATENDIDA
    if any(i.quantidade_baixada for i in ativos):
        return StatusSolicitacao.PARCIAL
    return StatusSolicitacao.PENDENTE


class SolicitarListaSaida(BaseModel):
    pedido_id: int | None = Field(description="Pedido de reposição criado; None se todo o estoque estava suficiente")
    itens: int
    com_estoque: int = Field(description="Componentes da lista com estoque suficiente (não entraram no pedido)")


class ConsumoSaida(BaseModel):
    """O que um notebook consumiu do estoque ao terminar a produção (Expedição ou Scrap)."""

    id: int
    producao_id: int
    numero_serie: str
    componente_id: int
    sku: str
    componente_nome: str
    quantidade: int
    lote_insumo: str | None = None
    origem_fiscal: str | None = None
    usuario_nome: str
    registrado_em: datetime

    @classmethod
    def de(cls, c: Consumo) -> "ConsumoSaida":
        return cls(id=c.id, producao_id=c.producao_id, numero_serie=c.producao.numero_serie,
                   componente_id=c.componente_id, sku=c.componente.sku, componente_nome=c.componente.nome,
                   quantidade=c.quantidade, lote_insumo=c.lote_insumo, origem_fiscal=c.origem_fiscal,
                   usuario_nome=c.usuario.nome, registrado_em=tempo.utc(c.registrado_em))


class ProducaoDetalhe(ProducaoSaida):
    passagens: list[PassagemSaida]
    nao_conformidades: list[NaoConformidadeSaida]
    solicitacoes: list[SolicitacaoSaida]
    consumos: list[ConsumoSaida] = []
    materiais_pendentes: int
    mesmo_modelo: list[ProducaoSaida]
    proxima_etapa_id: int | None


class PermissoesRas(BaseModel):
    producao: bool
    excluir_producao: bool
    solicitar: bool
    baixar: bool
    componentes: bool
    modelos_etapas: bool


class OpcoesSaida(BaseModel):
    etapas: list[EtapaSaida]
    turnos: list[dict] = []
    responsaveis: list[dict]
    status_solicitacao: list[StatusSolicitacao]
    limite_estoque_critico: int
    permissoes: PermissoesRas
