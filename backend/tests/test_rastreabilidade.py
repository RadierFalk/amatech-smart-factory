"""Testes do módulo de Rastreabilidade (/api/ras).

Portam as regras de rastreabilidade/tests (número de série, etapas, reprovação com não conformidade, fluxo de
materiais com estoque, máquinas por chave) e cobrem as permissões por persona e o elo com a Qualidade.
"""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core import tempo
from app.core.rbac import Perfil
from app.modulos.manutencao.modelos import Equipamento
from app.modulos.qualidade.modelos import Estacao, Produto, TipoDefeito
from app.modulos.rastreabilidade.constantes import ETAPAS_PADRAO
from app.modulos.rastreabilidade.materiais import quantidade_a_repor
from app.modulos.rastreabilidade.modelos import Componente, Etapa, Modelo, ModeloComponente, NaoConformidade, Passagem

AGORA = datetime(2026, 11, 12, 2, 30, tzinfo=UTC)  # 22:30 de 11/11 em Manaus
CHAVE = {"X-API-Key": "amatech-iot-demo"}


@pytest.fixture
def ras(sessao, criar_usuario, monkeypatch):
    monkeypatch.setattr(tempo, "agora", lambda: AGORA)
    u = {
        "adm": criar_usuario("ADM-0001", Perfil.ADMINISTRADOR, nome="Ana"),
        "ges": criar_usuario("GES-0001", Perfil.SUPERVISOR, nome="Orlando"),
        "pcp": criar_usuario("PCP-0001", Perfil.PCPM, nome="Paulo"),
        "alm": criar_usuario("ALM-0001", Perfil.ALMOXARIFE, nome="Carlos"),
        "ali": criar_usuario("ALI-0001", Perfil.ALIMENTADOR, nome="Aline"),
        "lid": criar_usuario("LID-0001", Perfil.LIDER, nome="Lucas"),
        "ope": criar_usuario("OPE-0001", Perfil.OPERADOR, nome="João"),
        "qua": criar_usuario("QUA-0001", Perfil.INSPETOR, nome="Maria"),
        "rep": criar_usuario("REP-0001", Perfil.REPARADOR, nome="Renato"),
        "eng": criar_usuario("ENG-0001", Perfil.ENGENHEIRO, nome="Eduardo"),
        "tec": criar_usuario("TEC-2001", Perfil.TECNICO, nome="João Lima"),
        "svc": criar_usuario("SVC-INTEGRACAO", Perfil.OPERADOR, ativo=False, nome="Integração"),
    }
    etapas = {nome: Etapa(nome=nome, ordem=ordem) for nome, ordem in ETAPAS_PADRAO}
    cpu = Componente(sku="CPU-I5-12", nome="Processador i5", estoque=10)
    ram = Componente(sku="RAM-8G-D4", nome="Memória 8GB", estoque=3)
    modelo = Modelo(codigo="N14-I5-8-256", nome="AMT N14", meta=600)
    modelo.componentes = [ModeloComponente(componente=cpu, quantidade=1), ModeloComponente(componente=ram, quantidade=2)]
    sessao.add_all([*etapas.values(), cpu, ram, modelo])
    sessao.commit()
    return {"u": u, "etapa": {n: e.id for n, e in etapas.items()}, "cpu": cpu.id, "ram": ram.id, "modelo": modelo.id}


