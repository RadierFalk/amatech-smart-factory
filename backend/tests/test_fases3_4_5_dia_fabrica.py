"""Testes integrados das Fases 3, 4 e 5 + Simulação E2E 'Um Dia na Fábrica' (12 Atos)."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core import tempo
from app.core.rbac import Perfil
from app.modulos.dashboard.constantes import LIMITES_PADRAO, TIPOS_PERDA_PADRAO, TURNOS_PADRAO
from app.modulos.dashboard.modelos import Limite, Perda, TipoPerda, Turno
from app.modulos.manutencao.modelos import Chamado, Equipamento, Peca
from app.modulos.qualidade.modelos import Estacao, Ocorrencia, TipoDefeito
from app.modulos.rastreabilidade.constantes import ETAPAS_PADRAO
from app.modulos.rastreabilidade.modelos import Componente, Etapa, Modelo, ModeloComponente, Producao

AGORA = datetime(2026, 11, 13, 15, 0, tzinfo=UTC)  # 11:00 Manaus (1º turno)


@pytest.fixture
def relogio(monkeypatch):
    estado = {"agora": AGORA}
    monkeypatch.setattr(tempo, "agora", lambda: estado["agora"])
    return estado


@pytest.fixture
def cenario_base(sessao, criar_usuario, relogio):
    usuarios = {
        m: criar_usuario(m, p, nome=m)
        for m, p in (
            ("ADM-0001", Perfil.ADMINISTRADOR),
            ("GES-0001", Perfil.SUPERVISOR),
            ("PCP-0001", Perfil.PCPM),
            ("ALM-0001", Perfil.ALMOXARIFE),
            ("ALI-0001", Perfil.ALIMENTADOR),
            ("LID-0001", Perfil.LIDER),
            ("OPE-0001", Perfil.OPERADOR),
            ("QUA-0001", Perfil.INSPETOR),
            ("REP-0001", Perfil.REPARADOR),
            ("ENG-0001", Perfil.ENGENHEIRO),
            ("TEC-2001", Perfil.TECNICO),
        )
    }

    etapas = {n: Etapa(nome=n, ordem=o) for n, o in ETAPAS_PADRAO}
    sessao.add_all(etapas.values())
    for nome, ini, fim in TURNOS_PADRAO:
        sessao.add(Turno(nome=nome, hora_inicio=ini, hora_fim=fim))
    for ind, v, am, s in LIMITES_PADRAO:
        sessao.add(Limite(indicador=ind.value, limite_verde=v, limite_amarelo=am, sentido=s.value))
    for np in TIPOS_PERDA_PADRAO:
        sessao.add(TipoPerda(nome=np, ativo=True))

    est_fct = Estacao(nome="Teste Funcional", descricao="FCT")
    est_oqc = Estacao(nome="Inspeção de Qualidade", descricao="OQC")
    def_tela = TipoDefeito(nome="Tela", descricao="Display")
    def_pcb = TipoDefeito(nome="Placa Mãe", descricao="Curto")
    equip = Equipamento(codigo_tag="FCT-01", nome="Testador FCT", setor="Testes Funcionais")
    peca = Peca(
        codigo_peca="PN-SONDA-01",
        nome="Sonda FCT",
        unidade_medida="UN",
        estoque_atual=Decimal("0.00"),
        estoque_minimo=Decimal("2.00"),
    )
    comp_pcb = Componente(sku="PCB-N14", nome="Placa Principal", estoque=100, origem_fiscal="PPB_ZFM", subconjunto_ppb=True)
    comp_lcd = Componente(sku="LCD-14FHD", nome="Display 14 FHD", estoque=100, origem_fiscal="NACIONAL", subconjunto_ppb=False)
    comp_cpu = Componente(sku="CPU-I7", nome="Core i7", estoque=50, origem_fiscal="IMPORTADO", subconjunto_ppb=False)
    modelo = Modelo(codigo="AMT-N14", nome="AMATECH N14", meta=10)
    sessao.add_all([est_fct, est_oqc, def_tela, def_pcb, equip, peca, comp_pcb, comp_lcd, comp_cpu, modelo])
    sessao.flush()
    sessao.add_all(
        [
            ModeloComponente(modelo_id=modelo.id, componente_id=comp_pcb.id, quantidade=1),
            ModeloComponente(modelo_id=modelo.id, componente_id=comp_lcd.id, quantidade=1),
        ]
    )
    sessao.commit()
    return {
        "u": usuarios,
        "etapas": etapas,
        "est_fct": est_fct,
        "est_oqc": est_oqc,
        "def_tela": def_tela,
        "def_pcb": def_pcb,
        "equip": equip,
        "peca": peca,
        "comp_pcb": comp_pcb,
        "comp_lcd": comp_lcd,
        "comp_cpu": comp_cpu,
        "modelo": modelo,
    }


def _registrar_rnc(cliente, token_de, base, prod_id: int, *, classificacao="MAIOR", estacao_id=None, tipo_defeito_id=None):
    r = cliente.post(
        "/api/qld/ocorrencias",
        headers=token_de("QUA-0001"),
        json={
            "ocorrida_em": AGORA.isoformat(),
            "classificacao": classificacao,
            "situacao_produto": "REPROVADO",
            "status": "ABERTA",
            "observacao": "Falha funcional detectada no teste.",
            "acao_realizada": "",
            "producao_id": prod_id,
            "estacao_id": estacao_id or base["est_fct"].id,
            "tipo_defeito_id": tipo_defeito_id or base["def_tela"].id,
            "equipamento_id": base["equip"].id,
            "abrir_chamado": False,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["ocorrencia"]


def test_fase3_bancada_reparo_us_rep_05_reteste_mrb_e_8d(cliente, token_de, cenario_base, sessao):
    base = cenario_base
    ope = base["u"]["OPE-0001"]
    p1 = Producao(
        numero_serie="AMT-000101",
        id_unica="PRD-101",
        modelo_id=base["modelo"].id,
        etapa_id=base["etapas"]["Teste Funcional (FCT)"].id,
        responsavel_id=ope.id,
        criado_por_id=ope.id,
        iniciada_em=AGORA,
        atualizada_em=AGORA,
    )
    p2 = Producao(
        numero_serie="AMT-000102",
        id_unica="PRD-102",
        modelo_id=base["modelo"].id,
        etapa_id=base["etapas"]["Teste Funcional (FCT)"].id,
        responsavel_id=ope.id,
        criado_por_id=ope.id,
        qtd_retrabalhos=2,
        iniciada_em=AGORA,
        atualizada_em=AGORA,
    )
    sessao.add_all([p1, p2])
    sessao.commit()

    # 1. RNC na unidade 1 -> Bancada 920 -> Pedido US-REP-05 -> Alerta para Almoxarife
    oc1 = _registrar_rnc(cliente, token_de, base, p1.id, classificacao="MAIOR")
    r_ass = cliente.post(f"/api/qld/reparos/{oc1['id']}/assumir", headers=token_de("REP-0001"))
    assert r_ass.status_code == 200, r_ass.text
    laudo1 = r_ass.json()
    assert laudo1["disposicao"] == "EM_REPARO"

    r_sol = cliente.post(
        f"/api/qld/reparos/{laudo1['id']}/solicitar-componente",
        headers=token_de("REP-0001"),
        json={"componente_id": base["comp_lcd"].id, "quantidade": 1, "justificativa": "Troca do display defeituoso"},
    )
    assert r_sol.status_code == 201, r_sol.text
    sol_id = r_sol.json()["solicitacao_id"]
    assert r_sol.json()["laudo"]["disposicao"] == "AGUARDANDO_COMPONENTE"

    # Alerta REPARO_AGUARDANDO_COMPONENTE ativo para ALM-0001
    r_alerta = cliente.get("/api/alertas", headers=token_de("ALM-0001"))
    assert any(a["tipo"] == "REPARO_AGUARDANDO_COMPONENTE" and a["ativo"] for a in r_alerta.json()["alertas"])

    # Tentativa de concluir reparo antes da baixa do almoxarifado deve bloquear (409)
    r_blk = cliente.post(
        f"/api/qld/reparos/{laudo1['id']}/concluir",
        headers=token_de("REP-0001"),
        json={
            "diagnostico_defeito": "Display sem brilho",
            "causa_defeito": "COMPONENTE_DEFEITUOSO",
            "acao_reparo": "Substituir display",
            "parecer_reparo": "ENVIAR_RETESTE",
            "componente_substituido_id": base["comp_lcd"].id,
            "quantidade_componente": 1,
        },
    )
    assert r_blk.status_code == 409

    # Almoxarife faz a baixa -> disposição volta para EM_REPARO
    r_baixa = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/baixar",
        headers=token_de("ALM-0001"),
        json={"quantidade": 1, "lote_insumo": "NAC-LCD-01", "origem_fiscal": "NACIONAL"},
    )
    assert r_baixa.status_code == 201, r_baixa.text

    # Técnico conclui reparo -> cria perda automatica e envia para Reteste (930)
    r_conc = cliente.post(
        f"/api/qld/reparos/{laudo1['id']}/concluir",
        headers=token_de("REP-0001"),
        json={
            "diagnostico_defeito": "Driver backlight queimado",
            "causa_defeito": "COMPONENTE_DEFEITUOSO",
            "acao_reparo": "Substituído painel LCD com rastreio de lote.",
            "parecer_reparo": "ENVIAR_RETESTE",
            "componente_substituido_id": base["comp_lcd"].id,
            "quantidade_componente": 1,
        },
    )
    assert r_conc.status_code == 200, r_conc.text
    assert r_conc.json()["etapa_atual"] == "Aguardando Reteste"
    assert r_conc.json()["disposicao"] == "RETRABALHADO_RETESTE"

    perda_rep = sessao.scalar(select(Perda).where(Perda.ocorrencia_id == oc1["id"]))
    assert perda_rep is not None
    assert perda_rep.origem == "automatico_reparo"

    # Alerta PRODUTO_AGUARDANDO_RETESTE ativo para QUA-0001 e Inspetor aprova Reteste
    assert any(
        a["tipo"] == "PRODUTO_AGUARDANDO_RETESTE" and a["ativo"]
        for a in cliente.get("/api/alertas", headers=token_de("QUA-0001")).json()["alertas"]
    )
    r_ret = cliente.post(
        f"/api/qld/reparos/{laudo1['id']}/reteste",
        headers=token_de("QUA-0001"),
        json={"resultado": "APROVADO", "observacao": "Display OK após troca", "estacao_retorno_id": base["est_oqc"].id},
    )
    assert r_ret.status_code == 200, r_ret.text
    assert r_ret.json()["disposicao"] == "APROVADO_RETESTE"
    assert r_ret.json()["etapa_atual"] == "Inspeção de Qualidade (OQC)"

    # 2. Unidade 2 crítica com 2 retrabalhos -> MRB Scrap com reaproveitamento -> Plano 8D obrigatório
    oc2 = _registrar_rnc(cliente, token_de, base, p2.id, classificacao="CRITICO", tipo_defeito_id=base["def_pcb"].id)
    laudo2 = cliente.post(f"/api/qld/reparos/{oc2['id']}/assumir", headers=token_de("REP-0001")).json()
    r_mrb_env = cliente.post(
        f"/api/qld/reparos/{laudo2['id']}/concluir",
        headers=token_de("REP-0001"),
        json={
            "diagnostico_defeito": "Trilha rompida",
            "causa_defeito": "DANO_IRRECUPERAVEL",
            "acao_reparo": "Enviado ao MRB por atingir limite de retrabalhos.",
            "parecer_reparo": "ENVIAR_RETESTE",
        },
    )
    assert r_mrb_env.status_code == 200
    assert r_mrb_env.json()["disposicao"] == "AGUARDANDO_MRB"
    assert r_mrb_env.json()["etapa_atual"] == "Quarentena MRB"

    # Fechar RNC crítica sem 8D deve falhar (409)
    r_fail_rnc = cliente.patch(
        f"/api/qld/ocorrencias/{oc2['id']}/status",
        headers=token_de("QUA-0001"),
        json={"status": "RESOLVIDA"},
    )
    assert r_fail_rnc.status_code == 409

    est_cpu_antes = sessao.get(Componente, base["comp_cpu"].id).estoque
    r_dec = cliente.post(
        f"/api/qld/mrb/{oc2['id']}/decidir",
        headers=token_de("ENG-0001"),
        json={
            "decisao": "APROVAR_SCRAP",
            "justificativa_tecnica": "PCB condenada, recuperar CPU íntegra.",
            "componentes_aproveitados": [{"componente_id": base["comp_cpu"].id, "quantidade": 2}],
        },
    )
    assert r_dec.status_code == 200, r_dec.text
    assert r_dec.json()["decisao"] == "APROVAR_SCRAP"
    sessao.expire_all()
    assert sessao.get(Componente, base["comp_cpu"].id).estoque == est_cpu_antes + 2
    assert sessao.scalar(select(Perda).where(Perda.ocorrencia_id == oc2["id"], Perda.origem == "automatico_mrb")) is not None

    # Plano 8D + 5W2H -> verificar eficácia -> RNC vira RESOLVIDA
    r_8d = cliente.post(
        "/api/qld/planos-acao",
        headers=token_de("ENG-0001"),
        json={
            "ocorrencia_id": oc2["id"],
            "acao_contencao_d3": "Segregado lote de placas suspeitas",
            "causa_raiz_6m": "METODO",
            "cinco_porques": "1. Curto -> 2. Aquecimento -> 3. Perfil sem revisão",
        },
    )
    assert r_8d.status_code == 201, r_8d.text
    plano_id = r_8d.json()["id"]

    r_5w = cliente.post(
        f"/api/qld/planos-acao/{plano_id}/acoes",
        headers=token_de("ENG-0001"),
        json={
            "o_que": "Revisar perfil térmico SMT",
            "por_que": "Evitar delaminação",
            "onde": "SMT-02",
            "quando": (AGORA + timedelta(days=3)).isoformat(),
            "quem_id": base["u"]["TEC-2001"].id,
            "como": "Calibrar zonas de temperatura",
            "quanto_custa": "250.00",
        },
    )
    assert r_5w.status_code == 201, r_5w.text
    acao_id = r_5w.json()["acoes"][0]["id"]

    r_done_5w = cliente.patch(
        f"/api/qld/planos-acao/{plano_id}/acoes/{acao_id}",
        headers=token_de("ENG-0001"),
        json={"status": "CONCLUIDA"},
    )
    assert r_done_5w.status_code == 200
    assert r_done_5w.json()["status"] == "AGUARDANDO_VERIFICACAO"

    r_ef = cliente.post(
        f"/api/qld/planos-acao/{plano_id}/verificar-eficacia",
        headers=token_de("GES-0001"),
        json={"eficaz": True, "parecer_eficacia": "Zero recorrência após ajuste de perfil."},
    )
    assert r_ef.status_code == 200
    assert r_ef.json()["status"] == "CONCLUIDO_EFICAZ"
    assert cliente.get(f"/api/qld/ocorrencias/{oc2['id']}", headers=token_de("QUA-0001")).json()["status"] == "RESOLVIDA"


def test_fase4_tryout_mro_aguardando_peca_preventiva_e_tpm(cliente, token_de, cenario_base, relogio):
    base = cenario_base

    # 1. OS Corretiva -> falta estoque MRO (409) -> aguardar-peca -> repor -> retomar -> concluir-tecnico -> Try-out duplo
    r_os = cliente.post(
        "/api/mnt/chamados",
        headers=token_de("OPE-0001"),
        json={"equipamento_id": base["equip"].id, "prioridade": "ALTA", "descricao_falha": "Pinos travando na mesa"},
    )
    assert r_os.status_code == 201
    os_id = r_os.json()["id"]

    assert cliente.post(f"/api/mnt/chamados/{os_id}/assumir", headers=token_de("TEC-2001")).status_code == 200

    # Estoque zero -> deve retornar 409
    r_sem_mro = cliente.post(
        f"/api/mnt/chamados/{os_id}/pecas",
        headers=token_de("TEC-2001"),
        json={"peca_id": base["peca"].id, "quantidade": 1},
    )
    assert r_sem_mro.status_code == 409

    # Alerta ESTOQUE_MRO_BAIXO já está ativo pois estoque_atual (0) <= estoque_minimo (2)
    assert any(
        a["tipo"] == "ESTOQUE_MRO_BAIXO" and a["ativo"]
        for a in cliente.get("/api/alertas", headers=token_de("TEC-2001")).json()["alertas"]
    )

    relogio["agora"] = AGORA + timedelta(minutes=5)
    r_pausa = cliente.post(
        f"/api/mnt/chamados/{os_id}/aguardar-peca",
        headers=token_de("TEC-2001"),
        json={"observacao": "Sem sonda no estoque"},
    )
    assert r_pausa.status_code == 200
    assert r_pausa.json()["status_chamado"] == "AGUARDANDO_PECA"

    r_repor = cliente.post(
        f"/api/mnt/pecas/{base['peca'].id}/repor",
        headers=token_de("GES-0001"),
        json={"quantidade": 5},
    )
    assert r_repor.status_code == 200
    assert r_repor.json()["estoque_atual"] == 5.0

    relogio["agora"] = AGORA + timedelta(minutes=20)
    r_retoma = cliente.post(f"/api/mnt/chamados/{os_id}/retomar", headers=token_de("TEC-2001"))
    assert r_retoma.status_code == 200
    assert r_retoma.json()["status_chamado"] == "EM_ANDAMENTO"
    assert r_retoma.json()["tempo_espera_peca_min"] == 15.0

    r_add = cliente.post(
        f"/api/mnt/chamados/{os_id}/pecas",
        headers=token_de("TEC-2001"),
        json={"peca_id": base["peca"].id, "quantidade": 1},
    )
    assert r_add.status_code == 200

    r_ct = cliente.post(
        f"/api/mnt/chamados/{os_id}/concluir-tecnico",
        headers=token_de("TEC-2001"),
        json={"diagnostico_tecnico": "Sonda substituída", "causa_raiz": "Desgaste natural do componente", "tipo_manutencao": "CORRETIVA"},
    )
    assert r_ct.status_code == 200
    assert r_ct.json()["status_chamado"] == "AGUARDANDO_LIBERACAO"
    assert r_ct.json()["status_equipamento"] == "EM_TESTE_OPERACIONAL"

    # Alerta Try-out ativo
    assert any(
        a["tipo"] == "MAQUINA_AGUARDANDO_LIBERACAO" and a["ativo"]
        for a in cliente.get("/api/alertas", headers=token_de("QUA-0001")).json()["alertas"]
    )

    # Operador não pode aprovar QUALIDADE (403)
    r_403 = cliente.post(
        f"/api/mnt/chamados/{os_id}/validar-liberacao",
        headers=token_de("OPE-0001"),
        json={"perfil_validacao": "QUALIDADE", "aprovado": True},
    )
    assert r_403.status_code == 403

    r_v1 = cliente.post(
        f"/api/mnt/chamados/{os_id}/validar-liberacao",
        headers=token_de("OPE-0001"),
        json={"perfil_validacao": "OPERACAO", "aprovado": True, "observacao": "Mecânica firme"},
    )
    assert r_v1.status_code == 200
    assert r_v1.json()["status_chamado"] == "AGUARDANDO_LIBERACAO"

    r_v2 = cliente.post(
        f"/api/mnt/chamados/{os_id}/validar-liberacao",
        headers=token_de("QUA-0001"),
        json={"perfil_validacao": "QUALIDADE", "aprovado": True, "observacao": "Leitura ok"},
    )
    assert r_v2.status_code == 200
    assert r_v2.json()["status_chamado"] == "CONCLUIDO"
    assert r_v2.json()["status_equipamento"] == "OPERACIONAL"

    # 2. Plano Preventivo + Checklist obrigatório
    r_pl = cliente.post(
        "/api/mnt/planos-preventiva",
        headers=token_de("TEC-2001"),
        json={
            "equipamento_id": base["equip"].id,
            "nome": "Preventiva Semanal",
            "periodicidade_dias": 7,
            "itens": [{"ordem": 1, "descricao_passo": "Limpar contatos ESD", "obrigatorio": True}],
        },
    )
    assert r_pl.status_code == 201
    plano_id = r_pl.json()["id"]

    r_gos = cliente.post(f"/api/mnt/planos-preventiva/{plano_id}/gerar-os", headers=token_de("TEC-2001"))
    assert r_gos.status_code == 201
    prev_os_id = r_gos.json()["id"]
    item_id = r_gos.json()["checklist_itens"][0]["id"]

    assert cliente.post(f"/api/mnt/chamados/{prev_os_id}/assumir", headers=token_de("TEC-2001")).status_code == 200
    # Tentar concluir com checklist obrigatório pendente -> 422
    assert cliente.post(
        f"/api/mnt/chamados/{prev_os_id}/concluir",
        headers=token_de("TEC-2001"),
        json={"diagnostico_tecnico": "Feito", "causa_raiz": "Programa de manutenção preventiva", "tipo_manutencao": "PREVENTIVA"},
    ).status_code == 422

    assert cliente.put(
        f"/api/mnt/chamados/{prev_os_id}/checklist/{item_id}",
        headers=token_de("TEC-2001"),
        json={"concluido": True, "observacao": "Limpo com álcool isopropílico"},
    ).status_code == 200
    assert cliente.post(
        f"/api/mnt/chamados/{prev_os_id}/concluir",
        headers=token_de("TEC-2001"),
        json={"diagnostico_tecnico": "Feito", "causa_raiz": "Programa de manutenção preventiva", "tipo_manutencao": "PREVENTIVA"},
    ).status_code == 200

    # 3. TPM Diário com anomalia -> abre chamado corretivo automático
    r_tpm = cliente.post(
        "/api/mnt/tpm",
        headers=token_de("OPE-0001"),
        json={
            "estacao_id": base["est_fct"].id,
            "equipamento_id": base["equip"].id,
            "pulseira_esd_ok": False,
            "aterramento_bancada_ok": True,
            "organizacao_5s_ok": True,
            "instrumentos_calibrados_ok": True,
            "observacao": "Pulseira ESD apresentou circuito aberto no testador de entrada.",
        },
    )
    assert r_tpm.status_code == 201, r_tpm.text
    assert r_tpm.json()["status"] == "ANOMALIA_DETECTADA"
    assert r_tpm.json()["chamado_gerado_id"] is not None


def test_fase5_dia_na_fabrica_12_atos_e_kpis_dashboard(cliente, sessao, relogio):
    # Reset idempotente (2x seguidas)
    r1 = cliente.post("/api/demo/dia-fabrica/resetar")
    assert r1.status_code == 200, r1.text
    assert r1.json()["total_atos"] == 12
    r2 = cliente.post("/api/demo/dia-fabrica/resetar")
    assert r2.status_code == 200, r2.text

    # Troca de persona emite JWT válido para rotas reais
    r_tok = cliente.post("/api/demo/dia-fabrica/trocar-persona", json={"matricula": "GES-0001"})
    assert r_tok.status_code == 200, r_tok.text
    jwt_ges = {"Authorization": f"Bearer {r_tok.json()['access_token']}"}
    assert r_tok.json()["usuario"]["matricula"] == "GES-0001"

    # Executar todos os 12 atos em sequência
    ultimo_ato = None
    for numero in range(1, 13):
        res = cliente.post(f"/api/demo/dia-fabrica/executar-ato/{numero}")
        assert res.status_code == 200, f"Falha no Ato {numero}: {res.text}"
        ultimo_ato = res.json()

    det = ultimo_ato["detalhes"]
    assert det["status_op"] == "CONCLUIDA"
    assert det["qualidade_pim"]["unidades_avaliadas"] == 5
    assert det["qualidade_pim"]["fpy_aprovadas"] == 3
    assert det["qualidade_pim"]["fpy_pct"] == 60.0
    assert det["qualidade_pim"]["scrap"] == 1
    assert det["qualidade_pim"]["perdas_automaticas"] == 2  # 1 LCD no reparo + 1 notebook Scrap MRB
    # Consumo no fim da produção: 2 componentes PPB/ZFM do modelo × 5 notebooks (4 expedidos + 1 Scrap)
    assert det["conformidade_ppb"]["ppb_zfm"] == 10
    assert det["conformidade_ppb"]["unidades_expedidas"] == 4

    # Verificar endpoint /api/dsh/painel com token do Gestor
    hoje = tempo.agora().astimezone(tempo.FUSO_FABRICA).date().isoformat()
    r_dsh = cliente.get(f"/api/dsh/painel?de={hoje}&ate={hoje}", headers=jwt_ges)
    assert r_dsh.status_code == 200, r_dsh.text
    painel = r_dsh.json()
    for chave in ("oee", "qualidade_pim", "quadro_hora_a_hora", "conformidade_ppb", "detalhamento_paradas"):
        assert chave in painel
    assert painel["oee"]["oee_pct"] is not None
    assert len(painel["quadro_hora_a_hora"]) > 0
