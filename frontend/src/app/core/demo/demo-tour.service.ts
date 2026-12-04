import { HttpClient } from '@angular/common/http';
import { Injectable, OnDestroy, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../auth/auth.service';
import { mensagemDeErro } from '../erros';
import { ModuloERP, Usuario } from '../modelos';

export interface AtoRoteiroDemo {
  ato: number;
  titulo: string;
  persona_matricula: string;
  persona_nome: string;
  perfil: string;
  modulo: string;
  rota_frontend: string;
  acao_resumo: string;
  narracao: string;
}

export interface ContextoDemo {
  op_id?: number | null;
  primeira_producao_id?: number | null;
  primeira_serie?: string | null;
  quarta_producao_id?: number | null;
  quarta_serie?: string | null;
  quinta_producao_id?: number | null;
  quinta_serie?: string | null;
  os_corretiva_id?: number | null;
}

export interface EstadoDemo {
  codigo_op: string;
  op_criada: boolean;
  status_op: string | null;
  atos_concluidos: number;
  total_atos: number;
  atos: { ato: number; titulo: string; concluido: boolean }[];
  roteiro: AtoRoteiroDemo[];
  contexto?: ContextoDemo;
}

export interface RespostaAtoDemo {
  ato: AtoRoteiroDemo;
  ja_executado: boolean;
  detalhes: Record<string, unknown>;
  estado: EstadoDemo;
}

export type EstadoCursorDemo = 'parado' | 'movendo' | 'clicando' | 'digitando' | 'selecionando';

export interface CursorPosicaoDemo {
  x: number;
  y: number;
  visivel: boolean;
}

export interface CliqueOndaDemo {
  x: number;
  y: number;
  seq: number;
}

export interface PassoFocoDemo {
  indice: number;
  totalNoAto: number;
  etiquetaComponente: string;
  seletor: string;
  rota: (ctx?: ContextoDemo) => string;
  personaMatricula: string;
  personaNome: string;
  perfil: string;
  acaoManipulacao: string;
  relato: string;
  executarVisual?: (ctxExec: ExecutorVisualDemo) => Promise<void>;
}

export interface ExecutorVisualDemo {
  readonly idExec: number;
  readonly ctx: ContextoDemo | undefined;
  readonly jaConcluido: boolean;
  moverCursorPara(el: HTMLElement, etiqueta: string): Promise<boolean>;
  clicarVisual(el: HTMLElement, etiqueta: string, esperaAposMs?: number): Promise<boolean>;
  clicarBotaoPorTexto(container: ParentNode, trecho: string, etiqueta?: string): Promise<boolean>;
  digitarVisual(el: HTMLInputElement | HTMLTextAreaElement, texto: string, etiqueta?: string): Promise<boolean>;
  selecionarVisual(sel: HTMLSelectElement, trecho: string, etiqueta?: string): Promise<boolean>;
  aguardarElemento<T extends Element>(busca: () => T | null, timeoutMs?: number): Promise<T | null>;
  aguardarCondicao(cond: () => boolean, timeoutMs?: number): Promise<boolean>;
  marcarAlvo(el: Element | null): boolean;
  aguardar(ms: number): Promise<boolean>;
  atualizarEstado(): Promise<ContextoDemo | undefined>;
  notificarFoco(): void;
}

interface RespostaTrocaPersonaDemo {
  access_token: string;
  token_type: 'bearer';
  usuario: Omit<Usuario, 'criado_em'> & { criado_em?: string };
  modulos: ModuloERP[];
}

const CHAVE_DEMO_ATIVA = 'amatech_demo_tour_ativo';
/**
 * Multiplicador ÚNICO de velocidade da demonstração.
 * 1 = ritmo rápido original · 2 = 2x mais lento · 3 = 3x mais lento.
 * Afeta movimento do cursor, cliques, digitação e pausas entre focos.
 */
export const VELOCIDADE_DEMO = 2.5;

const PAUSA_POS_MANIPULACAO_MS = 2200 * VELOCIDADE_DEMO;

function buscarBotaoPorTexto(container: ParentNode, trecho: string): HTMLButtonElement | null {
  const alvo = trecho.toLowerCase();
  const botoes = Array.from(container.querySelectorAll('button'));
  return (
    botoes.find((b) => !b.disabled && (b.textContent ?? '').toLowerCase().includes(alvo)) ??
    botoes.find((b) => (b.textContent ?? '').toLowerCase().includes(alvo)) ??
    null
  );
}

function buscarLinha(container: ParentNode, ...trechos: string[]): HTMLTableRowElement | null {
  const linhas = Array.from(container.querySelectorAll<HTMLTableRowElement>('tbody tr'));
  return (
    linhas.find((tr) => {
      const txt = (tr.textContent ?? '').toLowerCase();
      return trechos.every((t) => txt.includes(t.toLowerCase()));
    }) ?? null
  );
}

function definirValorNativo(el: HTMLInputElement | HTMLTextAreaElement, valor: string): void {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const desc = Object.getOwnPropertyDescriptor(proto, 'value');
  if (desc?.set) {
    desc.set.call(el, valor);
  } else {
    el.value = valor;
  }
  el.dispatchEvent(new Event('input', { bubbles: true }));
}

function encontrarIndexOpcao(sel: HTMLSelectElement, trecho: string): number {
  const opts = Array.from(sel.options);
  const alvo = trecho.trim().toLowerCase();
  if (alvo) {
    const idx = opts.findIndex((o) => !o.disabled && (o.textContent ?? '').toLowerCase().includes(alvo));
    if (idx >= 0) return idx;
    const idxVal = opts.findIndex((o) => !o.disabled && (o.value ?? '').toLowerCase().includes(alvo));
    if (idxVal >= 0) return idxVal;
  }
  return opts.findIndex((o) => !o.disabled && o.value !== '0: 0' && o.value !== '');
}

async function preencherSubmit(
  ex: ExecutorVisualDemo,
  formSel: string,
  acoes: () => Promise<void>,
  textoBtn: string,
  seletorResultado = '.aviso.sucesso',
): Promise<boolean> {
  const form = await ex.aguardarElemento(() => document.querySelector<HTMLFormElement>(formSel));
  if (!form) return false;
  await acoes();
  const btn = buscarBotaoPorTexto(form, textoBtn);
  if (!btn) return false;
  const ok = await ex.clicarVisual(btn, `Clicando: ${textoBtn}`);
  if (!ok) return false;
  await ex.aguardarCondicao(() => Boolean(document.querySelector(seletorResultado)), 5000);
  ex.notificarFoco();
  return true;
}

function passosParaAto(ato: AtoRoteiroDemo | null): PassoFocoDemo[] {
  if (!ato) return [];
  const rotaProd1 = (c?: ContextoDemo) =>
    c?.primeira_producao_id ? `/rastreabilidade/producoes/${c.primeira_producao_id}` : '/rastreabilidade/producoes';
  const rotaOs = (c?: ContextoDemo) => (c?.os_corretiva_id ? `/manutencao/ordens/${c.os_corretiva_id}` : '/manutencao/fila');

  switch (ato.ato) {
    case 1:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Formulário BOM · Modelo AMT-DEMO-N14',
          seletor: 'am-cadastros-ras form.grade-form, am-cadastros-ras .cartao',
          rota: () => '/rastreabilidade/cadastros',
          personaMatricula: 'ENG-0001',
          personaNome: 'Eduardo Nogueira',
          perfil: 'Engenheiro de Processo e Qualidade',
          acaoManipulacao: 'Clica em Editar na linha do modelo AMT-DEMO-N14 para conferir estrutura PPB-ZFM e meta do turno.',
          relato: 'O Engenheiro abre a BOM real na tela para confirmar os 4 componentes vinculados e a conformidade PPB/SUFRAMA.',
          executarVisual: async (ex) => {
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'AMT-DEMO-N14'));
            if (!tr) return;
            const btnEditar = buscarBotaoPorTexto(tr, 'Editar');
            if (btnEditar) await ex.clicarVisual(btnEditar, 'Abrindo BOM de AMT-DEMO-N14', 250);
            const inpNome = await ex.aguardarElemento(() =>
              document.querySelector<HTMLInputElement>('am-cadastros-ras form.grade-form input[formcontrolname="nome"]'),
            );
            if (inpNome) await ex.moverCursorPara(inpNome, 'Conferindo modelo e BOM PPB');
            const inpMeta = document.querySelector<HTMLInputElement>('am-cadastros-ras form.grade-form input[formcontrolname="meta"]');
            if (inpMeta) await ex.moverCursorPara(inpMeta, 'Meta diária: 5 un.');
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Catálogo de Modelos & Metas',
          seletor: 'am-cadastros-ras tr[data-demo-alvo="ativo"], am-cadastros-ras section.tabela-rolagem',
          rota: () => '/rastreabilidade/cadastros',
          personaMatricula: 'ENG-0001',
          personaNome: 'Eduardo Nogueira',
          perfil: 'Engenheiro de Processo e Qualidade',
          acaoManipulacao: 'Audita o modelo AMT-DEMO-N14 ativo no catálogo industrial com 4 itens na lista técnica.',
          relato: 'Com a BOM PPB-ZFM validada e a meta do turno configurada, a engenharia libera a estrutura para o PCPM.',
          executarVisual: async (ex) => {
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'AMT-DEMO-N14'));
            ex.marcarAlvo(tr);
            ex.notificarFoco();
            if (tr) await ex.moverCursorPara(tr, 'AMT-DEMO-N14 validado (4 itens BOM)');
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Plano Preventivo Periódico (FCT)',
          seletor: 'am-preventivas form.formulario, am-preventivas section.cartao',
          rota: () => '/manutencao/preventivas',
          personaMatricula: 'TEC-2001',
          personaNome: 'João Lima Silva',
          perfil: 'Técnico de Manutenção',
          acaoManipulacao: 'Acessa Planos Periódicos, preenche nome, periodicidade (30 dias) e checklist, e cadastra o plano do FCT.',
          relato: 'A manutenção cadastra pelo formulário real o plano preventivo periódico com passos obrigatórios para TEST-02-DEMO.',
          executarVisual: async (ex) => {
            const tabPlanos = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Planos'));
            if (tabPlanos) await ex.clicarVisual(tabPlanos, 'Aba Planos Periódicos', 200);
            if (ex.jaConcluido) return;
            await preencherSubmit(
              ex,
              'am-preventivas form.formulario',
              async () => {
                const sel = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-preventivas select[formcontrolname="equipamento_id"]'),
                );
                if (sel) await ex.selecionarVisual(sel, 'TEST-02-DEMO', 'Máquina TEST-02-DEMO');
                const nome = document.querySelector<HTMLInputElement>('am-preventivas input[formcontrolname="nome"]');
                if (nome) await ex.digitarVisual(nome, 'Calibração Preventiva FCT 30 Dias', 'Digitando nome do plano');
                const dias = document.querySelector<HTMLInputElement>('am-preventivas input[formcontrolname="periodicidade_dias"]');
                if (dias) await ex.digitarVisual(dias, '30', 'Periodicidade: 30 dias');
                const ciclos = document.querySelector<HTMLInputElement>('am-preventivas input[formcontrolname="limite_ciclos"]');
                if (ciclos) await ex.digitarVisual(ciclos, '500', 'Limite: 500 ciclos');
                const passos = document.querySelector<HTMLInputElement>('am-preventivas input[formcontrolname="passos_texto"]');
                if (passos) {
                  await ex.digitarVisual(
                    passos,
                    'Conferir resistência de pinos pogo <= 0.5 Ohm; Validar aterramento e fonte 24V',
                    'Digitando passos do checklist',
                  );
                }
              },
              'Cadastrar Plano Preventivo',
            );
          },
        },
      ];

    case 2:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Simulador Clear-to-Build (CTB)',
          seletor: 'am-ordens .grade-topo > section.cartao:first-child',
          rota: () => '/rastreabilidade/ordens',
          personaMatricula: 'PCP-0001',
          personaNome: 'Paulo Castro',
          perfil: 'Analista de PCPM',
          acaoManipulacao: 'Seleciona AMT-DEMO-N14, digita quantidade = 5 e clica no botão real [Simular Clear-to-Build].',
          relato: 'Paulo executa a simulação CTB pela tela, verificando em tempo real a disponibilidade de estoque e o índice PPB (50%).',
          executarVisual: async (ex) => {
            await preencherSubmit(
              ex,
              'am-ordens form.form-ctb',
              async () => {
                const sel = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-ordens form.form-ctb select[formcontrolname="modelo_id"]'),
                );
                if (sel) await ex.selecionarVisual(sel, 'AMT-DEMO-N14', 'Modelo AMT-DEMO-N14');
                const qtd = document.querySelector<HTMLInputElement>('am-ordens form.form-ctb input[formcontrolname="quantidade"]');
                if (qtd) await ex.digitarVisual(qtd, '5', 'Quantidade: 5 un.');
              },
              'Simular Clear-to-Build',
              'am-ordens .caixa-resultado-ctb',
            );
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Abertura de Ordem de Produção (OP)',
          seletor: 'am-ordens .grade-topo > section.cartao:last-child',
          rota: () => '/rastreabilidade/ordens',
          personaMatricula: 'PCP-0001',
          personaNome: 'Paulo Castro',
          perfil: 'Analista de PCPM',
          acaoManipulacao: 'Preenche AMT-DEMO-N14, 5 unidades, código OP-DEMO-DIA e aciona [Abrir e Liberar OP (Gerar Seriais)].',
          relato: 'Ao clicar em Abrir e Liberar OP, a tela gera 5 números de série sequenciais no banco e coloca a OP na fila do Almoxarifado.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            await preencherSubmit(
              ex,
              'am-ordens form.form-op',
              async () => {
                const sel = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-ordens form.form-op select[formcontrolname="modelo_id"]'),
                );
                if (sel) await ex.selecionarVisual(sel, 'AMT-DEMO-N14', 'Modelo AMT-DEMO-N14');
                const qtd = document.querySelector<HTMLInputElement>('am-ordens form.form-op input[formcontrolname="quantidade_meta"]');
                if (qtd) await ex.digitarVisual(qtd, '5', 'Meta da OP: 5 unidades');
                const cod = document.querySelector<HTMLInputElement>('am-ordens form.form-op input[formcontrolname="codigo_op"]');
                if (cod) await ex.digitarVisual(cod, 'OP-DEMO-DIA', 'Digitando OP-DEMO-DIA');
              },
              'Abrir e Liberar OP',
            );
            await ex.atualizarEstado();
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Ordens Cadastradas · OP-DEMO-DIA',
          seletor: 'am-ordens tr[data-demo-alvo="ativo"], am-ordens > .pagina > section.cartao:last-of-type',
          rota: () => '/rastreabilidade/ordens',
          personaMatricula: 'PCP-0001',
          personaNome: 'Paulo Castro',
          perfil: 'Analista de PCPM',
          acaoManipulacao: 'Localiza a OP-DEMO-DIA recém-gerada na tabela com status Aguardando Kitting (ALM) e faixa serial sequencial.',
          relato: 'Os 5 números de série ficam rastreados desde o nascimento da Ordem até a expedição final.',
          executarVisual: async (ex) => {
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'OP-DEMO-DIA'));
            ex.marcarAlvo(tr);
            ex.notificarFoco();
            if (tr) await ex.moverCursorPara(tr, 'OP-DEMO-DIA criada com 5 seriais');
          },
        },
      ];

    case 3:
      return [
        {
          indice: 1,
          totalNoAto: 2,
          etiquetaComponente: 'Separação de Kit Fiscal (ALM)',
          seletor: 'am-kitting section.cartao',
          rota: () => '/rastreabilidade/kitting',
          personaMatricula: 'ALM-0001',
          personaNome: 'Carlos Oliveira',
          perfil: 'Almoxarife',
          acaoManipulacao: 'Digita o lote fiscal ZFM-PPB-2026-L01 na linha da OP-DEMO-DIA e clica em [Separar Kit e Baixar Estoque].',
          relato: 'Carlos vincula o lote de insumos ao kit físico pelo formulário de Kitting para rastreabilidade SUFRAMA; o estoque baixa quando cada notebook termina a produção.',
          executarVisual: async (ex) => {
            const tab = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Separar Kits'));
            if (tab) await ex.clicarVisual(tab, 'Aba Separar Kits (ALM)', 200);
            if (ex.jaConcluido) return;
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'OP-DEMO-DIA'));
            if (!tr) return;
            const inpLote = tr.querySelector<HTMLInputElement>('input.lote-input:not([readonly])');
            if (inpLote) await ex.digitarVisual(inpLote, 'ZFM-PPB-2026-L01', 'Digitando lote fiscal PPB');
            const btn = buscarBotaoPorTexto(tr, 'Separar Kit');
            if (btn) {
              await ex.clicarVisual(btn, 'Baixando kit no estoque');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-kitting .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 2,
          etiquetaComponente: 'Confirmação de Abastecimento (ALI)',
          seletor: 'am-kitting section.cartao',
          rota: () => '/rastreabilidade/kitting',
          personaMatricula: 'ALI-0001',
          personaNome: 'Aline Costa',
          perfil: 'Alimentador de Linha',
          acaoManipulacao: 'Abre a aba Confirmar Abastecimento (ALI) e clica em [Confirmar Abastecimento na Linha] na OP-DEMO-DIA.',
          relato: 'Aline confirma o recebimento físico dos componentes nos feeders da linha, liberando a OP para Setup e inspeção FAI.',
          executarVisual: async (ex) => {
            const tab = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Confirmar Abastecimento'));
            if (tab) await ex.clicarVisual(tab, 'Aba Abastecimento (ALI)', 250);
            if (ex.jaConcluido) return;
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'OP-DEMO-DIA'));
            if (!tr) return;
            const btn = buscarBotaoPorTexto(tr, 'Confirmar Abastecimento');
            if (btn) {
              await ex.clicarVisual(btn, 'Confirmando abastecimento nos feeders');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-kitting .aviso.sucesso')), 4000);
            }
          },
        },
      ];

    case 4:
      return [
        {
          indice: 1,
          totalNoAto: 2,
          etiquetaComponente: 'Liberação FAI (1ª Peça)',
          seletor: 'am-ordens tr[data-demo-alvo="ativo"], am-ordens > .pagina > section.cartao:last-of-type',
          rota: () => '/rastreabilidade/ordens',
          personaMatricula: 'QUA-0001',
          personaNome: 'Maria Santos',
          perfil: 'Inspetor de Qualidade',
          acaoManipulacao: 'Localiza OP-DEMO-DIA na grade de ordens e clica em [Aprovar FAI], destravando a ordem para EM_PRODUCAO.',
          relato: 'Maria realiza a inspeção da 1ª peça na linha e aprova formalmente o FAI diretamente na tela de Ordens.',
          executarVisual: async (ex) => {
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'OP-DEMO-DIA'));
            ex.marcarAlvo(tr);
            ex.notificarFoco();
            if (!tr || ex.jaConcluido) return;
            const btnFai = buscarBotaoPorTexto(tr, 'Aprovar FAI');
            if (btnFai) {
              await ex.clicarVisual(btnFai, 'Aprovando 1ª peça (FAI)');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-ordens .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 2,
          etiquetaComponente: 'Checklist Autônomo TPM (ESD / 5S)',
          seletor: 'am-preventivas form.formulario, am-preventivas section.cartao',
          rota: () => '/manutencao/preventivas',
          personaMatricula: 'OPE-0001',
          personaNome: 'João Silva',
          perfil: 'Operador de Produção',
          acaoManipulacao: 'Seleciona estação Teste Funcional e máquina TEST-02-DEMO, digita observação ESD/5S e salva o checklist TPM.',
          relato: 'O operador João valida pulseira antiestática, aterramento e organização 5S antes de iniciar os testes na estação FCT.',
          executarVisual: async (ex) => {
            const tab = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Checklist Diário TPM'));
            if (tab) await ex.clicarVisual(tab, 'Aba Checklist Diário TPM', 200);
            if (ex.jaConcluido) return;
            await preencherSubmit(
              ex,
              'am-preventivas form.formulario',
              async () => {
                const est = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-preventivas select[formcontrolname="estacao_id"]'),
                );
                if (est) await ex.selecionarVisual(est, 'Teste Funcional', 'Estação Teste Funcional');
                const eq = document.querySelector<HTMLSelectElement>('am-preventivas select[formcontrolname="equipamento_id"]');
                if (eq) await ex.selecionarVisual(eq, 'TEST-02-DEMO', 'Máquina TEST-02-DEMO');
                const obs = document.querySelector<HTMLInputElement>('am-preventivas input[formcontrolname="observacao"]');
                if (obs) {
                  await ex.digitarVisual(obs, 'Bancada FCT e pulseiras ESD aprovadas no início do turno.', 'Registrando parecer ESD/5S');
                }
              },
              'Salvar Checklist TPM',
            );
          },
        },
      ];

    case 5:
      return [
        {
          indice: 1,
          totalNoAto: 2,
          etiquetaComponente: 'Coletor/IoT & Liderança: Fluxo PPB Anti-Pulo',
          seletor: 'am-producao-detalhe form.grade, am-producao-detalhe .colunas',
          rota: rotaProd1,
          personaMatricula: 'LID-0001',
          personaNome: 'Lucas Dantas',
          perfil: 'Líder de Produção',
          acaoManipulacao: 'Tenta pular direto para Embalagem (recebe bloqueio 409 PPB), ativa sincronização do lote e avança 5 unidades ao FCT.',
          relato: 'O sistema comprova ao vivo a regra anti-pulo PPB na tela e em seguida registra a passagem sequencial até Teste Funcional (FCT).',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const form = await ex.aguardarElemento(() => document.querySelector<HTMLFormElement>('am-producao-detalhe form.grade'));
            if (!form) return;
            const selEtapa = form.querySelector<HTMLSelectElement>('select[formcontrolname="etapa_id"]');
            if (selEtapa) await ex.selecionarVisual(selEtapa, 'Embalagem', 'Testando pulo para Embalagem');
            const btnMudar = buscarBotaoPorTexto(form, 'Mudar etapa');
            if (btnMudar) {
              await ex.clicarVisual(btnMudar, 'Testando bloqueio anti-pulo');
              const erroEl = await ex.aguardarElemento(() => document.querySelector('am-producao-detalhe .aviso.erro'), 4000);
              if (erroEl) {
                await ex.moverCursorPara(erroEl as HTMLElement, 'Bloqueio PPB ativo na linha!');
                await ex.aguardar(700);
              }
            }
            const chkLote = form.querySelector<HTMLInputElement>('input[formcontrolname="aplicar_lote"]');
            if (chkLote && !chkLote.checked) {
              await ex.clicarVisual(chkLote, 'Ativando avanço do lote via Coletor/IoT', 200);
            }
            if (selEtapa) await ex.selecionarVisual(selEtapa, 'Teste Funcional', 'Selecionando Teste Funcional (FCT)');
            const btnSubmit = buscarBotaoPorTexto(form, 'Mudar etapa');
            if (btnSubmit) {
              await ex.clicarVisual(btnSubmit, 'Avançando as 5 unidades até FCT');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-producao-detalhe .aviso.sucesso')), 8000);
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 2,
          etiquetaComponente: 'Operador: Solicitação de Material de Processo',
          seletor: 'am-producao-detalhe .secao-materiais, am-producao-detalhe .aviso-operador-processo',
          rota: rotaProd1,
          personaMatricula: 'OPE-0001',
          personaNome: 'João Silva',
          perfil: 'Operador de Produção',
          acaoManipulacao: 'Perfil Operador visualiza tela sem avaliação de qualidade e clica em [Solicitar a lista do modelo] em Materiais.',
          relato: 'João fica focado na máquina e no abastecimento do posto, disparando a requisição de material pelo botão real da tela.',
          executarVisual: async (ex) => {
            const sec = await ex.aguardarElemento(() => document.querySelector<HTMLElement>('am-producao-detalhe .secao-materiais'));
            if (!sec || ex.jaConcluido) return;
            const btn = buscarBotaoPorTexto(sec, 'Solicitar a lista');
            if (btn) {
              await ex.clicarVisual(btn, 'Solicitando lista de insumos do modelo');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-producao-detalhe .aviso.sucesso')), 4000);
            }
          },
        },
      ];

    case 6:
      return [
        {
          indice: 1,
          totalNoAto: 4,
          etiquetaComponente: 'Abertura de Chamado Corretivo (OPE)',
          seletor: 'am-abrir-chamado form.formulario',
          rota: () => '/manutencao/abrir',
          personaMatricula: 'OPE-0001',
          personaNome: 'João Silva',
          perfil: 'Operador de Produção',
          acaoManipulacao: 'Seleciona TEST-02-DEMO, marca prioridade Alta, descreve a falha da sonda e clica em [Abrir chamado e parar máquina].',
          relato: 'Ao perceber falha de contato no testador FCT, o operador abre a OS corretiva parando imediatamente o ativo na fábrica.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const form = await ex.aguardarElemento(() => document.querySelector<HTMLFormElement>('am-abrir-chamado form.formulario'));
            if (!form) return;
            const sel = form.querySelector<HTMLSelectElement>('select[formcontrolname="equipamento_id"]');
            if (sel) await ex.selecionarVisual(sel, 'TEST-02-DEMO', 'Selecionando TEST-02-DEMO');
            const radioAlta = form.querySelector<HTMLInputElement>('input[type="radio"][value="ALTA"]');
            if (radioAlta) await ex.clicarVisual(radioAlta.parentElement ?? radioAlta, 'Prioridade ALTA', 180);
            const txt = form.querySelector<HTMLTextAreaElement>('textarea[formcontrolname="descricao_falha"]');
            if (txt) await ex.digitarVisual(txt, 'Falha intermitente de leitura na matriz de sondas FCT Posto 02', 'Descrevendo sintoma');
            const btn = buscarBotaoPorTexto(form, 'Abrir chamado');
            if (btn) {
              await ex.clicarVisual(btn, 'Parando máquina e abrindo OS');
              await ex.aguardarCondicao(() => !document.querySelector('am-abrir-chamado'), 4500);
              await ex.atualizarEstado();
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 4,
          etiquetaComponente: 'Assumir OS & Bloqueio MRO Zerado',
          seletor: 'am-ordem-servico .colunas',
          rota: rotaOs,
          personaMatricula: 'TEC-2001',
          personaNome: 'João Lima Silva',
          perfil: 'Técnico de Manutenção',
          acaoManipulacao: 'Assume a OS, tenta baixar PN-DEMO-SONDA (erro de estoque zerado MRO) e clica em [Pausar (Aguardar peça MRO)].',
          relato: 'O sistema impede uso de peça sem saldo MRO e separa o tempo de espera em AGUARDANDO_PECA para não distorcer o MTTR.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const btnAssumir = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Assumir esta OS'));
            if (btnAssumir) {
              await ex.clicarVisual(btnAssumir, 'Assumindo Ordem de Serviço', 350);
              await ex.aguardarElemento(() => document.querySelector('am-ordem-servico .nova-peca select'), 4000);
            }
            const formPeca = document.querySelector<HTMLFormElement>('am-ordem-servico .nova-peca');
            if (formPeca) {
              const selPeca = formPeca.querySelector<HTMLSelectElement>('select[formcontrolname="peca_id"]');
              if (selPeca) await ex.selecionarVisual(selPeca, 'PN-DEMO-SONDA', 'Tentando vincular PN-DEMO-SONDA');
              const qtd = formPeca.querySelector<HTMLInputElement>('input[formcontrolname="quantidade"]');
              if (qtd) await ex.digitarVisual(qtd, '1', 'Quantidade: 1');
              const btnAdd = buscarBotaoPorTexto(formPeca, 'Adicionar');
              if (btnAdd) {
                await ex.clicarVisual(btnAdd, 'Tentando baixar peça');
                const err = await ex.aguardarElemento(() => document.querySelector('am-ordem-servico .aviso.erro'), 4000);
                if (err) {
                  await ex.moverCursorPara(err as HTMLElement, 'Estoque MRO zerado!');
                  await ex.aguardar(650);
                }
              }
            }
            const btnPausar = buscarBotaoPorTexto(document, 'Aguardar peça MRO');
            if (btnPausar) {
              await ex.clicarVisual(btnPausar, 'Pausando OS em AGUARDANDO_PECA');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-ordem-servico .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 3,
          totalNoAto: 4,
          etiquetaComponente: 'Reposição de Estoque MRO (Gestão)',
          seletor: 'am-cadastros-mnt tr[data-demo-alvo="ativo"], am-cadastros-mnt section.tabela-rolagem',
          rota: () => '/manutencao/cadastros',
          personaMatricula: 'GES-0001',
          personaNome: 'Orlando Vandres',
          perfil: 'Supervisor / Gestor',
          acaoManipulacao: 'Abre a aba Peças em Cadastros MNT e clica duas vezes em [+5 MRO] na sonda PN-DEMO-SONDA (saldo: 10 UN).',
          relato: 'O Supervisor abastece o saldo MRO na tela de cadastros, destravando o atendimento técnico da OS pausada.',
          executarVisual: async (ex) => {
            const tabPecas = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Peças'));
            if (tabPecas) await ex.clicarVisual(tabPecas, 'Aba Peças MRO', 250);
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'PN-DEMO-SONDA'));
            ex.marcarAlvo(tr);
            ex.notificarFoco();
            if (!tr || ex.jaConcluido) return;
            const btnRepor = buscarBotaoPorTexto(tr, '+5 MRO');
            if (btnRepor) {
              await ex.clicarVisual(btnRepor, 'Repondo +5 UN MRO', 450);
              const btnRepor2 = buscarBotaoPorTexto(buscarLinha(document, 'PN-DEMO-SONDA') ?? document, '+5 MRO');
              if (btnRepor2) {
                await ex.clicarVisual(btnRepor2, 'Completando 10 UN no MRO');
                await ex.aguardarCondicao(() => Boolean(document.querySelector('am-cadastros-mnt .aviso.sucesso')), 4000);
              }
            }
          },
        },
        {
          indice: 4,
          totalNoAto: 4,
          etiquetaComponente: 'Retomar OS, Trocar Peça & Enviar Try-out',
          seletor: 'am-ordem-servico .colunas > section.cartao:last-child, am-ordem-servico .colunas',
          rota: rotaOs,
          personaMatricula: 'TEC-2001',
          personaNome: 'João Lima Silva',
          perfil: 'Técnico de Manutenção',
          acaoManipulacao: 'Retoma a OS, adiciona PN-DEMO-SONDA (1 UN), digita diagnóstico/causa raiz e clica em [Enviar p/ Try-out].',
          relato: 'Com a peça reposta, o técnico finaliza o conserto, registra o laudo e envia o FCT para validação dupla (Try-out).',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const btnRetomar = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Retomar atendimento'));
            if (btnRetomar) {
              await ex.clicarVisual(btnRetomar, 'Retomando OS', 350);
              await ex.aguardarElemento(() => document.querySelector('am-ordem-servico .nova-peca select'), 4000);
            }
            const formPeca = document.querySelector<HTMLFormElement>('am-ordem-servico .nova-peca');
            if (formPeca) {
              const selPeca = formPeca.querySelector<HTMLSelectElement>('select[formcontrolname="peca_id"]');
              if (selPeca) await ex.selecionarVisual(selPeca, 'PN-DEMO-SONDA', 'Selecionando PN-DEMO-SONDA');
              const qtd = formPeca.querySelector<HTMLInputElement>('input[formcontrolname="quantidade"]');
              if (qtd) await ex.digitarVisual(qtd, '1', 'Quantidade: 1 UN');
              const btnAdd = buscarBotaoPorTexto(formPeca, 'Adicionar');
              if (btnAdd) {
                await ex.clicarVisual(btnAdd, 'Aplicando peça na OS', 350);
                await ex.aguardarCondicao(() => Boolean(document.querySelector('am-ordem-servico .aviso.sucesso')), 4000);
              }
            }
            await preencherSubmit(
              ex,
              'am-ordem-servico form.laudo',
              async () => {
                const diag = document.querySelector<HTMLTextAreaElement>('am-ordem-servico textarea[formcontrolname="diagnostico_tecnico"]');
                if (diag) await ex.digitarVisual(diag, 'Substituída sonda pogo desgastada no bloco FCT', 'Digitando diagnóstico');
                const causa = document.querySelector<HTMLInputElement>('am-ordem-servico input[formcontrolname="causa_raiz"]');
                if (causa) await ex.digitarVisual(causa, 'Desgaste natural do componente', 'Informando causa raiz');
              },
              'Enviar p/ Try-out',
            );
          },
        },
      ];

    case 7:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Try-out Operacional (Líder)',
          seletor: 'am-ordem-servico .colunas > section.cartao:first-child',
          rota: rotaOs,
          personaMatricula: 'LID-0001',
          personaNome: 'Lucas Dantas',
          perfil: 'Líder de Produção',
          acaoManipulacao: 'Digita parecer operacional no bloco Try-out da OS e clica no botão real [Aprovar Try-out (Operação)].',
          relato: 'O Líder de Produção aprova o funcionamento mecânico e elétrico da máquina após o conserto da manutenção.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const tryout = await ex.aguardarElemento(() => document.querySelector<HTMLElement>('am-ordem-servico .tryout'));
            if (!tryout) return;
            const inp = tryout.querySelector<HTMLInputElement>('input');
            if (inp) await ex.digitarVisual(inp, 'Leitura mecânica e elétrica estável', 'Parecer de Operação');
            const btn = buscarBotaoPorTexto(tryout, 'Aprovar Try-out (Operação)');
            if (btn) {
              await ex.clicarVisual(btn, 'Assinando Try-out Operação');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-ordem-servico .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Try-out de Qualidade (Inspetor)',
          seletor: 'am-ordem-servico .colunas > section.cartao:first-child',
          rota: rotaOs,
          personaMatricula: 'QUA-0001',
          personaNome: 'Maria Santos',
          perfil: 'Inspetor de Qualidade',
          acaoManipulacao: 'Digita validação de Golden Sample no bloco Try-out e clica em [Aprovar Try-out (Qualidade)], concluindo a OS.',
          relato: 'A Qualidade assina a segunda liberação obrigatória, encerrando a OS e retornando TEST-02-DEMO a OPERACIONAL.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const tryout = await ex.aguardarElemento(() => document.querySelector<HTMLElement>('am-ordem-servico .tryout'));
            if (!tryout) return;
            const inp = tryout.querySelector<HTMLInputElement>('input');
            if (inp) await ex.digitarVisual(inp, 'Golden sample aprovada sem desvios', 'Parecer de Qualidade');
            const btn = buscarBotaoPorTexto(tryout, 'Aprovar Try-out (Qualidade)');
            if (btn) {
              await ex.clicarVisual(btn, 'Liberando máquina para produção');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-ordem-servico .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Equipamento Liberado (OPERACIONAL)',
          seletor: 'am-painel-mnt article[data-demo-alvo="ativo"], am-painel-mnt .grade',
          rota: () => '/manutencao/painel',
          personaMatricula: 'QUA-0001',
          personaNome: 'Maria Santos',
          perfil: 'Inspetor de Qualidade',
          acaoManipulacao: 'Confere no painel sinótico de máquinas o card da TEST-02-DEMO em verde (OPERACIONAL).',
          relato: 'Com a dupla validação concluída, o testador FCT volta à cor verde e fica liberado para os testes de qualidade do turno.',
          executarVisual: async (ex) => {
            const card = await ex.aguardarElemento(() =>
              Array.from(document.querySelectorAll('am-painel-mnt article.maquina')).find((el) =>
                (el.textContent ?? '').includes('TEST-02-DEMO'),
              ) ?? null,
            );
            ex.marcarAlvo(card);
            ex.notificarFoco();
            if (card) await ex.moverCursorPara(card as HTMLElement, 'TEST-02-DEMO · OPERACIONAL');
          },
        },
      ];

    case 8:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Registro de RNC na 4ª Unidade (FCT)',
          seletor: 'am-formulario-ocorrencia form.formulario',
          rota: () => '/qualidade/registrar',
          personaMatricula: 'QUA-0001',
          personaNome: 'Maria Santos',
          perfil: 'Inspetor de Qualidade',
          acaoManipulacao: 'Seleciona a 4ª unidade, estação Teste Funcional, defeito Tela e registra a RNC na raia de Triagem 910.',
          relato: 'A 4ª unidade reprova no FCT; a Inspetora preenche e envia o formulário oficial de não conformidade.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            await preencherSubmit(
              ex,
              'am-formulario-ocorrencia form.formulario',
              async () => {
                const prod = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="producao_id"]'),
                );
                if (prod) await ex.selecionarVisual(prod, ex.ctx?.quarta_serie || 'AMT-', '4ª unidade reprovada');
                const est = document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="estacao_id"]');
                if (est) await ex.selecionarVisual(est, 'Teste Funcional', 'Estação Teste Funcional');
                const maq = document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="equipamento_id"]');
                if (maq) await ex.selecionarVisual(maq, 'TEST-02-DEMO', 'Máquina TEST-02-DEMO');
                const def = document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="tipo_defeito_id"]');
                if (def) await ex.selecionarVisual(def, 'Tela', 'Defeito: Tela');
                const obs = document.querySelector<HTMLTextAreaElement>('am-formulario-ocorrencia textarea[formcontrolname="observacao"]');
                if (obs) await ex.digitarVisual(obs, 'Display sem iluminação de backlight no Teste Funcional FCT.', 'Observação da falha');
                const acao = document.querySelector<HTMLTextAreaElement>('am-formulario-ocorrencia textarea[formcontrolname="acao_realizada"]');
                if (acao) await ex.digitarVisual(acao, 'Produto retido na triagem 910 para diagnóstico em bancada.', 'Ação imediata');
              },
              'Registrar ocorrência',
            );
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Assunção na Bancada (Raia 920)',
          seletor: 'am-bancada-reparo > .pagina > section.cartao:first-of-type, am-bancada-reparo .grade-laudos',
          rota: () => '/qualidade/reparo',
          personaMatricula: 'REP-0001',
          personaNome: 'Renato Peixoto',
          perfil: 'Técnico de Reparo',
          acaoManipulacao: 'Na Fila de Triagem (910), Renato clica em [Assumir na Bancada (920)] abrindo o laudo técnico da unidade.',
          relato: 'O Técnico de Reparo puxa a unidade da triagem para sua bancada, gerando o Laudo de Reparo rastreável.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const tr = await ex.aguardarElemento(() =>
              buscarLinha(document, ex.ctx?.quarta_serie || 'Tela') ?? buscarLinha(document, 'Tela'),
            );
            if (!tr) return;
            const btn = buscarBotaoPorTexto(tr, 'Assumir na Bancada');
            if (btn) {
              await ex.clicarVisual(btn, 'Assumindo RNC na bancada 920');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-bancada-reparo .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Pedido US-REP-05 ao Almoxarifado',
          seletor: 'am-bancada-reparo .grade-laudos article.subcartao:first-child',
          rota: () => '/qualidade/reparo',
          personaMatricula: 'REP-0001',
          personaNome: 'Renato Peixoto',
          perfil: 'Técnico de Reparo',
          acaoManipulacao: 'Abre o bloco US-REP-05 no card do laudo, escolhe DEMO-LCD-14FHD (Qtd: 1) e envia pedido ao Almoxarifado.',
          relato: 'Renato solicita um novo painel LCD pelo fluxo US-REP-05, aguardando separação pelo Almoxarife.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const card = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-bancada-reparo .grade-laudos article.subcartao:first-child'),
            );
            if (!card) return;
            const btnAbrir = buscarBotaoPorTexto(card, 'US-REP-05');
            if (btnAbrir) await ex.clicarVisual(btnAbrir, 'Abrindo pedido US-REP-05', 250);
            await preencherSubmit(
              ex,
              'am-bancada-reparo form.form-bloco',
              async () => {
                const comp = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="componente_id"]'),
                );
                if (comp) await ex.selecionarVisual(comp, 'DEMO-LCD-14FHD', 'Selecionando DEMO-LCD-14FHD');
                const qtd = document.querySelector<HTMLInputElement>('am-bancada-reparo form.form-bloco input[formcontrolname="quantidade"]');
                if (qtd) await ex.digitarVisual(qtd, '1', 'Qtd: 1');
                const just = document.querySelector<HTMLInputElement>('am-bancada-reparo form.form-bloco input[formcontrolname="justificativa"]');
                if (just) await ex.digitarVisual(just, 'Troca do painel LCD por falha de circuito backlight na bancada.', 'Justificativa US-REP-05');
              },
              'Enviar pedido ao Almoxarifado',
            );
          },
        },
      ];

    case 9:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Baixa US-REP-05 na Fila de Picking (ALM)',
          seletor: 'am-kitting section.cartao',
          rota: () => '/rastreabilidade/kitting',
          personaMatricula: 'ALM-0001',
          personaNome: 'Carlos Oliveira',
          perfil: 'Almoxarife',
          acaoManipulacao: 'Abre Fila de Picking / Reparo (US-ALM-04), preenche lote NAC-LCD-2026-L09 e origem NACIONAL e clica em [Baixar].',
          relato: 'O Almoxarife atende o pedido US-REP-05 com rastreabilidade de lote, liberando a peça nova para a bancada.',
          executarVisual: async (ex) => {
            const tab = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Fila de Picking'));
            if (tab) await ex.clicarVisual(tab, 'Aba Fila de Picking (US-ALM-04)', 250);
            if (ex.jaConcluido) return;
            const tr = await ex.aguardarElemento(() =>
              buscarLinha(document, 'REPOSICAO_REPARO', 'DEMO-LCD-14FHD') ?? buscarLinha(document, 'REPOSICAO_REPARO'),
            );
            if (!tr) return;
            const inpLote = tr.querySelector<HTMLInputElement>('input.lote-input');
            if (inpLote) await ex.digitarVisual(inpLote, 'NAC-LCD-2026-L09', 'Lote NAC-LCD-2026-L09');
            const selOrig = tr.querySelector<HTMLSelectElement>('select.origem-select');
            if (selOrig) await ex.selecionarVisual(selOrig, 'NACIONAL', 'Origem NACIONAL');
            const btn = buscarBotaoPorTexto(tr, 'Baixar');
            if (btn) {
              await ex.clicarVisual(btn, 'Baixando LCD para reparo');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-kitting .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Conclusão do Laudo Técnico de Reparo',
          seletor: 'am-bancada-reparo .grade-laudos article.subcartao:first-child',
          rota: () => '/qualidade/reparo',
          personaMatricula: 'REP-0001',
          personaNome: 'Renato Peixoto',
          perfil: 'Técnico de Reparo',
          acaoManipulacao: 'Clica em [Concluir Reparo Técnico], digita diagnóstico/ação com DEMO-LCD-14FHD e salva enviando ao Reteste (930).',
          relato: 'Renato conclui o reparo: o sistema gera automaticamente a perda em dsh.perdas e envia o notebook para a raia 930.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const card = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-bancada-reparo .grade-laudos article.subcartao:first-child'),
            );
            if (!card) return;
            const btnConc = buscarBotaoPorTexto(card, 'Concluir Reparo');
            if (btnConc) await ex.clicarVisual(btnConc, 'Abrindo Laudo Técnico de Reparo', 250);
            await preencherSubmit(
              ex,
              'am-bancada-reparo form.form-bloco',
              async () => {
                const diag = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLTextAreaElement>('am-bancada-reparo form.form-bloco textarea[formcontrolname="diagnostico_defeito"]'),
                );
                if (diag) await ex.digitarVisual(diag, 'Driver backlight do display queimado.', 'Diagnóstico do defeito');
                const causa = document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="causa_defeito"]');
                if (causa) await ex.selecionarVisual(causa, 'Componente', 'Causa: Componente Defeituoso');
                const par = document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="parecer_reparo"]');
                if (par) await ex.selecionarVisual(par, 'Reteste', 'Parecer: Enviar p/ Reteste 930');
                const acao = document.querySelector<HTMLTextAreaElement>('am-bancada-reparo form.form-bloco textarea[formcontrolname="acao_reparo"]');
                if (acao) await ex.digitarVisual(acao, 'Substituído conjunto de display LCD 14 FHD com peça nova do almoxarifado.', 'Ação executada');
                const sub = document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="componente_substituido_id"]');
                if (sub) await ex.selecionarVisual(sub, 'DEMO-LCD-14FHD', 'Peça: DEMO-LCD-14FHD');
                const lote = document.querySelector<HTMLInputElement>('am-bancada-reparo form.form-bloco input[formcontrolname="lote_insumo"]');
                if (lote) await ex.digitarVisual(lote, 'NAC-LCD-2026-L09', 'Lote NAC-LCD-2026-L09');
              },
              'Salvar Laudo',
            );
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Reteste Obrigatório (Raia 930)',
          seletor: 'am-bancada-reparo .grade-laudos article.subcartao:first-child',
          rota: () => '/qualidade/reparo',
          personaMatricula: 'QUA-0001',
          personaNome: 'Maria Santos',
          perfil: 'Inspetor de Qualidade',
          acaoManipulacao: 'Maria clica em [Registrar Reteste (930)], seleciona Aprovado e confirma o retorno da unidade recuperada à linha.',
          relato: 'Pela segregação de funções, apenas a Qualidade executa o Reteste 930 e devolve a 4ª unidade para Inspeção Final (OQC).',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const card = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-bancada-reparo .grade-laudos article.subcartao:first-child'),
            );
            if (!card) return;
            const btnRet = buscarBotaoPorTexto(card, 'Registrar Reteste');
            if (btnRet) await ex.clicarVisual(btnRet, 'Abrindo Reteste 930', 250);
            await preencherSubmit(
              ex,
              'am-bancada-reparo form.form-bloco',
              async () => {
                const res = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="resultado"]'),
                );
                if (res) await ex.selecionarVisual(res, 'Aprovado', 'Resultado: APROVADO');
                const est = document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="estacao_retorno_id"]');
                if (est) await ex.selecionarVisual(est, 'Inspeção de Qualidade', 'Retorno para OQC');
                const obs = document.querySelector<HTMLInputElement>('am-bancada-reparo form.form-bloco input[formcontrolname="observacao"]');
                if (obs) await ex.digitarVisual(obs, 'Reteste completo aprovado: brilho, contraste e LVDS 100% conformes.', 'Parecer de reteste');
              },
              'Confirmar Reteste',
            );
          },
        },
      ];

    case 10:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'RNC Crítica · 5ª Unidade (Placa Mãe)',
          seletor: 'am-formulario-ocorrencia form.formulario',
          rota: () => '/qualidade/registrar',
          personaMatricula: 'QUA-0001',
          personaNome: 'Maria Santos',
          perfil: 'Inspetor de Qualidade',
          acaoManipulacao: 'Seleciona a 5ª unidade, defeito Placa Mãe, marca gravidade Crítico e registra a RNC para encaminhamento ao MRB.',
          relato: 'A 5ª unidade apresenta falha grave de curto na placa mãe durante os testes e entra como ocorrência crítica.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            await preencherSubmit(
              ex,
              'am-formulario-ocorrencia form.formulario',
              async () => {
                const prod = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="producao_id"]'),
                );
                if (prod) await ex.selecionarVisual(prod, ex.ctx?.quinta_serie || 'AMT-', '5ª unidade com curto');
                const est = document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="estacao_id"]');
                if (est) await ex.selecionarVisual(est, 'Teste Funcional', 'Estação Teste Funcional');
                const maq = document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="equipamento_id"]');
                if (maq) await ex.selecionarVisual(maq, 'TEST-02-DEMO', 'Máquina TEST-02-DEMO');
                const def = document.querySelector<HTMLSelectElement>('am-formulario-ocorrencia select[formcontrolname="tipo_defeito_id"]');
                if (def) await ex.selecionarVisual(def, 'Placa Mãe', 'Defeito: Placa Mãe');
                const radioCrit = document.querySelector<HTMLInputElement>('am-formulario-ocorrencia input[type="radio"][value="CRITICO"]');
                if (radioCrit) await ex.clicarVisual(radioCrit.parentElement ?? radioCrit, 'Classificação CRÍTICO', 180);
                const obs = document.querySelector<HTMLTextAreaElement>('am-formulario-ocorrencia textarea[formcontrolname="observacao"]');
                if (obs) await ex.digitarVisual(obs, 'Curto-circuito crítico no barramento principal após reincidência na linha.', 'Descrevendo falha crítica');
                const acao = document.querySelector<HTMLTextAreaElement>('am-formulario-ocorrencia textarea[formcontrolname="acao_realizada"]');
                if (acao) await ex.digitarVisual(acao, 'Unidade isolada e encaminhada para deliberação de Quarentena MRB.', 'Ação imediata');
              },
              'Registrar ocorrência',
            );
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Parecer de Bancada -> Quarentena MRB (940)',
          seletor: 'am-bancada-reparo section.cartao',
          rota: () => '/qualidade/reparo',
          personaMatricula: 'REP-0001',
          personaNome: 'Renato Peixoto',
          perfil: 'Técnico de Reparo',
          acaoManipulacao: 'Assume a 5ª unidade da triagem, constata dano irrecuperável na PCB e encaminha ao Comitê MRB (940).',
          relato: 'Por segurança técnica, Renato não condena nem libera a placa sozinho: o parecer SOLICITAR_SCRAP move a unidade para a raia 940.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const tr = await ex.aguardarElemento(() =>
              buscarLinha(document, ex.ctx?.quinta_serie || 'Placa Mãe') ?? buscarLinha(document, 'Placa Mãe'),
            );
            if (!tr) return;
            const btnAssumir = buscarBotaoPorTexto(tr, 'Assumir na Bancada');
            if (btnAssumir) {
              await ex.clicarVisual(btnAssumir, 'Assumindo 5ª unidade na bancada', 350);
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-bancada-reparo .aviso.sucesso')), 4000);
            }
            const card = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-bancada-reparo .grade-laudos article.subcartao:first-child'),
            );
            if (!card) return;
            const btnConc = buscarBotaoPorTexto(card, 'Concluir Reparo');
            if (btnConc) await ex.clicarVisual(btnConc, 'Emitindo parecer para MRB', 250);
            await preencherSubmit(
              ex,
              'am-bancada-reparo form.form-bloco',
              async () => {
                const diag = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLTextAreaElement>('am-bancada-reparo form.form-bloco textarea[formcontrolname="diagnostico_defeito"]'),
                );
                if (diag) await ex.digitarVisual(diag, 'Trilha interna da PCB rompida por superaquecimento reincidente.', 'Diagnóstico PCB');
                const causa = document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="causa_defeito"]');
                if (causa) await ex.selecionarVisual(causa, 'Dano', 'Causa: Dano Irrecuperável');
                const par = document.querySelector<HTMLSelectElement>('am-bancada-reparo form.form-bloco select[formcontrolname="parecer_reparo"]');
                if (par) await ex.selecionarVisual(par, 'Comitê MRB', 'Encaminhar ao Comitê MRB (940)');
                const acao = document.querySelector<HTMLTextAreaElement>('am-bancada-reparo form.form-bloco textarea[formcontrolname="acao_reparo"]');
                if (acao) await ex.digitarVisual(acao, 'Unidade encaminhada ao Comitê MRB por dano irrecuperável na PCB.', 'Ação recomendada');
              },
              'Salvar Laudo',
            );
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Deliberação MRB & Colheita de Peças (990)',
          seletor: 'am-mrb-comite > .pagina > section.cartao:first-of-type',
          rota: () => '/qualidade/mrb',
          personaMatricula: 'ENG-0001',
          personaNome: 'Eduardo Nogueira',
          perfil: 'Engenheiro de Processo e Qualidade',
          acaoManipulacao: 'Clica em [Deliberar MRB], escolhe Aprovar Scrap (990), colhe CPU Core i7 para o estoque e registra decisão.',
          relato: 'Eduardo aprova o Scrap com aproveitamento de componentes nobres íntegros, estornando a CPU ao estoque do Almoxarifado.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const btnDelib = await ex.aguardarElemento(() => buscarBotaoPorTexto(document, 'Deliberar MRB'));
            if (btnDelib) await ex.clicarVisual(btnDelib, 'Abrindo deliberação MRB', 250);
            await preencherSubmit(
              ex,
              'am-mrb-comite form.form-bloco',
              async () => {
                const dec = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-mrb-comite select[formcontrolname="decisao"]'),
                );
                if (dec) await ex.selecionarVisual(dec, 'Scrap', 'Decisão: Aprovar Scrap (990)');
                const colh = document.querySelector<HTMLSelectElement>('am-mrb-comite select[formcontrolname="colher_componente_id"]');
                if (colh) await ex.selecionarVisual(colh, 'DEMO-CPU-I7', 'Colhendo CPU Core i7');
                const qtd = document.querySelector<HTMLInputElement>('am-mrb-comite input[formcontrolname="colher_quantidade"]');
                if (qtd) await ex.digitarVisual(qtd, '1', 'Qtd aproveitada: 1');
                const just = document.querySelector<HTMLTextAreaElement>('am-mrb-comite textarea[formcontrolname="justificativa_tecnica"]');
                if (just) {
                  await ex.digitarVisual(just, 'PCB condenada; aprovada colheita de CPU Core i7 íntegra de volta ao estoque.', 'Justificativa MRB');
                }
              },
              'Registrar Decisão MRB',
            );
          },
        },
      ];

    case 11:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Abertura Plano 8D (D3 / 6M / 5 Porquês)',
          seletor: 'am-planos-acao-8d form.grade-form',
          rota: () => '/qualidade/planos-acao',
          personaMatricula: 'ENG-0001',
          personaNome: 'Eduardo Nogueira',
          perfil: 'Engenheiro de Processo e Qualidade',
          acaoManipulacao: 'Seleciona a RNC crítica, causa 6M Método, digita contenção D3 e os 5 Porquês e clica em [Criar Plano 8D].',
          relato: 'Eduardo abre formalmente o Plano 8D na tela para investigar e conter a recorrência de curto na placa mãe.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            await preencherSubmit(
              ex,
              'am-planos-acao-8d form.grade-form',
              async () => {
                const rnc = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLSelectElement>('am-planos-acao-8d form.grade-form select[formcontrolname="ocorrencia_id"]'),
                );
                if (rnc) await ex.selecionarVisual(rnc, ex.ctx?.quinta_serie || 'Placa Mãe', 'Selecionando RNC crítica');
                const m6 = document.querySelector<HTMLSelectElement>('am-planos-acao-8d form.grade-form select[formcontrolname="causa_raiz_6m"]');
                if (m6) await ex.selecionarVisual(m6, 'Método', 'Causa 6M: Método');
                const d3 = document.querySelector<HTMLInputElement>('am-planos-acao-8d form.grade-form input[formcontrolname="acao_contencao_d3"]');
                if (d3) await ex.digitarVisual(d3, 'Segregado lote de PCBs e reforçada inspeção térmica pós-refusão.', 'Contenção D3');
                const p5 = document.querySelector<HTMLTextAreaElement>('am-planos-acao-8d form.grade-form textarea[formcontrolname="cinco_porques"]');
                if (p5) {
                  await ex.digitarVisual(
                    p5,
                    '1. PCB em curto -> 2. Aquecimento -> 3. Perfil térmico descalibrado -> 4. Falta checklist -> 5. TPM preventiva.',
                    'Análise 5 Porquês (D4)',
                  );
                }
              },
              'Criar Plano 8D',
            );
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Plano de Ação 5W2H & Conclusão',
          seletor: 'am-planos-acao-8d article.plano:first-child',
          rota: () => '/qualidade/planos-acao',
          personaMatricula: 'ENG-0001',
          personaNome: 'Eduardo Nogueira',
          perfil: 'Engenheiro de Processo e Qualidade',
          acaoManipulacao: 'Adiciona ação 5W2H atribuída a TEC-2001 (calibrar pirômetro, R$ 450), salva e clica em [Concluir 5W2H].',
          relato: 'A ação corretiva 5W2H define o quê, por quê, onde, quem, como e quanto custa, sendo concluída após execução em campo.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const plano = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-planos-acao-8d article.plano:first-child'),
            );
            if (!plano) return;
            const btnAdd = buscarBotaoPorTexto(plano, 'Adicionar Ação 5W2H');
            if (btnAdd) await ex.clicarVisual(btnAdd, 'Abrindo formulário 5W2H', 250);
            await preencherSubmit(
              ex,
              'am-planos-acao-8d article.plano:first-child form.subform',
              async () => {
                const sub = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLFormElement>('am-planos-acao-8d article.plano:first-child form.subform'),
                );
                if (!sub) return;
                const oQue = sub.querySelector<HTMLInputElement>('input[formcontrolname="o_que"]');
                if (oQue) await ex.digitarVisual(oQue, 'Ajustar perfil de refusão térmica no posto SMT-02', 'O quê (What)');
                const porQue = sub.querySelector<HTMLInputElement>('input[formcontrolname="por_que"]');
                if (porQue) await ex.digitarVisual(porQue, 'Eliminar estresse térmico em trilhas multicamada', 'Por quê (Why)');
                const onde = sub.querySelector<HTMLInputElement>('input[formcontrolname="onde"]');
                if (onde) await ex.digitarVisual(onde, 'Linha 01 - Estação SMT/FCT', 'Onde (Where)');
                const quem = sub.querySelector<HTMLSelectElement>('select[formcontrolname="quem_id"]');
                if (quem) await ex.selecionarVisual(quem, 'TEC-2001', 'Responsável: TEC-2001');
                const como = sub.querySelector<HTMLInputElement>('input[formcontrolname="como"]');
                if (como) await ex.digitarVisual(como, 'Calibrar pirômetro e atualizar SOP de setup térmico', 'Como (How)');
                const custo = sub.querySelector<HTMLInputElement>('input[formcontrolname="quanto_custa"]');
                if (custo) await ex.digitarVisual(custo, '450', 'Custo: R$ 450');
              },
              'Salvar 5W2H',
            );
            const btnConc = await ex.aguardarElemento(() =>
              buscarBotaoPorTexto(
                document.querySelector('am-planos-acao-8d article.plano:first-child') ?? document,
                'Concluir 5W2H',
              ),
            );
            if (btnConc) {
              await ex.clicarVisual(btnConc, 'Marcando 5W2H como concluída');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-planos-acao-8d .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'Verificação de Eficácia (D8)',
          seletor: 'am-planos-acao-8d article.plano:first-child',
          rota: () => '/qualidade/planos-acao',
          personaMatricula: 'GES-0001',
          personaNome: 'Orlando Vandres',
          perfil: 'Supervisor / Gestor',
          acaoManipulacao: 'Supervisor abre [Verificar Eficácia (D8)], confirma resultado Eficaz, digita parecer e encerra a RNC.',
          relato: 'Orlando audita o efeito da ação na linha e assina a verificação D8, encerrando oficialmente o ciclo CAPA e a RNC crítica.',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const plano = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-planos-acao-8d article.plano:first-child'),
            );
            if (!plano) return;
            const btnEf = buscarBotaoPorTexto(plano, 'Verificar Eficácia');
            if (btnEf) await ex.clicarVisual(btnEf, 'Abrindo Verificação D8', 250);
            await preencherSubmit(
              ex,
              'am-planos-acao-8d article.plano:first-child form.subform',
              async () => {
                const sub = await ex.aguardarElemento(() =>
                  document.querySelector<HTMLFormElement>('am-planos-acao-8d article.plano:first-child form.subform'),
                );
                if (!sub) return;
                const sel = sub.querySelector<HTMLSelectElement>('select[formcontrolname="eficaz"]');
                if (sel) await ex.selecionarVisual(sel, 'Eficaz', 'Resultado: Eficaz');
                const par = sub.querySelector<HTMLInputElement>('input[formcontrolname="parecer_eficacia"]');
                if (par) await ex.digitarVisual(par, 'SOP revisado e validado sem reincidência térmica no lote.', 'Parecer de eficácia');
              },
              'Confirmar Eficácia',
            );
          },
        },
      ];

    case 12:
      return [
        {
          indice: 1,
          totalNoAto: 3,
          etiquetaComponente: 'Expedição das 4 Unidades Conformes',
          seletor: 'am-producao-detalhe form.grade',
          rota: rotaProd1,
          personaMatricula: 'LID-0001',
          personaNome: 'Lucas Dantas',
          perfil: 'Líder de Produção',
          acaoManipulacao: 'Ativa sincronização do lote, escolhe Expedição e avança as 4 unidades aprovadas por Burn-in, OQC e Embalagem.',
          relato: 'Todas as unidades conformes avançam automaticamente pelas etapas restantes até a Expedição (preservando a 5ª em Scrap).',
          executarVisual: async (ex) => {
            if (ex.jaConcluido) return;
            const form = await ex.aguardarElemento(() => document.querySelector<HTMLFormElement>('am-producao-detalhe form.grade'));
            if (!form) return;
            const chk = form.querySelector<HTMLInputElement>('input[formcontrolname="aplicar_lote"]');
            if (chk && !chk.checked) await ex.clicarVisual(chk, 'Sincronizando unidades conformes', 200);
            const sel = form.querySelector<HTMLSelectElement>('select[formcontrolname="etapa_id"]');
            if (sel) await ex.selecionarVisual(sel, 'Expedição', 'Destino: Expedição');
            const btn = buscarBotaoPorTexto(form, 'Mudar etapa');
            if (btn) {
              await ex.clicarVisual(btn, 'Expedindo unidades conformes');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-producao-detalhe .aviso.sucesso')), 8000);
            }
          },
        },
        {
          indice: 2,
          totalNoAto: 3,
          etiquetaComponente: 'Encerramento Oficial da OP-DEMO-DIA',
          seletor: 'am-ordens tr[data-demo-alvo="ativo"], am-ordens > .pagina > section.cartao:last-of-type',
          rota: () => '/rastreabilidade/ordens',
          personaMatricula: 'PCP-0001',
          personaNome: 'Paulo Castro',
          perfil: 'Analista de PCPM',
          acaoManipulacao: 'Localiza OP-DEMO-DIA na grade de ordens e clica no botão real [Concluir OP] encerrando a ordem do turno.',
          relato: 'O Analista de PCPM encerra oficialmente a OP-DEMO-DIA após a conclusão física do lote na Expedição.',
          executarVisual: async (ex) => {
            const tr = await ex.aguardarElemento(() => buscarLinha(document, 'OP-DEMO-DIA'));
            ex.marcarAlvo(tr);
            ex.notificarFoco();
            if (!tr || ex.jaConcluido) return;
            const btn = buscarBotaoPorTexto(tr, 'Concluir OP');
            if (btn) {
              await ex.clicarVisual(btn, 'Encerrando OP-DEMO-DIA');
              await ex.aguardarCondicao(() => Boolean(document.querySelector('am-ordens .aviso.sucesso')), 4000);
            }
          },
        },
        {
          indice: 3,
          totalNoAto: 3,
          etiquetaComponente: 'KPIs Executivos · OEE, FPY & PPB/SUFRAMA',
          seletor: 'am-aba-geral section[aria-label="Indicadores industriais PIM e PPB/SUFRAMA"], am-aba-geral section.kpis',
          rota: () => '/dashboard',
          personaMatricula: 'GES-0001',
          personaNome: 'Orlando Vandres',
          perfil: 'Supervisor / Gestor',
          acaoManipulacao: 'Consolida OEE Global, FPY, Retrabalho vs. Scrap, conformidade PPB/SUFRAMA e Quadro Hora a Hora.',
          relato: 'Fim do dia na fábrica: todo o resultado exibido no Dashboard Executivo nasceu das operações reais executadas na tela.',
          executarVisual: async (ex) => {
            const kpis = await ex.aguardarElemento(() =>
              document.querySelector<HTMLElement>('am-aba-geral section[aria-label="Indicadores industriais PIM e PPB/SUFRAMA"]'),
            );
            if (kpis) await ex.moverCursorPara(kpis, 'OEE, FPY & Conformidade PPB');
            const hxh = document.querySelector<HTMLElement>('am-aba-geral section[aria-label="Quadro Hora a Hora da linha"]');
            if (hxh) {
              await ex.aguardar(650);
              await ex.moverCursorPara(hxh, 'Quadro Hora a Hora atualizado');
            }
          },
        },
      ];

    default:
      return [];
  }
}

