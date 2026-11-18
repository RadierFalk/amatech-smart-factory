"""Serviço da demonstração guiada 'Um Dia na Fábrica' (12 atos integrando todas as personas)."""
from dataclasses import asdict, dataclass
from datetime import time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import tempo
from app.core.erros import ErroNegocio
from app.core.rbac import Perfil, modulos_do_perfil
from app.core.seguranca import criar_token, gerar_hash
from app.modulos.auditoria import registro as auditoria
from app.modulos.dashboard import calculo
from app.modulos.dashboard.constantes import LIMITES_PADRAO, TIPOS_PERDA_PADRAO, TURNOS_PADRAO, Indicador, Sentido
from app.modulos.dashboard.modelos import Limite, Meta, Perda, TipoPerda, Turno
from app.modulos.manutencao import cadastros as mnt_cadastros
from app.modulos.manutencao import servico as mnt_servico
from app.modulos.manutencao.constantes import Prioridade, StatusEquipamento, TipoManutencao
from app.modulos.manutencao.modelos import (
    Chamado,
    ChecklistTPM,
    Equipamento,
    HistoricoStatus,
    Peca,
    PlanoPreventiva,
)
from app.modulos.qualidade import reparo as qld_reparo
from app.modulos.qualidade import servico as qld_servico
from app.modulos.qualidade.constantes import (
    CausaDefeitoReparo,
    CausaRaiz6M,
    Classificacao,
    DecisaoMRBEnum,
    ParecerReparo,
    ResultadoReteste,
    SituacaoProduto,
    StatusAcao5W2H,
    StatusOcorrencia,
)
from app.modulos.qualidade.modelos import (
    Acao5W2H,
    DecisaoMRB,
    Estacao,
    LaudoReparo,
    Ocorrencia,
    PlanoAcao,
    Produto,
    TipoDefeito,
)
from app.modulos.qualidade.servico import DadosOcorrencia
from app.modulos.rastreabilidade import cadastros as ras_cadastros
from app.modulos.rastreabilidade import materiais as ras_materiais
from app.modulos.rastreabilidade import ordens as ras_ordens
from app.modulos.rastreabilidade import producao as ras_producao
from app.modulos.rastreabilidade.constantes import ETAPAS_PADRAO, Origem, OrigemFiscal, StatusOP
from app.modulos.rastreabilidade.modelos import (
    Baixa,
    Componente,
    Etapa,
    Modelo,
    ModeloComponente,
    NaoConformidade,
    OrdemProducao,
    Passagem,
    Producao,
    Solicitacao,
)
from app.modulos.usuarios.modelos import Usuario

CODIGO_OP_DEMO = "OP-DEMO-DIA"
CODIGO_MODELO_DEMO = "AMT-DEMO-N14"
TAG_EQUIP_DEMO = "TEST-02-DEMO"
CODIGO_PECA_DEMO = "PN-DEMO-SONDA"
SENHA_DEMO = "amatech1234"

DEMO_PERSONAS: list[tuple[str, str, Perfil]] = [
    ("ADM-0001", "Ana Souza", Perfil.ADMINISTRADOR),
    ("GES-0001", "Orlando Vandres", Perfil.SUPERVISOR),
    ("PCP-0001", "Paulo Castro", Perfil.PCPM),
    ("ALM-0001", "Carlos Oliveira", Perfil.ALMOXARIFE),
    ("ALI-0001", "Aline Costa", Perfil.ALIMENTADOR),
    ("LID-0001", "Lucas Dantas", Perfil.LIDER),
    ("OPE-0001", "João Silva", Perfil.OPERADOR),
    ("QUA-0001", "Maria Santos", Perfil.INSPETOR),
    ("REP-0001", "Renato Peixoto", Perfil.REPARADOR),
    ("ENG-0001", "Eduardo Nogueira", Perfil.ENGENHEIRO),
    ("TEC-2001", "João Lima Silva", Perfil.TECNICO),
]


@dataclass(frozen=True)
class AtoRoteiro:
    ato: int
    titulo: str
    persona_matricula: str
    persona_nome: str
    perfil: str
    modulo: str
    rota_frontend: str
    acao_resumo: str
    narracao: str


