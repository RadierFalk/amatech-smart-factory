import { CommonModule, DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import {
  FUSO_FABRICA,
  OrdemProducao,
  ROTULO_SOLICITACAO,
  Solicitacao,
  TOM_SOLICITACAO,
} from '../ras.modelos';
import { RasService } from '../ras.service';

export interface ItemPickingForm {
  lote_insumo: string;
  quantidade: number;
  origem_fiscal: string;
}

@Component({
  selector: 'am-kitting',
  imports: [CommonModule, FormsModule, RouterLink, DatePipe, Etiqueta],
  templateUrl: './kitting.html',
  styles: `
    .grade-abas {
      display: flex;
      gap: var(--space-2);
      border-bottom: 1px solid var(--linha);
      margin-bottom: var(--space-4);
    }
    .grade-abas button {
      background: none;
      border: 0;
      border-bottom: 3px solid transparent;
      padding: var(--space-2) var(--space-4);
      font: inherit;
      font-weight: 600;
      color: var(--tinta-2);
      cursor: pointer;
      &.ativa {
        color: var(--sinal);
        border-bottom-color: var(--sinal);
      }
    }
    .badge-contador {
      display: inline-block;
      margin-left: var(--space-1);
      padding: 1px 6px;
      border-radius: var(--radius-pill);
      font-size: 11px;
      background: var(--linha-forte);
      color: var(--tinta);
    }
    .form-linha {
      display: flex;
      gap: var(--space-2);
      align-items: center;
      flex-wrap: wrap;
    }
    .lote-input {
      width: 170px;
    }
    .origem-select {
      width: 130px;
    }
    .qtd-input {
      width: 75px;
    }
    .nowrap { white-space: nowrap; }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .falta { color: var(--critico); font-weight: 600; }
  `,
})
export class KittingAbastecimento implements OnInit {
  private readonly ras = inject(RasService);
  private readonly auth = inject(AuthService);

  protected readonly fuso = FUSO_FABRICA;
  protected readonly rotuloSol = ROTULO_SOLICITACAO;
  protected readonly tomSol = TOM_SOLICITACAO;

  protected readonly aba = signal<'kitting' | 'abastecimento' | 'picking'>('kitting');
  protected readonly opsKitting = signal<OrdemProducao[]>([]);
  protected readonly opsKittingProcessadas = signal<OrdemProducao[]>([]);
  protected readonly opsAbastecimento = signal<OrdemProducao[]>([]);
  protected readonly opsAbastecimentoProcessadas = signal<OrdemProducao[]>([]);
  protected readonly solicitacoesPicking = signal<Solicitacao[]>([]);

  protected readonly ocupado = signal<boolean>(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly aviso = signal<string | null>(null);

  // Modelos de entrada por linha
  protected lotesOP: Record<number, string> = {};
  protected dadosPicking: Record<number, ItemPickingForm> = {};

  protected readonly perfil = computed(() => this.auth.usuario()?.perfil ?? '');
  protected readonly podeKitting = computed(() =>
    ['Almoxarife', 'Administrador'].includes(this.perfil())
  );
  protected readonly podeAbastecer = computed(() =>
    ['Alimentador de Linha', 'Líder de Produção', 'Administrador'].includes(this.perfil())
  );

  async ngOnInit(): Promise<void> {
    await this.carregar();
  }

  async carregar(): Promise<void> {
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await this.ras.carregarOpcoes();
      const [kitting, abastecimento, todasOps, solicitacoes] = await Promise.all([
        firstValueFrom(this.ras.listarOPs({ status_op: 'AGUARDANDO_KITTING' })),
        firstValueFrom(this.ras.listarOPs({ status_op: 'AGUARDANDO_ABASTECIMENTO' })),
        firstValueFrom(this.ras.listarOPs()),
        firstValueFrom(this.ras.solicitacoes()),
      ]);

      this.opsKitting.set(kitting);
      this.opsKittingProcessadas.set(
        todasOps.filter((op) =>
          ['AGUARDANDO_ABASTECIMENTO', 'LIBERADA_SETUP', 'EM_PRODUCAO', 'CONCLUIDA'].includes(op.status_op)
        )
      );
      this.opsAbastecimento.set(abastecimento);
      this.opsAbastecimentoProcessadas.set(
        todasOps.filter((op) =>
          ['LIBERADA_SETUP', 'EM_PRODUCAO', 'CONCLUIDA'].includes(op.status_op)
        )
      );

      // Fila de picking: solicitações de reposição avulsas (reparo / perda de linha / unitárias) em aberto
      const picking = solicitacoes.filter(
        (s) =>
          (s.status === 'PENDENTE' || s.status === 'PARCIAL') &&
          s.motivo_solicitacao !== 'KITTING_OP'
      );
      this.solicitacoesPicking.set(picking);

      // Inicializa modelos de formulário para cada item de picking
      for (const s of picking) {
        if (!this.dadosPicking[s.id]) {
          const saldo = s.quantidade - s.quantidade_baixada;
          this.dadosPicking[s.id] = {
            lote_insumo: s.lote_insumo || '',
            origem_fiscal: s.origem_fiscal || 'PPB_ZFM',
            quantidade: Math.max(1, Math.min(saldo, s.estoque)),
          };
        }
      }
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  trocarAba(novaAba: 'kitting' | 'abastecimento' | 'picking'): void {
    this.aba.set(novaAba);
  }

  obterDadosPicking(s: Solicitacao): ItemPickingForm {
    if (!this.dadosPicking[s.id]) {
      const saldo = s.quantidade - s.quantidade_baixada;
      this.dadosPicking[s.id] = {
        lote_insumo: s.lote_insumo || '',
        origem_fiscal: s.origem_fiscal || 'PPB_ZFM',
        quantidade: Math.max(1, Math.min(saldo, s.estoque)),
      };
    }
    return this.dadosPicking[s.id];
  }

  async executarKitting(op: OrdemProducao): Promise<void> {
    const lote = (this.lotesOP[op.id] || '').trim();
    if (!lote) {
      this.erro.set(`Informe o lote do insumo para o kit da OP ${op.codigo_op} (obrigatório SUFRAMA/LTAI).`);
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(this.ras.executarKitting(op.id, lote));
      this.aviso.set(`Kit da OP ${op.codigo_op} separado e baixado com sucesso! OP liberada para Abastecimento.`);
      delete this.lotesOP[op.id];
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  async confirmarAbastecimento(op: OrdemProducao): Promise<void> {
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(this.ras.confirmarAbastecimento(op.id));
      this.aviso.set(`Abastecimento da OP ${op.codigo_op} confirmado na linha! OP avançada para LIBERADA_SETUP.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  async baixarPicking(s: Solicitacao): Promise<void> {
    const dados = this.obterDadosPicking(s);
    if (!dados || !dados.lote_insumo.trim()) {
      this.erro.set('O lote do insumo é obrigatório para atendimento da solicitação de picking.');
      return;
    }
    if (dados.quantidade <= 0) {
      this.erro.set('A quantidade a baixar deve ser maior que zero.');
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(
        this.ras.baixarSolicitacao(s.id, {
          quantidade: dados.quantidade,
          lote_insumo: dados.lote_insumo.trim(),
          origem_fiscal: dados.origem_fiscal,
        })
      );
      this.aviso.set(`Insumo ${s.sku} baixado com sucesso para a solicitação #${s.id}!`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  async recusarPicking(s: Solicitacao): Promise<void> {
    const motivo = window.prompt(`Informe o motivo da recusa para a solicitação de ${s.sku}:`);
    if (!motivo || !motivo.trim()) return;

    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(this.ras.recusarSolicitacao(s.id, motivo.trim()));
      this.aviso.set(`Solicitação #${s.id} recusada com sucesso.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