/**
 * Motor de Automação Visual "Um Dia na Fábrica" (12 atos, 11 personas):
 * conduz o Cursor Virtual visível sobre os formulários reais da plataforma Angular,
 * digita letra por letra, seleciona opções e clica nos botões reais para executar cada etapa no ERP.
 */
@Injectable({ providedIn: 'root' })
export class DemoTourService implements OnDestroy {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private timerId: ReturnType<typeof setTimeout> | null = null;
  private execucaoSeq = 0;
  private ondaSeq = 0;

  readonly ativo = signal(false);
  readonly reproduzindo = signal(false);
  readonly carregando = signal(false);
  readonly manipulando = signal(false);
  readonly atoAtual = signal(0);
  readonly passoIndice = signal(0);
  readonly focoAtualizadoSeq = signal(0);
  readonly estado = signal<EstadoDemo | null>(null);
  readonly ultimoResultado = signal<RespostaAtoDemo | null>(null);
  readonly erro = signal<string | null>(null);

  readonly cursorPos = signal<CursorPosicaoDemo>({ x: 540, y: 320, visivel: false });
  readonly cursorEstado = signal<EstadoCursorDemo>('parado');
  readonly cursorEtiqueta = signal<string>('');
  readonly cliqueOnda = signal<CliqueOndaDemo | null>(null);

