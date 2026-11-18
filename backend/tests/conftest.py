"""Fixtures dos testes.

Banco usado pelos testes que precisam de banco (fixtures `sessao` e `cliente`):
1. AMATECH_TEST_DATABASE_URL, se definida (o CI define, com PostgreSQL). Se ela não responder, os testes são PULADOS.
2. Sem a variável: o PostgreSQL do docker-compose.dev.yml (banco amatech_testes).
3. Sem o PostgreSQL no ar: SQLite em memória, só para desenvolver numa máquina sem Docker.
   Ele cobre as regras de negócio, mas NÃO substitui o Postgres: o CI roda tudo no Postgres e falha se algo for pulado.
   Testes que dependem de comportamento exclusivo do Postgres usam a marca @pytest.mark.postgres.

O banco de testes é recriado do zero a cada execução: nunca aponte para o banco real.
"""
import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import SCHEMAS_MODULOS, Base, obter_sessao
from app.core.rbac import Perfil
from app.core.seguranca import gerar_hash
from app.modelos import Usuario
from app.main import app

URL_EXPLICITA = os.environ.get("AMATECH_TEST_DATABASE_URL")
URL_PADRAO = "postgresql+psycopg://amatech:amatech@localhost:5432/amatech_testes"
SENHA = "senha-de-teste-123"


def pytest_configure(config):
    config.addinivalue_line("markers", "postgres: teste que só faz sentido no PostgreSQL (pulado no SQLite local)")


def _engine_sqlite():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _anexar_schemas(conexao, _):
        for schema in SCHEMAS_MODULOS:
            conexao.execute(f"ATTACH DATABASE ':memory:' AS {schema}")
        conexao.execute("PRAGMA foreign_keys = ON")

    return engine


def _conecta(engine) -> bool:
    try:
        with engine.connect():
            return True
    except OperationalError:
        return False


@pytest.fixture(scope="session")
def engine_testes():
    if URL_EXPLICITA:
        engine = create_engine(URL_EXPLICITA)
        if not _conecta(engine):
            pytest.skip(f"Banco de testes indisponível em {URL_EXPLICITA}")
    else:
        engine = create_engine(URL_PADRAO, connect_args={"connect_timeout": 2})
        if not _conecta(engine):
            engine = _engine_sqlite()

    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            for schema in SCHEMAS_MODULOS:
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
                conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    else:
        import app.core.db
        import app.main
        app.core.db.engine = engine
        app.main.engine = engine
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _pular_marcados_postgres(request):
    if request.node.get_closest_marker("postgres"):
        engine = request.getfixturevalue("engine_testes")
        if engine.dialect.name != "postgresql":
            pytest.skip("Comportamento exclusivo do PostgreSQL")


@pytest.fixture
def sessao(engine_testes) -> Iterator[Session]:
    fabrica = sessionmaker(bind=engine_testes, expire_on_commit=False)
    with fabrica() as s:
        yield s
    # Isola cada teste: limpa todas as tabelas do ERP.
    tabelas = Base.metadata.sorted_tables
    with engine_testes.begin() as conn:
        if engine_testes.dialect.name == "postgresql":
            nomes = ", ".join(f'"{t.schema}"."{t.name}"' for t in tabelas)
            conn.execute(text(f"TRUNCATE {nomes} RESTART IDENTITY CASCADE"))
        else:
            conn.execute(text("PRAGMA foreign_keys = OFF"))
            for t in reversed(tabelas):
                conn.execute(t.delete())
            conn.execute(text("PRAGMA foreign_keys = ON"))


@pytest.fixture
def cliente(engine_testes, sessao) -> Iterator[TestClient]:
    fabrica = sessionmaker(bind=engine_testes, expire_on_commit=False)

    def sessao_teste():
        s = fabrica()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    app.dependency_overrides[obter_sessao] = sessao_teste
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def criar_usuario(sessao):
    def _criar(matricula: str, perfil: Perfil, ativo: bool = True, nome: str = "Teste") -> Usuario:
        u = Usuario(matricula=matricula, nome=nome, senha_hash=gerar_hash(SENHA), perfil=perfil.value, ativo=ativo)
        sessao.add(u)
        sessao.commit()
        return u

    return _criar