def nova_producao(cliente, h, ras, **extra):
    payload = {"modelo_id": ras["modelo"], "golden_sample": True, **extra}
    r = cliente.post("/api/ras/producoes", headers=h, json=payload)
    if r.status_code == 403:
        from tests.conftest import SENHA
        if "responsavel_id" not in extra:
            r_me = cliente.get("/api/auth/me", headers=h)
            if r_me.status_code == 200:
                payload["responsavel_id"] = r_me.json()["id"]
        r_adm = cliente.post("/api/auth/login", json={"matricula": "ADM-0001", "senha": SENHA})
        h_adm = {"Authorization": f"Bearer {r_adm.json()['access_token']}"}
        r = cliente.post("/api/ras/producoes", headers=h_adm, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def mudar(cliente, h, producao_id, etapa_id, **extra):
    return cliente.post(f"/api/ras/producoes/{producao_id}/etapa", headers=h, json={"etapa_id": etapa_id, **extra})


# ---------------------------------------------------------------- permissões


def test_permissoes_por_persona(cliente, token_de, ras):
    esperado = {
        "ADM-0001": dict(producao=True, excluir_producao=True, solicitar=True, baixar=True, componentes=True, modelos_etapas=True),
        "GES-0001": dict(producao=True, excluir_producao=True, solicitar=True, baixar=False, componentes=True, modelos_etapas=True),
        "LID-0001": dict(producao=True, excluir_producao=False, solicitar=False, baixar=False, componentes=False, modelos_etapas=False),
        "OPE-0001": dict(producao=False, excluir_producao=False, solicitar=True, baixar=False, componentes=False, modelos_etapas=False),
        "QUA-0001": dict(producao=True, excluir_producao=False, solicitar=False, baixar=False, componentes=False, modelos_etapas=False),
        "ALM-0001": dict(producao=False, excluir_producao=False, solicitar=True, baixar=True, componentes=True, modelos_etapas=False),
    }
    for matricula, perm in esperado.items():
        r = cliente.get("/api/ras/opcoes", headers=token_de(matricula))
        assert r.status_code == 200 and r.json()["permissoes"] == perm, matricula
    responsaveis = [p["matricula"] for p in cliente.get("/api/ras/opcoes", headers=token_de("ADM-0001")).json()["responsaveis"]]
    assert "TEC-2001" not in responsaveis and "SVC-INTEGRACAO" not in responsaveis  # sem acesso / inativo
    assert cliente.get("/api/ras/producoes", headers=token_de("TEC-2001")).status_code == 403


# ---------------------------------------------------------------- produção


def test_criar_producao_gera_serie_id_unica_e_primeira_passagem(cliente, token_de, ras, sessao):
    p = nova_producao(cliente, token_de("OPE-0001"), ras)
    assert p["numero_serie"] == f"AMT-{p['id']:06d}"
    assert p["id_unica"] == f"PRD-{p['numero_serie']}-20261111"  # dia da fábrica, não o dia UTC
    assert p["etapa_nome"] == "Em Fila (Kitting)" and p["responsavel_nome"] == "João"
    assert [h["etapa_nome"] for h in p["passagens"]] == ["Em Fila (Kitting)"]
    assert p["proxima_etapa_id"] == ras["etapa"]["SMT"]


def test_almoxarife_nao_cria_producao(cliente, token_de, ras):
    r = cliente.post("/api/ras/producoes", headers=token_de("ALM-0001"), json={"modelo_id": ras["modelo"]})
    assert r.status_code == 403


def test_mudar_etapa_registra_passagem_e_reprovar_exige_falha(cliente, token_de, ras, sessao):
    h = token_de("QUA-0001")
    p = nova_producao(cliente, token_de("OPE-0001"), ras)
    e = ras["etapa"]

    r = mudar(cliente, h, p["id"], e["SMT"], responsavel_id=ras["u"]["ope"].id)
    assert r.status_code == 200 and r.json()["etapa_nome"] == "SMT"
    assert mudar(cliente, h, p["id"], e["SMT"]).status_code == 409  # já está nessa etapa

    sem_falha = mudar(cliente, h, p["id"], e["Reprovado (Triagem)"])
    assert sem_falha.status_code == 422 and "falha" in sem_falha.text

    r = mudar(cliente, h, p["id"], e["Reprovado (Triagem)"], descricao_falha="Tela com pixels mortos", motivo_reprovacao="Defeito de tela")
    d = r.json()
    assert d["etapa_nome"] == "Reprovado (Triagem)"
    assert [x["etapa_nome"] for x in d["passagens"]] == ["Em Fila (Kitting)", "SMT", "Reprovado (Triagem)"]
    assert d["passagens"][-1]["usuario_nome"] == "Maria"
    assert d["nao_conformidades"][0]["motivo_reprovacao"] == "Defeito de tela"
    assert d["proxima_etapa_id"] == e["SMT"]  # de Reprovado (Triagem) volta para a 2ª etapa (retrabalho)


def test_nao_conformidade_sem_mudar_etapa(cliente, token_de, ras):
    p = nova_producao(cliente, token_de("OPE-0001"), ras)
    r = cliente.post(f"/api/ras/producoes/{p['id']}/nao-conformidades", headers=token_de("QUA-0001"),
                     json={"descricao_falha": "Risco na tampa", "motivo_reprovacao": "Estético"})
    assert r.status_code == 201
    assert r.json()["etapa_nome"] == "Em Fila (Kitting)" and len(r.json()["nao_conformidades"]) == 1


def test_busca_e_filtros(cliente, token_de, ras):
    h = token_de("OPE-0001")
    h_lid = token_de("LID-0001")
    a = nova_producao(cliente, h, ras)
    b = nova_producao(cliente, h, ras)
    assert mudar(cliente, h, b["id"], ras["etapa"]["SMT"]).status_code == 403
    assert mudar(cliente, h_lid, b["id"], ras["etapa"]["SMT"]).status_code == 200

    def series(**params):
        return [p["numero_serie"] for p in cliente.get("/api/ras/producoes", headers=h, params=params).json()]

    assert series(busca=a["numero_serie"][-3:]) == [a["numero_serie"]]
    assert series(busca="n14") == [b["numero_serie"], a["numero_serie"]]  # atualizada por último primeiro
    assert series(etapa_id=ras["etapa"]["SMT"]) == [b["numero_serie"]]


def test_excluir_producao(cliente, token_de, ras):
    p = nova_producao(cliente, token_de("OPE-0001"), ras)
    assert cliente.delete(f"/api/ras/producoes/{p['id']}", headers=token_de("OPE-0001")).status_code == 403

    # Uma entrega à linha (solicitação unitária) bloqueia a exclusão.
    sol = cliente.post("/api/ras/solicitacoes", headers=token_de("OPE-0001"),
                       json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 1}).json()
    cliente.post("/api/ras/baixas", headers=token_de("ALM-0001"), json={"solicitacao_id": sol["id"], "quantidade": 1})
    r = cliente.delete(f"/api/ras/producoes/{p['id']}", headers=token_de("GES-0001"))
    assert r.status_code == 409 and "entregas" in r.text

    # O pedido de reposição é do estoque: sobrevive à exclusão do notebook, só perde o vínculo.
    outra = nova_producao(cliente, token_de("OPE-0001"), ras)
    pedido = cliente.post(f"/api/ras/producoes/{outra['id']}/solicitar-materiais", headers=token_de("OPE-0001")).json()
    assert cliente.delete(f"/api/ras/producoes/{outra['id']}", headers=token_de("GES-0001")).status_code == 204
    assert cliente.get(f"/api/ras/producoes/{outra['id']}", headers=token_de("GES-0001")).status_code == 404
    depois = cliente.get(f"/api/ras/pedidos-reposicao/{pedido['pedido_id']}", headers=token_de("ALM-0001")).json()
    assert depois["producao_id"] is None and len(depois["itens"]) == 2


# ---------------------------------------------------------------- materiais


def test_quantidade_a_repor():
    # Estoque projetado, necessidade do notebook -> quanto pedir (o estoque fica acima do limite crítico de 50)
    assert quantidade_a_repor(200, 1) == 0     # sobra: não pede
    assert quantidade_a_repor(51, 1) == 0      # acima do crítico e cobre o notebook
    assert quantidade_a_repor(50, 1) == 2      # no limite crítico: depois de consumir 1, fica com 51
    assert quantidade_a_repor(10, 1) == 42
    assert quantidade_a_repor(60, 70) == 61    # insuficiente mesmo acima do crítico


def test_solicitar_lista_gera_um_pedido_de_reposicao(cliente, token_de, ras):
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)

    # CPU (10) e RAM (3) estão no limite crítico: um único pedido com os dois itens.
    r = cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json()
    assert r["itens"] == 2 and r["com_estoque"] == 0 and r["pedido_id"]
    # De novo: o que já foi pedido conta como estoque a caminho, então nada é pedido outra vez.
    assert cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json() == {
        "pedido_id": None, "itens": 0, "com_estoque": 2}

    pedidos = cliente.get("/api/ras/pedidos-reposicao", headers=alm).json()
    assert len(pedidos) == 1 and pedidos[0]["status"] == "PENDENTE" and pedidos[0]["numero_serie"] == p["numero_serie"]
    itens = {i["sku"]: i for i in pedidos[0]["itens"]}
    assert (itens["CPU-I5-12"]["quantidade"], itens["RAM-8G-D4"]["quantidade"]) == (42, 50)
    assert {i["motivo_solicitacao"] for i in itens.values()} == {"REPOSICAO_ESTOQUE"}


def test_pedido_nao_e_criado_com_estoque_suficiente(cliente, token_de, ras, sessao):
    for cid in (ras["cpu"], ras["ram"]):
        sessao.get(Componente, cid).estoque = 195
    sessao.commit()
    ope = token_de("OPE-0001")
    p = nova_producao(cliente, ope, ras)
    r = cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json()
    assert r == {"pedido_id": None, "itens": 0, "com_estoque": 2}
    assert cliente.get("/api/ras/pedidos-reposicao", headers=token_de("ALM-0001")).json() == []


