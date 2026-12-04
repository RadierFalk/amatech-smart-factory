"""Testes do Dashboard (/api/dsh).

O caso de referência do enunciado (15/08/2026, 1º turno, meta 1.500, 1.420 produzidos, 60 reprovados, 85 min de
parada -> 94,7%, 4,2% e 215,7 un/h) é o mesmo dos testes do sistema antigo, agora com os dados vindos da RAS e da MNT.
"""
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, insert, select

from app.core import tempo
from app.core.rbac import Perfil
from app.modulos.dashboard.constantes import LIMITES_PADRAO, TIPOS_PERDA_PADRAO, TURNOS_PADRAO
from app.modulos.dashboard.modelos import Limite, Meta, TipoPerda, Turno
from app.modulos.manutencao.modelos import Chamado, ChecklistTPM, Equipamento, Peca, PlanoPreventiva
from app.modulos.qualidade.modelos import (
    Acao5W2H, DecisaoMRB, Estacao, LaudoReparo, Ocorrencia, PlanoAcao, Produto, TipoDefeito,
)
from app.modulos.rastreabilidade.constantes import ETAPAS_PADRAO
from app.modulos.rastreabilidade.modelos import (
    Baixa, Componente, Etapa, Modelo, ModeloComponente, NaoConformidade, OrdemProducao, Passagem, Producao, Solicitacao,
)

DIA = date(2026, 8, 15)
AGORA = datetime(2026, 8, 16, 15, 0, tzinfo=UTC)  # 11:00 de 16/08 em Manaus


def manaus(dia: date, hora: int, minuto: int = 0) -> datetime:
    """Horário de Manaus (UTC-4) em UTC."""
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=tempo.FUSO_FABRICA).astimezone(UTC)


@pytest.fixture
def dsh(sessao, criar_usuario, monkeypatch):
    monkeypatch.setattr(tempo, "agora", lambda: AGORA)
    u = {
        "adm": criar_usuario("ADM-0001", Perfil.ADMINISTRADOR, nome="Ana"),
        "ges": criar_usuario("GES-0001", Perfil.SUPERVISOR, nome="Orlando"),
        "ope": criar_usuario("OPE-0001", Perfil.OPERADOR, nome="João"),
        "tec": criar_usuario("TEC-2001", Perfil.TECNICO, nome="João Lima"),
        "alm": criar_usuario("ALM-0001", Perfil.ALMOXARIFE, nome="Carlos"),
        "ali": criar_usuario("ALI-0001", Perfil.ALIMENTADOR, nome="Aline"),
    }
    turnos = [Turno(nome=n, hora_inicio=i, hora_fim=f) for n, i, f in TURNOS_PADRAO]
    sessao.add_all(turnos)
    sessao.add_all(Limite(indicador=i.value, limite_verde=v, limite_amarelo=a, sentido=s.value) for i, v, a, s in LIMITES_PADRAO)
    sessao.add_all(TipoPerda(nome=n) for n in TIPOS_PERDA_PADRAO)
    etapas = {n: Etapa(nome=n, ordem=o) for n, o in ETAPAS_PADRAO}
    for extra_nome, extra_ordem in (("Aprovado", 85), ("Reprovado", 915)):
        if extra_nome not in etapas:
            etapas[extra_nome] = Etapa(nome=extra_nome, ordem=extra_ordem)
    modelos = [Modelo(codigo="N14-I5-8-256", nome="AMT N14"), Modelo(codigo="N16-I7-16-512", nome="AMT N16")]
    estacoes = [Estacao(nome="Teste Funcional"), Estacao(nome="Montagem Final")]
    maquina = Equipamento(codigo_tag="TEST-02", nome="Testador 02", setor="Testes Funcionais")
    sessao.add_all([*etapas.values(), *modelos, *estacoes, maquina, TipoDefeito(nome="Tela")])
    sessao.commit()
    producoes = []
    for i, m in enumerate(modelos, start=1):
        p = Producao(numero_serie=f"AMT-{i:06d}", id_unica=f"PRD-{i}", modelo_id=m.id, etapa_id=etapas["Em Fila (Kitting)"].id,
                     responsavel_id=u["ope"].id, criado_por_id=u["ope"].id, iniciada_em=manaus(DIA, 6),
                     atualizada_em=manaus(DIA, 6))
        producoes.append(p)
    sessao.add_all(producoes)
    sessao.commit()
    return {"u": u, "turno": [t.id for t in turnos], "etapa": {n: e.id for n, e in etapas.items()},
            "modelo": [m.id for m in modelos], "producao": [p.id for p in producoes], "estacao": [e.id for e in estacoes],
            "maquina": maquina.id}


def novos_notebooks(sessao, dsh, n: int, modelo=0) -> list[int]:
    """n produções novas (já fora da linha: não entram em "em produção")."""
    if not n:
        return []
    inicio = sessao.scalar(select(func.count()).select_from(Producao)) + 1
    linhas = [{"numero_serie": f"AMT-T{i:06d}", "id_unica": f"PRD-T{i}", "modelo_id": dsh["modelo"][modelo],
               "etapa_id": dsh["etapa"]["Expedição"], "responsavel_id": dsh["u"]["ope"].id,
               "criado_por_id": dsh["u"]["ope"].id, "iniciada_em": manaus(DIA, 6), "atualizada_em": manaus(DIA, 6)}
              for i in range(inicio, inicio + n)]
    return list(sessao.scalars(insert(Producao).returning(Producao.id), linhas))


def passar(sessao, dsh, producao_id: int, etapa: str, quando: datetime):
    sessao.execute(insert(Passagem), [{"producao_id": producao_id, "etapa_id": dsh["etapa"][etapa],
                                      "usuario_id": dsh["u"]["ope"].id, "registrada_em": quando, "origem": "MANUAL"}])


def passagens(sessao, dsh, quando: datetime, *, aprovadas=0, reprovadas=0, modelo=0):
    """Notebooks novos, cada um com uma passagem por Aprovado ou Reprovado (as etapas do sistema antigo)."""
    for etapa, n in (("Aprovado", aprovadas), ("Reprovado", reprovadas)):
        linhas = [{"producao_id": pid, "etapa_id": dsh["etapa"][etapa], "usuario_id": dsh["u"]["ope"].id,
                   "registrada_em": quando, "origem": "MANUAL"} for pid in novos_notebooks(sessao, dsh, n, modelo)]
        if linhas:
            sessao.execute(insert(Passagem), linhas)
    sessao.commit()