  readonly roteiro = computed(() => this.estado()?.roteiro ?? []);
  readonly totalAtos = computed(() => this.estado()?.total_atos ?? 12);
  readonly atoInfo = computed<AtoRoteiroDemo | null>(() => {
    const n = this.atoAtual();
    return this.roteiro().find((a) => a.ato === n) ?? null;
  });
  readonly passosDoAto = computed<PassoFocoDemo[]>(() => passosParaAto(this.atoInfo()));
  readonly passoAtual = computed<PassoFocoDemo | null>(() => this.passosDoAto()[this.passoIndice()] ?? null);
  readonly concluido = computed(() => {
    const ultimoIdx = Math.max(0, this.passosDoAto().length - 1);
    return this.atoAtual() >= this.totalAtos() && this.passoIndice() >= ultimoIdx && !this.manipulando();
  });

  ngOnDestroy(): void {
    this.execucaoSeq++;
    this.limparTimer();
    this.removerFlagDemoStorage();
  }

  async iniciarDemonstracao(): Promise<void> {
    this.execucaoSeq++;
    this.limparTimer();
    this.definirFlagDemoStorage(true);
    this.ativo.set(true);
    this.erro.set(null);
    this.carregando.set(true);
    this.manipulando.set(false);
    this.ultimoResultado.set(null);
    this.atoAtual.set(0);
    this.passoIndice.set(0);
    this.cursorPos.set({ x: 540, y: 320, visivel: this.temLayoutReal() });
    if (typeof document !== 'undefined') {
      document.documentElement.style.setProperty('--demo-cursor-ms', `${Math.round(360 * VELOCIDADE_DEMO)}ms`);
    }

    try {
      await firstValueFrom(this.http.post('/api/demo/dia-fabrica/resetar', {}));
      const est = await firstValueFrom(this.http.get<EstadoDemo>('/api/demo/dia-fabrica/estado'));
      this.estado.set(est);
      this.reproduzindo.set(true);
      await this.avancarProximo();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
      this.reproduzindo.set(false);
    } finally {
      this.carregando.set(false);
    }
  }

