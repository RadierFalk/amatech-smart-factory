"""Valores fixos do módulo de Rastreabilidade (portados de rastreabilidade/app/config.py e seed.py)."""
from enum import StrEnum

PREFIXO_SERIE = "AMT"          # número de série: AMT-000245
ESTOQUE_CRITICO = 50           # estoque menor ou igual a isso aparece como crítico
ORDEM_LATERAL = 900            # etapas com ordem >= 900 (Parado, Reprovado) ficam fora do fluxo principal
LIMITE_MAX_RETRABALHOS = 2

# Etapas com significado nas regras (o nome é o que está cadastrado em ras.etapas).
ETAPA_TRIAGEM = "Reprovado (Triagem)"
ETAPA_REPARO = "Em Diagnóstico e Reparo"
ETAPA_RETESTE = "Aguardando Reteste"
ETAPA_MRB = "Quarentena MRB"
ETAPA_SCRAP = "Scrap"
ETAPA_REPROVADO = "Reprovado (Triagem)"
ETAPA_APROVADO = "Inspeção de Qualidade (OQC)"
ETAPA_MONTAGEM = "Montagem Final"
ETAPA_FINAL = "Expedição"

ETAPAS_PADRAO = [  # nome, ordem
    # Fluxo Principal PPB / SUFRAMA (ordem 1 a 100)
    ("Em Fila (Kitting)", 1),
    ("SMT", 10),
    ("Inserção Manual (PTH)", 20),
    ("Teste Elétrico (ICT)", 30),
    ("Montagem Final", 40),
    ("Instalação de Software", 50),
    ("Teste Funcional (FCT)", 60),
    ("Burn-in", 70),
    ("Inspeção de Qualidade (OQC)", 80),
    ("Embalagem", 90),
    ("Expedição", 100),
    # Raias Laterais e de Reparo (ordem >= 900)
    ("Parado", 900),
    ("Reprovado (Triagem)", 910),
    ("Em Diagnóstico e Reparo", 920),
    ("Aguardando Reteste", 930),
    ("Quarentena MRB", 940),
    ("Scrap", 990),
]


class StatusSolicitacao(StrEnum):
    PENDENTE = "PENDENTE"
    PARCIAL = "PARCIAL"
    ATENDIDA = "ATENDIDA"
    CANCELADA = "CANCELADA"


SOLICITACAO_ABERTA = (StatusSolicitacao.PENDENTE, StatusSolicitacao.PARCIAL)


class StatusOP(StrEnum):
    """Ciclo de vida de uma Ordem de Produção (OP / Work Order)."""

    PLANEJADA = "PLANEJADA"
    AGUARDANDO_KITTING = "AGUARDANDO_KITTING"
    AGUARDANDO_ABASTECIMENTO = "AGUARDANDO_ABASTECIMENTO"
    LIBERADA_SETUP = "LIBERADA_SETUP"
    EM_PRODUCAO = "EM_PRODUCAO"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"


# Alias para compatibilidade
StatusOrdemProducao = StatusOP


class OrigemFiscal(StrEnum):
    """Origem fiscal dos insumos para auditoria SUFRAMA e LTAI."""

    PPB_ZFM = "PPB_ZFM"
    NACIONAL = "NACIONAL"
    IMPORTADO = "IMPORTADO"


class MotivoSolicitacao(StrEnum):
    """Motivo do pedido de material ao almoxarifado."""

    KITTING_OP = "KITTING_OP"
    REPOSICAO_PERDA_LINHA = "REPOSICAO_PERDA_LINHA"
    REPOSICAO_REPARO = "REPOSICAO_REPARO"
    UNITARIA = "UNITARIA"
    # Pedido de compra/abastecimento: receber SOMA ao estoque (os outros motivos entregam à linha e tiram do estoque)
    REPOSICAO_ESTOQUE = "REPOSICAO_ESTOQUE"


class Origem(StrEnum):
    """Quem provocou a passagem de etapa."""

    MANUAL = "MANUAL"
    MAQUINA = "MAQUINA/IOT"
    QUALIDADE = "QUALIDADE"
