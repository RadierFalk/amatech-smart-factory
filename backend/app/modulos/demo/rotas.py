"""Rotas do modo demonstração guiada 'Um Dia na Fábrica' (/api/demo)."""
from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import obter_configuracao
from app.core.deps import SessaoDep
from app.core.erros import ErroNegocio
from app.modulos.demo import servico

rotas = APIRouter(prefix="/api/demo/dia-fabrica", tags=["Demonstração Guiada"])


class TrocarPersonaEntrada(BaseModel):
    matricula: str


def _garantir_demo_habilitada() -> None:
    if obter_configuracao().ambiente == "producao":
        raise ErroNegocio("Modo demonstração desabilitado em ambiente de produção.", status=403)


@rotas.get("/estado")
def estado(sessao: SessaoDep):
    _garantir_demo_habilitada()
    return servico.obter_estado(sessao)


@rotas.post("/resetar")
def resetar(sessao: SessaoDep):
    _garantir_demo_habilitada()
    return servico.resetar(sessao)


@rotas.post("/trocar-persona")
def trocar_persona(dados: TrocarPersonaEntrada, sessao: SessaoDep):
    _garantir_demo_habilitada()
    return servico.trocar_persona(sessao, dados.matricula)


@rotas.post("/executar-ato/{numero}")
def executar_ato(numero: int, sessao: SessaoDep):
    _garantir_demo_habilitada()
    return servico.executar_ato(sessao, numero)