def test_receber_reposicao_soma_ao_estoque(cliente, token_de, ras, sessao):
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)
    pedido_id = cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json()["pedido_id"]
    itens = {i["sku"]: i for i in cliente.get(f"/api/ras/pedidos-reposicao/{pedido_id}", headers=alm).json()["itens"]}
    ram = itens["RAM-8G-D4"]

    assert cliente.post("/api/ras/baixas", headers=ope, json={"solicitacao_id": ram["id"], "quantidade": 1}).status_code == 403
    b = cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": ram["id"], "quantidade": 10})
    assert b.status_code == 201, b.text
    assert b.json()["tipo"] == "ENTRADA"
    sessao.expire_all()
    assert sessao.get(Componente, ras["ram"]).estoque == 13   # 3 + 10
    pedido = cliente.get(f"/api/ras/pedidos-reposicao/{pedido_id}", headers=alm).json()
    assert pedido["status"] == "PARCIAL"

    excede = cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": ram["id"], "quantidade": 41})
    assert excede.status_code == 409 and "saldo" in excede.text   # saldo do item: 40

    # Alterar ou excluir o recebimento desfaz a entrada.
    bid = b.json()["id"]
    assert cliente.put(f"/api/ras/baixas/{bid}", headers=alm, json={"quantidade": 5}).status_code == 200
    sessao.expire_all()
    assert sessao.get(Componente, ras["ram"]).estoque == 8
    assert cliente.delete(f"/api/ras/baixas/{bid}", headers=alm).status_code == 204
    sessao.expire_all()
    assert sessao.get(Componente, ras["ram"]).estoque == 3

    # Receber o pedido inteiro: cada item soma o seu saldo.
    recebido = cliente.post(f"/api/ras/pedidos-reposicao/{pedido_id}/receber", headers=alm)
    assert recebido.status_code == 200, recebido.text
    assert recebido.json()["status"] == "ATENDIDA"
    sessao.expire_all()
    assert (sessao.get(Componente, ras["cpu"]).estoque, sessao.get(Componente, ras["ram"]).estoque) == (52, 53)
    assert cliente.post(f"/api/ras/pedidos-reposicao/{pedido_id}/receber", headers=alm).status_code == 409


def test_desfazer_recebimento_ja_usado_e_recusado(cliente, token_de, ras, sessao):
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)
    pedido_id = cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json()["pedido_id"]
    ram = next(i for i in cliente.get(f"/api/ras/pedidos-reposicao/{pedido_id}", headers=alm).json()["itens"]
               if i["sku"] == "RAM-8G-D4")
    b = cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": ram["id"], "quantidade": 10}).json()
    sessao.get(Componente, ras["ram"]).estoque = 4   # o que entrou já foi usado
    sessao.commit()
    r = cliente.delete(f"/api/ras/baixas/{b['id']}", headers=alm)
    assert r.status_code == 409 and "já foi usado" in r.text


def test_cancelar_pedido_de_reposicao(cliente, token_de, ras):
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)
    pedido_id = cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json()["pedido_id"]
    cancelado = cliente.post(f"/api/ras/pedidos-reposicao/{pedido_id}/cancelar", headers=ope).json()
    assert cancelado["status"] == "CANCELADA"
    assert cliente.get("/api/ras/pedidos-reposicao", headers=alm, params={"abertos": True}).json() == []
    # Cancelado, o material deixa de contar como a caminho: pedir de novo gera outro pedido.
    assert cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=ope).json()["itens"] == 2


def test_entrega_a_linha_tira_do_estoque(cliente, token_de, ras, sessao):
    """Solicitação unitária (e reparo/perda de linha) continua sendo saída: entregar tira do estoque."""
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)
    s = cliente.post("/api/ras/solicitacoes", headers=ope,
                     json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 2}).json()
    b = cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": s["id"], "quantidade": 1})
    assert b.status_code == 201 and b.json()["tipo"] == "SAIDA"
    sessao.expire_all()
    assert sessao.get(Componente, ras["ram"]).estoque == 2
    assert cliente.delete(f"/api/ras/baixas/{b.json()['id']}", headers=alm).status_code == 204
    sessao.expire_all()
    assert sessao.get(Componente, ras["ram"]).estoque == 3


def test_expedicao_consome_a_lista_do_modelo(cliente, token_de, ras, sessao):
    h = token_de("ADM-0001")
    p = nova_producao(cliente, h, ras)
    expedicao = ras["etapa"]["Expedição"]

    r = mudar(cliente, h, p["id"], expedicao)
    assert r.status_code == 200, r.text
    consumos = {c["sku"]: c["quantidade"] for c in r.json()["consumos"]}
    assert consumos == {"CPU-I5-12": 1, "RAM-8G-D4": 2}
    sessao.expire_all()
    assert (sessao.get(Componente, ras["cpu"]).estoque, sessao.get(Componente, ras["ram"]).estoque) == (9, 1)

    # Sair e voltar para a Expedição não consome de novo.
    mudar(cliente, h, p["id"], ras["etapa"]["Embalagem"])
    assert mudar(cliente, h, p["id"], expedicao).status_code == 200
    sessao.expire_all()
    assert sessao.get(Componente, ras["ram"]).estoque == 1

    # Outro notebook: falta RAM (1 em estoque, precisa 2) -> Expedição recusada e nada é baixado.
    outro = nova_producao(cliente, h, ras)
    recusa = mudar(cliente, h, outro["id"], expedicao)
    assert recusa.status_code == 409 and "RAM-8G-D4" in recusa.text
    sessao.expire_all()
    assert sessao.get(Componente, ras["cpu"]).estoque == 9
    assert cliente.get(f"/api/ras/producoes/{outro['id']}", headers=h).json()["etapa_id"] != expedicao

    # Excluir o notebook expedido devolve o que ele consumiu.
    assert cliente.delete(f"/api/ras/producoes/{p['id']}", headers=token_de("GES-0001")).status_code == 204
    sessao.expire_all()
    assert (sessao.get(Componente, ras["cpu"]).estoque, sessao.get(Componente, ras["ram"]).estoque) == (10, 3)


def test_scrap_tambem_consome_a_lista_do_modelo(cliente, token_de, ras, sessao):
    h = token_de("ADM-0001")
    p = nova_producao(cliente, h, ras)
    r = mudar(cliente, h, p["id"], ras["etapa"]["Scrap"])
    assert r.status_code == 200, r.text
    assert {c["sku"]: c["quantidade"] for c in r.json()["consumos"]} == {"CPU-I5-12": 1, "RAM-8G-D4": 2}
    sessao.expire_all()
    assert (sessao.get(Componente, ras["cpu"]).estoque, sessao.get(Componente, ras["ram"]).estoque) == (9, 1)

    # Sem estoque, o Scrap também é recusado (RAM: 1 em estoque, precisa 2).
    outro = nova_producao(cliente, h, ras)
    recusa = mudar(cliente, h, outro["id"], ras["etapa"]["Scrap"])
    assert recusa.status_code == 409 and "Scrap" in recusa.text and "RAM-8G-D4" in recusa.text


