"""Contratos de entrada e saída da API de Qualidade (/api/qld)."""
from datetime import datetime
from decimal import Decimal
import json

from pydantic import BaseModel, Field

from app.core import tempo
from app.modulos.manutencao.constantes import StatusChamado, StatusEquipamento
from app.modulos.manutencao.modelos import Chamado, Equipamento
from app.modulos.qualidade.constantes import (
    CausaDefeitoReparo,
    CausaRaiz6M,
    Classificacao,
    DecisaoMRBEnum,
    DisposicaoOcorrencia,
    ParecerReparo,
    ResultadoReteste,
    SituacaoProduto,
    StatusAcao5W2H,
    StatusOcorrencia,
    StatusPlanoAcao,
)
from app.modulos.qualidade.modelos import Acao5W2H, DecisaoMRB, Estacao, LaudoReparo, Ocorrencia, PlanoAcao, Produto, TipoDefeito
from app.modulos.qualidade.servico import Aviso, DadosOcorrencia
from app.modulos.rastreabilidade.modelos import Producao

# ---------------------------------------------------------------- entrada


class OcorrenciaEntrada(BaseModel):
    ocorrida_em: datetime = Field(description="Sem fuso, vale a hora da fábrica (Manaus)")
    classificacao: Classificacao
    situacao_produto: SituacaoProduto
    status: StatusOcorrencia = StatusOcorrencia.ABERTA
    observacao: str = Field(min_length=1, max_length=2000)
    acao_realizada: str = Field("", max_length=2000)
    producao_id: int | None = Field(None, description="Notebook: produção da Rastreabilidade (GET /api/qld/notebooks)")
    produto_id: int | None = Field(None, description="Só para notebooks do histórico, sem produção na Rastreabilidade")
    estacao_id: int
    estacao_retorno_id: int | None = None
    tipo_defeito_id: int
    equipamento_id: int

    def dados(self) -> DadosOcorrencia:
        return DadosOcorrencia(**self.model_dump(include=set(DadosOcorrencia.__dataclass_fields__)))


class OcorrenciaStatusEntrada(BaseModel):
    status: StatusOcorrencia


class OcorrenciaRegistrar(OcorrenciaEntrada):
    abrir_chamado: bool = Field(False, description="Defeito causado pela máquina: abre chamado na Manutenção")


class ItemCriar(BaseModel):
    """Estação ou tipo de defeito."""

    nome: str = Field(min_length=1, max_length=60)
    descricao: str | None = Field(None, max_length=200)


class ItemAlterar(BaseModel):
    nome: str | None = Field(None, min_length=1, max_length=60)
    descricao: str | None = Field(None, max_length=200)
    ativo: bool | None = None


# ---------------------------------------------------------------- saída


class ProdutoSaida(BaseModel):
    id: int
    numero_serie: str
    modelo: str
    ativo: bool
    producao_id: int | None = Field(description="Produção da Rastreabilidade; vazio = notebook do histórico")

    @classmethod
    def de(cls, p: Produto) -> "ProdutoSaida":
        return cls(id=p.id, numero_serie=p.numero_serie, modelo=p.modelo, ativo=p.ativo, producao_id=p.producao_id)


class NotebookSaida(BaseModel):
    """Produção da Rastreabilidade que pode receber ocorrência."""

    id: int = Field(description="producao_id")
    numero_serie: str
    modelo: str
    etapa: str

    @classmethod
    def de(cls, p: Producao) -> "NotebookSaida":
        return cls(id=p.id, numero_serie=p.numero_serie, modelo=p.modelo.nome, etapa=p.etapa.nome)


class ItemSaida(BaseModel):
    id: int
    nome: str
    descricao: str | None
    ativo: bool

    @classmethod
    def de(cls, i: Estacao | TipoDefeito) -> "ItemSaida":
        return cls(id=i.id, nome=i.nome, descricao=i.descricao, ativo=i.ativo)


