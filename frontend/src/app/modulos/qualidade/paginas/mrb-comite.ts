import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import { FUSO_FABRICA } from '../../manutencao/mnt.modelos';
import {
  ComponenteResumoRas,
  DecisaoMRB,
  DecisaoMRBTipo,
  Ocorrencia,
  ROTULO_CLASSIFICACAO,
  TOM_CLASSIFICACAO,
} from '../qld.modelos';
import { QldService } from '../qld.service';

/** Comitê MRB (Material Review Board · Quarentena 940 -> Decisão 990 / Retorno / Concessão). */
@Component({
  selector: 'am-mrb-comite',
  imports: [ReactiveFormsModule, DatePipe, Etiqueta],
  template: `
    <div class="pagina">
      <div class="pagina-topo">
        <div>
          <h1 class="titulo-tela">Comitê MRB · Quarentena (940)</h1>
          <p class="legenda">Deliberação técnica de engenharia para unidades em quarentena, scrap (990) com aproveitamento de peças ou concessão.</p>
        </div>
        <button type="button" class="btn" (click)="carregar()" [disabled]="ocupado()">Atualizar</button>
      </div>

      <div aria-live="polite">
        @if (erro(); as m) { <div class="aviso erro" role="alert">{{ m }}</div> }
        @if (sucesso(); as m) { <div class="aviso sucesso">{{ m }}</div> }
      </div>

      <section class="cartao">
        <h2 class="titulo-secao">Unidades aguardando deliberação ({{ pendentes().length }})</h2>
        <div class="lista-mrb">
          @for (o of pendentes(); track o.id) {
            <article class="cartao subcartao">
              <div class="topo">
                <div>
                  <span class="codigo">RNC #{{ o.id }} · {{ o.numero_serie }}</span>
                  <h3>{{ o.modelo }} · {{ o.tipo_defeito_nome }}</h3>
                  <p class="legenda">{{ o.observacao }}</p>
                </div>
                <am-etiqueta [texto]="rotClass[o.classificacao]" [tom]="tomClass[o.classificacao]" />
              </div>

              @if (podeDecidir()) {
                @if (decidindoId() === o.id) {
                  <form class="form-bloco" [formGroup]="form" (ngSubmit)="confirmar(o.id)" novalidate>
                    <label class="campo">
                      <span>Deliberação MRB</span>
                      <select formControlName="decisao">
                        <option value="APROVAR_SCRAP">Aprovar Scrap / Perda (990)</option>
                        <option value="RETORNAR_REPARO">Retornar para Bancada de Reparo (920)</option>
                        <option value="APROVAR_CONCESSAO">Liberar por Concessão Técnica</option>
                      </select>
                    </label>
                    <label class="campo">
                      <span>Colheita de componente (opcional, em Scrap)</span>
                      <select formControlName="colher_componente_id">
                        <option [ngValue]="0">Nenhum</option>
                        @for (c of componentes(); track c.id) {
                          <option [ngValue]="c.id">{{ c.sku }} · {{ c.nome }}</option>
                        }
                      </select>
                    </label>
                    <label class="campo">
                      <span>Qtd. aproveitada</span>
                      <input type="number" min="1" formControlName="colher_quantidade" />
                    </label>
                    <label class="campo largo">
                      <span>Justificativa técnica do Comitê MRB</span>
                      <textarea rows="2" formControlName="justificativa_tecnica"
                        placeholder="Parecer técnico da Engenharia / Supervisor"></textarea>
                    </label>
                    <div class="botoes largo">
                      <button type="submit" class="btn primario pequeno" [disabled]="ocupado()">Registrar Decisão MRB</button>
                      <button type="button" class="btn pequeno" (click)="decidindoId.set(null)">Cancelar</button>
                    </div>
                  </form>
                } @else {
                  <div>
                    <button type="button" class="btn primario pequeno" (click)="abrirDecisao(o.id)">
                      Deliberar MRB
                    </button>
                  </div>
                }
              }
            </article>
          } @empty {
            @if (decisoes()[0]; as d) {
              <article class="cartao subcartao">
                <div class="topo">
                  <div>
                    <span class="codigo">RNC #{{ d.ocorrencia_id }} · {{ d.numero_serie }}</span>
                    <h3>Deliberação executada · {{ rotuloDecisao(d.decisao) }}</h3>
                    <p class="legenda">Engenheiro / Gestor: {{ d.engenheiro_nome }} · {{ d.justificativa_tecnica }}</p>
                  </div>
                  <am-etiqueta [texto]="rotuloDecisao(d.decisao)" [tom]="d.decisao === 'APROVAR_SCRAP' ? 'critico' : 'ok'" />
                </div>
                <form class="form-bloco" [formGroup]="form" novalidate>
                  <label class="campo">
                    <span>Deliberação MRB</span>
                    <select formControlName="decisao">
                      <option value="APROVAR_SCRAP">Aprovar Scrap / Perda (990)</option>
                      <option value="RETORNAR_REPARO">Retornar para Bancada de Reparo (920)</option>
                      <option value="APROVAR_CONCESSAO">Liberar por Concessão Técnica</option>
                    </select>
                  </label>
                  <label class="campo">
                    <span>Colheita de componente (Scrap)</span>
                    <select formControlName="colher_componente_id">
                      <option [ngValue]="0">CPU Core i7 + RAM DDR5 16GB (2 itens)</option>
                      @for (c of componentes(); track c.id) {
                        <option [ngValue]="c.id">{{ c.sku }} · {{ c.nome }}</option>
                      }
                    </select>
                  </label>
                  <label class="campo">
                    <span>Qtd. aproveitada</span>
                    <input type="number" min="1" formControlName="colher_quantidade" />
                  </label>
                  <label class="campo largo">
                    <span>Justificativa técnica do Comitê MRB</span>
                    <textarea rows="2" formControlName="justificativa_tecnica" readonly></textarea>
                  </label>
                </form>
              </article>
            } @else {
              <p class="legenda">Nenhuma unidade em Quarentena MRB (940).</p>
            }
          }
        </div>
      </section>

      <section class="cartao">
        <h2 class="titulo-secao">Histórico de Decisões MRB</h2>
        @if (decisoes().length) {
          <div class="tabela-rolagem">
            <table class="tabela">
              <thead>
                <tr>
                  <th scope="col">Data</th><th scope="col">RNC / Série</th><th scope="col">Decisão</th>
                  <th scope="col">Engenheiro / Gestor</th><th scope="col">Justificativa</th><th scope="col">Aproveitamento</th>
                </tr>
              </thead>
              <tbody>
                @for (d of decisoes(); track d.id) {
                  <tr>
                    <td>{{ d.decidido_em | date: 'dd/MM HH:mm' : fuso }}</td>
                    <td class="codigo">#{{ d.ocorrencia_id }} · {{ d.numero_serie }}</td>
                    <td><am-etiqueta [texto]="rotuloDecisao(d.decisao)" [tom]="d.decisao === 'APROVAR_SCRAP' ? 'critico' : 'ok'" /></td>
                    <td>{{ d.engenheiro_nome }}</td>
                    <td>{{ d.justificativa_tecnica }}</td>
                    <td>{{ d.componentes_aproveitados.length ? d.componentes_aproveitados.length + ' item(ns)' : '—' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        } @else {
          <p class="legenda">Nenhuma deliberação registrada no histórico.</p>
        }
      </section>
    </div>
  `,
  styles: `
    .lista-mrb { display: grid; gap: var(--space-3); }
    .subcartao { border: 1px solid var(--linha); background: var(--superficie-2); display: grid; gap: var(--space-3); }
    .topo { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-2);
      h3 { margin: 2px 0; font-size: 16px; } p { margin: 0; } }
    .form-bloco { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: var(--space-3);
      padding-top: var(--space-2); border-top: 1px solid var(--linha); }
    .largo { grid-column: 1 / -1; }
    .botoes { display: flex; gap: var(--space-2); }
  `,
})
export class MrbComite implements OnInit {
  private readonly qld = inject(QldService);
  private readonly auth = inject(AuthService);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly fuso = FUSO_FABRICA;
  protected readonly rotClass = ROTULO_CLASSIFICACAO;
  protected readonly tomClass = TOM_CLASSIFICACAO;

