import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import { FUSO_FABRICA } from '../../manutencao/mnt.modelos';
import {
  CausaDefeitoReparo,
  ComponenteResumoRas,
  ItemCadastro,
  LaudoReparo,
  Ocorrencia,
  ParecerReparo,
  ROTULO_CAUSA_REPARO,
  ROTULO_CLASSIFICACAO,
  ROTULO_DISPOSICAO,
  ResultadoReteste,
  TOM_CLASSIFICACAO,
  TOM_DISPOSICAO,
} from '../qld.modelos';
import { QldService } from '../qld.service';

/** Bancada de Reparo (910 -> 920 -> US-REP-05 -> Reteste 930). */
@Component({
  selector: 'am-bancada-reparo',
  imports: [ReactiveFormsModule, DatePipe, Etiqueta],
  template: `
    <div class="pagina">
      <div class="pagina-topo">
        <div>
          <h1 class="titulo-tela">Bancada de Reparo &amp; Reteste</h1>
          <p class="legenda">Triagem (910), diagnóstico em bancada (920), pedido US-REP-05 ao Almoxarifado e reteste obrigatório (930).</p>
        </div>
        <button type="button" class="btn" (click)="carregar()" [disabled]="ocupado()">Atualizar</button>
      </div>

      <div aria-live="polite">
        @if (erro(); as m) { <div class="aviso erro" role="alert">{{ m }}</div> }
        @if (sucesso(); as m) { <div class="aviso sucesso">{{ m }}</div> }
      </div>

      <section class="cartao">
        <h2 class="titulo-secao">Fila de Triagem (910) · {{ fila().length }} unidade(s)</h2>
        @if (fila().length) {
          <div class="tabela-rolagem">
            <table class="tabela">
              <thead>
                <tr>
                  <th scope="col">RNC</th><th scope="col">Número de série</th><th scope="col">Defeito</th>
                  <th scope="col">Gravidade</th><th scope="col">Estação</th><th scope="col">Disposição</th>
                  @if (podeReparar()) { <th scope="col"><span class="so-leitor">Ação</span></th> }
                </tr>
              </thead>
              <tbody>
                @for (o of fila(); track o.id) {
                  <tr>
                    <td class="codigo">#{{ o.id }}</td>
                    <td class="codigo">{{ o.numero_serie }} <span class="legenda">· {{ o.modelo }}</span></td>
                    <td>{{ o.tipo_defeito_nome }}</td>
                    <td><am-etiqueta [texto]="rotClass[o.classificacao]" [tom]="tomClass[o.classificacao]" /></td>
                    <td>{{ o.estacao_nome }}</td>
                    <td><am-etiqueta [texto]="rotDisp[o.disposicao ?? 'AGUARDANDO_TRIAGEM']" [tom]="tomDisp[o.disposicao ?? 'AGUARDANDO_TRIAGEM']" /></td>
                    @if (podeReparar()) {
                      <td>
                        <button type="button" class="btn primario pequeno" [disabled]="ocupado()" (click)="assumir(o.id)">
                          Assumir na Bancada (920)
                        </button>
                      </td>
                    }
                  </tr>
                }
              </tbody>
            </table>
          </div>
        } @else {
          <p class="legenda">Nenhuma unidade aguardando triagem na raia 910.</p>
        }
      </section>

      <section class="cartao">
        <h2 class="titulo-secao">Laudos de Reparo e Reteste (920 / 930) · {{ laudos().length }} registro(s)</h2>
        <div class="grade-laudos">
          @for (l of laudos(); track l.id) {
            <article class="cartao subcartao">
              <div class="topo-laudo">
                <div>
                  <span class="codigo">Laudo #{{ l.id }} · RNC #{{ l.ocorrencia_id }}</span>
                  <h3>{{ l.numero_serie }} <span class="legenda">· {{ l.modelo }}</span></h3>
                </div>
                <am-etiqueta [texto]="rotDisp[l.disposicao]" [tom]="tomDisp[l.disposicao]" />
              </div>

              <dl class="detalhes">
                <div><dt>Etapa RAS</dt><dd>{{ l.etapa_atual }}</dd></div>
                <div><dt>Retrabalhos</dt><dd>{{ l.qtd_retrabalhos }}</dd></div>
                <div><dt>Técnico</dt><dd>{{ l.tecnico_reparo_nome }}</dd></div>
                <div><dt>Início</dt><dd>{{ l.iniciado_em | date: 'dd/MM HH:mm' : fuso }}</dd></div>
                @if (l.solicitacao_id) {
                  <div><dt>Pedido US-REP-05</dt><dd>#{{ l.solicitacao_id }} ({{ l.solicitacao_status }})</dd></div>
                }
                @if (l.lote_insumo) {
                  <div><dt>Lote Insumo</dt><dd class="codigo">{{ l.lote_insumo }}</dd></div>
                }
              </dl>

              @if (l.diagnostico_defeito) {
                <p class="texto-laudo"><strong>Diagnóstico:</strong> {{ l.diagnostico_defeito }} · <strong>Ação:</strong> {{ l.acao_reparo }}</p>
              }
              @if (l.resultado_reteste) {
                <p class="texto-laudo"><strong>Reteste ({{ l.retestado_por_nome }}):</strong> {{ l.resultado_reteste }} — {{ l.observacao_reteste }}</p>
              }

              @if (podeReparar() && (l.disposicao === 'EM_REPARO' || l.disposicao === 'AGUARDANDO_COMPONENTE') && !l.concluido_em) {
                <div class="acoes-laudo">
                  @if (l.disposicao === 'EM_REPARO' && !l.solicitacao_id) {
                    <button type="button" class="btn pequeno" (click)="abrirFormPedido(l.id)">
                      US-REP-05 · Solicitar Componente
                    </button>
                  }
                  @if (l.disposicao === 'EM_REPARO') {
                    <button type="button" class="btn primario pequeno" (click)="abrirFormConcluir(l.id)">
                      Concluir Reparo Técnico
                    </button>
                  } @else {
                    <am-etiqueta texto="Aguardando baixa do Almoxarifado (US-REP-05)" tom="critico" />
                  }
                </div>
              }

              @if (l.solicitacao_id || l.concluido_em) {
                <div class="acoes-laudo">
                  @if (l.solicitacao_id) {
                    <button type="button" class="btn pequeno demo-btn-pedido" (click)="visualizarPedidoDemo(l)">
                      US-REP-05 · Ver Pedido de Componente
                    </button>
                  }
                  @if (l.concluido_em) {
                    <button type="button" class="btn pequeno demo-btn-laudo" (click)="visualizarLaudoDemo(l)">
                      Ver Laudo / Reteste (920/930)
                    </button>
                  }
                </div>
              }

              @if (podeRetestar() && l.disposicao === 'RETRABALHADO_RETESTE') {
                <div class="acoes-laudo">
                  <button type="button" class="btn primario pequeno" (click)="abrirFormReteste(l.id)">
                    Registrar Reteste (930)
                  </button>
                </div>
              }

              @if (pedidoLaudoId() === l.id) {
                <form class="form-bloco" [formGroup]="formPedido" (ngSubmit)="enviarPedido(l.id)" novalidate>
                  <h4>Solicitar Componente ao Almoxarifado (US-REP-05)</h4>
                  <label class="campo">
                    <span>Componente (SKU)</span>
                    <select formControlName="componente_id">
                      <option [ngValue]="0" disabled>Selecione…</option>
                      @for (c of componentes(); track c.id) {
                        <option [ngValue]="c.id">{{ c.sku }} · {{ c.nome }} (Estoque: {{ c.estoque }})</option>
                      }
                    </select>
                  </label>
                  <label class="campo">
                    <span>Quantidade</span>
                    <input type="number" min="1" formControlName="quantidade" />
                  </label>
                  <label class="campo largo">
                    <span>Justificativa do Técnico</span>
                    <input formControlName="justificativa" placeholder="Ex.: LCD com falha de backlight detectada no diagnóstico" />
                  </label>
                  <div class="botoes largo">
                    <button type="submit" class="btn primario pequeno" [disabled]="ocupado()">Enviar pedido ao Almoxarifado</button>
                    <button type="button" class="btn pequeno" (click)="pedidoLaudoId.set(null)">Cancelar</button>
                  </div>
                </form>
              }

              @if (concluirLaudoId() === l.id) {
                <form class="form-bloco" [formGroup]="formConcluir" (ngSubmit)="concluirReparo(l.id)" novalidate>
                  <h4>Laudo Técnico de Reparo</h4>
                  <label class="campo largo">
                    <span>Diagnóstico do defeito</span>
                    <textarea rows="2" formControlName="diagnostico_defeito"></textarea>
                  </label>
                  <label class="campo">
                    <span>Causa raiz técnica</span>
                    <select formControlName="causa_defeito">
                      @for (c of causas; track c) { <option [value]="c">{{ rotCausa[c] }}</option> }
                    </select>
                  </label>
                  <label class="campo">
                    <span>Parecer</span>
                    <select formControlName="parecer_reparo">
                      <option value="ENVIAR_RETESTE">Enviar para Reteste (930)</option>
                      <option value="SOLICITAR_SCRAP">Encaminhar ao Comitê MRB (940)</option>
                    </select>
                  </label>
                  <label class="campo largo">
                    <span>Ação de reparo executada</span>
                    <textarea rows="2" formControlName="acao_reparo"></textarea>
                  </label>
                  <label class="campo">
                    <span>Componente substituído (opcional)</span>
                    <select formControlName="componente_substituido_id">
                      <option [ngValue]="0">Nenhum</option>
                      @for (c of componentes(); track c.id) { <option [ngValue]="c.id">{{ c.sku }} · {{ c.nome }}</option> }
                    </select>
                  </label>
                  <label class="campo">
                    <span>Lote do insumo (rastreabilidade)</span>
                    <input formControlName="lote_insumo" placeholder="Obrigatório se houver US-REP-05 ou troca manual" />
                  </label>
                  <div class="botoes largo">
                    <button type="submit" class="btn primario pequeno" [disabled]="ocupado()">Salvar Laudo</button>
                    <button type="button" class="btn pequeno" (click)="concluirLaudoId.set(null)">Cancelar</button>
                  </div>
                </form>
              }

              @if (retesteLaudoId() === l.id) {
                <form class="form-bloco" [formGroup]="formReteste" (ngSubmit)="enviarReteste(l.id)" novalidate>
                  <h4>Inspeção de Reteste Obrigatório (930)</h4>
                  <label class="campo">
                    <span>Resultado</span>
                    <select formControlName="resultado">
                      <option value="APROVADO">Aprovado (Liberar para Linha)</option>
                      <option value="REPROVADO">Reprovado (Retornar Bancada / MRB)</option>
                    </select>
                  </label>
                  <label class="campo">
                    <span>Estação de retorno (opcional)</span>
                    <select formControlName="estacao_retorno_id">
                      <option [ngValue]="0">Padrão da RNC</option>
                      @for (e of estacoes(); track e.id) { <option [ngValue]="e.id">{{ e.nome }}</option> }
                    </select>
                  </label>
                  <label class="campo largo">
                    <span>Observação do reteste</span>
                    <input formControlName="observacao" placeholder="Ex.: Testes funcionais FCT 100% ok" />
                  </label>
                  <div class="botoes largo">
                    <button type="submit" class="btn primario pequeno" [disabled]="ocupado()">Confirmar Reteste</button>
                    <button type="button" class="btn pequeno" (click)="retesteLaudoId.set(null)">Cancelar</button>
                  </div>
                </form>
              }
            </article>
          } @empty {
            <p class="legenda">Nenhum laudo de reparo registrado ainda.</p>
          }
        </div>
      </section>
    </div>
  `,
  styles: `
    .grade-laudos { display: grid; gap: var(--space-3); }
    .subcartao { border: 1px solid var(--linha); background: var(--superficie-2); display: grid; gap: var(--space-3); }
    .topo-laudo { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-2);
      h3 { margin: 2px 0 0; font-size: 16px; } }
    .detalhes { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: var(--space-2); margin: 0;
      dt { font-size: 11px; text-transform: uppercase; color: var(--tinta-2); font-weight: 600; }
      dd { margin: 0; font-size: 13px; } }
    .texto-laudo { margin: 0; font-size: 13px; }
    .acoes-laudo, .botoes { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
    .form-bloco { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: var(--space-3);
      padding-top: var(--space-3); border-top: 1px solid var(--linha);
      h4 { grid-column: 1 / -1; margin: 0; font-size: 14px; } }
    .largo { grid-column: 1 / -1; }
  `,
})
export class BancadaReparo implements OnInit {
  private readonly qld = inject(QldService);
  private readonly auth = inject(AuthService);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly fuso = FUSO_FABRICA;
  protected readonly rotClass = ROTULO_CLASSIFICACAO;
  protected readonly tomClass = TOM_CLASSIFICACAO;
  protected readonly rotDisp = ROTULO_DISPOSICAO;
  protected readonly tomDisp = TOM_DISPOSICAO;
  protected readonly rotCausa = ROTULO_CAUSA_REPARO;
  protected readonly causas: CausaDefeitoReparo[] = [
    'COMPONENTE_DEFEITUOSO',
    'PROCESSO_MONTAGEM',
    'FALHA_MAQUINA',
    'DANO_IRRECUPERAVEL',
  ];