class MaquinaSaida(BaseModel):
    id: int
    codigo_tag: str
    nome: str
    setor: str
    status_operacional: StatusEquipamento

    @classmethod
    def de(cls, e: Equipamento) -> "MaquinaSaida":
        return cls(id=e.id, codigo_tag=e.codigo_tag, nome=e.nome, setor=e.setor, status_operacional=e.status_operacional)


class OcorrenciaSaida(BaseModel):
    id: int
    ocorrida_em: datetime
    classificacao: Classificacao
    situacao_produto: SituacaoProduto
    status: StatusOcorrencia
    disposicao: DisposicaoOcorrencia
    observacao: str
    acao_realizada: str
    produto_id: int
    producao_id: int | None = Field(description="Produção da Rastreabilidade; vazio = notebook do histórico")
    numero_serie: str
    modelo: str
    estacao_id: int
    estacao_nome: str
    estacao_retorno_id: int | None = None
    tipo_defeito_id: int
    tipo_defeito_nome: str
    equipamento_id: int
    equipamento_tag: str
    equipamento_nome: str
    responsavel_id: int
    responsavel_nome: str
    chamado_id: int | None = Field(description="Chamado aberto na Manutenção para esta ocorrência")
    chamado_status: StatusChamado | None

    @classmethod
    def de(cls, o: Ocorrencia, chamado: Chamado | None = None) -> "OcorrenciaSaida":
        return cls(
            id=o.id,
            ocorrida_em=tempo.utc(o.ocorrida_em),
            classificacao=o.classificacao,
            situacao_produto=o.situacao_produto,
            status=o.status,
            disposicao=o.disposicao,
            observacao=o.observacao,
            acao_realizada=o.acao_realizada,
            produto_id=o.produto_id,
            producao_id=o.produto.producao_id,
            numero_serie=o.produto.numero_serie,
            modelo=o.produto.modelo,
            estacao_id=o.estacao_id,
            estacao_nome=o.estacao.nome,
            estacao_retorno_id=o.estacao_retorno_id,
            tipo_defeito_id=o.tipo_defeito_id,
            tipo_defeito_nome=o.tipo_defeito.nome,
            equipamento_id=o.equipamento_id,
            equipamento_tag=o.equipamento.codigo_tag,
            equipamento_nome=o.equipamento.nome,
            responsavel_id=o.responsavel_id,
            responsavel_nome=o.responsavel.nome,
            chamado_id=chamado.id if chamado else None,
            chamado_status=chamado.status_chamado if chamado else None,
        )


class AvisoSaida(BaseModel):
    tipo: str
    mensagem: str

    @classmethod
    def de(cls, a: Aviso) -> "AvisoSaida":
        return cls(tipo=a.tipo, mensagem=a.mensagem)


class RegistroSaida(BaseModel):
    ocorrencia: OcorrenciaSaida
    avisos: list[AvisoSaida]


class PermissoesQld(BaseModel):
    registrar: bool
    editar: bool
    ocultar: bool
    abrir_chamado: bool
    cadastros: bool


class OpcoesSaida(BaseModel):
    classificacoes: dict[str, str]
    situacoes: dict[str, str]
    status: dict[str, str]
    permissoes: PermissoesQld


# ---------------------------------------------------------------- Fase 3: Reparo, Reteste, MRB e 8D/5W2H


class SolicitarComponenteReparoEntrada(BaseModel):
    componente_id: int
    quantidade: int = Field(1, gt=0)
    justificativa: str = Field(min_length=3, max_length=1000)


class ConcluirReparoEntrada(BaseModel):
    diagnostico_defeito: str = Field(min_length=3, max_length=2000)
    causa_defeito: CausaDefeitoReparo
    acao_reparo: str = Field(min_length=3, max_length=2000)
    parecer_reparo: ParecerReparo
    componente_substituido_id: int | None = None
    quantidade_componente: int = Field(1, gt=0)
    lote_insumo: str | None = Field(None, max_length=50)


class RetesteEntrada(BaseModel):
    resultado: ResultadoReteste
    observacao: str = Field("", max_length=1000)
    estacao_retorno_id: int | None = None