def test_expedicao_nao_desconta_o_que_ja_foi_entregue(cliente, token_de, ras, sessao):
    """Entregas unitárias feitas antes da regra nova já tiraram do estoque: a Expedição só baixa o restante."""
    h, alm = token_de("ADM-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, h, ras)
    s = cliente.post("/api/ras/solicitacoes", headers=h,
                     json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 2}).json()
    cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": s["id"], "quantidade": 2})
    r = mudar(cliente, h, p["id"], ras["etapa"]["Expedição"])
    assert r.status_code == 200, r.text
    assert {c["sku"]: c["quantidade"] for c in r.json()["consumos"]} == {"CPU-I5-12": 1}
    sessao.expire_all()
    assert (sessao.get(Componente, ras["cpu"]).estoque, sessao.get(Componente, ras["ram"]).estoque) == (9, 1)


def test_baixa_maior_que_estoque_e_solicitacao_cancelada(cliente, token_de, ras):
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)
    s = cliente.post("/api/ras/solicitacoes", headers=ope,
                     json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 5}).json()
    r = cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": s["id"], "quantidade": 4})
    assert r.status_code == 409 and "Estoque insuficiente" in r.text

    c = cliente.put(f"/api/ras/solicitacoes/{s['id']}", headers=ope, json={"quantidade": 5, "cancelada": True})
    assert c.json()["status"] == "CANCELADA"
    r = cliente.post("/api/ras/baixas", headers=alm, json={"solicitacao_id": s["id"], "quantidade": 1})
    assert r.status_code == 409 and "cancelada" in r.text


# ---------------------------------------------------------------- máquinas


def test_maquina_informa_etapa_com_chave(cliente, token_de, ras, sessao):
    p = nova_producao(cliente, token_de("OPE-0001"), ras)
    corpo = {"numero_serie": p["numero_serie"].lower(), "etapa": "smt", "maquina": "SMT-01"}
    assert cliente.post("/api/ras/maquinas/status", json=corpo).status_code == 401
    assert cliente.post("/api/ras/maquinas/status", json=corpo, headers={"X-API-Key": "errada"}).status_code == 401

    r = cliente.post("/api/ras/maquinas/status", json=corpo, headers=CHAVE)
    assert r.status_code == 200 and r.json()["alterado"] is True and r.json()["producao"]["etapa_nome"] == "SMT"
    assert cliente.post("/api/ras/maquinas/status", json=corpo, headers=CHAVE).json()["alterado"] is False

    r = cliente.post("/api/ras/maquinas/status", json={**corpo, "etapa": "Reprovado (Triagem)"}, headers=CHAVE)
    sessao.expire_all()
    nc = sessao.scalar(select(NaoConformidade))
    assert "SMT-01" in nc.descricao_falha and nc.usuario_id == ras["u"]["svc"].id
    origens = sessao.scalars(select(Passagem.origem).where(Passagem.producao_id == p["id"]).order_by(Passagem.id)).all()
    assert origens == ["MANUAL", "MAQUINA/IOT", "MAQUINA/IOT"]

    assert cliente.post("/api/ras/maquinas/status", json={**corpo, "numero_serie": "AMT-999999"}, headers=CHAVE).status_code == 404
    assert cliente.post("/api/ras/maquinas/status", json={**corpo, "etapa": "Voando"}, headers=CHAVE).status_code == 404


# ---------------------------------------------------------------- Qualidade -> Rastreabilidade


@pytest.fixture
def inspecao(sessao, ras):
    """Cadastros da Qualidade para registrar ocorrências do notebook criado no teste."""
    maquina = Equipamento(codigo_tag="TEST-02", nome="Testador", setor="Testes")
    estacao, tipo = Estacao(nome="Teste Funcional"), TipoDefeito(nome="Tela")
    sessao.add_all([maquina, estacao, tipo])
    sessao.commit()

    def registrar(cliente, numero_serie, situacao, classificacao="MAIOR"):
        produto = sessao.scalar(select(Produto).where(Produto.numero_serie == numero_serie))
        if produto is None:
            produto = Produto(numero_serie=numero_serie, modelo="AMT N14")
            sessao.add(produto)
            sessao.commit()
        from tests.conftest import SENHA  # noqa: PLC0415
        tok = cliente.post("/api/auth/login", json={"matricula": "QUA-0001", "senha": SENHA}).json()["access_token"]
        r = cliente.post("/api/qld/ocorrencias", headers={"Authorization": f"Bearer {tok}"}, json={
            "ocorrida_em": "2026-11-11T20:00:00", "classificacao": classificacao, "situacao_produto": situacao,
            "status": "ABERTA", "observacao": "Linhas na tela", "acao_realizada": "Retido", "produto_id": produto.id,
            "estacao_id": estacao.id, "tipo_defeito_id": tipo.id, "equipamento_id": maquina.id,
        })
        assert r.status_code == 201, r.text
        return r.json()

    return registrar


def _etapas(cliente, h, producao_id):
    return [x["etapa_nome"] for x in cliente.get(f"/api/ras/producoes/{producao_id}", headers=h).json()["passagens"]]


def test_qualidade_reprova_e_reprocessa(cliente, token_de, ras, inspecao):
    h = token_de("ADM-0001")
    p = nova_producao(cliente, h, ras)
    mudar(cliente, h, p["id"], ras["etapa"]["Teste Funcional (FCT)"])

    r = inspecao(cliente, p["numero_serie"], "REPROVADO")
    assert "marcado como Reprovado" in r["avisos"][0]["mensagem"]
    d = cliente.get(f"/api/ras/producoes/{p['id']}", headers=h).json()
    assert d["etapa_nome"] == "Reprovado (Triagem)"
    nc = d["nao_conformidades"][0]
    assert (nc["origem_sistema"], nc["id_externo"]) == ("qualidade", f"QLD-{r['ocorrencia']['id']}")
    assert nc["motivo_reprovacao"] == "Tela (Maior)"
    assert d["passagens"][-1]["origem"] == "QUALIDADE"

    outro = nova_producao(cliente, h, ras)
    inspecao(cliente, outro["numero_serie"], "EM_REPROCESSO")
    assert _etapas(cliente, h, outro["id"]) == ["Em Fila (Kitting)", "Reprovado (Triagem)", "Montagem Final"]