def meta(sessao, dsh, quantidade, dia=DIA, turno=0, modelo=0):
    sessao.add(Meta(data=dia, turno_id=dsh["turno"][turno], modelo_id=dsh["modelo"][modelo], quantidade=quantidade,
                    registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA))
    sessao.commit()


def chamado(sessao, dsh, abertura: datetime, *, fim: datetime | None = None, downtime: int | None = None,
            status="CONCLUIDO") -> Chamado:
    c = Chamado(equipamento_id=dsh["maquina"], operador_abertura_id=dsh["u"]["ope"].id, prioridade="ALTA",
                status_chamado=status, descricao_falha="Sondas do ICT sem contato", data_hora_abertura=abertura,
                data_hora_fim_atendimento=fim, downtime_minutos=downtime)
    sessao.add(c)
    sessao.commit()
    return c


def painel(cliente, h, **params):
    r = cliente.get("/api/dsh/painel", headers=h, params={"de": DIA.isoformat(), "ate": DIA.isoformat(), **params})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- indicadores


def test_caso_de_referencia_do_enunciado(cliente, token_de, dsh, sessao):
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=1360, reprovadas=60)
    meta(sessao, dsh, 1500)
    chamado(sessao, dsh, manaus(DIA, 8), fim=manaus(DIA, 9, 25), downtime=85)

    p = painel(cliente, token_de("GES-0001"))
    assert p["producao"] == {"realizada": 1420, "aprovada": 1360, "reprovada": 60, "meta": 1500}
    assert p["atendimento_meta"] == {"valor": 94.7, "semaforo": "amarelo"}
    assert p["indice_defeitos"] == {"valor": 4.2, "com_defeito": 60, "semaforo": "amarelo"}
    assert p["produtividade"] == {"valor": 215.7, "minutos_turno": 480, "minutos_produtivos": 395}
    assert p["tempo_parada"] == {"minutos": 85, "paradas": 1, "em_andamento": 0}
    assert p["graficos"]["producao_x_meta"] == [{"modelo": "AMT N14", "realizada": 1420, "meta": 1500}]
    assert p["graficos"]["parada_por_turno"] == [{"rotulo": "1º turno", "minutos": 85}, {"rotulo": "2º turno", "minutos": 0}]


def test_dia_e_turno_da_fabrica(cliente, token_de, dsh, sessao):
    passagens(sessao, dsh, manaus(DIA, 21, 30), aprovadas=2)        # 01:30 UTC de 16/08: 2º turno de 15/08
    passagens(sessao, dsh, manaus(DIA, 22, 30), aprovadas=5)        # depois do 2º turno: fora
    passagens(sessao, dsh, manaus(DIA, 5, 59), aprovadas=7)         # antes do 1º turno: fora
    passagens(sessao, dsh, manaus(DIA, 6), aprovadas=1, modelo=1)   # 1º turno, outro modelo
    h = token_de("OPE-0001")

    assert painel(cliente, h)["producao"]["realizada"] == 3
    assert painel(cliente, h, turno_id=dsh["turno"][1])["producao"]["realizada"] == 2
    assert painel(cliente, h, modelo_id=dsh["modelo"][1])["producao"]["realizada"] == 1
    assert painel(cliente, h)["produtividade"]["minutos_turno"] == 960  # dois turnos com produção


def test_sem_meta_nao_tem_semaforo(cliente, token_de, dsh, sessao):
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=10)
    p = painel(cliente, token_de("GES-0001"))
    assert p["atendimento_meta"] == {"valor": None, "semaforo": None}  # RN03: "sem meta", sem dividir por zero
    assert p["indice_defeitos"] == {"valor": 0.0, "com_defeito": 0, "semaforo": "verde"}


def test_cada_notebook_conta_uma_vez(cliente, token_de, dsh, sessao):
    """O caso que contava em dobro: reprovado, reparado e aprovado no mesmo período é 1 produzido (com defeito)."""
    reparado, direto, parado_no_oqc, sucata, reprocesso = novos_notebooks(sessao, dsh, 5)
    passar(sessao, dsh, reparado, "Inspeção de Qualidade (OQC)", manaus(DIA, 8))
    passar(sessao, dsh, reparado, "Reprovado (Triagem)", manaus(DIA, 8, 10))
    passar(sessao, dsh, reparado, "Em Diagnóstico e Reparo", manaus(DIA, 8, 30))
    passar(sessao, dsh, reparado, "Aguardando Reteste", manaus(DIA, 9))
    passar(sessao, dsh, reparado, "Inspeção de Qualidade (OQC)", manaus(DIA, 9, 30))
    passar(sessao, dsh, reparado, "Embalagem", manaus(DIA, 9, 40))
    passar(sessao, dsh, reparado, "Expedição", manaus(DIA, 10))
    passar(sessao, dsh, direto, "Inspeção de Qualidade (OQC)", manaus(DIA, 8))
    passar(sessao, dsh, direto, "Embalagem", manaus(DIA, 8, 20))
    passar(sessao, dsh, parado_no_oqc, "Inspeção de Qualidade (OQC)", manaus(DIA, 11))  # ainda não inspecionado
    passar(sessao, dsh, sucata, "Reprovado (Triagem)", manaus(DIA, 9))
    passar(sessao, dsh, sucata, "Quarentena MRB", manaus(DIA, 10))
    passar(sessao, dsh, sucata, "Scrap", manaus(DIA, 11))
    passar(sessao, dsh, reprocesso, "Reprovado (Triagem)", manaus(DIA, 12))  # reprovado e devolvido à montagem
    passar(sessao, dsh, reprocesso, "Montagem Final", manaus(DIA, 12))
    sessao.commit()

    p = painel(cliente, token_de("GES-0001"))
    assert p["producao"] == {"realizada": 4, "aprovada": 2, "reprovada": 2, "meta": 0}
    assert p["indice_defeitos"]["valor"] == 75.0 and p["indice_defeitos"]["com_defeito"] == 3
    assert p["indice_retrabalho"]["retrabalho"] == 2 and p["indice_retrabalho"]["valor"] == 50.0  # reparado e reprocesso
    qp = p["qualidade_pim"]
    assert (qp["unidades_avaliadas"], qp["fpy_aprovadas"], qp["fpy_pct"], qp["scrap"]) == (4, 1, 25.0, 1)
    assert qp["retrabalho_pct"] == p["indice_retrabalho"]["valor"]
    assert p["oee"]["qualidade_pct"] == qp["fpy_pct"]
    assert sum(h["realizada"] for h in p["quadro_hora_a_hora"]) == 4