ROTEIRO_12_ATOS: list[AtoRoteiro] = [
    AtoRoteiro(
        ato=1,
        titulo="Engenharia, Metas & Setup PPB/SUFRAMA",
        persona_matricula="ENG-0001",
        persona_nome="Eduardo Nogueira",
        perfil=Perfil.ENGENHEIRO.value,
        modulo="RAS",
        rota_frontend="/rastreabilidade/cadastros",
        acao_resumo="Confere BOM PPB-ZFM (PCB e RAM locais) e registra meta diária + plano preventivo.",
        narracao=(
            "07:00 — O Engenheiro Eduardo confere a estrutura PPB/SUFRAMA do notebook AMT-DEMO-N14, "
            "as metas do turno e ativa o plano de manutenção preventiva periódica do testador FCT."
        ),
    ),
    AtoRoteiro(
        ato=2,
        titulo="Analista de PCPM: CTB & Emissão de OP",
        persona_matricula="PCP-0001",
        persona_nome="Paulo Castro",
        perfil=Perfil.PCPM.value,
        modulo="RAS",
        rota_frontend="/rastreabilidade/ordens",
        acao_resumo="Executa Clear-to-Build (CTB) e cria OP-DEMO-DIA com 5 unidades seriadas.",
        narracao=(
            "07:30 — Paulo (PCPM) executa a análise Clear-to-Build (CTB), confirma cobertura dos insumos "
            "PPB-ZFM e gera a Ordem de Produção OP-DEMO-DIA com 5 números de série sequenciais."
        ),
    ),
    AtoRoteiro(
        ato=3,
        titulo="Almoxarifado & Alimentação: Kitting e Line Supply",
        persona_matricula="ALM-0001",
        persona_nome="Carlos Oliveira",
        perfil=Perfil.ALMOXARIFE.value,
        modulo="RAS",
        rota_frontend="/rastreabilidade/ordens",
        acao_resumo="Carlos separa o kit com lote ZFM-PPB-2026-L01 e Aline (ALI-0001) confirma abastecimento.",
        narracao=(
            "08:00 — No Almoxarifado, Carlos executa o Kitting vinculando o lote fiscal PPB. Em seguida, "
            "Aline (Alimentadora de Linha) confirma o abastecimento físico nos feeders da linha."
        ),
    ),
    AtoRoteiro(
        ato=4,
        titulo="Liberação FAI & Checklist Autônomo TPM (ESD/5S)",
        persona_matricula="QUA-0001",
        persona_nome="Maria Santos",
        perfil=Perfil.INSPETOR.value,
        modulo="MNT",
        rota_frontend="/manutencao/preventivas",
        acao_resumo="Maria (Inspetora) aprova a 1ª peça (FAI) e João (OPE-0001) valida checklist ESD/5S.",
        narracao=(
            "08:25 — Maria (Qualidade) aprova a Inspeção de Primeira Peça (FAI), destravando a OP. "
            "João (Operador) conclui o checklist autônomo TPM (pulseira ESD, aterramento e 5S)."
        ),
    ),
    AtoRoteiro(
        ato=5,
        titulo="Fluxo PPB (Liderança/IoT) & Pedido de Material (OPE)",
        persona_matricula="LID-0001",
        persona_nome="Lucas Dantas",
        perfil=Perfil.LIDER.value,
        modulo="RAS",
        rota_frontend="/rastreabilidade",
        acao_resumo="Líder/IoT avançam as 5 unidades até o FCT (com bloqueio anti-pulo) e João (OPE-0001) solicita material para o processo.",
        narracao=(
            "09:10 — As máquinas/coletor da liderança avançam as 5 unidades por SMT, PTH, ICT, Montagem e Software "
            "até o FCT (bloqueando pulo de etapa). Quando precisa de insumo, João (Operador) solicita material "
            "para o seu processo na Rastreabilidade."
        ),
    ),
    AtoRoteiro(
        ato=6,
        titulo="Manutenção MNT: Parada FCT, Falta MRO & Reparo",
        persona_matricula="TEC-2001",
        persona_nome="João Lima Silva",
        perfil=Perfil.TECNICO.value,
        modulo="MNT",
        rota_frontend="/manutencao/fila",
        acao_resumo="Assume OS, pausa por falta de peça MRO, repõe estoque, troca sonda e conclui para Try-out.",
        narracao=(
            "10:15 — O testador FCT falha. João Lima assume a OS, detecta estoque zerado da Sonda MRO e "
            "pausa em AGUARDANDO_PECA. Após reposição pelo Gestor, aplica a peça e envia para Try-out."
        ),
    ),
    AtoRoteiro(
        ato=7,
        titulo="Try-out Duplo: Líder de Produção + Inspetor",
        persona_matricula="LID-0001",
        persona_nome="Lucas Dantas",
        perfil=Perfil.LIDER.value,
        modulo="MNT",
        rota_frontend="/manutencao/equipamentos",
        acao_resumo="Lucas (Produção) e Maria (Qualidade) liberam o try-out; máquina volta a OPERACIONAL.",
        narracao=(
            "11:00 — Try-out pós-reparo: Lucas (Líder de Produção) valida operação mecânica/elétrica e "
            "Maria (Qualidade) assina a liberação de estabilidade, retornando a máquina a OPERACIONAL."
        ),
    ),
    AtoRoteiro(
        ato=8,
        titulo="Qualidade & Bancada de Reparo: Reprovação + US-REP-05",
        persona_matricula="REP-0001",
        persona_nome="Renato Peixoto",
        perfil=Perfil.REPARADOR.value,
        modulo="QLD",
        rota_frontend="/qualidade/reparo",
        acao_resumo="4ª unidade reprova no FCT (910); Renato assume bancada (920) e solicita LCD (US-REP-05).",
        narracao=(
            "13:30 — A 4ª unidade reprova no FCT por falha de tela (raia 910). Renato (Técnico de Reparo) "
            "assume na bancada (920) e abre pedido US-REP-05 de painel LCD ao Almoxarifado."
        ),
    ),
    AtoRoteiro(
        ato=9,
        titulo="Baixa de Peça de Reparo, Perda Automática & Reteste",
        persona_matricula="QUA-0001",
        persona_nome="Maria Santos",
        perfil=Perfil.INSPETOR.value,
        modulo="QLD",
        rota_frontend="/qualidade/reparo",
        acao_resumo="Almoxarife entrega LCD, Renato conclui troca (perda automática) e Maria aprova Reteste (930).",
        narracao=(
            "14:20 — Almoxarife atende o pedido liberando a bancada. Renato conclui o laudo (gerando perda "
            "automática em dsh.perdas) e Maria aprova o Reteste (raia 930), devolvendo à linha."
        ),
    ),
    AtoRoteiro(
        ato=10,
        titulo="Comitê MRB: Reincidência & Scrap com Aproveitamento",
        persona_matricula="ENG-0001",
        persona_nome="Eduardo Nogueira",
        perfil=Perfil.ENGENHEIRO.value,
        modulo="QLD",
        rota_frontend="/qualidade/mrb",
        acao_resumo="5ª unidade entra em Quarentena MRB (940); Engenharia aprova Scrap (990) colhendo CPU e RAM.",
        narracao=(
            "15:15 — A 5ª unidade atinge limite de retrabalhos e entra em Quarentena MRB (940). Eduardo "
            "decide Scrap (990) e colhe CPU e RAM íntegras de volta para o estoque do Almoxarifado."
        ),
    ),
    AtoRoteiro(
        ato=11,
        titulo="Plano de Ação 8D / 5W2H & Verificação de Eficácia",
        persona_matricula="GES-0001",
        persona_nome="Orlando Vandres",
        perfil=Perfil.SUPERVISOR.value,
        modulo="QLD",
        rota_frontend="/qualidade/planos-acao",
        acao_resumo="Engenharia cria Plano 8D (D3/D4 6M + 5 Porquês) com 5W2H; Supervisor valida eficácia.",
        narracao=(
            "16:00 — Eduardo registra Plano 8D com 5 Porquês e ação 5W2H contra dano em manuseio. Após "
            "execução, Orlando (Supervisor) aprova a verificação de eficácia e encerra a RNC crítica."
        ),
    ),
    AtoRoteiro(
        ato=12,
        titulo="Expedição Final & Painel Executivo OEE / PPB",
        persona_matricula="GES-0001",
        persona_nome="Orlando Vandres",
        perfil=Perfil.SUPERVISOR.value,
        modulo="DSH",
        rota_frontend="/dashboard",
        acao_resumo="4 unidades são expedidas, OP-DEMO-DIA é concluída e Dashboard exibe OEE, FPY e PPB.",
        narracao=(
            "17:00 — As 4 unidades conformes concluem Burn-in, OQC, Embalagem e chegam à Expedição. A OP "
            "é encerrada e o Dashboard exibe OEE, FPY vs. Scrap/Retrabalho, Hora-a-Hora e rastreabilidade PPB."
        ),
    ),
]


