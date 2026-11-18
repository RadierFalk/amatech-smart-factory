"""Valores fixos do módulo de Qualidade (portados de qualidade/ocorrencia.py e integracao.py)."""
from enum import StrEnum

from app.modulos.manutencao.constantes import Prioridade


class Classificacao(StrEnum):
    CRITICO = "CRITICO"
    MAIOR = "MAIOR"
    MENOR = "MENOR"


class SituacaoProduto(StrEnum):
    APROVADO = "APROVADO"
    REPROVADO = "REPROVADO"
    EM_REPROCESSO = "EM_REPROCESSO"


class StatusOcorrencia(StrEnum):
    ABERTA = "ABERTA"
    EM_ANALISE = "EM_ANALISE"
    RESOLVIDA = "RESOLVIDA"


class DisposicaoOcorrencia(StrEnum):
    AGUARDANDO_TRIAGEM = "AGUARDANDO_TRIAGEM"
    EM_REPARO = "EM_REPARO"
    AGUARDANDO_COMPONENTE = "AGUARDANDO_COMPONENTE"
    RETRABALHADO_RETESTE = "RETRABALHADO_RETESTE"
    AGUARDANDO_MRB = "AGUARDANDO_MRB"
    SCRAP_APROVADO = "SCRAP_APROVADO"
    LIBERADO_CONCESSAO = "LIBERADO_CONCESSAO"
    APROVADO_RETESTE = "APROVADO_RETESTE"


class CausaDefeitoReparo(StrEnum):
    PROCESSO_MONTAGEM = "PROCESSO_MONTAGEM"
    COMPONENTE_DEFEITUOSO = "COMPONENTE_DEFEITUOSO"
    FALHA_MAQUINA = "FALHA_MAQUINA"
    DANO_IRRECUPERAVEL = "DANO_IRRECUPERAVEL"


class ParecerReparo(StrEnum):
    ENVIAR_RETESTE = "ENVIAR_RETESTE"
    SOLICITAR_SCRAP = "SOLICITAR_SCRAP"


class ResultadoReteste(StrEnum):
    APROVADO = "APROVADO"
    REPROVADO = "REPROVADO"


class DecisaoMRBEnum(StrEnum):
    APROVAR_SCRAP = "APROVAR_SCRAP"
    RETORNAR_REPARO = "RETORNAR_REPARO"
    APROVAR_CONCESSAO = "APROVAR_CONCESSAO"


class CausaRaiz6M(StrEnum):
    METODO = "METODO"
    MAQUINA = "MAQUINA"
    MATERIAL = "MATERIAL"
    MAO_DE_OBRA = "MAO_DE_OBRA"
    MEDIDA = "MEDIDA"
    MEIO_AMBIENTE = "MEIO_AMBIENTE"


class StatusPlanoAcao(StrEnum):
    ABERTO = "ABERTO"
    EM_ANDAMENTO = "EM_ANDAMENTO"
    AGUARDANDO_VERIFICACAO = "AGUARDANDO_VERIFICACAO"
    CONCLUIDO_EFICAZ = "CONCLUIDO_EFICAZ"
    INEFICAZ_REABERTO = "INEFICAZ_REABERTO"


class StatusAcao5W2H(StrEnum):
    PENDENTE = "PENDENTE"
    EM_EXECUCAO = "EM_EXECUCAO"
    CONCLUIDA = "CONCLUIDA"


ROTULOS_CLASSIFICACAO = {Classificacao.CRITICO: "Crítico", Classificacao.MAIOR: "Maior", Classificacao.MENOR: "Menor"}
ROTULOS_SITUACAO = {
    SituacaoProduto.APROVADO: "Aprovado",
    SituacaoProduto.REPROVADO: "Reprovado",
    SituacaoProduto.EM_REPROCESSO: "Em reprocesso",
}
ROTULOS_STATUS = {
    StatusOcorrencia.ABERTA: "Aberta",
    StatusOcorrencia.EM_ANALISE: "Em análise",
    StatusOcorrencia.RESOLVIDA: "Resolvida",
}

# Valores gravados pelo sistema antigo (SQLite) -> valores novos. Usado pelo script de migração.
LEGADO_CLASSIFICACAO = {"Critico": Classificacao.CRITICO, "Maior": Classificacao.MAIOR, "Menor": Classificacao.MENOR}
LEGADO_SITUACAO = {
    "Aprovado": SituacaoProduto.APROVADO,
    "Reprovado": SituacaoProduto.REPROVADO,
    "Em_reprocesso": SituacaoProduto.EM_REPROCESSO,
}
LEGADO_STATUS = {
    "Aberta": StatusOcorrencia.ABERTA,
    "Em_analise": StatusOcorrencia.EM_ANALISE,
    "Resolvida": StatusOcorrencia.RESOLVIDA,
}

# Defeito causado pela máquina vira chamado na Manutenção com prioridade pela gravidade.
PRIORIDADE_CHAMADO = {
    Classificacao.CRITICO: Prioridade.CRITICA,
    Classificacao.MAIOR: Prioridade.ALTA,
    Classificacao.MENOR: Prioridade.MEDIA,
}
ORIGEM_CHAMADO = "qualidade"


def id_externo(ocorrencia_id: int) -> str:
    """Identificador da ocorrência no chamado da Manutenção (o mesmo do sistema antigo)."""
    return f"QLD-{ocorrencia_id}"
