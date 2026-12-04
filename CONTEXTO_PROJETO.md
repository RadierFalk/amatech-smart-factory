# AMATECH Smart Factory: contexto e estado atual

> Atualizado em **04/12/2026**, na branch `feat/dashboard-indicadores-consistentes` (sobre a `main` em `b41bd0e`).
> Ponto de partida para quem chega ao projeto, pessoa ou
> agente: o que é o sistema, como ele está organizado, como rodar e testar, e o que está pendente.
> Detalhes de cada assunto estão nos documentos citados em cada seção.

## 1. O que é

ERP de uma fábrica fictícia de notebooks, a **AMATECH Electronics**, no Polo Industrial de Manaus. É o Projeto
Integrador de Engenharia da Computação da FMM (2026). Começou como quatro sistemas independentes, feitos por equipes
diferentes, e foi unificado num único ERP:

| Sigla | Setor | O que faz |
| --- | --- | --- |
| `RAS` | Rastreabilidade e Materiais | Ordens de Produção (OP), números de série `AMT-000001`, etapas da linha (SMT → Expedição), kitting, estoque de componentes, relatórios |
| `QLD` | Controle da Qualidade | Ocorrências de defeito, bancada de reparo, comitê MRB (scrap), planos de ação 8D/5W2H |
| `MNT` | Manutenção | Máquinas (TAGs), chamados e Ordens de Serviço, preventivas, try-out, peças (MRO), MTTR/MTBF |
| `DSH` | Dashboard Industrial | Indicadores de produção, qualidade, manutenção e materiais, metas, perdas, semáforo |
| `USR` | Usuários | Cadastro central, personas e permissões (RBAC) |
| `AUD` | Auditoria | Trilha de quem alterou o quê, em todos os módulos |

Há ainda os módulos de **alertas** (avisos por persona: estoque insuficiente, OP aguardando kitting, máquina parada
sem técnico…) e de **demonstração guiada** ("Um Dia na Fábrica", 12 atos que atravessam todas as personas).

## 2. Duas gerações no mesmo repositório

| | **ERP novo (atual)** | **Legado (Streamlit)** |
| --- | --- | --- |
| Pastas | `backend/`, `frontend/` | `rastreabilidade/`, `qualidade/`, `manutencao/`, `dashboard/`, `portal/`, `app.py` |
| Tecnologia | FastAPI + SQLAlchemy 2 + Alembic, Angular 21, PostgreSQL 17 | Streamlit, FastAPI por sistema, SQLite por sistema |
| Deploy | `docker-compose.yml` (Swarm + Traefik) | `docker-compose.legado.yml`, mantido só para voltar atrás |
| Guia de servidor | [SERVIDOR_ERP.md](SERVIDOR_ERP.md) | [SERVIDOR.md](SERVIDOR.md) |

**Todo trabalho novo vai no ERP novo.** O legado não recebe funcionalidades. O [README.md](README.md) da raiz ainda
descreve principalmente o legado (portal Streamlit na porta 8501, 6 personas); a seção "Demonstração da nova
versão" é a parte que vale para o ERP atual.

## 3. Arquitetura do ERP

```
navegador ──► erp-web (nginx + Angular) ──/api──► erp-api (FastAPI) ──► erp-db (PostgreSQL)
                                                     │  um schema por módulo: usr, ras, qld, mnt, dsh
                                                     └─ aplica as migrações (Alembic) ao subir
```

- **Uma API só** (`backend/app/main.py`), com um pacote por módulo em `backend/app/modulos/<módulo>/`
  (`modelos.py`, `esquemas.py`, `rotas.py` e o serviço com as regras de negócio). Rotas em `/api/<sigla>/...`,
  documentação em `/api/docs`.
- **Um banco só**, `amatech`, com um schema por módulo. Todas as referências a usuário apontam para `usr.usuarios`.
- **Migrações** em `backend/alembic/versions/`, de `0001` a `0013`. A mais recente é
  `0013_ras_reposicao_consumo.py` (pedidos de reposição e consumo de materiais). Os modelos e as migrações precisam
  bater: o CI roda `alembic check` e falha se um `modelos.py` divergir da migração (até num `ondelete`). Ao mudar
  uma coluna ou chave estrangeira, rode `python -m alembic check` antes do push.