def test_reprovado_antes_do_periodo_e_aprovado_nele(cliente, token_de, dsh, sessao):
    (pid,) = novos_notebooks(sessao, dsh, 1)
    passar(sessao, dsh, pid, "Reprovado (Triagem)", manaus(DIA - timedelta(days=1), 20))
    passar(sessao, dsh, pid, "Inspeção de Qualidade (OQC)", manaus(DIA, 7))
    passar(sessao, dsh, pid, "Embalagem", manaus(DIA, 8))
    sessao.commit()
    p = painel(cliente, token_de("GES-0001"))
    assert p["producao"]["aprovada"] == 1 and p["indice_defeitos"]["com_defeito"] == 0  # o defeito é do dia anterior
    assert p["indice_retrabalho"]["retrabalho"] == 1 and p["qualidade_pim"]["fpy_aprovadas"] == 0


def test_defeitos_por_estacao_vem_da_qualidade(cliente, token_de, dsh, sessao):
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=18, reprovadas=2)
    produto = Produto(numero_serie="AMT-000001", modelo="AMT N14")
    sessao.add(produto)
    sessao.commit()
    tipo = sessao.scalar(select(TipoDefeito))
    for situacao, estacao, oculta in (("EM_REPROCESSO", 0, False), ("REPROVADO", 0, False), ("EM_REPROCESSO", 1, False),
                                      ("EM_REPROCESSO", 1, True)):
        sessao.add(Ocorrencia(ocorrida_em=manaus(DIA, 11), classificacao="MAIOR", situacao_produto=situacao, status="ABERTA",
                              observacao="x", acao_realizada="y", oculta=oculta, produto_id=produto.id,
                              estacao_id=dsh["estacao"][estacao], tipo_defeito_id=tipo.id, equipamento_id=dsh["maquina"],
                              responsavel_id=dsh["u"]["ges"].id))
    sessao.commit()

    p = painel(cliente, token_de("GES-0001"))
    assert p["graficos"]["defeitos_por_estacao"] == [{"rotulo": "Teste Funcional", "quantidade": 2},  # oculta não conta
                                                     {"rotulo": "Montagem Final", "quantidade": 1}]
    # O retrabalho é o da RAS (ninguém voltou à linha), não a situação das ocorrências.
    assert p["indice_retrabalho"] == {"valor": 0.0, "retrabalho": 0, "semaforo": "verde"}
    assert painel(cliente, token_de("GES-0001"), modelo_id=dsh["modelo"][1])["graficos"]["defeitos_por_estacao"] == []


def test_paradas_cancelada_e_em_andamento(cliente, token_de, dsh, sessao):
    chamado(sessao, dsh, manaus(DIA, 7), fim=manaus(DIA, 7, 30), status="CANCELADO", downtime=0)
    ativo = chamado(sessao, dsh, manaus(DIA, 13), status="EM_ANDAMENTO")
    sessao.get(Equipamento, dsh["maquina"]).status_operacional = "EM_MANUTENCAO"
    sessao.commit()

    p = painel(cliente, token_de("TEC-2001"))  # o técnico vê o painel
    # Ativa conta até agora: 13:00 de 15/08 até 11:00 de 16/08 = 22 h.
    assert p["tempo_parada"] == {"minutos": 22 * 60, "paradas": 1, "em_andamento": 1}
    assert [x["chamado_id"] for x in p["paradas_em_andamento"]] == [ativo.id]
    # O aviso de máquina parada não depende do período escolhido.
    outro_dia = cliente.get("/api/dsh/painel", headers=token_de("TEC-2001"), params={"de": "2026-08-01", "ate": "2026-08-01"}).json()
    assert len(outro_dia["paradas_em_andamento"]) == 1 and outro_dia["tempo_parada"]["paradas"] == 0


def test_periodo_invalido(cliente, token_de, dsh):
    h = token_de("GES-0001")
    assert cliente.get("/api/dsh/painel", headers=h, params={"de": "2026-08-16", "ate": "2026-08-15"}).status_code == 422
    assert cliente.get("/api/dsh/painel", headers=h, params={"de": "2025-01-01", "ate": "2026-08-15"}).status_code == 422
    sem_datas = cliente.get("/api/dsh/painel", headers=h).json()
    assert sem_datas["periodo"] == {"de": "2026-08-16", "ate": "2026-08-16"}  # hoje na fábrica


def test_alimentador_sem_acesso_e_almoxarife_com_acesso(cliente, token_de, dsh):
    assert cliente.get("/api/dsh/painel", headers=token_de("ALI-0001")).status_code == 403
    assert cliente.get("/api/dsh/painel", headers=token_de("ALM-0001")).status_code == 200


# ---------------------------------------------------------------- metas, perdas e planilhas


def test_meta_gravada_de_novo_atualiza(cliente, token_de, dsh, sessao):
    h = token_de("GES-0001")
    corpo = {"data": "2026-08-15", "turno_id": dsh["turno"][0], "modelo_id": dsh["modelo"][0], "quantidade": 100}
    assert cliente.put("/api/dsh/metas", headers=token_de("OPE-0001"), json=corpo).status_code == 403
    primeira = cliente.put("/api/dsh/metas", headers=h, json=corpo).json()
    segunda = cliente.put("/api/dsh/metas", headers=h, json={**corpo, "quantidade": 120}).json()
    assert primeira["id"] == segunda["id"] and segunda["quantidade"] == 120  # RN09
    assert len(cliente.get("/api/dsh/metas", headers=h, params={"de": "2026-08-15"}).json()) == 1
    assert cliente.delete(f"/api/dsh/metas/{segunda['id']}", headers=h).status_code == 204


def test_perdas(cliente, token_de, dsh, sessao):
    h = token_de("GES-0001")
    tipo = sessao.scalar(select(TipoPerda).where(TipoPerda.nome == "Componente danificado"))
    corpo = {"data": "2026-08-15", "turno_id": dsh["turno"][0], "estacao_id": dsh["estacao"][1],
             "modelo_id": dsh["modelo"][0], "tipo_perda_id": tipo.id, "quantidade": 3}
    assert cliente.post("/api/dsh/perdas", headers=h, json={**corpo, "quantidade": 0}).status_code == 422  # RN07
    assert cliente.post("/api/dsh/perdas", headers=h, json={**corpo, "data": "2026-08-17"}).status_code == 422  # futuro
    assert cliente.post("/api/dsh/perdas", headers=h, json=corpo).status_code == 201
    p = painel(cliente, h)
    assert p["perdas"] == {"total": 3, "por_tipo": [{"rotulo": "Componente danificado", "quantidade": 3}]}
    assert painel(cliente, h, turno_id=dsh["turno"][1])["perdas"]["total"] == 0


