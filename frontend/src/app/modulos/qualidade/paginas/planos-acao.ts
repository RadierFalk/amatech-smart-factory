import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import {
  CausaRaiz6M,
  Ocorrencia,
  PlanoAcao8D,
  ROTULO_6M,
  ROTULO_STATUS_PLANO,
} from '../qld.modelos';
import { QldService } from '../qld.service';

/** Planos de Ação 8D / Ishikawa 6M + Plano 5W2H e Verificação de Eficácia. */
@Component({
  selector: 'am-planos-acao-8d',
  imports: [ReactiveFormsModule, Etiqueta],
  template: `
    <div class="pagina">
      <div class="pagina-topo">
        <div>
          <h1 class="titulo-tela">Planos de Ação 8D / 5W2H</h1>
          <p class="legenda">Contenção (D3), Causa Raiz 6M e 5 Porquês (D4), ações 5W2H e verificação formal de eficácia para RNCs críticas.</p>
        </div>
        <button type="button" class="btn" (click)="carregar()" [disabled]="ocupado()">Atualizar</button>
      </div>

      <div aria-live="polite">
        @if (erro(); as m) { <div class="aviso erro" role="alert">{{ m }}</div> }
        @if (sucesso(); as m) { <div class="aviso sucesso">{{ m }}</div> }
      </div>

      @if (podeEditar()) {
        <form class="cartao grade-form" [formGroup]="formPlano" (ngSubmit)="criarPlano()" novalidate>
          <h2 class="titulo-secao largura-total">Abrir novo Plano 8D</h2>
          <label class="campo">
            <span>RNC / Ocorrência</span>
            <select formControlName="ocorrencia_id">
              <option [ngValue]="0" disabled>Selecione…</option>
              @for (o of ocorrencias(); track o.id) {
                <option [ngValue]="o.id">#{{ o.id }} · {{ o.numero_serie }} · {{ o.tipo_defeito_nome }}</option>
              }
            </select>
          </label>
          <label class="campo">
            <span>Causa raiz (6M)</span>
            <select formControlName="causa_raiz_6m">
              @for (m of causas6m; track m) { <option [value]="m">{{ rot6m[m] }}</option> }
            </select>
          </label>
          <label class="campo largura-total">
            <span>Contenção Imediata (D3)</span>
            <input formControlName="acao_contencao_d3" placeholder="Ex.: Segregação do lote na linha SMT e 100% de inspeção" />
          </label>
          <label class="campo largura-total">
            <span>Análise dos 5 Porquês (D4)</span>
            <textarea rows="2" formControlName="cinco_porques" placeholder="1... -> 2... -> 3... -> 4... -> 5..."></textarea>
          </label>
          <div class="largura-total"><button type="submit" class="btn primario" [disabled]="ocupado()">Criar Plano 8D</button></div>
        </form>
      }

      <section class="lista-planos">
        @for (p of planos(); track p.id) {
          <article class="cartao plano">
            <div class="topo">
              <div>
                <span class="codigo">Plano 8D #{{ p.id }} · RNC #{{ p.ocorrencia_id }} ({{ p.numero_serie }})</span>
                <h3>{{ p.defeito_nome }} · {{ rot6m[p.causa_raiz_6m] }}</h3>
              </div>
              <am-etiqueta [texto]="rotStatus[p.status]" [tom]="p.status === 'CONCLUIDO_EFICAZ' ? 'ok' : (p.status === 'INEFICAZ_REABERTO' ? 'critico' : 'atencao')" />
            </div>

            <p class="txt"><strong>D3 (Contenção):</strong> {{ p.acao_contencao_d3 }}</p>
            <p class="txt"><strong>D4 (5 Porquês):</strong> {{ p.cinco_porques }}</p>

            @if (p.acoes.length) {
              <div class="tabela-rolagem">
                <table class="tabela">
                  <thead>
                    <tr>
                      <th scope="col">O quê (What)</th><th scope="col">Onde</th><th scope="col">Quem</th>
                      <th scope="col">Custo</th><th scope="col">Status</th>
                      @if (podeEditar()) { <th scope="col"><span class="so-leitor">Ação</span></th> }
                    </tr>
                  </thead>
                  <tbody>
                    @for (a of p.acoes; track a.id) {
                      <tr>
                        <td>{{ a.o_que }}</td>
                        <td>{{ a.onde }}</td>
                        <td>{{ a.quem_nome }}</td>
                        <td>R$ {{ a.quanto_custa }}</td>
                        <td><am-etiqueta [texto]="a.status" [tom]="a.status === 'CONCLUIDA' ? 'ok' : 'atencao'" /></td>
                        @if (podeEditar()) {
                          <td>
                            @if (a.status !== 'CONCLUIDA') {
                              <button type="button" class="btn pequeno" [disabled]="ocupado()" (click)="concluirAcao(p.id, a.id)">
                                Concluir 5W2H
                              </button>
                            }
                          </td>
                        }
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            } @else {
              <p class="legenda">Nenhuma ação 5W2H adicionada ainda.</p>
            }

            @if (podeEditar() && p.status !== 'CONCLUIDO_EFICAZ') {
              <div class="acoes">
                <button type="button" class="btn pequeno" (click)="planoAcao5w2hId.set(p.id)">+ Adicionar Ação 5W2H</button>
                <button type="button" class="btn primario pequeno" (click)="planoEficaciaId.set(p.id)">Verificar Eficácia (D8)</button>
              </div>
            }

            @if (planoAcao5w2hId() === p.id) {
              <form class="grade-form subform" [formGroup]="formAcao" (ngSubmit)="adicionarAcao(p.id)" novalidate>
                <label class="campo"><span>O quê (What)</span><input formControlName="o_que" /></label>
                <label class="campo"><span>Por quê (Why)</span><input formControlName="por_que" /></label>
                <label class="campo"><span>Onde (Where)</span><input formControlName="onde" /></label>
                <label class="campo">
                  <span>Quem (Who)</span>
                  <select formControlName="quem_id">
                    <option [ngValue]="0" disabled>Selecione…</option>
                    @for (r of responsaveis(); track r.id) { <option [ngValue]="r.id">{{ r.matricula }} · {{ r.nome }}</option> }
                  </select>
                </label>
                <label class="campo largura-total"><span>Como (How)</span><input formControlName="como" /></label>
                <label class="campo"><span>Quanto (How much R$)</span><input type="number" min="0" formControlName="quanto_custa" /></label>
                <div class="acoes largura-total">
                  <button type="submit" class="btn primario pequeno" [disabled]="ocupado()">Salvar 5W2H</button>
                  <button type="button" class="btn pequeno" (click)="planoAcao5w2hId.set(null)">Cancelar</button>
                </div>
              </form>
            }

            @if (planoEficaciaId() === p.id) {
              <form class="grade-form subform" [formGroup]="formEficacia" (ngSubmit)="verificarEficacia(p.id)" novalidate>
                <label class="campo">
                  <span>Resultado da Verificação</span>
                  <select formControlName="eficaz">
                    <option [ngValue]="true">Eficaz (Encerrar 8D e RNC)</option>
                    <option [ngValue]="false">Ineficaz (Reabrir Plano)</option>
                  </select>
                </label>
                <label class="campo largura-total">
                  <span>Parecer de Eficácia</span>
                  <input formControlName="parecer_eficacia" placeholder="Evidência de auditoria ou reavaliação no lote" />
                </label>
                <div class="acoes largura-total">
                  <button type="submit" class="btn primario pequeno" [disabled]="ocupado()">Confirmar Eficácia</button>
                  <button type="button" class="btn pequeno" (click)="planoEficaciaId.set(null)">Cancelar</button>
                </div>
              </form>
            }
          </article>
        } @empty {
          <p class="legenda">Nenhum Plano 8D registrado.</p>
        }
      </section>
    </div>
  `,
  styles: `
    .grade-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: var(--space-3); }
    .largura-total { grid-column: 1 / -1; }
    .lista-planos { display: grid; gap: var(--space-4); }
    .plano { display: grid; gap: var(--space-3); }
    .topo { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-2);
      h3 { margin: 2px 0 0; font-size: 16px; } }
    .txt { margin: 0; font-size: 13px; }
    .acoes { display: flex; flex-wrap: wrap; gap: var(--space-2); }
    .subform { padding-top: var(--space-3); border-top: 1px solid var(--linha); }
  `,
})
export class PlanosAcao8d implements OnInit {
  private readonly qld = inject(QldService);
  private readonly auth = inject(AuthService);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly rot6m = ROTULO_6M;
  protected readonly rotStatus = ROTULO_STATUS_PLANO;
  protected readonly causas6m: CausaRaiz6M[] = ['METODO', 'MAQUINA', 'MATERIAL', 'MAO_DE_OBRA', 'MEDIDA', 'MEIO_AMBIENTE'];