class LaudoReparoSaida(BaseModel):
    id: int
    ocorrencia_id: int
    producao_id: int
    numero_serie: str
    modelo: str
    etapa_atual: str
    qtd_retrabalhos: int
    disposicao: DisposicaoOcorrencia
    tecnico_reparo_id: int
    tecnico_reparo_nome: str
    diagnostico_defeito: str
    causa_defeito: str | None
    acao_reparo: str
    componente_substituido_id: int | None
    componente_sku: str | None
    componente_nome: str | None
    quantidade_componente: int
    solicitacao_id: int | None
    solicitacao_status: str | None
    lote_insumo: str | None
    parecer_reparo: str | None
    iniciado_em: datetime
    concluido_em: datetime | None
    retestado_por_id: int | None
    retestado_por_nome: str | None
    resultado_reteste: str | None
    observacao_reteste: str | None
    retestado_em: datetime | None

    @classmethod
    def de(cls, l: LaudoReparo) -> "LaudoReparoSaida":
        return cls(
            id=l.id,
            ocorrencia_id=l.ocorrencia_id,
            producao_id=l.producao_id,
            numero_serie=l.producao.numero_serie,
            modelo=l.producao.modelo.nome,
            etapa_atual=l.producao.etapa.nome,
            qtd_retrabalhos=l.producao.qtd_retrabalhos,
            disposicao=l.ocorrencia.disposicao,
            tecnico_reparo_id=l.tecnico_reparo_id,
            tecnico_reparo_nome=l.tecnico_reparo.nome,
            diagnostico_defeito=l.diagnostico_defeito,
            causa_defeito=l.causa_defeito,
            acao_reparo=l.acao_reparo,
            componente_substituido_id=l.componente_substituido_id,
            componente_sku=l.componente_substituido.sku if l.componente_substituido else None,
            componente_nome=l.componente_substituido.nome if l.componente_substituido else None,
            quantidade_componente=l.quantidade_componente,
            solicitacao_id=l.solicitacao_id,
            solicitacao_status=l.solicitacao.status if l.solicitacao else None,
            lote_insumo=l.lote_insumo,
            parecer_reparo=l.parecer_reparo,
            iniciado_em=tempo.utc(l.iniciado_em),
            concluido_em=tempo.utc(l.concluido_em) if l.concluido_em else None,
            retestado_por_id=l.retestado_por_id,
            retestado_por_nome=l.retestado_por.nome if l.retestado_por else None,
            resultado_reteste=l.resultado_reteste,
            observacao_reteste=l.observacao_reteste,
            retestado_em=tempo.utc(l.retestado_em) if l.retestado_em else None,
        )


class PainelReparoSaida(BaseModel):
    fila: list[OcorrenciaSaida]
    laudos: list[LaudoReparoSaida]


class SolicitacaoReparoSaida(BaseModel):
    laudo: LaudoReparoSaida
    solicitacao_id: int
    solicitacao_status: str


class ComponenteAproveitadoEntrada(BaseModel):
    componente_id: int
    quantidade: int = Field(1, gt=0)


class DecidirMRBEntrada(BaseModel):
    decisao: DecisaoMRBEnum
    justificativa_tecnica: str = Field(min_length=5, max_length=2000)
    componentes_aproveitados: list[ComponenteAproveitadoEntrada] = Field(default_factory=list)


class DecisaoMRBSaida(BaseModel):
    id: int
    ocorrencia_id: int
    producao_id: int
    numero_serie: str
    engenheiro_id: int
    engenheiro_nome: str
    decisao: DecisaoMRBEnum
    justificativa_tecnica: str
    componentes_aproveitados: list[dict]
    decidido_em: datetime

    @classmethod
    def de(cls, m: DecisaoMRB) -> "DecisaoMRBSaida":
        return cls(
            id=m.id,
            ocorrencia_id=m.ocorrencia_id,
            producao_id=m.producao_id,
            numero_serie=m.producao.numero_serie,
            engenheiro_id=m.engenheiro_id,
            engenheiro_nome=m.engenheiro.nome,
            decisao=m.decisao,
            justificativa_tecnica=m.justificativa_tecnica,
            componentes_aproveitados=json.loads(m.componentes_aproveitados_json or "[]"),
            decidido_em=tempo.utc(m.decidido_em),
        )


