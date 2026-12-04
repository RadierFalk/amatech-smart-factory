"""Importa os modelos de todos os módulos para registrá-los no Base.metadata.

Usado pelo Alembic e pelos testes. Ao criar os modelos de um módulo novo, importe-os aqui.
"""
from app.modulos.alertas.modelos import Alerta, AlertaLido
from app.modulos.auditoria import registro as _registro_auditoria  # noqa: F401 - liga a auditoria nos flushes
from app.modulos.auditoria.modelos import RegistroAuditoria
from app.modulos.dashboard.modelos import Limite, Meta, Perda, TipoPerda, Turno
from app.modulos.manutencao.modelos import (
    Chamado,
    ChamadoChecklist,
    ChamadoPeca,
    ChecklistTPM,
    Equipamento,
    HistoricoStatus,
    Peca,
    PlanoItem,
    PlanoPreventiva,
)
from app.modulos.qualidade.modelos import Acao5W2H, DecisaoMRB, Estacao, LaudoReparo, Ocorrencia, PlanoAcao, Produto, TipoDefeito
from app.modulos.rastreabilidade.modelos import (
    Baixa, Componente, Consumo, Etapa, Modelo, ModeloComponente, NaoConformidade, OrdemProducao, Passagem,
    PedidoReposicao, Producao, Solicitacao,
)
from app.modulos.usuarios.modelos import Usuario

__all__ = [
    "Chamado", "ChamadoChecklist", "ChamadoPeca", "ChecklistTPM", "Equipamento", "Estacao",
    "HistoricoStatus", "Ocorrencia", "Peca", "PlanoItem", "PlanoPreventiva", "Produto",
    "TipoDefeito", "Usuario", "LaudoReparo", "DecisaoMRB", "PlanoAcao", "Acao5W2H",
    "Baixa", "Componente", "Etapa", "Modelo", "ModeloComponente", "NaoConformidade", "OrdemProducao", "Passagem", "Producao",
    "Solicitacao", "PedidoReposicao", "Consumo",
    "Limite", "Meta", "Perda", "TipoPerda", "Turno",
    "RegistroAuditoria", "Alerta", "AlertaLido",
]