def _usuario(sessao: Session, matricula: str) -> Usuario:
    mat = matricula.strip().upper()
    if mat == "TEC-0001":
        u = sessao.scalar(select(Usuario).where(Usuario.matricula == "TEC-0001"))
        if u is None:
            mat = "TEC-2001"
    u = sessao.scalar(select(Usuario).where(Usuario.matricula == mat))
    if u is None:
        raise ErroNegocio(f"Usuário demo '{matricula}' não encontrado. Execute /resetar primeiro.", status=404)
    return u


def _ensure_turno_atual(sessao: Session) -> Turno:
    for nome, ini, fim in TURNOS_PADRAO:
        if sessao.scalar(select(Turno).where(Turno.nome == nome)) is None:
            sessao.add(Turno(nome=nome, hora_inicio=ini, hora_fim=fim))
    sessao.flush()

    local = tempo.agora().astimezone(tempo.FUSO_FABRICA).time().replace(tzinfo=None)
    turnos = list(sessao.scalars(select(Turno).order_by(Turno.hora_inicio)))
    atual = next((t for t in turnos if t.hora_inicio <= local < t.hora_fim), None)
    if atual is None:
        if local < time(6, 0):
            nome_extra, ini, fim = "Turno Madrugada", time(0, 0), time(6, 0)
        else:
            nome_extra, ini, fim = "Turno Noturno", time(22, 0), time(23, 59, 59)
        atual = sessao.scalar(select(Turno).where(Turno.nome == nome_extra))
        if atual is None:
            atual = Turno(nome=nome_extra, hora_inicio=ini, hora_fim=fim)
            sessao.add(atual)
            sessao.flush()
    return atual


def _ensure_etapas_e_cadastros(sessao: Session) -> dict[str, Any]:
    for nome, ordem in ETAPAS_PADRAO:
        if ras_cadastros.etapa_por_nome(sessao, nome) is None:
            sessao.add(Etapa(nome=nome, ordem=ordem))

    for ind, verde, amarelo, sentido in LIMITES_PADRAO:
        if sessao.get(Limite, ind.value) is None:
            sessao.add(Limite(indicador=ind.value, limite_verde=verde, limite_amarelo=amarelo, sentido=sentido.value))

    for nome_perda in [*TIPOS_PERDA_PADRAO, "Componente Defeituoso (Reparo)", "Scrap / Refugo MRB"]:
        if sessao.scalar(select(TipoPerda).where(func.lower(TipoPerda.nome) == nome_perda.lower())) is None:
            sessao.add(TipoPerda(nome=nome_perda, ativo=True))

    estacoes_base = [
        ("SMT", "Montagem de componentes eletrônicos"),
        ("Teste Elétrico (ICT)", "Teste elétrico dos componentes na placa"),
        ("Teste Funcional", "Testes funcionais FCT do produto"),
        ("Inspeção de Qualidade", "Inspeção final OQC"),
    ]
    for nome_est, desc_est in estacoes_base:
        est = sessao.scalar(select(Estacao).where(Estacao.nome == nome_est))
        if est is None:
            sessao.add(Estacao(nome=nome_est, descricao=desc_est, ativo=True))
        elif not est.ativo:
            est.ativo = True

    for nome_def in ("Tela", "Placa Mãe", "Teclado", "Bateria"):
        td = sessao.scalar(select(TipoDefeito).where(TipoDefeito.nome == nome_def))
        if td is None:
            sessao.add(TipoDefeito(nome=nome_def, descricao=f"Falha em {nome_def}", ativo=True))
        elif not td.ativo:
            td.ativo = True

    equip = sessao.scalar(select(Equipamento).where(Equipamento.codigo_tag == TAG_EQUIP_DEMO))
    if equip is None:
        equip = Equipamento(
            codigo_tag=TAG_EQUIP_DEMO,
            nome="Testador Funcional FCT 02 (Demo)",
            setor="Testes Funcionais",
            posto_trabalho="Posto 02",
            status_operacional=StatusEquipamento.OPERACIONAL.value,
            ativo=True,
        )
        sessao.add(equip)
    else:
        equip.status_operacional = StatusEquipamento.OPERACIONAL.value
        equip.ativo = True

    peca = sessao.scalar(select(Peca).where(Peca.codigo_peca == CODIGO_PECA_DEMO))
    if peca is None:
        peca = Peca(
            codigo_peca=CODIGO_PECA_DEMO,
            nome="Sonda FCT de Precisão 24V (Demo)",
            unidade_medida="UN",
            estoque_atual=Decimal("0.00"),
            estoque_minimo=Decimal("2.00"),
            ativo=True,
        )
        sessao.add(peca)
    else:
        peca.estoque_atual = Decimal("0.00")
        peca.estoque_minimo = Decimal("2.00")
        peca.ativo = True

    specs_comp = [
        ("DEMO-PCB-N14", "Placa Mãe AMT N14 SMT (Demo)", OrigemFiscal.PPB_ZFM.value, True),
        ("DEMO-CPU-I7", "Processador Core i7 BGA (Demo)", OrigemFiscal.IMPORTADO.value, False),
        ("DEMO-RAM-16G", "Memória DDR5 16GB ZFM (Demo)", OrigemFiscal.PPB_ZFM.value, True),
        ("DEMO-LCD-14FHD", "Display LCD 14 FHD IPS (Demo)", OrigemFiscal.NACIONAL.value, False),
    ]
    comps: dict[str, Componente] = {}
    for sku, nome, orig, ppb in specs_comp:
        c = sessao.scalar(select(Componente).where(Componente.sku == sku))
        if c is None:
            c = Componente(sku=sku, nome=nome, estoque=200, ativo=True, origem_fiscal=orig, subconjunto_ppb=ppb)
            sessao.add(c)
        else:
            c.estoque = 200
            c.ativo = True
            c.origem_fiscal = orig
            c.subconjunto_ppb = ppb
        comps[sku] = c
    sessao.flush()

    modelo = sessao.scalar(select(Modelo).where(Modelo.codigo == CODIGO_MODELO_DEMO))
    if modelo is None:
        modelo = Modelo(codigo=CODIGO_MODELO_DEMO, nome="AMATECH Notebook N14 (Demo)", meta=5, ativo=True)
        sessao.add(modelo)
        sessao.flush()
    else:
        modelo.ativo = True
        modelo.meta = 5
    sessao.execute(delete(ModeloComponente).where(ModeloComponente.modelo_id == modelo.id))
    for comp in comps.values():
        sessao.add(ModeloComponente(modelo_id=modelo.id, componente_id=comp.id, quantidade=1))

    sessao.flush()
    return {"modelo": modelo, "comps": comps, "equip": equip, "peca": peca}