  protected readonly planos = signal<PlanoAcao8D[]>([]);
  protected readonly ocorrencias = signal<Ocorrencia[]>([]);
  protected readonly responsaveis = signal<{ id: number; nome: string; matricula: string }[]>([]);
  protected readonly planoAcao5w2hId = signal<number | null>(null);
  protected readonly planoEficaciaId = signal<number | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly sucesso = signal<string | null>(null);

  protected readonly podeEditar = computed(() => {
    const p = this.auth.usuario()?.perfil;
    return !!p && ['Engenheiro de Processo e Qualidade', 'Inspetor de Qualidade', 'Líder de Produção', 'Supervisor / Gestor', 'Administrador'].includes(p);
  });

  protected readonly formPlano = this.fb.group({
    ocorrencia_id: [0, Validators.min(1)],
    acao_contencao_d3: ['', [Validators.required, Validators.minLength(3)]],
    causa_raiz_6m: this.fb.control<CausaRaiz6M>('METODO'),
    cinco_porques: ['', [Validators.required, Validators.minLength(3)]],
  });

  protected readonly formAcao = this.fb.group({
    o_que: ['', [Validators.required, Validators.minLength(2)]],
    por_que: ['', [Validators.required, Validators.minLength(2)]],
    onde: ['', [Validators.required, Validators.minLength(2)]],
    quem_id: [0, Validators.min(1)],
    como: ['', [Validators.required, Validators.minLength(2)]],
    quanto_custa: [0, Validators.min(0)],
  });