@pytest.fixture
def token_de(cliente):
    def _token(matricula: str) -> dict[str, str]:
        r = cliente.post("/api/auth/login", json={"matricula": matricula, "senha": SENHA})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _token


@pytest.fixture
def personas_todas(sessao, criar_usuario):
    """Cria os usuários de demonstração para todas as 11 personas industriais do PIM."""
    return {
        "adm": criar_usuario("ADM-0001", Perfil.ADMINISTRADOR, nome="Ana Souza"),
        "ges": criar_usuario("GES-0001", Perfil.SUPERVISOR, nome="Orlando Vandres"),
        "pcp": criar_usuario("PCP-0001", Perfil.PCPM, nome="Paulo Castro"),
        "alm": criar_usuario("ALM-0001", Perfil.ALMOXARIFE, nome="Carlos Oliveira"),
        "ali": criar_usuario("ALI-0001", Perfil.ALIMENTADOR, nome="Aline Costa"),
        "lid": criar_usuario("LID-0001", Perfil.LIDER, nome="Lucas Dantas"),
        "ope": criar_usuario("OPE-0001", Perfil.OPERADOR, nome="João Silva"),
        "qua": criar_usuario("QUA-0001", Perfil.INSPETOR, nome="Maria Santos"),
        "rep": criar_usuario("REP-0001", Perfil.REPARADOR, nome="Renato Peixoto"),
        "eng": criar_usuario("ENG-0001", Perfil.ENGENHEIRO, nome="Eduardo Nogueira"),
        "tec": criar_usuario("TEC-2001", Perfil.TECNICO, nome="João Lima Silva"),
    }



PERSONAS_11 = [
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


@pytest.fixture
def base_usuarios(sessao, criar_usuario) -> dict[str, Usuario]:
    return {
        mat: criar_usuario(matricula=mat, perfil=perf, nome=nome)
        for mat, nome, perf in PERSONAS_11
    }


@pytest.fixture
def usuario_adm(base_usuarios) -> Usuario:
    return base_usuarios["ADM-0001"]


@pytest.fixture
def usuario_ges(base_usuarios) -> Usuario:
    return base_usuarios["GES-0001"]


@pytest.fixture
def usuario_pcpm(base_usuarios) -> Usuario:
    return base_usuarios["PCP-0001"]


@pytest.fixture
def usuario_alm(base_usuarios) -> Usuario:
    return base_usuarios["ALM-0001"]


@pytest.fixture
def usuario_ali(base_usuarios) -> Usuario:
    return base_usuarios["ALI-0001"]


@pytest.fixture
def usuario_lid(base_usuarios) -> Usuario:
    return base_usuarios["LID-0001"]


@pytest.fixture
def usuario_ope(base_usuarios) -> Usuario:
    return base_usuarios["OPE-0001"]


@pytest.fixture
def usuario_qua(base_usuarios) -> Usuario:
    return base_usuarios["QUA-0001"]


@pytest.fixture
def usuario_rep(base_usuarios) -> Usuario:
    return base_usuarios["REP-0001"]


@pytest.fixture
def usuario_eng(base_usuarios) -> Usuario:
    return base_usuarios["ENG-0001"]


@pytest.fixture
def usuario_tec(base_usuarios) -> Usuario:
    return base_usuarios["TEC-2001"]


@pytest.fixture
def token_adm(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("ADM-0001")


@pytest.fixture
def token_ges(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("GES-0001")


@pytest.fixture
def token_pcpm(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("PCP-0001")


@pytest.fixture
def token_alm(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("ALM-0001")


@pytest.fixture
def token_ali(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("ALI-0001")


@pytest.fixture
def token_lid(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("LID-0001")


@pytest.fixture
def token_ope(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("OPE-0001")


@pytest.fixture
def token_qua(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("QUA-0001")


@pytest.fixture
def token_rep(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("REP-0001")


@pytest.fixture
def token_eng(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("ENG-0001")


@pytest.fixture
def token_tec(cliente, base_usuarios, token_de) -> dict[str, str]:
    return token_de("TEC-2001")