  async reiniciar(): Promise<void> {
    await this.iniciarDemonstracao();
  }

  alternarReproducao(): void {
    if (this.reproduzindo()) {
      this.pausar();
    } else {
      this.retomar();
    }
  }

  pausar(): void {
    this.reproduzindo.set(false);
    this.limparTimer();
  }

  retomar(): void {
    if (!this.ativo() || this.concluido()) return;
    this.reproduzindo.set(true);
    if (!this.manipulando() && !this.carregando()) {
      this.agendarProximo();
    }
  }

  async avancarFoco(): Promise<void> {
    if (!this.ativo() || this.carregando()) return;
    const passos = this.passosDoAto();
    const proximoPasso = this.passoIndice() + 1;
    if (proximoPasso < passos.length) {
      await this.irParaPassoNoAto(proximoPasso);
      return;
    }
    await this.avancarProximo();
  }

  async voltarFoco(): Promise<void> {
    if (!this.ativo() || this.carregando()) return;
    const anterior = this.passoIndice() - 1;
    if (anterior >= 0) {
      await this.irParaPassoNoAto(anterior);
      return;
    }
    if (this.atoAtual() > 1) {
      await this.irParaAto(this.atoAtual() - 1, 0);
    }
  }

  async avancarProximo(): Promise<void> {
    const proximo = this.atoAtual() + 1;
    if (proximo > this.totalAtos()) {
      this.reproduzindo.set(false);
      this.limparTimer();
      return;
    }
    await this.irParaAto(proximo, 0);
  }