def _limpar_demo_anterior(sessao: Session) -> None:
    op = sessao.scalar(select(OrdemProducao).where(OrdemProducao.codigo_op == CODIGO_OP_DEMO))
    if op is not None:
        prod_ids = list(sessao.scalars(select(Producao.id).where(Producao.ordem_producao_id == op.id)))
        produto_ids = (
            list(sessao.scalars(select(Produto.id).where(Produto.producao_id.in_(prod_ids)))) if prod_ids else []
        )
        oc_ids = (
            list(sessao.scalars(select(Ocorrencia.id).where(Ocorrencia.produto_id.in_(produto_ids))))
            if produto_ids
            else []
        )
        sol_cond = (Solicitacao.ordem_producao_id == op.id) | (
            Solicitacao.producao_id.in_(prod_ids) if prod_ids else False
        )
        sol_ids = list(sessao.scalars(select(Solicitacao.id).where(sol_cond)))

        if oc_ids:
            sessao.execute(delete(Perda).where(Perda.ocorrencia_id.in_(oc_ids)))
            plano_ids = list(sessao.scalars(select(PlanoAcao.id).where(PlanoAcao.ocorrencia_id.in_(oc_ids))))
            if plano_ids:
                sessao.execute(delete(Acao5W2H).where(Acao5W2H.plano_id.in_(plano_ids)))
                sessao.execute(delete(PlanoAcao).where(PlanoAcao.id.in_(plano_ids)))
            sessao.execute(delete(DecisaoMRB).where(DecisaoMRB.ocorrencia_id.in_(oc_ids)))
            sessao.execute(delete(LaudoReparo).where(LaudoReparo.ocorrencia_id.in_(oc_ids)))

        if sol_ids:
            sessao.execute(delete(Baixa).where(Baixa.solicitacao_id.in_(sol_ids)))
            sessao.execute(delete(Solicitacao).where(Solicitacao.id.in_(sol_ids)))

        if oc_ids:
            sessao.execute(delete(Ocorrencia).where(Ocorrencia.id.in_(oc_ids)))
        if produto_ids:
            sessao.execute(delete(Produto).where(Produto.id.in_(produto_ids)))
        if prod_ids:
            sessao.execute(delete(NaoConformidade).where(NaoConformidade.producao_id.in_(prod_ids)))
            sessao.execute(delete(Passagem).where(Passagem.producao_id.in_(prod_ids)))
            sessao.execute(delete(Producao).where(Producao.id.in_(prod_ids)))
        sessao.execute(delete(OrdemProducao).where(OrdemProducao.id == op.id))

    equip = sessao.scalar(select(Equipamento).where(Equipamento.codigo_tag == TAG_EQUIP_DEMO))
    if equip is not None:
        sessao.execute(delete(ChecklistTPM).where(ChecklistTPM.equipamento_id == equip.id))
        sessao.execute(delete(HistoricoStatus).where(HistoricoStatus.equipamento_id == equip.id))
        chamados_ids = list(sessao.scalars(select(Chamado.id).where(Chamado.equipamento_id == equip.id)))
        if chamados_ids:
            for ch in sessao.scalars(select(Chamado).where(Chamado.id.in_(chamados_ids))).unique():
                sessao.delete(ch)
        sessao.flush()
        for pl in sessao.scalars(select(PlanoPreventiva).where(PlanoPreventiva.equipamento_id == equip.id)).unique():
            sessao.delete(pl)
        sessao.flush()


def roteiro_dict() -> list[dict[str, Any]]:
    return [asdict(a) for a in ROTEIRO_12_ATOS]


def resetar(sessao: Session) -> dict[str, Any]:
    """Reinicia de forma idempotente o cenário da demonstração 'Um Dia na Fábrica'."""
    auditoria.desligar(sessao)

    hash_padrao: str | None = None
    for mat, nome, perfil in DEMO_PERSONAS:
        u = sessao.scalar(select(Usuario).where(Usuario.matricula == mat))
        if u is None:
            if hash_padrao is None:
                hash_padrao = gerar_hash(SENHA_DEMO)
            sessao.add(Usuario(matricula=mat, nome=nome, senha_hash=hash_padrao, perfil=perfil.value, ativo=True))
        elif not u.ativo:
            u.ativo = True
    sessao.flush()

    _limpar_demo_anterior(sessao)
    turno = _ensure_turno_atual(sessao)
    refs = _ensure_etapas_e_cadastros(sessao)
    hoje = calculo.hoje_na_fabrica()
    sessao.execute(
        delete(Meta).where(Meta.data == hoje, Meta.turno_id == turno.id, Meta.modelo_id == refs["modelo"].id)
    )
    eng = _usuario(sessao, "ENG-0001")
    sessao.add(
        Meta(
            data=hoje,
            turno_id=turno.id,
            modelo_id=refs["modelo"].id,
            quantidade=5,
            registrado_por_id=eng.id,
            registrado_em=tempo.agora(),
        )
    )
    sessao.flush()

    return {
        "mensagem": "Cenário 'Um Dia na Fábrica' pronto para execução guiada (12 atos).",
        "total_atos": len(ROTEIRO_12_ATOS),
        "codigo_op": CODIGO_OP_DEMO,
        "modelo_codigo": CODIGO_MODELO_DEMO,
        "equipamento_tag": TAG_EQUIP_DEMO,
        "roteiro": roteiro_dict(),
    }