def test_qualidade_reprova_notebook_ja_reprovado_grava_a_nao_conformidade(cliente, token_de, ras, inspecao):
    h = token_de("ADM-0001")
    p = nova_producao(cliente, h, ras)
    mudar(cliente, h, p["id"], ras["etapa"]["Reprovado (Triagem)"], descricao_falha="Teclado", motivo_reprovacao="Falha no teclado")

    r = inspecao(cliente, p["numero_serie"], "REPROVADO")
    assert "já estava Reprovado; não conformidade registrada" in r["avisos"][0]["mensagem"]
    d = cliente.get(f"/api/ras/producoes/{p['id']}", headers=h).json()
    assert [x["etapa_nome"] for x in d["passagens"]] == ["Em Fila (Kitting)", "Reprovado (Triagem)"]  # sem passagem repetida
    assert [(n["origem_sistema"], n["motivo_reprovacao"]) for n in d["nao_conformidades"]] == [
        (None, "Falha no teclado"), ("qualidade", "Tela (Maior)")]

    # Em reprocesso a partir de Reprovado: grava a NC e devolve para a montagem.
    outra = inspecao(cliente, p["numero_serie"], "EM_REPROCESSO")
    assert "reprovado e devolvido" in outra["avisos"][0]["mensagem"]
    assert _etapas(cliente, h, p["id"])[-1] == "Montagem Final"


def test_qualidade_aprova_sem_voltar_notebook_adiantado(cliente, token_de, ras, inspecao):
    h = token_de("ADM-0001")
    em_teste = nova_producao(cliente, h, ras)
    mudar(cliente, h, em_teste["id"], ras["etapa"]["Teste Funcional (FCT)"])
    r = inspecao(cliente, em_teste["numero_serie"], "APROVADO")
    assert "marcado como Aprovado" in r["avisos"][0]["mensagem"]

    embalado = nova_producao(cliente, h, ras)
    mudar(cliente, h, embalado["id"], ras["etapa"]["Embalagem"])
    r = inspecao(cliente, embalado["numero_serie"], "APROVADO")
    assert "nada a alterar" in r["avisos"][0]["mensagem"]
    assert _etapas(cliente, h, embalado["id"])[-1] == "Embalagem"


# ---------------------------------------------------------------- cadastros, painel e relatórios


def test_cadastros_e_permissoes(cliente, token_de, ras):
    alm, ges = token_de("ALM-0001"), token_de("GES-0001")
    assert cliente.post("/api/ras/componentes", headers=alm, json={"sku": "ssd-256-nv", "nome": "SSD"}).json()["sku"] == "SSD-256-NV"
    assert cliente.post("/api/ras/componentes", headers=alm, json={"sku": "SSD-256-NV", "nome": "X"}).status_code == 409
    assert cliente.post("/api/ras/modelos", headers=alm, json={"codigo": "X", "nome": "X"}).status_code == 403

    m = cliente.post("/api/ras/modelos", headers=ges, json={
        "codigo": "n15-i5", "nome": "AMT N15", "componentes": [{"componente_id": ras["cpu"], "quantidade": 1}]}).json()
    assert m["codigo"] == "N15-I5" and [c["sku"] for c in m["componentes"]] == ["CPU-I5-12"]
    m = cliente.patch(f"/api/ras/modelos/{m['id']}", headers=ges, json={
        "componentes": [{"componente_id": ras["ram"], "quantidade": 2}]}).json()
    assert [(c["sku"], c["quantidade"]) for c in m["componentes"]] == [("RAM-8G-D4", 2)]
    duplicado = cliente.patch(f"/api/ras/modelos/{m['id']}", headers=ges, json={
        "componentes": [{"componente_id": ras["ram"], "quantidade": 1}, {"componente_id": ras["ram"], "quantidade": 2}]})
    assert duplicado.status_code == 422

    nova = cliente.post("/api/ras/etapas", headers=ges, json={"nome": "Gravação de BIOS"}).json()
    assert nova["ordem"] == 101  # depois da última etapa do fluxo principal (Expedição = 100)
    assert cliente.delete(f"/api/ras/etapas/{nova['id']}", headers=ges).status_code == 204
    assert cliente.delete(f"/api/ras/etapas/{ras['etapa']['Em Fila (Kitting)']}", headers=ges).status_code == 204  # nunca usada
    nova_producao(cliente, ges, ras)
    usada = cliente.delete(f"/api/ras/etapas/{ras['etapa']['SMT']}", headers=ges)
    assert usada.status_code == 409  # a produção começou nela (primeira etapa agora)


def test_painel_e_relatorios(cliente, token_de, ras):
    h = token_de("ADM-0001")
    p = nova_producao(cliente, h, ras)
    mudar(cliente, h, p["id"], ras["etapa"]["Reprovado (Triagem)"], descricao_falha="Wi-Fi", motivo_reprovacao="Módulo")
    cliente.post(f"/api/ras/producoes/{p['id']}/solicitar-materiais", headers=h)

    painel = cliente.get("/api/ras/painel", headers=h).json()
    assert painel["kpis"]["iniciadas_hoje"] == 1 and painel["kpis"]["reprovados"] == 1
    assert painel["kpis"]["solicitacoes_pendentes"] == 2
    assert painel["kpis"]["estoque_critico"] == 2  # 10 e 3 unidades: abaixo do limite de 50
    assert painel["ultimos_dias"][-1] == {"data": "2026-11-11", "quantidade": 1}

    estoque = cliente.get("/api/ras/relatorios/estoque", headers=h).json()
    ram = next(l for l in estoque["linhas"] if l["sku"] == "RAM-8G-D4")
    # O pedido de reposição não é demanda: entra como "em reposição" e não reduz o saldo.
    assert (ram["pendente"], ram["em_reposicao"], ram["saldo"], ram["situacao"]) == (0, 50, 3, "CRÍTICO")

    ncs = cliente.get("/api/ras/relatorios/nao_conformidades", headers=h, params={"de": "2026-11-11", "ate": "2026-11-11"}).json()
    assert len(ncs["linhas"]) == 1 and ncs["colunas"][0] == {"chave": "data", "titulo": "Data", "formato": "data"}
    vazio = cliente.get("/api/ras/relatorios/producao", headers=h, params={"de": "2026-11-12"}).json()
    assert vazio["linhas"] == []
    assert cliente.get("/api/ras/relatorios/inexistente", headers=h).status_code == 404


# ---------------------------------------------------------------- Fase 2: OP, CTB, Kitting e FAI (R3 e R4)