def test_importacao_csv_tudo_ou_nada(cliente, token_de, dsh):
    h = token_de("GES-0001")
    ruim = ("data;turno;estação;modelo;tipo;quantidade;observacao\n"
            "15/08/2026;1º turno;Montagem final;AMT N14;Componente danificado;2;ok\n"
            "2026-08-15;3º turno;Montagem Final;N16-I7-16-512;Material descartado;0;\n")
    r = cliente.post("/api/dsh/importacao/perdas", headers=h, json={"conteudo": ruim}).json()
    assert r["importadas"] == 0 and r["linhas_lidas"] == 2
    assert [(e["linha"], e["coluna"]) for e in r["erros"]] == [(3, "turno"), (3, "quantidade")]
    assert cliente.get("/api/dsh/perdas", headers=h, params={"de": "2026-08-15"}).json() == []

    bom = ruim.replace("3º turno", "2º turno").replace(";0;", ";4;")
    r = cliente.post("/api/dsh/importacao/perdas", headers=h, json={"conteudo": "﻿" + bom}).json()
    assert r == {"linhas_lidas": 2, "importadas": 2, "erros": []}
    perdas = cliente.get("/api/dsh/perdas", headers=h, params={"de": "2026-08-15"}).json()
    assert sorted(p["quantidade"] for p in perdas) == [2, 4] and {p["origem"] for p in perdas} == {"csv"}

    metas = "data,turno,modelo,quantidade\n2026-08-15,1º turno,AMT N14,50\n2026-08-15,1 turno,AMT N14,60\n"
    r = cliente.post("/api/dsh/importacao/metas", headers=h, json={"conteudo": metas}).json()
    assert r["erros"][0]["coluna"] == "turno"
    repetida = "data,turno,modelo,quantidade\n2026-08-15,1º turno,AMT N14,50\n2026-08-15,1º turno,amt n14,60\n"
    r = cliente.post("/api/dsh/importacao/metas", headers=h, json={"conteudo": repetida}).json()
    assert "RN09" in r["erros"][0]["mensagem"]

    sem_coluna = cliente.post("/api/dsh/importacao/metas", headers=h, json={"conteudo": "data;modelo\n2026-08-15;X\n"})
    assert sem_coluna.status_code == 422 and "turno" in sem_coluna.text
    modelo = cliente.get("/api/dsh/importacao/perdas/modelo", headers=h)
    assert modelo.status_code == 200 and modelo.text.startswith("﻿data;turno;estacao")


# ---------------------------------------------------------------- configuração


def test_limites_do_semaforo(cliente, token_de, dsh, sessao):
    h = token_de("GES-0001")
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=96, reprovadas=4)
    assert painel(cliente, h)["indice_defeitos"]["semaforo"] == "amarelo"  # 4% entre 2 e 5

    invertido = cliente.put("/api/dsh/limites/indice_defeitos", headers=h, json={"limite_verde": 5, "limite_amarelo": 3})
    assert invertido.status_code == 422 and "menor é melhor" in invertido.text
    assert cliente.put("/api/dsh/limites/indice_defeitos", headers=h, json={"limite_verde": 4, "limite_amarelo": 8}).status_code == 200
    assert painel(cliente, h)["indice_defeitos"]["semaforo"] == "verde"
    assert cliente.put("/api/dsh/limites/indice_defeitos", headers=token_de("OPE-0001"),
                       json={"limite_verde": 4, "limite_amarelo": 8}).status_code == 403


def test_turnos_e_tipos_de_perda(cliente, token_de, dsh):
    h = token_de("GES-0001")
    sobreposto = cliente.put(f"/api/dsh/turnos/{dsh['turno'][0]}", headers=h,
                             json={"nome": "1º turno", "hora_inicio": "06:00", "hora_fim": "15:00"})
    assert sobreposto.status_code == 409
    ok = cliente.put(f"/api/dsh/turnos/{dsh['turno'][0]}", headers=h,
                     json={"nome": "1º turno", "hora_inicio": "05:00", "hora_fim": "14:00"}).json()
    assert ok["duracao_min"] == 540

    novo = cliente.post("/api/dsh/tipos-perda", headers=h, json={"nome": "Peça riscada"}).json()
    assert cliente.post("/api/dsh/tipos-perda", headers=h, json={"nome": "peca riscada"}).status_code == 409
    cliente.patch(f"/api/dsh/tipos-perda/{novo['id']}", headers=h, json={"ativo": False})
    nomes_operador = [t["nome"] for t in cliente.get("/api/dsh/opcoes", headers=token_de("OPE-0001")).json()["tipos_perda"]]
    assert "Peça riscada" not in nomes_operador
    assert cliente.get("/api/dsh/opcoes", headers=token_de("OPE-0001")).json()["permissoes"] == {"lancar": False, "configurar": False}


def test_historico_de_producao(cliente, token_de, dsh, sessao):
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=9, reprovadas=1)
    passagens(sessao, dsh, manaus(DIA + timedelta(days=1), 15), aprovadas=4, modelo=1)
    meta(sessao, dsh, 20)
    r = cliente.get("/api/dsh/historico/producao", headers=token_de("OPE-0001"),
                    params={"de": "2026-08-15", "ate": "2026-08-16"}).json()
    assert [(l["data"], l["turno"], l["modelo"], l["realizada"], l["meta"], l["atendimento_meta"]) for l in r] == [
        ("2026-08-16", "2º turno", "AMT N16", 4, 0, None),
        ("2026-08-15", "1º turno", "AMT N14", 10, 20, 50.0),
    ]


# ---------------------------------------------------------------- abas por setor