- **Autenticação**: JWT (um turno de 8 h) e senhas com Argon2. O **RBAC** fica em `backend/app/core/rbac.py`:
  enum `Perfil` com as personas e `CATALOGO`, que diz quais personas veem cada módulo. Máquinas da linha informam a
  etapa em `/api/ras/maquinas/status` com a chave `X-API-Key`.
- **Frontend**: Angular 21 em `frontend/src/app/`, com um diretório por módulo em `modulos/` e telas em `paginas/`.
  Em desenvolvimento, o `ng serve` repassa `/api` para `localhost:8000` (`proxy.conf.json`).
- **Identidade visual**: cores, tipografia (IBM Plex) e códigos de setor comuns aos módulos. O guia está em
  [identidade/README.md](identidade/README.md). A fonte única é `identidade/tokens.json`; o Angular lê esses tokens
  em `frontend/src/styles/tokens.css`, gerado a partir dele.

### Personas

Onze personas, com prefixo de matrícula próprio. Nos dados de demonstração, todas usam a senha **`amatech1234`**:

| Matrícula | Persona | Matrícula | Persona |
| --- | --- | --- | --- |
| `ADM-0001` | Administrador | `OPE-0001` | Operador de Produção |
| `GES-0001` | Supervisor / Gestor | `QUA-0001` | Inspetor de Qualidade |
| `PCP-0001` | Analista de PCPM | `REP-0001` | Técnico de Reparo |
| `ALM-0001` | Almoxarife | `ENG-0001` | Engenheiro de Processo e Qualidade |
| `ALI-0001` | Alimentador de Linha | `TEC-2001` | Técnico de Manutenção |
| `LID-0001` | Líder de Produção | | |

A conta `SVC-INTEGRACAO` é de serviço: fica inativa, não faz login e assina as mudanças feitas pelas máquinas.

## 4. Regras de estoque (Rastreabilidade), após 03/12/2026

A mudança mais recente reorganizou o fluxo de materiais. O resumo com capturas de tela está em
[Resumo_Reposicao_Estoque_RAS.pdf](Resumo_Reposicao_Estoque_RAS.pdf).

| Situação | Efeito no estoque |
| --- | --- |
| "Solicitar a lista do modelo" (ficha da produção) | Gera **um** pedido de reposição com os componentes de estoque baixo ou insuficiente; com estoque suficiente, não pede |
| Receber um pedido de reposição (Materiais) | **Soma** ao estoque |
| Notebook chega à **Expedição** ou vai para **Scrap** | **Subtrai** a lista do modelo, uma vez por notebook; recusa a etapa se faltar estoque |
| Entregar peça de reparo ou de perda na linha | Subtrai na entrega (consumo fora da lista do modelo) |
| Kitting da OP | Não altera: confere o estoque e registra o lote |

- **Estoque baixo** é estoque projetado (estoque mais o que já está a caminho) que não cobre o notebook ou está no
  limite crítico, até 50 unidades (`ESTOQUE_CRITICO`). Nesse caso, pede o bastante para o estoque ficar com 51 depois
  do consumo.
- O código está em `backend/app/modulos/rastreabilidade/materiais.py`. O ponto em que a produção chama o consumo é
  `avancar_etapa`, em `producao.py`.

## 5. Regras dos indicadores (Dashboard), após 04/12/2026

Os indicadores são calculados na hora em `backend/app/modulos/dashboard/calculo.py`, a partir dos outros módulos.

| Indicador | Regra |
| --- | --- |
| Produção realizada | Cada notebook conta **uma vez** no período, pelas passagens da RAS: aprovado + reprovado |
| Aprovado | Passou do OQC para a frente (Embalagem ou Expedição). Chegar no OQC não conta: ainda vai ser inspecionado |
| Reprovado | Foi para Reprovado (Triagem) no período e não foi aprovado nele |
| Índice de defeitos | Notebooks que foram para Reprovado no período ÷ realizada (inclui os reparados e aprovados depois) |
| Retrabalho | Notebooks que voltaram ao fluxo principal depois de reprovados (reprocesso direto ou bancada) ÷ realizada. Uma definição só, da RAS |
| FPY e qualidade do OEE | Aprovados sem nenhuma reprovação antes ÷ realizada (os dois são o mesmo número) |
| Meta | Soma das OPs planejadas (com data e turno, não canceladas) para o dia, turno e modelo; sem OP, a meta lançada à mão no Dashboard |
| Disponibilidade das máquinas | Da Manutenção, sobre o tempo de turno das máquinas. A "Disp. da linha" do OEE é outra conta: turno com produção menos paradas |
| Rastreabilidade PPB | Expedidos no período com toda a lista do modelo consumida com origem fiscal (o lote do insumo não é exigido) |