def test_ctb_verificacao_estoque(cliente, token_de, ras):
    """R3: Simulação e validação de Clear-to-Build (CTB) antes de criar OP."""
    h_pcpm = token_de("PCP-0001")

    # 1. Quantidade suficiente (1 notebook precisa de 1 CPU e 2 RAM; estoque tem 10 CPU e 3 RAM)
    r_ok = cliente.get("/api/ras/ordens/ctb", headers=h_pcpm, params={"modelo_id": ras["modelo"], "quantidade": 1})
    assert r_ok.status_code == 200, r_ok.text
    dados_ok = r_ok.json()
    assert dados_ok["aprovado"] is True
    assert dados_ok.get("gargalos", []) == []

    # 2. Quantidade insuficiente (5 notebooks precisam de 5 CPU e 10 RAM; estoque só tem 3 RAM)
    r_falta = cliente.get("/api/ras/ordens/ctb", headers=h_pcpm, params={"modelo_id": ras["modelo"], "quantidade": 5})
    assert r_falta.status_code == 200, r_falta.text
    dados_falta = r_falta.json()
    assert dados_falta["aprovado"] is False
    assert len(dados_falta["gargalos"]) > 0

    # 3. Quantidade inválida (negativa ou zero)
    r_invalida = cliente.get("/api/ras/ordens/ctb", headers=h_pcpm, params={"modelo_id": ras["modelo"], "quantidade": 0})
    assert r_invalida.status_code in (422, 400)