def trocar_persona(sessao: Session, matricula: str) -> dict[str, Any]:
    """Emite JWT real da persona solicitada para navegação automática do tour guiado."""
    u = _usuario(sessao, matricula)
    if not u.ativo:
        raise ErroNegocio(f"Persona {u.matricula} está inativa.", status=403)
    token = criar_token(str(u.id), {"matricula": u.matricula, "perfil": u.perfil})
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": {
            "id": u.id,
            "matricula": u.matricula,
            "nome": u.nome,
            "perfil": u.perfil,
            "ativo": u.ativo,
        },
        "modulos": [
            {"id": m.id.value, "sigla": m.sigla, "nome": m.nome, "descricao": m.descricao}
            for m in modulos_do_perfil(u.perfil)
        ],
    }


def _op_demo(sessao: Session) -> OrdemProducao | None:
    return sessao.scalar(select(OrdemProducao).where(OrdemProducao.codigo_op == CODIGO_OP_DEMO))


def _equip_demo(sessao: Session) -> Equipamento:
    equip = sessao.scalar(select(Equipamento).where(Equipamento.codigo_tag == TAG_EQUIP_DEMO))
    if equip is None:
        raise ErroNegocio("Equipamento demo não encontrado.", status=409)
    return equip


def _ato_concluido(sessao: Session, numero: int) -> bool:
    op = _op_demo(sessao)
    equip = sessao.scalar(select(Equipamento).where(Equipamento.codigo_tag == TAG_EQUIP_DEMO))
    if numero == 1:
        return (
            equip is not None
            and sessao.scalar(select(PlanoPreventiva.id).where(PlanoPreventiva.equipamento_id == equip.id)) is not None
        )
    if numero == 2:
        return op is not None
    if numero == 3:
        return op is not None and op.status_op in (
            StatusOP.LIBERADA_SETUP.value,
            StatusOP.EM_PRODUCAO.value,
            StatusOP.CONCLUIDA.value,
        )
    if numero == 4:
        return op is not None and op.status_op in (StatusOP.EM_PRODUCAO.value, StatusOP.CONCLUIDA.value)
    if numero == 5:
        if op is None or len(op.unidades) < 5:
            return False
        fct = ras_cadastros.etapa_por_nome(sessao, "Teste Funcional (FCT)")
        return fct is not None and any(
            sessao.scalar(
                select(Passagem.id).where(Passagem.producao_id == op.unidades[0].id, Passagem.etapa_id == fct.id)
            )
            is not None
            for _ in [0]
        )
    if numero == 6:
        return (
            equip is not None
            and sessao.scalar(
                select(Chamado.id).where(
                    Chamado.equipamento_id == equip.id, Chamado.data_hora_conclusao_tecnica.is_not(None)
                )
            )
            is not None
        )
    if numero == 7:
        return (
            equip is not None
            and sessao.scalar(
                select(Chamado.id).where(Chamado.equipamento_id == equip.id, Chamado.status_chamado == "CONCLUIDO")
            )
            is not None
        )
    if numero == 8:
        if op is None or len(op.unidades) < 5:
            return False
        return (
            sessao.scalar(
                select(LaudoReparo.id).where(
                    LaudoReparo.producao_id == op.unidades[3].id, LaudoReparo.solicitacao_id.is_not(None)
                )
            )
            is not None
        )
    if numero == 9:
        if op is None or len(op.unidades) < 5:
            return False
        return (
            sessao.scalar(
                select(LaudoReparo.id).where(
                    LaudoReparo.producao_id == op.unidades[3].id, LaudoReparo.resultado_reteste == "APROVADO"
                )
            )
            is not None
        )
    if numero == 10:
        if op is None or len(op.unidades) < 5:
            return False
        return (
            sessao.scalar(select(DecisaoMRB.id).where(DecisaoMRB.producao_id == op.unidades[4].id)) is not None
        )
    if numero == 11:
        if op is None or len(op.unidades) < 5:
            return False
        return (
            sessao.scalar(
                select(PlanoAcao.id)
                .join(Ocorrencia, Ocorrencia.id == PlanoAcao.ocorrencia_id)
                .join(Produto, Produto.id == Ocorrencia.produto_id)
                .where(Produto.producao_id == op.unidades[4].id, PlanoAcao.status == "CONCLUIDO_EFICAZ")
            )
            is not None
        )
    if numero == 12:
        return op is not None and op.status_op == StatusOP.CONCLUIDA.value
    return False