O painel também traz o andamento das OPs, o Pareto de motivos de reprovação, bancada de reparo, MRB e 8D/5W2H,
ocorrências por máquina, preventivas vencidas, peças MRO abaixo do mínimo, checklists TPM e pedidos de reposição.
Os blocos dizem na legenda o que é "agora" e o que é do período.

## 6. Como rodar

### Demonstração completa (só precisa de Docker)

`iniciar-demo.bat` no Windows ou `./iniciar-demo.sh` no Linux/macOS. Abre em **http://localhost:8080**, com dados dos
últimos 7 dias. Os parâmetros `parar` e `zerar` encerram ou apagam os dados.

### Desenvolvimento

```bash
docker compose -f docker-compose.dev.yml up -d     # PostgreSQL: bancos amatech e amatech_testes, porta 5432
cd backend
python -m alembic upgrade head                      # cria/atualiza o banco amatech
python -m scripts.seed_demo                         # personas e dados de exemplo (só em tabelas vazias)
python -m uvicorn app.main:app --port 8000          # API em http://127.0.0.1:8000/api/docs
cd ../frontend && npm ci && npx ng serve            # telas em http://localhost:4200
```

Se o `ng test` ou o `ng serve` disser `Could not find the '@angular/build:...' builder`, o `node_modules` está
desatualizado em relação ao `package-lock.json`: rode `npm ci` de novo.

**Docker dentro do WSL (Windows sem Docker Desktop):**
- O WSL desliga quando fica ocioso e leva o contêiner do Postgres junto, porque ele não tem reinício automático.
  Mantenha-o ligado durante o trabalho (por exemplo, `wsl -d Ubuntu -- sleep infinity` numa janela à parte) e suba o
  banco de novo com `docker compose -f docker-compose.dev.yml up -d`.
- Com o contêiner no ar e o WSL em modo `nat`, o Windows alcança `localhost:5432`. Em outra máquina, com rede
  `mirrored`, a porta não era alcançável a partir do Windows. A alternativa registrada em
  [HANDOFF_POSTGRES.md](HANDOFF_POSTGRES.md) é rodar o backend dentro do WSL.
- Scripts `.sh` gravados pelo Windows podem vir com CRLF. Rode com `tr -d '\r' < script.sh | bash`.

## 7. Testes

| Suíte | Comando | Último resultado (04/12/2026, commit `47fb964`) |
| --- | --- | --- |
| Backend | `cd backend && python -m pytest -q` | **203 passando**, no PostgreSQL, nenhum pulado |
| Modelos × migrações | `cd backend && python -m alembic check` | **Em sincronia** (num banco vazio, depois do `upgrade head`) |
| Frontend | `cd frontend && npx ng test --watch=false` | **69 passando** (10 arquivos) |

- **Banco dos testes do backend:**
  1. Usam `AMATECH_TEST_DATABASE_URL`, se definida.
  2. Sem ela, usam o Postgres do `docker-compose.dev.yml` (banco `amatech_testes`).
  3. Sem Postgres no ar, caem num SQLite em memória, que cobre as regras mas não substitui o Postgres.
- Para garantir que rodou no Postgres, defina a URL explicitamente:
  `AMATECH_TEST_DATABASE_URL=postgresql+psycopg://amatech:amatech@localhost:5432/amatech_testes`.
- **CI (GitHub Actions):** `backend-testes.yml` (Alembic e pytest no Postgres), `frontend-testes.yml` e
  `erp-imagens.yml` (publica `ghcr.io/radierfalk/amatech-smart-factory-api` e `-web` a cada push na `main` que
  mexa em `backend/` ou `frontend/`). Cada workflow só roda quando o push mexe na pasta dele.
- **Situação do CI em 04/12/2026:**
  - No push de `b41bd0e`, os testes do backend e as imagens do ERP passaram.
  - Os testes do frontend rodaram pela última vez em `36d5bf2`, e passaram.
  - O push anterior (`36d5bf2`) tinha falhado no `alembic check`: o modelo de `ras.producoes` estava sem o
    `ondelete="SET NULL"` de duas chaves estrangeiras que a migração `0010` já tinha. O `b41bd0e` corrigiu.

## 8. Deploy