def test_criar_ordem_producao_restricao_e_bloqueio_ctb(cliente, token_de, ras):
    """R3: Criação de OP restrita a PCPM/ADM/GES e bloqueada (409) se CTB insuficiente."""
    h_pcpm = token_de("PCP-0001")
    h_ope = token_de("OPE-0001")
    h_alm = token_de("ALM-0001")

    # 1. Operador e Almoxarife não podem criar OP (403)
    r_ope = cliente.post("/api/ras/ordens", headers=h_ope, json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"})
    assert r_ope.status_code == 403
    assert cliente.post("/api/ras/ordens", headers=h_alm, json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"}).status_code == 403

    # 2. PCPM cria OP com estoque insuficiente (5 unidades exige 10 RAM, temos 3) -> 409
    r_409 = cliente.post("/api/ras/ordens", headers=h_pcpm, json={"modelo_id": ras["modelo"], "quantidade_meta": 5, "data_planejada": "2026-11-15"})
    assert r_409.status_code == 409, f"Esperava 409 para CTB insuficiente, obteve {r_409.status_code}"

    # 3. PCPM cria OP com estoque suficiente (1 unidade) -> 201
    r_201 = cliente.post("/api/ras/ordens", headers=h_pcpm, json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"})
    assert r_201.status_code == 201, r_201.text
    op = r_201.json()
    assert op["status_op"] == "AGUARDANDO_KITTING"
    assert op["ctb_aprovado"] is True
    assert op["quantidade_meta"] == 1


def test_geracao_sequencial_numeros_serie_op(cliente, token_de, ras):
    """R3: Geração consecutiva de números de série para o lote da OP."""
    h_pcpm = token_de("PCP-0001")
    # Aumenta estoque temporariamente para permitir lote de 3
    cliente.patch(f"/api/ras/componentes/{ras['ram']}", headers=token_de("ADM-0001"), json={"estoque": 20})

    r = cliente.post("/api/ras/ordens", headers=h_pcpm, json={"modelo_id": ras["modelo"], "quantidade_meta": 3, "data_planejada": "2026-11-15"})
    assert r.status_code == 201, r.text
    op = r.json()
    unidades = op.get("unidades", [])
    assert len(unidades) == 3
    series = [u["numero_serie"] if isinstance(u, dict) else u for u in unidades]
    for s in series:
        assert s.startswith("AMT-")
    # Verifica que os sufixos numéricos são consecutivos
    nums = [int(s.split("-")[1]) for s in series]
    assert nums == list(range(nums[0], nums[0] + 3))


def test_bloqueio_criacao_avulsa_unidades_operador(cliente, token_de, ras):
    """R3: Operador proibido de criar unidades avulsas (403); Golden Sample permitido para PCPM/ENG/ADM."""
    h_ope = token_de("OPE-0001")
    h_pcp = token_de("PCP-0001")
    h_eng = token_de("ENG-0001")

    # 1. Operador tentando criar unidade avulsa
    r_ope = cliente.post("/api/ras/producoes", headers=h_ope, json={"modelo_id": ras["modelo"]})
    assert r_ope.status_code == 403

    # 2. PCPM sem flag golden_sample -> 422
    r_sem_flag = cliente.post("/api/ras/producoes", headers=h_pcp, json={"modelo_id": ras["modelo"]})
    assert r_sem_flag.status_code == 422

    # 3. PCPM ou ENG com golden_sample: true -> 201
    r_gs = cliente.post("/api/ras/producoes", headers=h_eng, json={"modelo_id": ras["modelo"], "golden_sample": True})
    assert r_gs.status_code == 201, r_gs.text
    assert r_gs.json()["numero_serie"].startswith("AMT-")


def test_kitting_com_lote_insumo_obrigatorio(cliente, token_de, ras, sessao):
    """R4: Kitting exige lote_insumo (422 se ausente) e transiciona OP para AGUARDANDO_ABASTECIMENTO."""
    h_pcpm = token_de("PCP-0001")
    h_alm = token_de("ALM-0001")
    h_ope = token_de("OPE-0001")

    # Cria OP
    r_op = cliente.post("/api/ras/ordens", headers=h_pcpm, json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"})
    assert r_op.status_code == 201, r_op.text
    op_id = r_op.json()["id"]

    # 1. OPE não pode fazer kitting (403)
    r_ope = cliente.post(f"/api/ras/ordens/{op_id}/kitting", headers=h_ope, json={"lote_insumo": "LOTE-2026-001"})
    assert r_ope.status_code == 403

    # 2. ALM faz kitting sem lote_insumo (422)
    r_sem_lote = cliente.post(f"/api/ras/ordens/{op_id}/kitting", headers=h_alm, json={})
    assert r_sem_lote.status_code == 422

    # 3. ALM faz kitting com lote_insumo válido (200) -> status vira AGUARDANDO_ABASTECIMENTO
    r_ok = cliente.post(f"/api/ras/ordens/{op_id}/kitting", headers=h_alm, json={"lote_insumo": "LOTE-2026-001"})
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["status_op"] == "AGUARDANDO_ABASTECIMENTO"
    # O kitting só separa: o estoque baixa quando cada notebook chega à Expedição.
    sessao.expire_all()
    assert (sessao.get(Componente, ras["cpu"]).estoque, sessao.get(Componente, ras["ram"]).estoque) == (10, 3)
    # E os itens do kitting não podem ser "entregues" em Materiais (isso tiraria do estoque fora da Expedição).
    kit = next(s for s in cliente.get("/api/ras/solicitacoes", headers=h_alm).json() if s["motivo_solicitacao"] == "KITTING_OP")
    r_entrega = cliente.post("/api/ras/baixas", headers=h_alm, json={"solicitacao_id": kit["id"], "quantidade": 1})
    assert r_entrega.status_code == 409 and "Kitting" in r_entrega.text


def test_confirmacao_abastecimento_linha(cliente, token_de, ras):
    """R4: Confirmação de abastecimento por ALI grava ID e transiciona para LIBERADA_SETUP."""
    h_pcpm = token_de("PCP-0001")
    h_alm = token_de("ALM-0001")
    h_ali = token_de("ALI-0001")
    h_ope = token_de("OPE-0001")

    r_op = cliente.post("/api/ras/ordens", headers=h_pcpm, json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"})
    assert r_op.status_code == 201, r_op.text
    op_id = r_op.json()["id"]

    # Kitting pelo ALM
    cliente.post(f"/api/ras/ordens/{op_id}/kitting", headers=h_alm, json={"lote_insumo": "LOTE-2026-001"})

    # 1. OPE não pode confirmar abastecimento (403)
    assert cliente.post(f"/api/ras/ordens/{op_id}/confirmar-abastecimento", headers=h_ope).status_code == 403

    # 2. ALI confirma abastecimento (200)
    r_ali = cliente.post(f"/api/ras/ordens/{op_id}/confirmar-abastecimento", headers=h_ali)
    assert r_ali.status_code == 200, r_ali.text
    dados = r_ali.json()
    assert dados["status_op"] == "LIBERADA_SETUP"
    assert dados["confirmado_alimentador_por_id"] is not None


def test_fai_aprovacao_e_bloqueio_producao(cliente, token_de, ras):
    """R4: Bloqueia check-in antes do FAI (409) e libera para EM_PRODUCAO após aprovação por LID/QUA."""
    h_pcpm = token_de("PCP-0001")
    h_alm = token_de("ALM-0001")
    h_ali = token_de("ALI-0001")
    h_lid = token_de("LID-0001")
    h_qua = token_de("QUA-0001")
    h_ope = token_de("OPE-0001")

    r_op = cliente.post("/api/ras/ordens", headers=h_pcpm, json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"})
    assert r_op.status_code == 201, r_op.text
    op = r_op.json()
    op_id = op["id"]
    unidade_id = op["unidades"][0]["id"] if isinstance(op["unidades"][0], dict) else op["unidades"][0]

    # Kitting e Abastecimento
    cliente.post(f"/api/ras/ordens/{op_id}/kitting", headers=h_alm, json={"lote_insumo": "LOTE-2026-001"})
    cliente.post(f"/api/ras/ordens/{op_id}/confirmar-abastecimento", headers=h_ali)

    # 1. Tentativa de check-in na próxima etapa antes do FAI -> 409 (e operador bloqueado com 403)
    assert mudar(cliente, h_ope, unidade_id, ras["etapa"]["SMT"]).status_code == 403
    r_etapa_bloqueada = mudar(cliente, h_lid, unidade_id, ras["etapa"]["SMT"])
    assert r_etapa_bloqueada.status_code == 409, f"Esperava 409 antes do FAI, obteve {r_etapa_bloqueada.status_code}"

    # 2. OPE não pode aprovar FAI -> 403
    assert cliente.post(f"/api/ras/ordens/{op_id}/aprovar-fai", headers=h_ope).status_code == 403

    # 3. QUA aprova FAI -> 200, status vira EM_PRODUCAO
    r_fai = cliente.post(f"/api/ras/ordens/{op_id}/aprovar-fai", headers=h_qua)
    assert r_fai.status_code == 200, r_fai.text
    assert r_fai.json()["status_op"] == "EM_PRODUCAO"
    assert r_fai.json()["fai_aprovado_por_id"] is not None

    # 4. Agora check-in na etapa SMT pela Liderança deve ser permitido
    r_etapa_ok = mudar(cliente, h_lid, unidade_id, ras["etapa"]["SMT"])
    assert r_etapa_ok.status_code == 200


# ---------------------------------------------------------------- US-ALM-04 picking queue (baixar / recusar)


def test_us_alm_04_picking_queue_atendimento_com_lote_e_origem_fiscal(cliente, token_de, ras, sessao):
    """US-ALM-04: Atendimento de solicitação na fila de picking com lote_insumo e origem_fiscal."""
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)

    # Cria solicitação de material (RAM, estoque inicial = 2)
    s_resp = cliente.post(
        "/api/ras/solicitacoes",
        headers=ope,
        json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 1},
    )
    assert s_resp.status_code == 201, s_resp.text
    sol_id = s_resp.json()["id"]

    # 1. Operador não pode atender / baixar solicitação na fila de picking (403 Forbidden)
    r_ope_block = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/baixar",
        headers=ope,
        json={"quantidade": 1, "lote_insumo": "LOTE-NF-88392", "origem_fiscal": "NACIONAL"},
    )
    assert r_ope_block.status_code == 403

    # 2. Rejeição com 422 quando lote_insumo está ausente ou vazio
    r_sem_lote = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/baixar",
        headers=alm,
        json={"quantidade": 1, "lote_insumo": "", "origem_fiscal": "NACIONAL"},
    )
    assert r_sem_lote.status_code == 422

    # 3. Sucesso: Almoxarife baixa na fila com lote_insumo e origem_fiscal (201 Created)
    r_baixa = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/baixar",
        headers=alm,
        json={"quantidade": 1, "lote_insumo": "LOTE-NF-88392-2026", "origem_fiscal": "NACIONAL"},
    )
    assert r_baixa.status_code == 201, r_baixa.text
    baixa_dados = r_baixa.json()
    assert baixa_dados["solicitacao_id"] == sol_id
    assert baixa_dados["quantidade"] == 1
    assert baixa_dados["lote_insumo"] == "LOTE-NF-88392-2026"
    assert baixa_dados["origem_fiscal"] == "NACIONAL"

    # 4. Verifica que a solicitação foi atualizada para ATENDIDA com lote e origem fiscal gravados
    sols = cliente.get("/api/ras/solicitacoes", headers=alm, params={"status": "ATENDIDA"}).json()
    sol_atendida = next((s for s in sols if s["id"] == sol_id), None)
    assert sol_atendida is not None
    assert sol_atendida["status"] == "ATENDIDA"
    assert sol_atendida["lote_insumo"] == "LOTE-NF-88392-2026"
    assert sol_atendida["origem_fiscal"] == "NACIONAL"
    assert sol_atendida["quantidade_baixada"] == 1

    # 5. Verifica que o estoque do componente foi debitado (3 -> 2)
    sessao.expire_all()
    comp = sessao.get(Componente, ras["ram"])
    assert comp.estoque == 2


def test_us_alm_04_picking_queue_recusa_com_motivo(cliente, token_de, ras):
    """US-ALM-04: Recusa de solicitação na fila de picking informando motivo_recusa."""
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)

    # Cria solicitação
    s_resp = cliente.post(
        "/api/ras/solicitacoes",
        headers=ope,
        json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 1},
    )
    assert s_resp.status_code == 201, s_resp.text
    sol_id = s_resp.json()["id"]

    # 1. Operador não pode recusar solicitação na fila de picking (403 Forbidden)
    r_ope_block = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/recusar",
        headers=ope,
        json={"motivo_recusa": "Lote avariado"},
    )
    assert r_ope_block.status_code == 403

    # 2. Rejeição com 422 quando motivo_recusa está vazio
    r_sem_motivo = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/recusar",
        headers=alm,
        json={"motivo_recusa": "   "},
    )
    assert r_sem_motivo.status_code == 422

    # 3. Sucesso: Almoxarife recusa com motivo válido (200 OK)
    motivo = "Insumo oxidado no estoque físico durante triagem"
    r_recusa = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/recusar",
        headers=alm,
        json={"motivo_recusa": motivo},
    )
    assert r_recusa.status_code == 200, r_recusa.text
    recusa_dados = r_recusa.json()
    assert recusa_dados["id"] == sol_id
    assert recusa_dados["status"] == "CANCELADA"
    assert recusa_dados["motivo_recusa"] == motivo

    # 4. Tentativa posterior de baixa em solicitação recusada/cancelada retorna 409 Conflict
    r_baixa_bloqueada = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/baixar",
        headers=alm,
        json={"quantidade": 1, "lote_insumo": "LOTE-X", "origem_fiscal": "NACIONAL"},
    )
    assert r_baixa_bloqueada.status_code == 409

    # 5. Tentativa de recusar novamente solicitação já cancelada retorna 409 Conflict
    r_recusa_repetida = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/recusar",
        headers=alm,
        json={"motivo_recusa": "Outro motivo qualquer"},
    )
    assert r_recusa_repetida.status_code == 409


