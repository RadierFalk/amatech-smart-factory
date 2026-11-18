"""Testes da API de autenticação e usuários (precisam de PostgreSQL; ver conftest.py)."""
from app.core.rbac import Perfil
from tests.conftest import SENHA


def test_saude(cliente):
    r = cliente.get("/api/saude")
    assert r.status_code == 200
    assert r.json()["api"] == "ok"


def test_login_ok_devolve_token_e_usuario(cliente, criar_usuario):
    criar_usuario("ADM-0001", Perfil.ADMINISTRADOR)
    r = cliente.post("/api/auth/login", json={"matricula": "adm-0001", "senha": SENHA})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["token_type"] == "bearer"
    assert corpo["usuario"]["matricula"] == "ADM-0001"
    assert "senha_hash" not in corpo["usuario"]


def test_login_senha_errada_e_matricula_inexistente_tem_mesma_mensagem(cliente, criar_usuario):
    criar_usuario("OPE-0001", Perfil.OPERADOR)
    errada = cliente.post("/api/auth/login", json={"matricula": "OPE-0001", "senha": "x"})
    inexistente = cliente.post("/api/auth/login", json={"matricula": "OPE-9999", "senha": "x"})
    assert errada.status_code == inexistente.status_code == 401
    assert errada.json() == inexistente.json()


def test_conta_inativa_nao_entra(cliente, criar_usuario):
    criar_usuario("OPE-0002", Perfil.OPERADOR, ativo=False)
    r = cliente.post("/api/auth/login", json={"matricula": "OPE-0002", "senha": SENHA})
    assert r.status_code == 403


def test_me_e_modulos_por_persona(cliente, criar_usuario, token_de):
    criar_usuario("TEC-2001", Perfil.TECNICO)
    h = token_de("TEC-2001")
    assert cliente.get("/api/auth/me", headers=h).json()["perfil"] == "Técnico de Manutenção"
    siglas = {m["sigla"] for m in cliente.get("/api/auth/modulos", headers=h).json()}
    assert siglas == {"QLD", "MNT", "DSH"}

    criar_usuario("PCP-0001", Perfil.PCPM)
    h_pcp = token_de("PCP-0001")
    assert cliente.get("/api/auth/me", headers=h_pcp).json()["perfil"] == "Analista de PCPM"
    siglas_pcp = {m["sigla"] for m in cliente.get("/api/auth/modulos", headers=h_pcp).json()}
    assert siglas_pcp == {"RAS", "DSH"}

    criar_usuario("ALI-0001", Perfil.ALIMENTADOR)
    h_ali = token_de("ALI-0001")
    assert cliente.get("/api/auth/me", headers=h_ali).json()["perfil"] == "Alimentador de Linha"
    siglas_ali = {m["sigla"] for m in cliente.get("/api/auth/modulos", headers=h_ali).json()}
    assert siglas_ali == {"RAS"}


def test_sem_token_e_token_invalido_dao_401(cliente):
    assert cliente.get("/api/auth/me").status_code == 401
    assert cliente.get("/api/auth/me", headers={"Authorization": "Bearer lixo"}).status_code == 401


def test_conta_desativada_perde_acesso_mesmo_com_token(cliente, sessao, criar_usuario, token_de):
    u = criar_usuario("QUA-0001", Perfil.INSPETOR)
    h = token_de("QUA-0001")
    u.ativo = False
    sessao.commit()
    assert cliente.get("/api/auth/me", headers=h).status_code == 401


def test_nao_administrador_nao_acessa_usuarios(cliente, criar_usuario, token_de):
    criar_usuario("GES-0001", Perfil.SUPERVISOR)
    assert cliente.get("/api/usuarios", headers=token_de("GES-0001")).status_code == 403