Docker Swarm com Traefik na rede `VandreNet` e HTTPS por Let's Encrypt. Só o `erp-web` fica exposto; a API e o banco
ficam numa rede interna, sem porta publicada. Configuração, migração dos dados do legado, cópia de segurança e volta
para o sistema antigo estão em [SERVIDOR_ERP.md](SERVIDOR_ERP.md).

Imagens, Swarm de teste e migração dos volumes foram validados no Docker do WSL (ver
[HANDOFF_POSTGRES.md](HANDOFF_POSTGRES.md)). A publicação das imagens no GHCR funciona: o workflow **Imagens do ERP**
publicou com sucesso no push de 04/12. **Não validados:** o Traefik com HTTPS de verdade e o servidor baixando as
imagens do GHCR (se o pacote for privado, o servidor precisa de `docker login ghcr.io`). Este documento não
confirma se a virada já foi feita no servidor de produção.

## 9. Histórico recente

| Data | O que mudou |
| --- | --- |
| 10 a 12/11 | Fundação do ERP novo: API única, PostgreSQL com schemas por módulo, migração dos dados SQLite (`scripts/migrar_sqlite.py`), módulos USR, MNT, QLD, RAS e DSH no backend e no Angular |
| 12/11 | Imagens Docker, stack Swarm e guia de servidor do ERP |
| 13 a 15/11 | Ordens de Produção, kitting e etapas PPB/SUFRAMA (RAS); bancada de reparo, MRB e 8D (QLD); try-out, preventivas e MRO (MNT); alertas e auditoria; onze personas |
| 17/11 | Personas adequadas ao chão de fábrica e demonstração guiada "Um Dia na Fábrica" |
| 03/12 | Pedidos de reposição agrupados e consumo de materiais no fim da produção (migração `0013`) |
| 04/12 | Correção do modelo de `ras.producoes` (`ondelete="SET NULL"` em `ordem_producao_id` e `estacao_atual_id`), que deixava o `alembic check` do CI vermelho |
| 04/12 | Dashboard: cada notebook conta uma vez, retrabalho com uma definição só, rótulos de disponibilidade, Rastreabilidade PPB, meta vinda das OPs (turno planejado na OP) e dados novos de PCP, bancada, MRB/8D, preventivas, MRO, TPM e reposição. Sem migração nova |

## 10. Pendências e pontos de atenção

- **README desatualizado:** descreve o portal Streamlit como forma principal de rodar e lista só 6 personas.
- **Migração `0009`:** não desfaz (`alembic downgrade`) com as personas novas cadastradas, por causa da restrição de
  perfil. Para recriar o banco do zero, apague o banco e rode `alembic upgrade head`.
- **Solicitações antigas** de material, criadas antes de 03/12 pelo botão "Solicitar a lista do modelo", continuam no
  banco e aparecem em Materiais › Entregas à linha como "Avulsa". Podem ser canceladas.
- **Peças de reparo e de perda na linha** saem do estoque na entrega, e não no fim da produção, por decisão de
  projeto.
- **Lista de consumo:** a aba Materiais › Movimentações mostra uma linha por componente de cada notebook terminado.
  Com muitos notebooks, vale agrupar por notebook.
- **Pendências registradas em [HANDOFF_POSTGRES.md](HANDOFF_POSTGRES.md):** Traefik/HTTPS em produção, o servidor
  baixando as imagens do GHCR e a virada definitiva do Streamlit.

## 11. Onde está cada coisa

| Preciso de… | Arquivo |
| --- | --- |
| Personas e acesso aos módulos | `backend/app/core/rbac.py` |
| Configuração (variáveis `AMATECH_*`) | `backend/app/core/config.py` |
| Regras de um módulo | `backend/app/modulos/<módulo>/` (serviço, `rotas.py`) |
| Estrutura do banco | `backend/app/modulos/<módulo>/modelos.py` e `backend/alembic/versions/` |
| Dados de demonstração | `backend/scripts/seed_demo.py` e `backend/scripts/demo_*.py` |
| Telas | `frontend/src/app/modulos/<módulo>/paginas/` |
| Rotas do Angular | `frontend/src/app/app.routes.ts` |
| Histórico da migração para o ERP novo | [HANDOFF_POSTGRES.md](HANDOFF_POSTGRES.md) |
| Novidades do ERP (novembro) | [Novidades_ERP_AMATECH.pdf](Novidades_ERP_AMATECH.pdf) |
| Integração entre os sistemas legados | [RESUMO_ALTERACOES.md](RESUMO_ALTERACOES.md) |