def test_aba_producao_lead_time_e_etapas(cliente, token_de, dsh, sessao):
    # N14 começou às 06:00 e chegou na Expedição às 12:00 (6 h); N16 segue em Teste Funcional (FCT).
    sessao.execute(insert(Passagem), [{"producao_id": dsh["producao"][0], "etapa_id": dsh["etapa"]["Expedição"],
                                       "usuario_id": dsh["u"]["ope"].id, "registrada_em": manaus(DIA, 12), "origem": "MANUAL"}])
    sessao.get(Producao, dsh["producao"][0]).etapa_id = dsh["etapa"]["Expedição"]
    sessao.get(Producao, dsh["producao"][1]).etapa_id = dsh["etapa"]["Teste Funcional (FCT)"]
    sessao.commit()
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=9, reprovadas=1)
    meta(sessao, dsh, 20)

    p = painel(cliente, token_de("GES-0001"))
    assert p["lead_time"] == {"minutos": 360, "expedidos": 1, "por_modelo": [{"modelo": "AMT N14", "minutos": 360, "expedidos": 1}]}
    assert p["em_producao"]["total"] == 1
    assert {e["rotulo"]: e["quantidade"] for e in p["em_producao"]["por_etapa"]}["Teste Funcional (FCT)"] == 1
    assert "Expedição" not in [e["rotulo"] for e in p["em_producao"]["por_etapa"]]
    # 10 dos lançamentos + o N14 que chegou na Expedição (passou do OQC: aprovado).
    assert [(l["turno_id"], l["modelo"], l["realizada"], l["meta"]) for l in p["producao_por_turno"]] == [
        (dsh["turno"][0], "AMT N14", 11, 20)]
    ppb = p["conformidade_ppb"]
    assert (ppb["unidades_expedidas"], ppb["unidades_conformes_ltai"], ppb["rastreabilidade_completa_pct"]) == (1, 0, 0.0)
    filtrado = painel(cliente, token_de("GES-0001"), modelo_id=dsh["modelo"][1])
    assert filtrado["lead_time"]["minutos"] is None and filtrado["em_producao"]["total"] == 1


def test_aba_qualidade(cliente, token_de, dsh, sessao):
    produto = Produto(numero_serie="AMT-000001", modelo="AMT N14")
    sessao.add(produto)
    sessao.commit()
    tipo = sessao.scalar(select(TipoDefeito))
    for hora, classificacao, status in ((9, "CRITICO", "ABERTA"), (10, "CRITICO", "RESOLVIDA"), (11, "MENOR", "EM_ANALISE")):
        sessao.add(Ocorrencia(ocorrida_em=manaus(DIA, hora), classificacao=classificacao, situacao_produto="REPROVADO",
                              status=status, observacao="x", acao_realizada="y", produto_id=produto.id,
                              estacao_id=dsh["estacao"][0], tipo_defeito_id=tipo.id, equipamento_id=dsh["maquina"],
                              responsavel_id=dsh["u"]["ges"].id))
    sessao.commit()

    q = painel(cliente, token_de("GES-0001"))["qualidade"]
    assert (q["ocorrencias"], q["abertas"], q["em_analise"], q["resolvidas"]) == (3, 1, 1, 1)
    assert (q["criticas"], q["criticas_pendentes"]) == (2, 1)
    assert q["por_tipo"] == [{"rotulo": "Tela", "quantidade": 3}]
    assert q["por_dia"] == [{"data": "2026-08-15", "quantidade": 3}]
    assert [c["status"] for c in q["criticas_recentes"]] == ["RESOLVIDA", "ABERTA"]  # mais recente primeiro
    assert q["criticas_recentes"][0]["numero_serie"] == "AMT-000001"


def test_aba_manutencao(cliente, token_de, dsh, sessao):
    c = chamado(sessao, dsh, manaus(DIA, 8), fim=manaus(DIA, 9, 25), downtime=85)
    c.data_hora_inicio_atendimento = manaus(DIA, 8, 10)
    c.causa_raiz = "Desgaste mecânico"
    sessao.commit()

    m = painel(cliente, token_de("TEC-2001"))["manutencao"]
    assert (m["mttr_minutos"], m["mtta_minutos"]) == (75.0, 10.0)
    # 1 máquina × 1 dia × 2 turnos de 8 h = 960 min programados; 85 parados.
    assert m["disponibilidade"] == 91.15
    assert m["mtbf_minutos"] == 875.0
    assert (m["chamados"], m["chamados_ativos"]) == (1, 0)
    assert m["por_setor"] == [{"setor": "Testes Funcionais", "minutos": 85, "paradas": 1}]
    assert m["por_maquina"][0] | {"nome": None} == {"maquina": "TEST-02", "nome": None, "setor": "Testes Funcionais",
                                                    "minutos": 85, "paradas": 1, "parada_agora": False}
    assert m["por_dia"] == [{"data": "2026-08-15", "minutos": 85}]
    assert m["por_causa"] == [{"rotulo": "Desgaste mecânico", "quantidade": 1}]

    vazio = painel(cliente, token_de("TEC-2001"), de="2026-08-01", ate="2026-08-01")["manutencao"]
    assert (vazio["mttr_minutos"], vazio["mtbf_minutos"], vazio["disponibilidade"]) == (None, None, 100.0)


def test_aba_materiais(cliente, token_de, dsh, sessao):
    bateria = Componente(sku="BAT-45WH", nome="Bateria 45 Wh", estoque=4)
    tela = Componente(sku="LCD-156-FHD", nome="Tela 15,6", estoque=200)
    sessao.add_all([bateria, tela])
    sessao.commit()
    ges = dsh["u"]["ges"].id
    pedido_bateria = Solicitacao(producao_id=dsh["producao"][0], componente_id=bateria.id, quantidade=18, status="PENDENTE",
                                 criado_por_id=ges, criada_em=manaus(DIA, 7))
    pedido_tela = Solicitacao(producao_id=dsh["producao"][0], componente_id=tela.id, quantidade=10, status="PARCIAL",
                              criado_por_id=ges, criada_em=manaus(DIA, 7))
    sessao.add_all([pedido_bateria, pedido_tela])
    sessao.commit()
    sessao.add(Baixa(solicitacao_id=pedido_tela.id, usuario_id=ges, quantidade=4, registrada_em=manaus(DIA, 10)))
    sessao.commit()

    m = painel(cliente, token_de("GES-0001"))["materiais"]
    assert (m["pendentes"], m["parciais"], m["producoes_com_pendencia"]) == (1, 1, 1)
    assert (m["baixas"], m["unidades_baixadas"]) == (1, 4)
    assert m["estoque_critico"] == [{"sku": "BAT-45WH", "nome": "Bateria 45 Wh", "estoque": 4, "pedido": 18, "insuficiente": True}]
    assert [(p["sku"], p["quantidade"], p["insuficiente"]) for p in m["pendencias_por_componente"]] == [
        ("BAT-45WH", 18, True), ("LCD-156-FHD", 6, False)]
    outro = painel(cliente, token_de("GES-0001"), modelo_id=dsh["modelo"][1])["materiais"]
    assert (outro["pendentes"], outro["baixas"], outro["pendencias_por_componente"]) == (0, 0, [])