def test_us_alm_04_recusar_solicitacao_ja_baixada_ou_atendida_retorna_409(cliente, token_de, ras):
    """US-ALM-04: Recusa bloqueada (409) para solicitações com baixas já realizadas ou status ATENDIDA."""
    ope, alm = token_de("OPE-0001"), token_de("ALM-0001")
    p = nova_producao(cliente, ope, ras)

    # Cria solicitação
    s_resp = cliente.post(
        "/api/ras/solicitacoes",
        headers=ope,
        json={"producao_id": p["id"], "componente_id": ras["ram"], "quantidade": 1},
    )
    assert s_resp.status_code == 201, s_resp.text
    sol_id = s_resp.json()["id"]

    # Almoxarife baixa a solicitação
    r_baixa = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/baixar",
        headers=alm,
        json={"quantidade": 1, "lote_insumo": "LOTE-ADV-TEST", "origem_fiscal": "NACIONAL"},
    )
    assert r_baixa.status_code == 201, r_baixa.text

    # Tentativa de recusa em solicitação com baixa / atendida deve falhar com 409 Conflict
    r_recusa_apos_baixa = cliente.post(
        f"/api/ras/solicitacoes/{sol_id}/recusar",
        headers=alm,
        json={"motivo_recusa": "Tentativa indevida de recusar após baixa"},
    )
    assert r_recusa_apos_baixa.status_code == 409
    assert "Não é possível recusar solicitação que já possui baixas / foi atendida." in r_recusa_apos_baixa.json()["detail"]


def test_bloqueio_pular_etapa_inicial_smt_ordem_producao(cliente, token_de, ras):
    """R4: Unidade de OP em 'Em Fila (Kitting)' só pode avançar para a primeira etapa PPB (SMT). Pulos bloqueados com 409."""
    h_pcp = token_de("PCP-0001")
    h_alm = token_de("ALM-0001")
    h_ali = token_de("ALI-0001")
    h_lid = token_de("LID-0001")
    h_qua = token_de("QUA-0001")
    h_ope = token_de("OPE-0001")

    # 1. Criação da OP, Kitting, Abastecimento e Aprovação do FAI
    r_op = cliente.post(
        "/api/ras/ordens",
        headers=h_pcp,
        json={"modelo_id": ras["modelo"], "quantidade_meta": 1, "data_planejada": "2026-11-15"},
    )
    assert r_op.status_code == 201, r_op.text
    op = r_op.json()
    op_id = op["id"]
    unidade_id = op["unidades"][0]["id"] if isinstance(op["unidades"][0], dict) else op["unidades"][0]

    cliente.post(f"/api/ras/ordens/{op_id}/kitting", headers=h_alm, json={"lote_insumo": "LOTE-SMT-TEST"})
    cliente.post(f"/api/ras/ordens/{op_id}/confirmar-abastecimento", headers=h_ali)
    cliente.post(f"/api/ras/ordens/{op_id}/aprovar-fai", headers=h_qua)

    # Operador não manipula etapas diretamente (403)
    assert mudar(cliente, h_ope, unidade_id, ras["etapa"]["SMT"]).status_code == 403

    # 2. Tentativa de pular diretamente para Inserção Manual (PTH) -> 409 Conflict
    r_pulo_pth = mudar(cliente, h_lid, unidade_id, ras["etapa"]["Inserção Manual (PTH)"])
    assert r_pulo_pth.status_code == 409
    assert "Check-in inicial da Ordem de Produção deve ser realizado na etapa SMT." in r_pulo_pth.json()["detail"]

    # 3. Tentativa de pular diretamente para Expedição -> 409 Conflict
    r_pulo_exp = mudar(cliente, h_lid, unidade_id, ras["etapa"]["Expedição"])
    assert r_pulo_exp.status_code == 409
    assert "Check-in inicial da Ordem de Produção deve ser realizado na etapa SMT." in r_pulo_exp.json()["detail"]

    # 4. Check-in correto na primeira etapa (SMT) -> 200 OK
    r_smt = mudar(cliente, h_lid, unidade_id, ras["etapa"]["SMT"])
    assert r_smt.status_code == 200

    # 5. Uma vez em SMT, avanço sequencial para PTH deve ser permitido -> 200 OK
    r_pth = mudar(cliente, h_lid, unidade_id, ras["etapa"]["Inserção Manual (PTH)"])
    assert r_pth.status_code == 200