  async irParaAto(numero: number, passoInicial = 0): Promise<void> {
    const idExec = ++this.execucaoSeq;
    this.limparTimer();
    this.carregando.set(true);
    this.manipulando.set(false);
    this.erro.set(null);

    try {
      let estAtual = this.estado();
      if (!estAtual) {
        estAtual = await firstValueFrom(this.http.get<EstadoDemo>('/api/demo/dia-fabrica/estado'));
        if (idExec !== this.execucaoSeq) return;
        this.estado.set(estAtual);
      }

      const antConcluido = numero <= 1 || Boolean(estAtual.atos.find((a) => a.ato === numero - 1)?.concluido);
      if (!antConcluido) {
        const respFf = await firstValueFrom(
          this.http.post<RespostaAtoDemo>(`/api/demo/dia-fabrica/executar-ato/${numero - 1}`, {}),
        );
        if (idExec !== this.execucaoSeq) return;
        estAtual = respFf.estado;
        this.ultimoResultado.set(respFf);
        this.estado.set(estAtual);
      }

      const atoAlvo = estAtual.roteiro.find((a) => a.ato === numero);
      if (!atoAlvo) return;

      const passosPrevistos = passosParaAto(atoAlvo);
      const passoIdx = Math.min(Math.max(0, passoInicial), Math.max(0, passosPrevistos.length - 1));
      const passoAlvo = passosPrevistos[passoIdx];
      const matriculaAlvo = passoAlvo?.personaMatricula ?? atoAlvo.persona_matricula;

      await this.aplicarPersona(matriculaAlvo);
      if (idExec !== this.execucaoSeq) return;

      this.atoAtual.set(atoAlvo.ato);
      this.passoIndice.set(passoIdx);

      const rotaAlvo = passoAlvo?.rota(estAtual.contexto) ?? atoAlvo.rota_frontend;
      await this.navegarComRemontagem(rotaAlvo);
      if (idExec !== this.execucaoSeq) return;

      this.carregando.set(false);
      const jaConcluido = Boolean(estAtual.atos.find((a) => a.ato === numero)?.concluido);
      await this.executarPassoVisual(passoAlvo, jaConcluido, idExec);
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
      this.reproduzindo.set(false);
    } finally {
      if (idExec === this.execucaoSeq) {
        this.carregando.set(false);
      }
    }
  }