# ---------------------------------------------------------------- meta das OPs (sem cadastro duplicado)


def op(sessao, dsh, quantidade, *, dia=DIA, turno=0, modelo=0, status="EM_PRODUCAO", codigo=None) -> OrdemProducao:
    o = OrdemProducao(codigo_op=codigo or f"OP-T-{quantidade}-{turno}-{modelo}-{status}", modelo_id=dsh["modelo"][modelo],
                      quantidade_meta=quantidade, status_op=status, data_planejada=dia,
                      turno_id=dsh["turno"][turno] if turno is not None else None, criado_em=AGORA, atualizado_em=AGORA)
    sessao.add(o)
    sessao.commit()
    return o


def test_meta_vem_da_op_e_a_manual_completa(cliente, token_de, dsh, sessao):
    meta(sessao, dsh, 1500)                              # manual do 1º turno, N14: a OP planejada substitui
    meta(sessao, dsh, 300, turno=1)                      # manual do 2º turno: não tem OP, vale
    op(sessao, dsh, 800, codigo="OP-A")
    op(sessao, dsh, 400, codigo="OP-B")                  # duas OPs no mesmo dia, turno e modelo: somam
    op(sessao, dsh, 999, status="CANCELADA", codigo="OP-C")
    op(sessao, dsh, 50, turno=None, codigo="OP-D")       # sem turno: não vira meta
    passagens(sessao, dsh, manaus(DIA, 10), aprovadas=600)

    p = painel(cliente, token_de("GES-0001"))
    assert p["producao"]["meta"] == 1500                 # 800 + 400 (OPs) + 300 (manual do 2º turno)
    assert [(l["turno"], l["meta"], l["meta_origem"]) for l in p["producao_por_turno"]] == [
        ("2º turno", 300, "manual"), ("1º turno", 1200, "OP")]
    assert p["producao_por_turno"][1]["atendimento_meta"] == 50.0


def test_op_com_turno_exige_data_e_turno_existente(cliente, token_de, dsh, sessao):
    comp = Componente(sku="SSD-256", nome="SSD 256 GB", estoque=100)
    sessao.add(comp)
    sessao.commit()
    sessao.add(ModeloComponente(modelo_id=dsh["modelo"][0], componente_id=comp.id, quantidade=1))
    sessao.commit()
    h = token_de("ADM-0001")
    opcoes = cliente.get("/api/ras/opcoes", headers=h).json()
    assert [t["nome"] for t in opcoes["turnos"]] == ["1º turno", "2º turno"]
    base = {"modelo_id": dsh["modelo"][0], "quantidade_meta": 2}
    sem_data = cliente.post("/api/ras/ordens", headers=h, json={**base, "turno_id": dsh["turno"][0]})
    assert sem_data.status_code == 422 and "data planejada" in sem_data.text
    assert cliente.post("/api/ras/ordens", headers=h,
                        json={**base, "turno_id": 9999, "data_planejada": "2026-08-15"}).status_code == 422
    ok = cliente.post("/api/ras/ordens", headers=h, json={**base, "turno_id": dsh["turno"][0], "data_planejada": "2026-08-15"})
    assert ok.status_code == 201, ok.text
    assert painel(cliente, h)["producao"]["meta"] == 2


# ---------------------------------------------------------------- dados das outras áreas


def test_ordens_e_motivos_de_reprovacao(cliente, token_de, dsh, sessao):
    o = op(sessao, dsh, 4, codigo="OP-ANDAMENTO")
    unidades = novos_notebooks(sessao, dsh, 4)
    for pid, etapa in zip(unidades, ["Embalagem", "Expedição", "Burn-in", "Em Diagnóstico e Reparo"]):
        u = sessao.get(Producao, pid)
        u.ordem_producao_id, u.etapa_id = o.id, dsh["etapa"][etapa]
    for motivo in ("Tela sem imagem", "Tela sem imagem", "Teclado falhando"):
        sessao.add(NaoConformidade(producao_id=unidades[3], usuario_id=dsh["u"]["ope"].id, descricao_falha="x",
                                   motivo_reprovacao=motivo, registrada_em=manaus(DIA, 10)))
    sessao.commit()

    p = painel(cliente, token_de("GES-0001"))
    (linha,) = p["ordens"]["lista"]
    assert (linha["codigo"], linha["aprovadas"], linha["em_linha"], linha["reparo"], linha["progresso"]) == (
        "OP-ANDAMENTO", 2, 1, 1, 50.0)
    assert p["ordens"]["abertas"] == 1 and p["ordens"]["por_status"]["EM_PRODUCAO"] == 1
    assert p["reprovacoes_por_motivo"] == [{"rotulo": "Tela sem imagem", "quantidade": 2},
                                           {"rotulo": "Teclado falhando", "quantidade": 1}]
    assert painel(cliente, token_de("GES-0001"), modelo_id=dsh["modelo"][1])["reprovacoes_por_motivo"] == []


