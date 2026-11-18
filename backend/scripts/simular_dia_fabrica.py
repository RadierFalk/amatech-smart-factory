"""Simulador CLI 'Um Dia na Fábrica' AMATECH (executa os 12 atos das 11 personas em sequência).

Uso (a partir de backend/):
    python -m scripts.simular_dia_fabrica
"""
from app.core.db import SessaoLocal
from app.modulos.demo import servico


def main() -> None:
    with SessaoLocal() as sessao:
        print("=== RESETANDO CENÁRIO DEMO 'UM DIA NA FÁBRICA' ===")
        servico.resetar(sessao)
        sessao.commit()

        for ato in range(1, 13):
            res = servico.executar_ato(sessao, ato)
            sessao.commit()
            info = res["ato"]
            print(f"[Ato {ato:02d}/12] {info['titulo']} | Persona: {info['persona_matricula']} ({info['perfil']})")
            print(f"           -> {info['acao_resumo']}")
            if ato == 12:
                kpi = res["detalhes"]
                print("\n=== CONSOLIDAÇÃO DO TURNO (OP-DEMO-DIA CONCLUÍDA) ===")
                print(f"OEE: {kpi['oee']}")
                print(f"Qualidade PIM (FPY/Scrap): {kpi['qualidade_pim']}")
                print(f"Conformidade PPB/SUFRAMA: {kpi['conformidade_ppb']}")


if __name__ == "__main__":
    main()