  protected readonly fila = signal<Ocorrencia[]>([]);
  protected readonly laudos = signal<LaudoReparo[]>([]);
  protected readonly componentes = signal<ComponenteResumoRas[]>([]);
  protected readonly estacoes = signal<ItemCadastro[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly sucesso = signal<string | null>(null);

  protected readonly pedidoLaudoId = signal<number | null>(null);
  protected readonly concluirLaudoId = signal<number | null>(null);
  protected readonly retesteLaudoId = signal<number | null>(null);

  protected readonly podeReparar = computed(() => {
    const p = this.auth.usuario()?.perfil;
    return !!p && ['Técnico de Reparo', 'Engenheiro de Processo e Qualidade', 'Líder de Produção', 'Supervisor / Gestor', 'Administrador'].includes(p);
  });

  protected readonly podeRetestar = computed(() => {
    const p = this.auth.usuario()?.perfil;
    return !!p && ['Inspetor de Qualidade', 'Líder de Produção', 'Engenheiro de Processo e Qualidade', 'Supervisor / Gestor', 'Administrador'].includes(p);
  });

  protected readonly formPedido = this.fb.group({
    componente_id: [0, Validators.min(1)],
    quantidade: [1, [Validators.required, Validators.min(1)]],
    justificativa: ['', [Validators.required, Validators.minLength(3)]],
  });

  protected readonly formConcluir = this.fb.group({
    diagnostico_defeito: ['', [Validators.required, Validators.minLength(3)]],
    causa_defeito: this.fb.control<CausaDefeitoReparo>('COMPONENTE_DEFEITUOSO'),
    acao_reparo: ['', [Validators.required, Validators.minLength(3)]],
    parecer_reparo: this.fb.control<ParecerReparo>('ENVIAR_RETESTE'),
    componente_substituido_id: [0],
    lote_insumo: [''],
  });

  protected readonly formReteste = this.fb.group({
    resultado: this.fb.control<ResultadoReteste>('APROVADO'),
    estacao_retorno_id: [0],
    observacao: [''],
  });

  ngOnInit(): void {
    void this.carregar();
  }

  protected async carregar(): Promise<void> {
    this.erro.set(null);
    try {
      const [painel, estacoes] = await Promise.all([
        firstValueFrom(this.qld.reparos()),
        firstValueFrom(this.qld.itens('estacoes')),
      ]);
      this.fila.set(painel.fila);
      this.laudos.set(painel.laudos);
      this.estacoes.set(estacoes);
      try {
        this.componentes.set(await firstValueFrom(this.qld.componentesRas()));
      } catch {
        /* perfil sem leitura de componentes RAS mantém lista vazia */
      }
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }

  protected async assumir(ocorrenciaId: number): Promise<void> {
    this.ocupado.set(true);
    this.erro.set(null);
    this.sucesso.set(null);
    try {
      const l = await firstValueFrom(this.qld.assumirReparo(ocorrenciaId));
      this.sucesso.set(`Laudo #${l.id} aberto na bancada (920) para ${l.numero_serie}.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected abrirFormPedido(id: number): void {
    this.concluirLaudoId.set(null);
    this.retesteLaudoId.set(null);
    this.formPedido.reset({ componente_id: 0, quantidade: 1, justificativa: '' });
    this.pedidoLaudoId.set(id);
  }

  protected visualizarPedidoDemo(l: LaudoReparo): void {
    this.concluirLaudoId.set(null);
    this.retesteLaudoId.set(null);
    const compLcd =
      this.componentes().find((c) => c.sku === 'DEMO-LCD-14FHD') ??
      this.componentes().find((c) => c.id === l.componente_substituido_id) ??
      this.componentes()[0];
    this.formPedido.reset({
      componente_id: compLcd?.id ?? l.componente_substituido_id ?? 0,
      quantidade: l.quantidade_componente || 1,
      justificativa: 'Troca do painel LCD por falha de circuito backlight na bancada.',
    });
    this.pedidoLaudoId.set(l.id);
  }

  protected visualizarLaudoDemo(l: LaudoReparo): void {
    this.pedidoLaudoId.set(null);
    this.retesteLaudoId.set(null);
    this.formConcluir.reset({
      diagnostico_defeito: l.diagnostico_defeito || 'Driver backlight do display queimado.',
      causa_defeito: l.causa_defeito ?? 'COMPONENTE_DEFEITUOSO',
      acao_reparo: l.acao_reparo || 'Substituído conjunto de display LCD 14 FHD com peça nova do almoxarifado.',
      parecer_reparo: l.parecer_reparo ?? 'ENVIAR_RETESTE',
      componente_substituido_id: l.componente_substituido_id ?? 0,
      lote_insumo: l.lote_insumo ?? 'NAC-LCD-2026-L09',
    });
    this.concluirLaudoId.set(l.id);
  }

  protected async enviarPedido(laudoId: number): Promise<void> {
    if (this.formPedido.invalid) {
      this.erro.set('Selecione o componente, quantidade e informe a justificativa (US-REP-05).');
      return;
    }
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const r = await firstValueFrom(this.qld.solicitarComponenteReparo(laudoId, this.formPedido.getRawValue()));
      this.sucesso.set(`Solicitação #${r.solicitacao_id} enviada ao Almoxarifado (disposição: ${r.laudo.disposicao}).`);
      this.pedidoLaudoId.set(null);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected abrirFormConcluir(id: number): void {
    this.pedidoLaudoId.set(null);
    this.retesteLaudoId.set(null);
    this.formConcluir.reset({
      diagnostico_defeito: '',
      causa_defeito: 'COMPONENTE_DEFEITUOSO',
      acao_reparo: '',
      parecer_reparo: 'ENVIAR_RETESTE',
      componente_substituido_id: 0,
      lote_insumo: '',
    });
    this.concluirLaudoId.set(id);
  }

  protected async concluirReparo(laudoId: number): Promise<void> {
    if (this.formConcluir.invalid) {
      this.erro.set('Preencha diagnóstico e ação de reparo.');
      return;
    }
    const v = this.formConcluir.getRawValue();
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const r = await firstValueFrom(
        this.qld.concluirReparo(laudoId, {
          diagnostico_defeito: v.diagnostico_defeito,
          causa_defeito: v.causa_defeito,
          acao_reparo: v.acao_reparo,
          parecer_reparo: v.parecer_reparo,
          componente_substituido_id: v.componente_substituido_id || null,
          quantidade_componente: 1,
          lote_insumo: v.lote_insumo.trim() || null,
        }),
      );
      this.sucesso.set(`Reparo concluído (${this.rotDisp[r.disposicao]}).`);
      this.concluirLaudoId.set(null);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected abrirFormReteste(id: number): void {
    this.pedidoLaudoId.set(null);
    this.concluirLaudoId.set(null);
    this.formReteste.reset({ resultado: 'APROVADO', estacao_retorno_id: 0, observacao: '' });
    this.retesteLaudoId.set(id);
  }

  protected async enviarReteste(laudoId: number): Promise<void> {
    const v = this.formReteste.getRawValue();
    this.ocupado.set(true);
    this.erro.set(null);
    try {
      const r = await firstValueFrom(
        this.qld.registrarReteste(laudoId, {
          resultado: v.resultado,
          observacao: v.observacao,
          estacao_retorno_id: v.estacao_retorno_id || null,
        }),
      );
      this.sucesso.set(`Reteste registrado: ${r.resultado_reteste} (${r.etapa_atual}).`);
      this.retesteLaudoId.set(null);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
