import { CommonModule, DatePipe, DecimalPipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import {
  CTBResposta,
  FUSO_FABRICA,
  Modelo,
  OrdemProducao,
  ROTULO_OP,
  TOM_OP,
} from '../ras.modelos';
import { RasService } from '../ras.service';

@Component({
  selector: 'am-ordens',
  imports: [CommonModule, ReactiveFormsModule, RouterLink, DatePipe, DecimalPipe, Etiqueta],
  templateUrl: './ordens.html',
  styles: `
    .grade-topo {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
      gap: var(--space-4);
      align-items: start;
    }
    .form-ctb, .form-op, .filtros {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: var(--space-3);
      align-items: end;
    }
    .largura-total { grid-column: 1 / -1; }
    .botoes { display: flex; gap: var(--space-2); flex-wrap: wrap; }
    .nowrap { white-space: nowrap; }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .falta { color: var(--critico); font-weight: 600; }
    .caixa-resultado-ctb {
      margin-top: var(--space-3);
      padding: var(--space-3);
      border-radius: var(--radius-sm);
      border: 1px solid var(--linha);
      display: grid;
      gap: var(--space-2);
    }
    .ctb-aprovado {
      background: var(--ok-suave);
      border-color: var(--ok);
    }
    .ctb-reprovado {
      background: var(--critico-suave);
      border-color: var(--critico);
    }
    .selo-ppb {
      display: inline-flex;
      align-items: center;
      gap: var(--space-1);
      font-weight: 600;
      font-size: 13px;
    }
    .gargalos-lista {
      margin: 0;
      padding-left: var(--space-4);
      color: var(--critico);
      font-size: 13px;
    }
    .modal-fundo {
      position: fixed;
      inset: 0;
      background: rgba(0, 0, 0, 0.45);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 1000;
    }
    .modal-conteudo {
      background: var(--superficie);
      border-radius: var(--radius-md);
      box-shadow: var(--sombra-cartao);
      width: 90%;
      max-width: 650px;
      max-height: 85vh;
      overflow-y: auto;
      padding: var(--space-4);
      display: grid;
      gap: var(--space-3);
    }
    .grade-seriais {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
      gap: var(--space-2);
      max-height: 320px;
      overflow-y: auto;
      padding: var(--space-2);
      border: 1px solid var(--linha);
      border-radius: var(--radius-sm);
    }
  `,
})
export class OrdensProducao implements OnInit {
  private readonly ras = inject(RasService);
  private readonly auth = inject(AuthService);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly fuso = FUSO_FABRICA;
  protected readonly rotuloOP = ROTULO_OP;
  protected readonly tomOP = TOM_OP;

  protected readonly ops = signal<OrdemProducao[]>([]);
  protected readonly modelos = signal<Modelo[]>([]);
  protected readonly ctb = signal<CTBResposta | null>(null);
  protected readonly opSelecionada = signal<OrdemProducao | null>(null);

  protected readonly ocupado = signal<boolean>(false);
  protected readonly simulandoCtb = signal<boolean>(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly aviso = signal<string | null>(null);

  protected readonly perfil = computed(() => this.auth.usuario()?.perfil ?? '');
  protected readonly podeGerenciarOP = computed(() =>
    ['Analista de PCPM', 'Administrador', 'Supervisor / Gestor'].includes(this.perfil())
  );
  protected readonly podeAprovarFAI = computed(() =>
    ['Inspetor de Qualidade', 'Líder de Produção', 'Administrador'].includes(this.perfil())
  );
  protected readonly podeAbastecer = computed(() =>
    ['Alimentador de Linha', 'Líder de Produção', 'Administrador'].includes(this.perfil())
  );

  protected readonly formFiltros = this.fb.group({
    status_op: '',
    modelo_id: 0,
  });

  protected readonly formCtb = this.fb.group({
    modelo_id: [0, Validators.min(1)],
    quantidade: [10, [Validators.required, Validators.min(1)]],
  });

  protected readonly formOP = this.fb.group({
    modelo_id: [0, Validators.min(1)],
    quantidade_meta: [10, [Validators.required, Validators.min(1)]],
    codigo_op: '',
    data_planejada: '',
    turno_id: 0,
  });

  protected readonly turnos = computed(() => this.ras.opcoes()?.turnos ?? []);

  protected nomeTurno(id: number | null): string | null {
    return id ? (this.turnos().find((t) => t.id === id)?.nome ?? null) : null;
  }

  async ngOnInit(): Promise<void> {
    await this.carregar();
  }

  async carregar(): Promise<void> {
    try {
      this.erro.set(null);
      await this.ras.carregarOpcoes();
      const [mods, listaOps] = await Promise.all([
        firstValueFrom(this.ras.modelos()),
        firstValueFrom(this.ras.listarOPs()),
      ]);
      this.modelos.set(mods);
      this.ops.set(listaOps);
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }

  async filtrar(): Promise<void> {
    const f = this.formFiltros.getRawValue();
    try {
      this.erro.set(null);
      const lista = await firstValueFrom(
        this.ras.listarOPs({
          status_op: f.status_op || undefined,
          modelo_id: f.modelo_id || undefined,
        })
      );
      this.ops.set(lista);
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }

  limparFiltros(): void {
    this.formFiltros.reset();
    void this.filtrar();
  }

  async simularCtb(): Promise<void> {
    if (this.formCtb.invalid) {
      this.erro.set('Selecione o modelo e a quantidade para a simulação Clear-to-Build.');
      return;
    }
    const f = this.formCtb.getRawValue();
    this.simulandoCtb.set(true);
    this.erro.set(null);
    try {
      const res = await firstValueFrom(this.ras.consultarCTB(f.modelo_id, f.quantidade));
      this.ctb.set(res);
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.simulandoCtb.set(false);
    }
  }

  copiarParaAbertura(): void {
    const c = this.ctb();
    if (!c) return;
    this.formOP.patchValue({
      modelo_id: c.modelo_id,
      quantidade_meta: c.quantidade,
    });
    this.aviso.set('Parâmetros da simulação CTB transferidos para o formulário de abertura de OP.');
  }

  async criarOP(): Promise<void> {
    if (this.formOP.invalid) {
      this.erro.set('Selecione o modelo e a quantidade para a Ordem de Produção.');
      return;
    }
    const f = this.formOP.getRawValue();
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const op = await firstValueFrom(
        this.ras.criarOP({
          modelo_id: f.modelo_id,
          quantidade_meta: f.quantidade_meta,
          codigo_op: f.codigo_op.trim() || undefined,
          data_planejada: f.data_planejada || undefined,
          turno_id: f.turno_id || undefined,
        })
      );
      this.aviso.set(
        `Ordem de Produção ${op.codigo_op} criada com sucesso! Foram geradas ${op.unidades.length} unidades seriadas consecutivas (${op.unidades[0]?.numero_serie} a ${op.unidades[op.unidades.length - 1]?.numero_serie}).`
      );
      this.formOP.reset({ modelo_id: 0, quantidade_meta: 10, codigo_op: '', data_planejada: '', turno_id: 0 });
      this.ctb.set(null);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  async aprovarFAI(op: OrdemProducao): Promise<void> {
    const modoDemo = typeof sessionStorage !== 'undefined' && sessionStorage.getItem('amatech_demo_tour_ativo') === '1';
    if (
      !modoDemo &&
      !confirm(`Confirma a aprovação da 1ª Peça (FAI) da Ordem ${op.codigo_op}? Esta ação liberará a produção seriada na linha.`)
    ) {
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(this.ras.aprovarFAI(op.id));
      this.aviso.set(`FAI aprovado para a Ordem ${op.codigo_op}! Status avançado para EM_PRODUCAO.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  async concluirOP(op: OrdemProducao): Promise<void> {
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const atualizada = await firstValueFrom(this.ras.concluirOP(op.id));
      this.aviso.set(`Ordem de Produção ${atualizada.codigo_op} concluída com sucesso!`);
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
      this.aviso.set(`Abastecimento da OP ${op.codigo_op} confirmado! Status avançado para LIBERADA_SETUP.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  faixaSerial(op: OrdemProducao): string {
    if (!op.unidades || op.unidades.length === 0) return '—';
    const prim = op.unidades[0].numero_serie;
    const ult = op.unidades[op.unidades.length - 1].numero_serie;
    return `${prim} ~ ${ult} (${op.unidades.length})`;
  }

  abrirSeriais(op: OrdemProducao): void {
    this.opSelecionada.set(op);
  }

  fecharSeriais(): void {
    this.opSelecionada.set(null);
  }
}