def executar_ato(sessao: Session, numero: int) -> dict[str, Any]:
    """Executa o ato especificado (e eventuais pré-requisitos faltantes) devolvendo resumo detalhado."""
    if numero < 1 or numero > len(ROTEIRO_12_ATOS):
        raise ErroNegocio(f"Ato inválido ({numero}). Escolha entre 1 e {len(ROTEIRO_12_ATOS)}.", status=404)
    auditoria.desligar(sessao)

    if numero > 1 and not _ato_concluido(sessao, numero - 1):
        executar_ato(sessao, numero - 1)

    if numero == 1 and _op_demo(sessao) is None and sessao.scalar(select(Modelo).where(Modelo.codigo == CODIGO_MODELO_DEMO)) is None:
        resetar(sessao)

    if _ato_concluido(sessao, numero):
        ato_info = ROTEIRO_12_ATOS[numero - 1]
        return {"ato": asdict(ato_info), "ja_executado": True, "detalhes": _resumo_estado_atual(sessao)}

    ato_info = ROTEIRO_12_ATOS[numero - 1]
    detalhes: dict[str, Any] = {}

    if numero == 1:
        _ensure_etapas_e_cadastros(sessao)
        eng = _usuario(sessao, "ENG-0001")
        turno = _ensure_turno_atual(sessao)
        modelo = sessao.scalar(select(Modelo).where(Modelo.codigo == CODIGO_MODELO_DEMO))
        equip = _equip_demo(sessao)
        hoje = calculo.hoje_na_fabrica()
        meta_obj = sessao.scalar(
            select(Meta).where(Meta.data == hoje, Meta.turno_id == turno.id, Meta.modelo_id == modelo.id)
        )
        if meta_obj is None:
            sessao.add(
                Meta(
                    data=hoje,
                    turno_id=turno.id,
                    modelo_id=modelo.id,
                    quantidade=5,
                    registrado_por_id=eng.id,
                    registrado_em=tempo.agora(),
                )
            )
        plano = mnt_servico.criar_plano_preventiva(
            sessao,
            eng,
            equipamento_id=equip.id,
            nome="Calibração Preventiva FCT 30 Dias",
            periodicidade_dias=30,
            itens=[
                {"ordem": 1, "descricao_passo": "Conferir resistência de pinos pogo <= 0.5 Ohm", "obrigatorio": True},
                {"ordem": 2, "descricao_passo": "Validar aterramento e fonte 24V", "obrigatorio": True},
            ],
        )
        sessao.flush()
        detalhes = {"modelo": modelo.codigo, "meta_turno": 5, "turno": turno.nome, "plano_preventiva_id": plano.id}

    elif numero == 2:
        pcp = _usuario(sessao, "PCP-0001")
        turno = _ensure_turno_atual(sessao)
        modelo = sessao.scalar(select(Modelo).where(Modelo.codigo == CODIGO_MODELO_DEMO))
        hoje = calculo.hoje_na_fabrica()
        ctb = ras_ordens.verificar_ctb(sessao, modelo.id, 5)
        op = ras_ordens.criar_op(
            sessao,
            pcp,
            modelo_id=modelo.id,
            quantidade_meta=5,
            data_planejada=hoje,
            turno_id=turno.id,
            codigo_op=CODIGO_OP_DEMO,
        )
        detalhes = {
            "ctb_aprovado": ctb["aprovado"],
            "percentual_ppb": ctb["percentual_ppb"],
            "op_id": op.id,
            "codigo_op": op.codigo_op,
            "series": [u.numero_serie for u in op.unidades],
        }

    elif numero == 3:
        alm = _usuario(sessao, "ALM-0001")
        ali = _usuario(sessao, "ALI-0001")
        op = _op_demo(sessao)
        op = ras_ordens.executar_kitting(sessao, alm, op.id, lote_insumo="ZFM-PPB-2026-L01")
        op = ras_ordens.confirmar_abastecimento(sessao, ali, op.id)
        detalhes = {"codigo_op": op.codigo_op, "status_op": op.status_op, "lote_kitting": "ZFM-PPB-2026-L01"}

    elif numero == 4:
        qua = _usuario(sessao, "QUA-0001")
        ope = _usuario(sessao, "OPE-0001")
        op = _op_demo(sessao)
        op = ras_ordens.aprovar_fai(sessao, qua, op.id)
        equip = _equip_demo(sessao)
        est_fct = sessao.scalar(select(Estacao).where(Estacao.nome == "Teste Funcional"))
        tpm = mnt_servico.registrar_tpm_diario(
            sessao,
            ope,
            estacao_id=est_fct.id,
            equipamento_id=equip.id,
            pulseira_esd_ok=True,
            aterramento_bancada_ok=True,
            organizacao_5s_ok=True,
            instrumentos_calibrados_ok=True,
            observacao="Bancada FCT e pulseiras ESD aprovadas no início do turno.",
        )
        detalhes = {"status_op": op.status_op, "tpm_status": tpm.status, "tpm_id": tpm.id}

    elif numero == 5:
        lid = _usuario(sessao, "LID-0001")
        ope = _usuario(sessao, "OPE-0001")
        op = _op_demo(sessao)
        etapas = {e.nome: e for e in sessao.scalars(select(Etapa))}
        bloqueio_pulo = False
        try:
            ras_producao.avancar_etapa(sessao, op.unidades[0].id, lid, etapa_id=etapas["Embalagem"].id)
        except ErroNegocio:
            bloqueio_pulo = True

        rota_inicial = [
            "SMT",
            "Inserção Manual (PTH)",
            "Teste Elétrico (ICT)",
            "Montagem Final",
            "Instalação de Software",
            "Teste Funcional (FCT)",
        ]
        for prod in op.unidades:
            for nome_etapa in rota_inicial:
                ras_producao.avancar_etapa(
                    sessao,
                    prod.id,
                    lid,
                    etapa_id=etapas[nome_etapa].id,
                    origem=Origem.MAQUINA,
                )
        solicitacoes_ope = ras_materiais.solicitar_lista_do_modelo(sessao, ope, op.unidades[0].id)
        detalhes = {
            "bloqueio_anti_pulo_verificado": bloqueio_pulo,
            "unidades_em_fct": len(op.unidades),
            "producao_id": op.unidades[0].id,
            "numero_serie": op.unidades[0].numero_serie,
            "solicitacoes_operador": solicitacoes_ope["criadas"],
        }

    elif numero == 6:
        ope = _usuario(sessao, "OPE-0001")
        tec = _usuario(sessao, "TEC-2001")
        equip = _equip_demo(sessao)
        peca = sessao.scalar(select(Peca).where(Peca.codigo_peca == CODIGO_PECA_DEMO))

        os_obj = mnt_servico.abrir_chamado(
            sessao,
            equipamento_id=equip.id,
            executor=ope,
            prioridade=Prioridade.ALTA,
            descricao_falha="Falha intermitente de leitura na matriz de sondas FCT Posto 02",
        )
        os_obj = mnt_servico.assumir_chamado(sessao, os_obj.id, tec)
        bloqueio_mro = False
        try:
            mnt_servico.adicionar_peca(sessao, os_obj.id, tec, gestao=False, peca_id=peca.id, quantidade=Decimal("1.00"))
        except ErroNegocio:
            bloqueio_mro = True

        os_obj = mnt_servico.pausar_aguardando_peca(
            sessao, os_obj.id, tec, gestao=False, observacao="Sonda PN-DEMO-SONDA sem saldo no estoque MRO."
        )
        peca = mnt_cadastros.repor_estoque_peca(sessao, peca.id, Decimal("10.00"))
        os_obj = mnt_servico.retomar_atendimento(sessao, os_obj.id, tec, gestao=False)
        os_obj = mnt_servico.adicionar_peca(sessao, os_obj.id, tec, gestao=False, peca_id=peca.id, quantidade=Decimal("1.00"))
        os_obj = mnt_servico.concluir_tecnico_chamado(
            sessao,
            os_obj.id,
            tec,
            gestao=False,
            diagnostico_tecnico="Substituída sonda pogo desgastada no bloco FCT",
            causa_raiz="Desgaste natural do componente",
            tipo_manutencao=TipoManutencao.CORRETIVA,
        )
        detalhes = {
            "os_id": os_obj.id,
            "status_os": os_obj.status_chamado,
            "status_equipamento": equip.status_operacional,
            "bloqueio_estoque_mro_verificado": bloqueio_mro,
            "estoque_mro_restante": float(peca.estoque_atual),
        }

    elif numero == 7:
        lid = _usuario(sessao, "LID-0001")
        qua = _usuario(sessao, "QUA-0001")
        equip = _equip_demo(sessao)
        os_obj = sessao.scalar(
            select(Chamado)
            .where(Chamado.equipamento_id == equip.id, Chamado.status_chamado == "AGUARDANDO_LIBERACAO")
            .order_by(Chamado.id.desc())
        )
        os_obj = mnt_servico.validar_liberacao_chamado(
            sessao, os_obj.id, lid, perfil_validacao="OPERACAO", aprovado=True, observacao="Leitura mecânica estável"
        )
        os_obj = mnt_servico.validar_liberacao_chamado(
            sessao, os_obj.id, qua, perfil_validacao="QUALIDADE", aprovado=True, observacao="Golden sample aprovada"
        )
        detalhes = {
            "os_id": os_obj.id,
            "status_os": os_obj.status_chamado,
            "status_equipamento": equip.status_operacional,
        }

    elif numero == 8:
        qua = _usuario(sessao, "QUA-0001")
        rep = _usuario(sessao, "REP-0001")
        op = _op_demo(sessao)
        equip = _equip_demo(sessao)
        prod4 = op.unidades[3]
        est_fct = sessao.scalar(select(Estacao).where(Estacao.nome == "Teste Funcional"))
        def_tela = sessao.scalar(select(TipoDefeito).where(TipoDefeito.nome == "Tela"))
        comp_lcd = sessao.scalar(select(Componente).where(Componente.sku == "DEMO-LCD-14FHD"))

        oc4, _ = qld_servico.registrar(
            sessao,
            qua,
            DadosOcorrencia(
                ocorrida_em=tempo.agora(),
                classificacao=Classificacao.MAIOR,
                situacao_produto=SituacaoProduto.REPROVADO,
                status=StatusOcorrencia.ABERTA,
                observacao="Display sem iluminação de backlight no Teste Funcional FCT.",
                estacao_id=est_fct.id,
                tipo_defeito_id=def_tela.id,
                equipamento_id=equip.id,
                producao_id=prod4.id,
            ),
            abrir_chamado=False,
        )
        laudo4 = qld_reparo.assumir_reparo(sessao, rep, oc4.id)
        laudo4, sol4 = qld_reparo.solicitar_componente_reparo(
            sessao,
            rep,
            laudo4.id,
            componente_id=comp_lcd.id,
            quantidade=1,
            justificativa="Troca do painel LCD por falha de circuito backlight na bancada.",
        )
        detalhes = {
            "ocorrencia_id": oc4.id,
            "laudo_id": laudo4.id,
            "solicitacao_id": sol4.id,
            "disposicao": oc4.disposicao,
            "numero_serie": prod4.numero_serie,
        }

    elif numero == 9:
        alm = _usuario(sessao, "ALM-0001")
        rep = _usuario(sessao, "REP-0001")
        qua = _usuario(sessao, "QUA-0001")
        op = _op_demo(sessao)
        prod4 = op.unidades[3]
        laudo4 = sessao.scalar(
            select(LaudoReparo).where(LaudoReparo.producao_id == prod4.id).order_by(LaudoReparo.id.desc())
        )
        sol4 = laudo4.solicitacao
        ras_materiais.baixar_solicitacao(
            sessao,
            alm,
            solicitacao_id=sol4.id,
            quantidade=1,
            lote_insumo="NAC-LCD-2026-L09",
            origem_fiscal=OrigemFiscal.NACIONAL,
        )
        laudo4 = qld_reparo.concluir_reparo(
            sessao,
            rep,
            laudo4.id,
            diagnostico_defeito="Driver backlight do display queimado.",
            causa_defeito=CausaDefeitoReparo.COMPONENTE_DEFEITUOSO,
            acao_reparo="Substituído conjunto de display LCD 14 FHD com peça nova do almoxarifado.",
            parecer_reparo=ParecerReparo.ENVIAR_RETESTE,
            componente_substituido_id=laudo4.componente_substituido_id,
            quantidade_componente=1,
        )
        est_oqc = sessao.scalar(select(Estacao).where(Estacao.nome == "Inspeção de Qualidade"))
        laudo4 = qld_reparo.registrar_reteste(
            sessao,
            qua,
            laudo4.id,
            resultado=ResultadoReteste.APROVADO,
            observacao="Reteste completo aprovado: brilho, contraste e LVDS 100% conformes.",
            estacao_retorno_id=est_oqc.id if est_oqc else None,
        )
        detalhes = {
            "laudo_id": laudo4.id,
            "resultado_reteste": laudo4.resultado_reteste,
            "etapa_atual": prod4.etapa.nome,
            "fpy_unidade": prod4.aprovado_primeira_vez,
        }

    elif numero == 10:
        qua = _usuario(sessao, "QUA-0001")
        rep = _usuario(sessao, "REP-0001")
        eng = _usuario(sessao, "ENG-0001")
        op = _op_demo(sessao)
        equip = _equip_demo(sessao)
        prod5 = op.unidades[4]
        est_fct = sessao.scalar(select(Estacao).where(Estacao.nome == "Teste Funcional"))
        def_pcb = sessao.scalar(select(TipoDefeito).where(TipoDefeito.nome == "Placa Mãe"))
        comp_cpu = sessao.scalar(select(Componente).where(Componente.sku == "DEMO-CPU-I7"))
        comp_ram = sessao.scalar(select(Componente).where(Componente.sku == "DEMO-RAM-16G"))

        oc5, _ = qld_servico.registrar(
            sessao,
            qua,
            DadosOcorrencia(
                ocorrida_em=tempo.agora(),
                classificacao=Classificacao.CRITICO,
                situacao_produto=SituacaoProduto.REPROVADO,
                status=StatusOcorrencia.ABERTA,
                observacao="Curto-circuito crítico no barramento principal após reincidência na linha.",
                estacao_id=est_fct.id,
                tipo_defeito_id=def_pcb.id,
                equipamento_id=equip.id,
                producao_id=prod5.id,
            ),
            abrir_chamado=False,
        )
        prod5.qtd_retrabalhos = 2
        laudo5 = qld_reparo.assumir_reparo(sessao, rep, oc5.id)
        laudo5 = qld_reparo.concluir_reparo(
            sessao,
            rep,
            laudo5.id,
            diagnostico_defeito="Trilha interna da PCB rompida por superaquecimento reincidente.",
            causa_defeito=CausaDefeitoReparo.DANO_IRRECUPERAVEL,
            acao_reparo="Unidade encaminhada ao Comitê MRB por atingir limite de retrabalhos.",
            parecer_reparo=ParecerReparo.SOLICITAR_SCRAP,
        )
        mrb = qld_reparo.decidir_mrb(
            sessao,
            eng,
            oc5.id,
            decisao=DecisaoMRBEnum.APROVAR_SCRAP,
            justificativa_tecnica="PCB condenada; aprovada colheita de CPU e memória DDR5 íntegras.",
            componentes_aproveitados=[
                {"componente_id": comp_cpu.id, "quantidade": 1},
                {"componente_id": comp_ram.id, "quantidade": 1},
            ],
        )
        detalhes = {
            "mrb_id": mrb.id,
            "decisao": mrb.decisao,
            "etapa_atual": prod5.etapa.nome,
            "componentes_aproveitados": 2,
        }

    elif numero == 11:
        eng = _usuario(sessao, "ENG-0001")
        tec = _usuario(sessao, "TEC-2001")
        ges = _usuario(sessao, "GES-0001")
        op = _op_demo(sessao)
        prod5 = op.unidades[4]
        oc5 = sessao.scalar(
            select(Ocorrencia)
            .join(Produto, Produto.id == Ocorrencia.produto_id)
            .where(Produto.producao_id == prod5.id)
            .order_by(Ocorrencia.id.desc())
        )
        plano = qld_reparo.criar_plano_acao(
            sessao,
            eng,
            ocorrencia_id=oc5.id,
            acao_contencao_d3="Segregado lote de PCBs e reforçada inspeção térmica pós-refusão.",
            causa_raiz_6m=CausaRaiz6M.METODO,
            cinco_porques="1. PCB em curto -> 2. Aquecimento excessivo -> 3. Perfil térmico descalibrado -> 4. Falta de checklist -> 5. Implantação de TPM/preventiva.",
        )
        plano = qld_reparo.adicionar_acao_5w2h(
            sessao,
            plano_id=plano.id,
            o_que="Ajustar perfil de refusão e gabarito térmico no posto SMT-02",
            por_que="Eliminar estresse térmico em trilhas multicamada",
            onde="Linha 01 - Estação SMT/FCT",
            quando=tempo.agora() + timedelta(days=5),
            quem_id=tec.id,
            como="Calibrar pirômetro e atualizar SOP de setup térmico",
            quanto_custa=Decimal("450.00"),
        )
        acao_id = plano.acoes[0].id
        plano = qld_reparo.atualizar_acao_5w2h(
            sessao, plano_id=plano.id, acao_id=acao_id, novo_status=StatusAcao5W2H.CONCLUIDA
        )
        plano = qld_reparo.verificar_eficacia_plano(
            sessao,
            ges,
            plano_id=plano.id,
            eficaz=True,
            parecer_eficacia="SOP revisado e validado sem reincidência térmica no lote.",
        )
        detalhes = {"plano_8d_id": plano.id, "status_plano": plano.status, "status_rnc": oc5.status}

    elif numero == 12:
        lid = _usuario(sessao, "LID-0001")
        pcp = _usuario(sessao, "PCP-0001")
        op = _op_demo(sessao)
        etapas = {e.nome: e for e in sessao.scalars(select(Etapa))}

        for idx in (0, 1, 2):
            for etapa_nome in ("Burn-in", "Inspeção de Qualidade (OQC)", "Embalagem", "Expedição"):
                ras_producao.avancar_etapa(sessao, op.unidades[idx].id, lid, etapa_id=etapas[etapa_nome].id)
        for etapa_nome in ("Embalagem", "Expedição"):
            ras_producao.avancar_etapa(sessao, op.unidades[3].id, lid, etapa_id=etapas[etapa_nome].id)

        op = ras_ordens.concluir_op(sessao, pcp, op.id)
        hoje = calculo.hoje_na_fabrica()
        painel = calculo.painel(sessao, calculo.Filtro(de=hoje, ate=hoje))
        detalhes = {
            "status_op": op.status_op,
            "oee": painel["oee"],
            "qualidade_pim": painel["qualidade_pim"],
            "conformidade_ppb": painel["conformidade_ppb"],
        }

    sessao.flush()
    return {
        "ato": asdict(ato_info),
        "ja_executado": False,
        "detalhes": detalhes,
        "estado": _resumo_estado_atual(sessao),
    }