class PainelMRBSaida(BaseModel):
    pendentes: list[OcorrenciaSaida]
    decisoes: list[DecisaoMRBSaida]


class PlanoAcaoCriarEntrada(BaseModel):
    ocorrencia_id: int
    acao_contencao_d3: str = Field(min_length=3, max_length=2000)
    causa_raiz_6m: CausaRaiz6M
    cinco_porques: str = Field(min_length=3, max_length=3000)


class Acao5W2HCriarEntrada(BaseModel):
    o_que: str = Field(min_length=2, max_length=300)
    por_que: str = Field(min_length=2, max_length=300)
    onde: str = Field(min_length=2, max_length=160)
    quando: datetime | None = None
    quem_id: int
    como: str = Field(min_length=2, max_length=2000)
    quanto_custa: Decimal = Field(Decimal("0"), ge=0)


class Acao5W2HStatusEntrada(BaseModel):
    status: StatusAcao5W2H


class VerificarEficaciaEntrada(BaseModel):
    eficaz: bool
    parecer_eficacia: str = Field(min_length=3, max_length=2000)


class Acao5W2HSaida(BaseModel):
    id: int
    plano_id: int
    o_que: str
    por_que: str
    onde: str
    quando: datetime | None
    quem_id: int
    quem_nome: str
    como: str
    quanto_custa: float
    status: StatusAcao5W2H
    concluida_em: datetime | None

    @classmethod
    def de(cls, a: Acao5W2H) -> "Acao5W2HSaida":
        return cls(
            id=a.id,
            plano_id=a.plano_id,
            o_que=a.o_que,
            por_que=a.por_que,
            onde=a.onde,
            quando=tempo.utc(a.quando) if a.quando else None,
            quem_id=a.quem_id,
            quem_nome=a.quem.nome,
            como=a.como,
            quanto_custa=float(a.quanto_custa),
            status=a.status,
            concluida_em=tempo.utc(a.concluida_em) if a.concluida_em else None,
        )


class PlanoAcaoSaida(BaseModel):
    id: int
    ocorrencia_id: int
    numero_serie: str
    defeito_nome: str
    engenheiro_id: int
    engenheiro_nome: str
    acao_contencao_d3: str
    causa_raiz_6m: CausaRaiz6M
    cinco_porques: str
    status: StatusPlanoAcao
    eficacia_verificada_por_id: int | None
    eficacia_verificada_por_nome: str | None
    parecer_eficacia: str | None
    verificado_em: datetime | None
    criado_em: datetime
    acoes: list[Acao5W2HSaida]

    @classmethod
    def de(cls, p: PlanoAcao) -> "PlanoAcaoSaida":
        return cls(
            id=p.id,
            ocorrencia_id=p.ocorrencia_id,
            numero_serie=p.ocorrencia.produto.numero_serie,
            defeito_nome=p.ocorrencia.tipo_defeito.nome,
            engenheiro_id=p.engenheiro_id,
            engenheiro_nome=p.engenheiro.nome,
            acao_contencao_d3=p.acao_contencao_d3,
            causa_raiz_6m=p.causa_raiz_6m,
            cinco_porques=p.cinco_porques,
            status=p.status,
            eficacia_verificada_por_id=p.eficacia_verificada_por_id,
            eficacia_verificada_por_nome=p.eficacia_verificada_por.nome if p.eficacia_verificada_por else None,
            parecer_eficacia=p.parecer_eficacia,
            verificado_em=tempo.utc(p.verificado_em) if p.verificado_em else None,
            criado_em=tempo.utc(p.criado_em),
            acoes=[Acao5W2HSaida.de(a) for a in p.acoes],
        )