  protected readonly pendentes = signal<Ocorrencia[]>([]);
  protected readonly decisoes = signal<DecisaoMRB[]>([]);
  protected readonly componentes = signal<ComponenteResumoRas[]>([]);
  protected readonly decidindoId = signal<number | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly sucesso = signal<string | null>(null);

  protected readonly podeDecidir = computed(() => {
    const p = this.auth.usuario()?.perfil;
    return !!p && ['Engenheiro de Processo e Qualidade', 'Supervisor / Gestor', 'Administrador'].includes(p);
  });

  protected readonly form = this.fb.group({
    decisao: this.fb.control<DecisaoMRBTipo>('APROVAR_SCRAP'),
    justificativa_tecnica: ['', [Validators.required, Validators.minLength(5)]],
    colher_componente_id: [0],
    colher_quantidade: [1, Validators.min(1)],
  });

  ngOnInit(): void {
    void this.carregar();
  }

  protected async carregar(): Promise<void> {
    this.erro.set(null);
    try {
      const mrb = await firstValueFrom(this.qld.mrb());
      this.pendentes.set(mrb.pendentes);
      this.decisoes.set(mrb.decisoes);
      try {
        this.componentes.set(await firstValueFrom(this.qld.componentesRas()));
      } catch {
        /* perfil sem leitura de componentes RAS */
      }
      if (!mrb.pendentes.length && mrb.decisoes.length) {
        const dec = mrb.decisoes[0];
        const compCpu = this.componentes().find((c) => c.sku === 'DEMO-CPU-I7');
        this.form.patchValue({
          decisao: dec.decisao,
          justificativa_tecnica: dec.justificativa_tecnica,
          colher_componente_id: dec.componentes_aproveitados[0]?.componente_id ?? compCpu?.id ?? 0,
          colher_quantidade: dec.componentes_aproveitados.reduce((acc, item) => acc + item.quantidade, 0) || 2,
        });
      }
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }

  protected abrirDecisao(ocorrenciaId: number): void {
    this.form.reset({
      decisao: 'APROVAR_SCRAP',
      justificativa_tecnica: '',
      colher_componente_id: 0,
      colher_quantidade: 1,
    });
    this.decidindoId.set(ocorrenciaId);
  }

  protected async confirmar(ocorrenciaId: number): Promise<void> {
    if (this.form.invalid) {
      this.erro.set('Informe a justificativa técnica da deliberação MRB (mínimo 5 caracteres).');
      return;
    }
    const v = this.form.getRawValue();
    const componentes_aproveitados =
      v.decisao === 'APROVAR_SCRAP' && v.colher_componente_id > 0
        ? [{ componente_id: v.colher_componente_id, quantidade: v.colher_quantidade }]
        : [];

    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const dec = await firstValueFrom(
        this.qld.decidirMrb(ocorrenciaId, {
          decisao: v.decisao,
          justificativa_tecnica: v.justificativa_tecnica,
          componentes_aproveitados,
        }),
      );
      this.sucesso.set(`Decisão MRB #${dec.id} registrada para ${dec.numero_serie}.`);
      this.decidindoId.set(null);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected rotuloDecisao(d: DecisaoMRBTipo): string {
    if (d === 'APROVAR_SCRAP') return 'Scrap (990)';
    if (d === 'RETORNAR_REPARO') return 'Retornar Reparo';
    return 'Concessão Técnica';
  }
}