  sair(): void {
    this.execucaoSeq++;
    this.limparTimer();
    this.removerFlagDemoStorage();
    this.reproduzindo.set(false);
    this.manipulando.set(false);
    this.ativo.set(false);
    this.erro.set(null);
    this.cursorPos.update((p) => ({ ...p, visivel: false }));
    this.cursorEstado.set('parado');
    this.cursorEtiqueta.set('');
    if (typeof document !== 'undefined') {
      document.querySelectorAll('.demo-alvo-em-foco').forEach((el) => el.classList.remove('demo-alvo-em-foco'));
      document.querySelectorAll('.demo-campo-digitando').forEach((el) => el.classList.remove('demo-campo-digitando'));
      document.querySelectorAll('[data-demo-alvo="ativo"]').forEach((el) => el.removeAttribute('data-demo-alvo'));
    }
  }

  private async irParaPassoNoAto(indice: number): Promise<void> {
    const passo = this.passosDoAto()[indice];
    if (!passo) return;

    const idExec = ++this.execucaoSeq;
    this.limparTimer();
    this.carregando.set(true);
    this.manipulando.set(false);
    this.erro.set(null);

    try {
      const est = await this.atualizarEstadoSilencioso(idExec);
      if (idExec !== this.execucaoSeq) return;

      const personaMudou = this.auth.usuario()?.matricula !== passo.personaMatricula;
      if (personaMudou) {
        await this.aplicarPersona(passo.personaMatricula);
        if (idExec !== this.execucaoSeq) return;
      }

      this.passoIndice.set(indice);
      const rota = passo.rota((est ?? this.estado())?.contexto);
      if (this.router.url !== rota || personaMudou) {
        await this.navegarComRemontagem(rota);
        if (idExec !== this.execucaoSeq) return;
      }

      this.carregando.set(false);
      const jaConcluido = Boolean(this.estado()?.atos.find((a) => a.ato === this.atoAtual())?.concluido);
      await this.executarPassoVisual(passo, jaConcluido, idExec);
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
      this.reproduzindo.set(false);
    } finally {
      if (idExec === this.execucaoSeq) {
        this.carregando.set(false);
      }
    }
  }