def test_bancada_mrb_e_8d(cliente, token_de, dsh, sessao):
    produto = Produto(numero_serie="AMT-000001", modelo="AMT N14")
    sessao.add(produto)
    sessao.commit()
    tipo = sessao.scalar(select(TipoDefeito))
    ocs = []
    for _ in range(3):
        oc = Ocorrencia(ocorrida_em=manaus(DIA, 8), classificacao="CRITICO", situacao_produto="REPROVADO", status="ABERTA",
                        observacao="x", acao_realizada="y", oculta=False, produto_id=produto.id,
                        estacao_id=dsh["estacao"][0], tipo_defeito_id=tipo.id, equipamento_id=dsh["maquina"],
                        responsavel_id=dsh["u"]["ges"].id)
        sessao.add(oc)
        ocs.append(oc)
    sessao.commit()
    pid = dsh["producao"][0]
    tec = dsh["u"]["tec"].id
    sessao.add_all([
        LaudoReparo(ocorrencia_id=ocs[0].id, producao_id=pid, tecnico_reparo_id=tec, iniciado_em=manaus(DIA, 9),
                    concluido_em=manaus(DIA, 9, 40), causa_defeito="COMPONENTE_DEFEITUOSO", parecer_reparo="ENVIAR_RETESTE",
                    diagnostico_defeito="d", acao_reparo="a", retestado_em=manaus(DIA, 10), resultado_reteste="APROVADO"),
        LaudoReparo(ocorrencia_id=ocs[1].id, producao_id=pid, tecnico_reparo_id=tec, iniciado_em=manaus(DIA, 11),
                    concluido_em=manaus(DIA, 11, 20), causa_defeito="PROCESSO_MONTAGEM", parecer_reparo="ENVIAR_RETESTE",
                    diagnostico_defeito="d", acao_reparo="a"),
        LaudoReparo(ocorrencia_id=ocs[2].id, producao_id=pid, tecnico_reparo_id=tec, iniciado_em=manaus(DIA, 12),
                    diagnostico_defeito="", acao_reparo=""),
        DecisaoMRB(ocorrencia_id=ocs[0].id, producao_id=pid, engenheiro_id=dsh["u"]["adm"].id, decisao="APROVAR_SCRAP",
                   justificativa_tecnica="j", componentes_aproveitados_json="[]", decidido_em=manaus(DIA, 13)),
    ])
    plano = PlanoAcao(ocorrencia_id=ocs[0].id, engenheiro_id=dsh["u"]["adm"].id, acao_contencao_d3="c",
                      causa_raiz_6m="MATERIAL", cinco_porques="p", status="EM_ANDAMENTO", criado_em=manaus(DIA, 8))
    sessao.add(plano)
    sessao.commit()
    sessao.add_all([
        Acao5W2H(plano_id=plano.id, o_que="Trocar fornecedor do LCD", por_que="p", onde="o", como="c",
                 quem_id=dsh["u"]["ges"].id, quando=manaus(DIA, 10), status="PENDENTE"),
        Acao5W2H(plano_id=plano.id, o_que="Treinar montadores", por_que="p", onde="o", como="c",
                 quem_id=dsh["u"]["ges"].id, quando=AGORA + timedelta(days=3), status="EM_EXECUCAO"),
    ])
    sessao.commit()

    b = painel(cliente, token_de("GES-0001"))["bancada"]
    assert (b["reparos_concluidos"], b["tempo_medio_reparo_min"], b["reteste_aprovados"]) == (2, 30, 1)
    assert (b["na_bancada_agora"], b["aguardando_reteste_agora"]) == (1, 1)
    assert b["mrb_decisoes"] == [{"rotulo": "APROVAR_SCRAP", "quantidade": 1}]
    assert (b["planos_8d_abertos"], b["acoes_5w2h_pendentes"], b["total_acoes_atrasadas"]) == (1, 2, 1)
    assert b["acoes_5w2h_atrasadas"][0]["o_que"] == "Trocar fornecedor do LCD"
    assert b["acoes_5w2h_atrasadas"][0]["dias_atraso"] == 1
    q = painel(cliente, token_de("GES-0001"))["qualidade"]
    assert q["por_maquina"] == [{"rotulo": "TEST-02 · Testador 02", "quantidade": 3}]


def test_preventivas_mro_tpm_e_reposicao(cliente, token_de, dsh, sessao):
    sessao.add_all([
        PlanoPreventiva(equipamento_id=dsh["maquina"], nome="Limpeza das sondas", periodicidade_dias=7,
                        proxima_execucao_em=AGORA - timedelta(days=2), criado_por_id=dsh["u"]["tec"].id),
        PlanoPreventiva(equipamento_id=dsh["maquina"], nome="Calibração", periodicidade_dias=30,
                        proxima_execucao_em=AGORA + timedelta(days=3), criado_por_id=dsh["u"]["tec"].id),
        Peca(codigo_peca="SONDA-ICT", nome="Sonda do ICT", estoque_atual=1, estoque_minimo=5),
        Peca(codigo_peca="FUSIVEL", nome="Fusível", estoque_atual=10, estoque_minimo=5),
        ChecklistTPM(estacao_id=dsh["estacao"][0], equipamento_id=dsh["maquina"], operador_id=dsh["u"]["ope"].id,
                     pulseira_esd_ok=False, aterramento_bancada_ok=True, organizacao_5s_ok=True,
                     instrumentos_calibrados_ok=True, status="ANOMALIA_DETECTADA", observacao="Pulseira aberta",
                     registrado_em=manaus(DIA, 6, 10)),
        ChecklistTPM(estacao_id=dsh["estacao"][1], operador_id=dsh["u"]["ope"].id, pulseira_esd_ok=True,
                     aterramento_bancada_ok=True, organizacao_5s_ok=True, instrumentos_calibrados_ok=True,
                     status="APROVADO", registrado_em=manaus(DIA, 14, 10)),
    ])
    comp = Componente(sku="LCD-156", nome="Tela 15,6", estoque=3)
    sessao.add(comp)
    sessao.commit()
    sessao.add(Solicitacao(componente_id=comp.id, quantidade=40, status="PENDENTE", motivo_solicitacao="REPOSICAO_ESTOQUE",
                           criado_por_id=dsh["u"]["alm"].id, criada_em=AGORA))
    sessao.commit()

    p = painel(cliente, token_de("GES-0001"))
    mp = p["manutencao_planejada"]
    assert mp["preventivas_ativas"] == 2 and mp["preventivas_proximos_7_dias"] == 1
    assert [(v["plano"], v["maquina"], v["dias_atraso"]) for v in mp["preventivas_vencidas"]] == [
        ("Limpeza das sondas", "TEST-02", 2)]
    assert [(x["codigo"], x["estoque"], x["minimo"]) for x in mp["pecas_abaixo_minimo"]] == [("SONDA-ICT", 1.0, 5.0)]
    assert (mp["tpm_checklists"], mp["tpm_anomalias"]) == (2, 1)
    assert mp["tpm_anomalias_recentes"][0]["estacao"] == "Teste Funcional"
    assert painel(cliente, token_de("GES-0001"), turno_id=dsh["turno"][1])["manutencao_planejada"]["tpm_checklists"] == 1
    assert p["reposicao"] == {"itens_abertos": 1, "pedidos_abertos": 1, "unidades_pendentes": 40}
    assert p["materiais"]["pendentes"] == 0  # reposição não é falta de material na linha