  protected readonly formEficacia = this.fb.group({
    eficaz: [true],
    parecer_eficacia: ['', [Validators.required, Validators.minLength(3)]],
  });

  ngOnInit(): void {
    void this.carregar();
  }

  protected async carregar(): Promise<void> {
    this.erro.set(null);
    try {
      const [planos, ocs] = await Promise.all([
        firstValueFrom(this.qld.planosAcao()),
        firstValueFrom(this.qld.ocorrencias()),
      ]);
      this.planos.set(planos);
      this.ocorrencias.set(ocs);
      try {
        const ras = await firstValueFrom(this.qld.opcoesRas());
        this.responsaveis.set(ras.responsaveis);
      } catch {
        /* perfil sem leitura RAS */
      }
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }

  protected async criarPlano(): Promise<void> {
    if (this.formPlano.invalid) {
      this.erro.set('Selecione a RNC e preencha D3, 6M e os 5 Porquês.');
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const p = await firstValueFrom(this.qld.criarPlanoAcao(this.formPlano.getRawValue()));
      this.sucesso.set(`Plano 8D #${p.id} criado.`);
      this.formPlano.reset({ ocorrencia_id: 0, acao_contencao_d3: '', causa_raiz_6m: 'METODO', cinco_porques: '' });
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async adicionarAcao(planoId: number): Promise<void> {
    if (this.formAcao.invalid) {
      this.erro.set('Preencha todos os campos da ação 5W2H e selecione o responsável.');
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(this.qld.adicionarAcao5w2h(planoId, this.formAcao.getRawValue()));
      this.sucesso.set(`Ação 5W2H adicionada ao Plano #${planoId}.`);
      this.planoAcao5w2hId.set(null);
      this.formAcao.reset({ o_que: '', por_que: '', onde: '', quem_id: 0, como: '', quanto_custa: 0 });
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async concluirAcao(planoId: number, acaoId: number): Promise<void> {
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      await firstValueFrom(this.qld.atualizarAcao5w2h(planoId, acaoId, 'CONCLUIDA'));
      this.sucesso.set(`Ação #${acaoId} concluída.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async verificarEficacia(planoId: number): Promise<void> {
    if (this.formEficacia.invalid) {
      this.erro.set('Informe o parecer de verificação de eficácia.');
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const p = await firstValueFrom(this.qld.verificarEficacia(planoId, this.formEficacia.getRawValue()));
      this.sucesso.set(`Verificação registrada: ${this.rotStatus[p.status]}.`);
      this.planoEficaciaId.set(null);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