  private async executarPassoVisual(
    passo: PassoFocoDemo | undefined,
    jaConcluido: boolean,
    idExec: number,
  ): Promise<void> {
    this.focoAtualizadoSeq.update((v) => v + 1);
    const executor = this.criarExecutorVisual(jaConcluido, idExec);

    const rodar = async (): Promise<void> => {
      this.manipulando.set(true);
      this.cursorEstado.set('parado');
      this.cursorEtiqueta.set('');
      this.cursorPos.update((p) => ({ ...p, visivel: this.temLayoutReal() || this.cursorPos().visivel }));
      try {
        if (passo?.executarVisual) {
          await passo.executarVisual(executor);
        }
        if (idExec === this.execucaoSeq && passo && passo.indice >= passo.totalNoAto) {
          await this.atualizarEstadoSilencioso(idExec);
        }
      } finally {
        if (idExec === this.execucaoSeq) {
          this.manipulando.set(false);
          this.cursorEstado.set('parado');
          this.focoAtualizadoSeq.update((v) => v + 1);
          if (this.reproduzindo() && !this.concluido()) {
            this.agendarProximo();
          } else if (this.concluido()) {
            this.reproduzindo.set(false);
          }
        }
      }
    };

    if (!this.temLayoutReal()) {
      await rodar();
    } else {
      void rodar();
    }
  }