def test_crud_de_usuarios_pelo_administrador(cliente, criar_usuario, token_de):
    criar_usuario("ADM-0001", Perfil.ADMINISTRADOR)
    h = token_de("ADM-0001")

    novo = cliente.post(
        "/api/usuarios", headers=h, json={"nome": "Paula", "perfil": "Almoxarife", "senha": "senha-forte-1"}
    )
    assert novo.status_code == 201, novo.text
    assert novo.json()["matricula"] == "ALM-0001"  # gerada pelo prefixo do perfil
    uid = novo.json()["id"]

    duplicado = cliente.post(
        "/api/usuarios",
        headers=h,
        json={"nome": "X", "perfil": "Almoxarife", "senha": "senha-forte-1", "matricula": "alm-0001"},
    )
    assert duplicado.status_code == 409

    alterado = cliente.patch(f"/api/usuarios/{uid}", headers=h, json={"perfil": "Inspetor de Qualidade"})
    assert alterado.json()["perfil"] == "Inspetor de Qualidade"

    assert cliente.post(f"/api/usuarios/{uid}/senha", headers=h, json={"nova_senha": "nova-senha-9"}).status_code == 204
    login = cliente.post("/api/auth/login", json={"matricula": "ALM-0001", "senha": "nova-senha-9"})
    assert login.status_code == 200

    assert len(cliente.get("/api/usuarios", headers=h).json()) == 2


def test_senha_curta_e_perfil_invalido_dao_422(cliente, criar_usuario, token_de):
    criar_usuario("ADM-0001", Perfil.ADMINISTRADOR)
    h = token_de("ADM-0001")
    assert cliente.post("/api/usuarios", headers=h, json={"nome": "A", "perfil": "Almoxarife", "senha": "123"}).status_code == 422
    assert cliente.post("/api/usuarios", headers=h, json={"nome": "A", "perfil": "Chefe", "senha": "senha-forte-1"}).status_code == 422


def test_administrador_nao_se_desativa(cliente, criar_usuario, token_de):
    adm = criar_usuario("ADM-0001", Perfil.ADMINISTRADOR)
    r = cliente.patch(f"/api/usuarios/{adm.id}", headers=token_de("ADM-0001"), json={"ativo": False})
    assert r.status_code == 409


def test_criacao_usuario_novas_personas_gera_prefixos_corretos(cliente, criar_usuario, token_de):
    criar_usuario("ADM-0001", Perfil.ADMINISTRADOR)
    h = token_de("ADM-0001")
    novas = [
        ("Analista de PCPM", "PCP-0001"),
        ("Alimentador de Linha", "ALI-0001"),
        ("Líder de Produção", "LID-0001"),
        ("Técnico de Reparo", "REP-0001"),
        ("Engenheiro de Processo e Qualidade", "ENG-0001"),
    ]
    for perfil, mat_esperada in novas:
        r = cliente.post("/api/usuarios", headers=h, json={"nome": "Colaborador", "perfil": perfil, "senha": "senha-forte-1"})
        assert r.status_code == 201, r.text
        assert r.json()["matricula"] == mat_esperada


def test_login_e_modulos_para_todas_as_11_personas(cliente, base_usuarios, token_de):
    from app.core.rbac import modulos_do_perfil

    for mat, usuario in base_usuarios.items():
        h = token_de(mat)
        me = cliente.get("/api/auth/me", headers=h)
        assert me.status_code == 200, f"Falha no me para {mat}"
        assert me.json()["matricula"] == mat
        assert me.json()["perfil"] == usuario.perfil

        modulos_resp = cliente.get("/api/auth/modulos", headers=h)
        assert modulos_resp.status_code == 200, f"Falha no modulos para {mat}"
        siglas = {m["sigla"] for m in modulos_resp.json()}
        esperadas = {m.sigla for m in modulos_do_perfil(usuario.perfil)}
        assert siglas == esperadas, f"Módulos divergentes para {mat}: {siglas} != {esperadas}"


def test_acesso_negado_ao_modulo_usuarios_para_todas_as_10_personas_nao_admin(cliente, base_usuarios, token_de):
    for mat in base_usuarios:
        if mat == "ADM-0001":
            continue
        r = cliente.get("/api/usuarios", headers=token_de(mat))
        assert r.status_code == 403, f"Esperado 403 para {mat}, obteve {r.status_code}"