def test_quadro_hora_a_hora_ignora_fora_dos_dois_turnos(cliente, token_de, dsh, sessao):
    passagens(sessao, dsh, manaus(DIA, 5, 30), aprovadas=3)   # fora dos turnos
    passagens(sessao, dsh, manaus(DIA, 8, 0), aprovadas=1)    # 1º turno
    passagens(sessao, dsh, manaus(DIA, 15, 0), reprovadas=1)  # 2º turno
    passagens(sessao, dsh, manaus(DIA, 22, 30), aprovadas=4)  # fora dos turnos

    quadro = painel(cliente, token_de("OPE-0001"))["quadro_hora_a_hora"]
    assert [h["hora"] for h in quadro] == [f"{h:02d}:00" for h in range(6, 22)]
    assert {h["turno"] for h in quadro} == {"1º turno", "2º turno"}
    assert sum(h["realizada"] for h in quadro) == 2


def test_demo_ensure_turno_atual_mantem_apenas_dois_turnos(sessao, monkeypatch):
    from datetime import time
    from app.modulos.demo import servico as demo_servico

    monkeypatch.setattr(tempo, "agora", lambda: manaus(DIA, 3, 0))
    t_madrugada = demo_servico._ensure_turno_atual(sessao)
    assert t_madrugada.nome == "1º turno"

    monkeypatch.setattr(tempo, "agora", lambda: manaus(DIA, 23, 0))
    t_noturno = demo_servico._ensure_turno_atual(sessao)
    assert t_noturno.nome == "2º turno"

    turnos = list(sessao.scalars(select(Turno).order_by(Turno.hora_inicio)))
    assert [(t.nome, t.hora_inicio, t.hora_fim) for t in turnos] == [
        ("1º turno", time(6, 0), time(14, 0)),
        ("2º turno", time(14, 0), time(22, 0)),
    ]


def test_reparo_resolver_turno_cria_apenas_dois_turnos_padrao(sessao):
    from datetime import time
    from app.modulos.qualidade.reparo import _resolver_turno_e_tipo_perda

    turno_id, _ = _resolver_turno_e_tipo_perda(sessao, manaus(DIA, 23, 0), "Componente Defeituoso (Reparo)")
    turnos = list(sessao.scalars(select(Turno).order_by(Turno.hora_inicio)))
    assert [(t.nome, t.hora_inicio, t.hora_fim) for t in turnos] == [
        ("1º turno", time(6, 0), time(14, 0)),
        ("2º turno", time(14, 0), time(22, 0)),
    ]
    assert turno_id == turnos[1].id


def _carregar_migracao_0014():
    import importlib.util
    from pathlib import Path

    caminho = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0014_dsh_padronizar_dois_turnos.py"
    spec = importlib.util.spec_from_file_location("mig_0014", caminho)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_migracao_0014_nao_insere_em_banco_vazio(sessao):
    mig = _carregar_migracao_0014()
    mig.padronizar_dois_turnos(sessao.connection())
    assert sessao.scalars(select(Turno)).all() == []


def test_migracao_0014_remove_turnos_extras_e_reaponta_registros(sessao, dsh):
    from datetime import time
    from app.modulos.dashboard.modelos import Perda

    mig = _carregar_migracao_0014()
    t1 = sessao.get(Turno, dsh["turno"][0])
    t2 = sessao.get(Turno, dsh["turno"][1])
    t1.hora_inicio = time(5, 0)  # fora do padrão para validar restauração 06:00–14:00

    madrugada = Turno(nome="Turno Madrugada", hora_inicio=time(0, 0), hora_fim=time(6, 0))
    noturno = Turno(nome="Turno Noturno", hora_inicio=time(22, 0), hora_fim=time(23, 59, 59))
    sessao.add_all([madrugada, noturno])
    sessao.flush()

    tipo_perda = sessao.scalar(select(TipoPerda))
    sessao.add_all([
        Meta(data=DIA, turno_id=t1.id, modelo_id=dsh["modelo"][0], quantidade=100,
             registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA),
        Meta(data=DIA, turno_id=madrugada.id, modelo_id=dsh["modelo"][0], quantidade=999,
             registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA),  # conflita com t1
        Meta(data=DIA, turno_id=madrugada.id, modelo_id=dsh["modelo"][1], quantidade=50,
             registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA),
        Meta(data=DIA, turno_id=noturno.id, modelo_id=dsh["modelo"][0], quantidade=80,
             registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA),
        Perda(data=DIA, turno_id=madrugada.id, estacao_id=dsh["estacao"][0], modelo_id=dsh["modelo"][0],
              tipo_perda_id=tipo_perda.id, quantidade=2, registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA),
        Perda(data=DIA, turno_id=noturno.id, estacao_id=dsh["estacao"][0], modelo_id=dsh["modelo"][0],
              tipo_perda_id=tipo_perda.id, quantidade=3, registrado_por_id=dsh["u"]["ges"].id, registrado_em=AGORA),
        OrdemProducao(codigo_op="OP-MIG-M", modelo_id=dsh["modelo"][0], quantidade_meta=10, status_op="EM_PRODUCAO",
                      data_planejada=DIA, turno_id=madrugada.id, criado_em=AGORA, atualizado_em=AGORA),
        OrdemProducao(codigo_op="OP-MIG-N", modelo_id=dsh["modelo"][0], quantidade_meta=20, status_op="EM_PRODUCAO",
                      data_planejada=DIA, turno_id=noturno.id, criado_em=AGORA, atualizado_em=AGORA),
    ])
    sessao.commit()

    mig.padronizar_dois_turnos(sessao.connection())
    sessao.commit()
    sessao.expire_all()

    turnos = list(sessao.scalars(select(Turno).order_by(Turno.hora_inicio)))
    assert [(t.nome, t.hora_inicio, t.hora_fim) for t in turnos] == [
        ("1º turno", time(6, 0), time(14, 0)),
        ("2º turno", time(14, 0), time(22, 0)),
    ]

    metas_dia = list(sessao.scalars(select(Meta).where(Meta.data == DIA).order_by(Meta.turno_id, Meta.modelo_id)))
    assert [(m.turno_id, m.modelo_id, m.quantidade) for m in metas_dia] == [
        (t1.id, dsh["modelo"][0], 100),
        (t1.id, dsh["modelo"][1], 50),
        (t2.id, dsh["modelo"][0], 80),
    ]
    assert sessao.scalar(select(OrdemProducao.turno_id).where(OrdemProducao.codigo_op == "OP-MIG-M")) == t1.id
    assert sessao.scalar(select(OrdemProducao.turno_id).where(OrdemProducao.codigo_op == "OP-MIG-N")) == t2.id
    perdas_migradas = list(sessao.scalars(select(Perda).order_by(Perda.quantidade)))
    assert [(p.turno_id, p.quantidade) for p in perdas_migradas] == [(t1.id, 2), (t2.id, 3)]