  private criarExecutorVisual(jaConcluido: boolean, idExec: number): ExecutorVisualDemo {
    const valido = (): boolean => this.ativo() && idExec === this.execucaoSeq;
    const esperaCurta = (): boolean => !this.temLayoutReal();

    const aguardar = async (ms: number): Promise<boolean> => {
      if (!valido()) return false;
      const dur = esperaCurta() ? 0 : Math.round(ms * VELOCIDADE_DEMO);
      await new Promise((r) => setTimeout(r, dur));
      return valido();
    };

    const aguardarElemento = async <T extends Element>(busca: () => T | null, timeoutMs = 2400): Promise<T | null> => {
      if (!valido()) return null;
      const achadoInicial = busca();
      if (achadoInicial) return achadoInicial;
      if (esperaCurta()) return null;

      const inicio = Date.now();
      while (Date.now() - inicio < timeoutMs) {
        if (!valido()) return null;
        await new Promise((r) => setTimeout(r, 90));
        const achado = busca();
        if (achado) return achado;
      }
      return null;
    };

    const aguardarCondicao = async (cond: () => boolean, timeoutMs = 4000): Promise<boolean> => {
      if (!valido()) return false;
      if (cond()) return true;
      if (esperaCurta()) return false;

      const inicio = Date.now();
      while (Date.now() - inicio < timeoutMs) {
        if (!valido()) return false;
        await new Promise((r) => setTimeout(r, 100));
        if (cond()) return true;
      }
      return false;
    };

    const moverCursorPara = async (el: HTMLElement, etiqueta: string): Promise<boolean> => {
      if (!valido()) return false;
      if (this.temLayoutReal() && typeof el.scrollIntoView === 'function') {
        try {
          el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
        } catch {
          /* ignore */
        }
      }
      const rect = el.getBoundingClientRect();
      const x = Math.round(rect.left + Math.min(rect.width * 0.5, 180));
      const y = Math.round(rect.top + Math.min(rect.height * 0.5, 24));
      this.cursorEstado.set('movendo');
      this.cursorEtiqueta.set(etiqueta);
      this.cursorPos.set({ x, y, visivel: true });
      this.focoAtualizadoSeq.update((v) => v + 1);
      return await aguardar(340);
    };

    const clicarVisual = async (el: HTMLElement, etiqueta: string, esperaAposMs = 420): Promise<boolean> => {
      if (!(await moverCursorPara(el, etiqueta))) return false;
      const pos = this.cursorPos();
      this.cursorEstado.set('clicando');
      this.cursorEtiqueta.set(`👆 ${etiqueta}`);
      this.cliqueOnda.set({ x: pos.x, y: pos.y, seq: ++this.ondaSeq });
      if (!(await aguardar(140))) return false;
      el.click();
      this.cursorEstado.set('parado');
      this.focoAtualizadoSeq.update((v) => v + 1);
      return await aguardar(esperaAposMs);
    };

    const digitarVisual = async (
      el: HTMLInputElement | HTMLTextAreaElement,
      texto: string,
      etiqueta = 'Digitando...',
    ): Promise<boolean> => {
      if (!(await clicarVisual(el, etiqueta, 140))) return false;
      el.classList.add('demo-campo-digitando');
      this.cursorEstado.set('digitando');
      this.cursorEtiqueta.set(`⌨️ ${etiqueta}`);
      try {
        el.focus();
        definirValorNativo(el, '');
        if (esperaCurta()) {
          definirValorNativo(el, texto);
          el.dispatchEvent(new Event('change', { bubbles: true }));
          return valido();
        }
        const passoChar = texto.length > 36 ? 3 : texto.length > 18 ? 2 : 1;
        const atrasoMs = Math.round((texto.length > 36 ? 20 : 28) * VELOCIDADE_DEMO);
        for (let i = passoChar; i <= texto.length + passoChar - 1; i += passoChar) {
          if (!valido()) return false;
          definirValorNativo(el, texto.slice(0, Math.min(texto.length, i)));
          await new Promise((r) => setTimeout(r, atrasoMs));
        }
        el.dispatchEvent(new Event('change', { bubbles: true }));
        return await aguardar(160);
      } finally {
        el.classList.remove('demo-campo-digitando');
        if (valido()) this.cursorEstado.set('parado');
      }
    };

    const selecionarVisual = async (
      sel: HTMLSelectElement,
      trecho: string,
      etiqueta = 'Selecionando...',
    ): Promise<boolean> => {
      if (!(await moverCursorPara(sel, `▾ ${etiqueta}`))) return false;
      sel.classList.add('demo-campo-digitando');
      this.cursorEstado.set('selecionando');
      this.cursorEtiqueta.set(`▾ ${etiqueta}`);
      try {
        await aguardarCondicao(() => encontrarIndexOpcao(sel, trecho) >= 0, 2200);
        const idx = encontrarIndexOpcao(sel, trecho);
        if (idx < 0 || !valido()) return false;
        sel.selectedIndex = idx;
        sel.value = sel.options[idx].value;
        sel.dispatchEvent(new Event('input', { bubbles: true }));
        sel.dispatchEvent(new Event('change', { bubbles: true }));
        return await aguardar(260);
      } finally {
        sel.classList.remove('demo-campo-digitando');
        if (valido()) this.cursorEstado.set('parado');
      }
    };

    return {
      idExec,
      ctx: this.estado()?.contexto,
      jaConcluido,
      moverCursorPara,
      clicarVisual,
      clicarBotaoPorTexto: async (container, trecho, etiqueta) => {
        const btn = buscarBotaoPorTexto(container, trecho);
        return btn ? await clicarVisual(btn, etiqueta ?? trecho) : false;
      },
      digitarVisual,
      selecionarVisual,
      aguardarElemento,
      aguardarCondicao,
      marcarAlvo: (el) => {
        if (typeof document === 'undefined') return false;
        document.querySelectorAll('[data-demo-alvo="ativo"]').forEach((n) => n.removeAttribute('data-demo-alvo'));
        if (!el) return false;
        el.setAttribute('data-demo-alvo', 'ativo');
        return true;
      },
      aguardar,
      atualizarEstado: async () => (await this.atualizarEstadoSilencioso(idExec))?.contexto,
      notificarFoco: () => {
        if (valido()) this.focoAtualizadoSeq.update((v) => v + 1);
      },
    };
  }

  private async atualizarEstadoSilencioso(idExec: number): Promise<EstadoDemo | null> {
    if (idExec !== this.execucaoSeq || !this.ativo()) return null;
    try {
      const est = await firstValueFrom(this.http.get<EstadoDemo>('/api/demo/dia-fabrica/estado'));
      if (idExec === this.execucaoSeq) this.estado.set(est);
      return est;
    } catch {
      return this.estado();
    }
  }

  private async aplicarPersona(matricula: string): Promise<void> {
    const sessao = await firstValueFrom(
      this.http.post<RespostaTrocaPersonaDemo>('/api/demo/dia-fabrica/trocar-persona', { matricula }),
    );
    this.auth.aplicarSessaoDemo(
      sessao.access_token,
      { ...sessao.usuario, criado_em: sessao.usuario.criado_em ?? '' },
      sessao.modulos,
    );
  }

  private async navegarComRemontagem(rota: string): Promise<void> {
    if (this.router.url.startsWith(rota)) {
      await this.router.navigateByUrl('/', { skipLocationChange: true });
    }
    await this.router.navigateByUrl(rota);
  }

  private agendarProximo(): void {
    this.limparTimer();
    this.timerId = setTimeout(() => {
      if (this.reproduzindo() && this.ativo() && !this.carregando() && !this.manipulando() && !this.concluido()) {
        void this.avancarFoco();
      }
    }, PAUSA_POS_MANIPULACAO_MS);
  }

  private limparTimer(): void {
    if (this.timerId !== null) {
      clearTimeout(this.timerId);
      this.timerId = null;
    }
  }

  private temLayoutReal(): boolean {
    return typeof document !== 'undefined' && Boolean(document.body) && document.body.getBoundingClientRect().width > 0;
  }

  private definirFlagDemoStorage(ativa: boolean): void {
    if (typeof sessionStorage === 'undefined') return;
    if (ativa) sessionStorage.setItem(CHAVE_DEMO_ATIVA, '1');
    else sessionStorage.removeItem(CHAVE_DEMO_ATIVA);
  }

  private removerFlagDemoStorage(): void {
    this.definirFlagDemoStorage(false);
  }
}