def _resumo_estado_atual(sessao: Session) -> dict[str, Any]:
    op = _op_demo(sessao)
    equip = sessao.scalar(select(Equipamento).where(Equipamento.codigo_tag == TAG_EQUIP_DEMO))
    os_recente = (
        sessao.scalar(
            select(Chamado).where(Chamado.equipamento_id == equip.id).order_by(Chamado.id.desc())
        )
        if equip is not None
        else None
    )
    atos_status = [{"ato": a.ato, "titulo": a.titulo, "concluido": _ato_concluido(sessao, a.ato)} for a in ROTEIRO_12_ATOS]
    executados = sum(1 for item in atos_status if item["concluido"])
    return {
        "codigo_op": op.codigo_op if op else CODIGO_OP_DEMO,
        "op_criada": op is not None,
        "status_op": op.status_op if op else None,
        "atos_concluidos": executados,
        "total_atos": len(ROTEIRO_12_ATOS),
        "atos": atos_status,
        "roteiro": roteiro_dict(),
        "contexto": {
            "op_id": op.id if op else None,
            "primeira_producao_id": op.unidades[0].id if op and len(op.unidades) > 0 else None,
            "primeira_serie": op.unidades[0].numero_serie if op and len(op.unidades) > 0 else None,
            "quarta_producao_id": op.unidades[3].id if op and len(op.unidades) > 3 else None,
            "quarta_serie": op.unidades[3].numero_serie if op and len(op.unidades) > 3 else None,
            "quinta_producao_id": op.unidades[4].id if op and len(op.unidades) > 4 else None,
            "quinta_serie": op.unidades[4].numero_serie if op and len(op.unidades) > 4 else None,
            "os_corretiva_id": os_recente.id if os_recente else None,
        },
    }


def obter_estado(sessao: Session) -> dict[str, Any]:
    return _resumo_estado_atual(sessao)
