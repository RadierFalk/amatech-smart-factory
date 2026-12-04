import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Observable, firstValueFrom } from 'rxjs';

import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import { FUSO_FABRICA } from '../../manutencao/mnt.modelos';
import {
  Baixa,
  Consumo,
  MotivoSolicitacao,
  PedidoReposicao,
  ROTULO_MOTIVO,
  ROTULO_SOLICITACAO,
  Solicitacao,
  StatusSolicitacao,
  TOM_SOLICITACAO,
} from '../ras.modelos';
import { RasService } from '../ras.service';

/** Saldo que ainda falta atender numa solicitação (receber, na reposição; entregar, nas demais). */
export function saldo(s: Solicitacao): number {
  return s.quantidade - s.quantidade_baixada;
}

export function ehReposicao(s: Solicitacao): boolean {
  return s.motivo_solicitacao === 'REPOSICAO_ESTOQUE';
}

/** Quanto sugerir agora: na reposição, todo o saldo (entra no estoque); na entrega, o saldo limitado ao estoque. */
export function sugestaoBaixa(s: Solicitacao): number {
  return ehReposicao(s) ? saldo(s) : Math.max(0, Math.min(saldo(s), s.estoque));
}

const ABERTA: StatusSolicitacao[] = ['PENDENTE', 'PARCIAL'];

/** Almoxarifado: pedidos de reposição (entram no estoque), entregas à linha (saem) e o histórico de movimentações. */
@Component({
  selector: 'am-materiais',
  imports: [FormsModule, RouterLink, DatePipe, Etiqueta],
  template: `
    <div class="pagina">
      <div>
        <h1 class="titulo-tela">Materiais</h1>
        <p class="legenda">Receber um pedido de reposição soma a quantidade ao estoque. A lista do modelo sai do estoque
          quando a produção termina (Expedição ou Scrap). Entregas à linha (reparo e perda) tiram do estoque na hora.</p>
      </div>

      <div class="abas" role="tablist">
        <button type="button" role="tab" [attr.aria-selected]="aba() === 'solicitacoes'" [class.ativa]="aba() === 'solicitacoes'" (click)="trocar('solicitacoes')">Solicitações</button>
        <button type="button" role="tab" [attr.aria-selected]="aba() === 'movimentacoes'" [class.ativa]="aba() === 'movimentacoes'" (click)="trocar('movimentacoes')">Movimentações</button>
      </div>

      <div aria-live="polite">
        @if (aviso(); as m) { <div class="aviso sucesso" role="status">{{ m }}</div> }
        @if (erro(); as m) { <div class="aviso erro" role="alert">{{ m }}</div> }
      </div>

      @if (aba() === 'solicitacoes') {
        <div class="filtro">
          <label class="campo"><span>Situação</span>
            <select [ngModel]="status()" (ngModelChange)="status.set($event); carregar()">
              <option value="">Em aberto (pendente ou parcial)</option>
              @for (s of todosStatus; track s) { <option [value]="s">{{ rotulo[s] }}</option> }
            </select></label>
        </div>

        <section class="bloco">
          <h2 class="titulo-secao">Pedidos de reposição</h2>
          @for (p of pedidos(); track p.id) {
            <article class="cartao pedido">
              <div class="pedido-topo">
                <div>
                  <strong>Pedido nº {{ p.id }}</strong>
                  @if (p.producao_id) {
                    · <a class="codigo" [routerLink]="['/rastreabilidade/producoes', p.producao_id]">{{ p.numero_serie }}</a>
                  }
                  · {{ p.itens.length }} {{ p.itens.length === 1 ? 'item' : 'itens' }}
                  <am-etiqueta [texto]="rotulo[p.status]" [tom]="tom[p.status]" />
                  <br /><span class="legenda">{{ p.criado_em | date: 'dd/MM HH:mm' : fuso }} · {{ p.solicitante_nome }}</span>
                </div>
                <div class="acoes">
                  @if (permissoes()?.baixar && aberto(p.status)) {
                    <button type="button" class="btn pequeno primario" [disabled]="ocupado()" (click)="receberTudo(p)">Receber tudo</button>
                  }
                  @if (permissoes()?.solicitar && aberto(p.status)) {
                    <button type="button" class="btn pequeno perigo" [disabled]="ocupado()" (click)="cancelarPedido(p)">Cancelar pedido</button>
                  }
                </div>
              </div>
              <div class="tabela-rolagem">
                <table class="tabela">
                  <thead><tr><th scope="col">Componente</th><th scope="col" class="num">Pedida</th><th scope="col" class="num">Recebida</th>
                    <th scope="col" class="num">Estoque</th><th scope="col">Situação</th><th scope="col"><span class="so-leitor">Ações</span></th></tr></thead>
                  <tbody>
                    @for (s of p.itens; track s.id) {
                      <tr>
                        <td><span class="codigo">{{ s.sku }}</span> {{ s.componente_nome }}</td>
                        <td class="num">{{ s.quantidade }}</td><td class="num">{{ s.quantidade_baixada }}</td>
                        <td class="num">{{ s.estoque }}</td>
                        <td><am-etiqueta [texto]="rotulo[s.status]" [tom]="tom[s.status]" /></td>
                        <td class="acoes">
                          @if (permissoes()?.baixar && s.status !== 'CANCELADA' && saldo(s) > 0) {
                            <label class="so-leitor" [for]="'qtd-' + s.id">Quantidade a receber</label>
                            <input class="qtd" type="number" min="1" [max]="saldo(s)" [id]="'qtd-' + s.id" [(ngModel)]="quantidades[s.id]" />
                            <button type="button" class="btn pequeno" [disabled]="ocupado()" (click)="atender(s)">Receber</button>
                          }
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            </article>
          } @empty { <p class="legenda">Nenhum pedido de reposição nessa situação.</p> }
        </section>

        <section class="bloco">
          <h2 class="titulo-secao">Entregas à linha</h2>
          <section class="cartao tabela-rolagem">
            @if (entregas().length) {
              <table class="tabela">
                <thead><tr><th scope="col">Nº</th><th scope="col">Notebook</th><th scope="col">Motivo</th><th scope="col">Componente</th>
                  <th scope="col" class="num">Pedida</th><th scope="col" class="num">Entregue</th><th scope="col" class="num">Estoque</th>
                  <th scope="col">Situação</th><th scope="col">Pedido</th><th scope="col"><span class="so-leitor">Ações</span></th></tr></thead>
                <tbody>
                  @for (s of entregas(); track s.id) {
                    <tr>
                      <td class="codigo">{{ s.id }}</td>
                      <td>@if (s.producao_id) { <a class="codigo" [routerLink]="['/rastreabilidade/producoes', s.producao_id]">{{ s.numero_serie }}</a> }</td>
                      <td>{{ motivo(s.motivo_solicitacao) }}</td>
                      <td><span class="codigo">{{ s.sku }}</span> {{ s.componente_nome }}</td>
                      <td class="num">{{ s.quantidade }}</td><td class="num">{{ s.quantidade_baixada }}</td>
                      <td class="num" [class.falta]="s.estoque < saldo(s)">{{ s.estoque }}</td>
                      <td><am-etiqueta [texto]="rotulo[s.status]" [tom]="tom[s.status]" /></td>
                      <td class="nowrap">{{ s.criada_em | date: 'dd/MM HH:mm' : fuso }}<br /><span class="legenda">{{ s.solicitante_nome }}</span></td>
                      <td class="acoes">
                        @if (permissoes()?.baixar && s.status !== 'CANCELADA' && s.motivo_solicitacao !== 'KITTING_OP' && saldo(s) > 0) {
                          <label class="so-leitor" [for]="'qtd-' + s.id">Quantidade a entregar</label>
                          <input class="qtd" type="number" min="1" [max]="saldo(s)" [id]="'qtd-' + s.id" [(ngModel)]="quantidades[s.id]" />
                          <button type="button" class="btn pequeno primario" [disabled]="ocupado()" (click)="atender(s)">Entregar</button>
                        }
                        @if (permissoes()?.solicitar && s.status !== 'CANCELADA' && s.status !== 'ATENDIDA') {
                          <button type="button" class="btn pequeno perigo" [disabled]="ocupado()" (click)="cancelar(s)">Cancelar</button>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            } @else { <p class="legenda">Nenhuma entrega à linha nessa situação.</p> }
          </section>
        </section>
      } @else {
        <section class="bloco">
          <h2 class="titulo-secao">Recebimentos e entregas</h2>
          <section class="cartao tabela-rolagem">
            @if (baixas().length) {
              <table class="tabela">
                <thead><tr><th scope="col">Data</th><th scope="col">Tipo</th><th scope="col">Notebook</th><th scope="col">Componente</th>
                  <th scope="col" class="num">Quantidade</th><th scope="col">Por</th><th scope="col"><span class="so-leitor">Ações</span></th></tr></thead>
                <tbody>
                  @for (b of baixas(); track b.id) {
                    <tr>
                      <td class="nowrap">{{ b.registrada_em | date: 'dd/MM HH:mm' : fuso }}</td>
                      <td><am-etiqueta [texto]="b.tipo === 'ENTRADA' ? 'Entrada' : 'Saída'" [tom]="b.tipo === 'ENTRADA' ? 'ok' : 'neutro'" /></td>
                      <td class="codigo">{{ b.numero_serie }}</td>
                      <td><span class="codigo">{{ b.sku }}</span> {{ b.componente_nome }}</td>
                      <td class="num">{{ b.tipo === 'ENTRADA' ? '+' : '−' }}{{ b.quantidade }}</td>
                      <td>{{ b.usuario_nome }}</td>
                      <td class="acoes">
                        @if (permissoes()?.baixar) {
                          <button type="button" class="btn pequeno" [disabled]="ocupado()" (click)="alterarBaixa(b)">Alterar</button>
                          <button type="button" class="btn pequeno perigo" [disabled]="ocupado()" (click)="excluirBaixa(b)">Excluir</button>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            } @else { <p class="legenda">Nenhum recebimento ou entrega registrado.</p> }
          </section>
        </section>

        <section class="bloco">
          <h2 class="titulo-secao">Consumo da produção (Expedição ou Scrap)</h2>
          <section class="cartao tabela-rolagem">
            @if (consumos().length) {
              <table class="tabela">
                <thead><tr><th scope="col">Data</th><th scope="col">Notebook</th><th scope="col">Componente</th>
                  <th scope="col" class="num">Quantidade</th><th scope="col">Lote</th><th scope="col">Por</th></tr></thead>
                <tbody>
                  @for (c of consumos(); track c.id) {
                    <tr>
                      <td class="nowrap">{{ c.registrado_em | date: 'dd/MM HH:mm' : fuso }}</td>
                      <td><a class="codigo" [routerLink]="['/rastreabilidade/producoes', c.producao_id]">{{ c.numero_serie }}</a></td>
                      <td><span class="codigo">{{ c.sku }}</span> {{ c.componente_nome }}</td>
                      <td class="num">−{{ c.quantidade }}</td>
                      <td class="codigo">{{ c.lote_insumo ?? '—' }}</td>
                      <td>{{ c.usuario_nome }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            } @else { <p class="legenda">Nenhum notebook terminou a produção ainda.</p> }
          </section>
        </section>
      }
    </div>
  `,
  styles: `
    .abas { display: flex; gap: var(--space-1); border-bottom: 1px solid var(--linha); }
    .abas button {
      background: none; border: 0; border-bottom: 3px solid transparent; padding: var(--space-2) var(--space-4);
      font: inherit; font-weight: 600; color: var(--tinta-2); cursor: pointer;
      &.ativa { color: var(--sinal); border-bottom-color: var(--sinal); }
    }
    .filtro { max-width: 320px; }
    .bloco { display: flex; flex-direction: column; gap: var(--space-2); }
    .pedido { display: flex; flex-direction: column; gap: var(--space-2); }
    .pedido-topo { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: var(--space-2); }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .falta { color: var(--critico); font-weight: 600; }
    .nowrap { white-space: nowrap; }
    .acoes { display: flex; flex-wrap: wrap; gap: var(--space-1); align-items: center; }
    .qtd { width: 72px; }
  `,
})
export class Materiais implements OnInit {
  private readonly ras = inject(RasService);
  protected readonly fuso = FUSO_FABRICA;
  protected readonly rotulo = ROTULO_SOLICITACAO;
  protected readonly tom = TOM_SOLICITACAO;
  protected readonly todosStatus: StatusSolicitacao[] = ['PENDENTE', 'PARCIAL', 'ATENDIDA', 'CANCELADA'];
  protected readonly saldo = saldo;

  protected readonly aba = signal<'solicitacoes' | 'movimentacoes'>('solicitacoes');
  protected readonly status = signal<StatusSolicitacao | ''>('');
  protected readonly pedidos = signal<PedidoReposicao[]>([]);
  protected readonly entregas = signal<Solicitacao[]>([]);
  protected readonly baixas = signal<Baixa[]>([]);
  protected readonly consumos = signal<Consumo[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly aviso = signal<string | null>(null);
  protected readonly permissoes = computed(() => this.ras.opcoes()?.permissoes);
  protected quantidades: Record<number, number> = {};

  async ngOnInit(): Promise<void> {
    try {
      await this.ras.carregarOpcoes();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
    await this.carregar();
  }

  protected aberto(status: StatusSolicitacao): boolean {
    return ABERTA.includes(status);
  }

  protected motivo(m: MotivoSolicitacao | string | undefined): string {
    return ROTULO_MOTIVO[(m ?? 'UNITARIA') as MotivoSolicitacao] ?? m ?? '';
  }

  protected trocar(aba: 'solicitacoes' | 'movimentacoes'): void {
    this.aba.set(aba);
    this.aviso.set(null);
    this.erro.set(null);
    void this.carregar();
  }

  protected async carregar(): Promise<void> {
    try {
      if (this.aba() === 'movimentacoes') {
        const [baixas, consumos] = await Promise.all([firstValueFrom(this.ras.baixas()), firstValueFrom(this.ras.consumos())]);
        this.baixas.set(baixas);
        this.consumos.set(consumos);
        return;
      }
      const status = this.status();
      const naSituacao = (s: StatusSolicitacao) => (status ? s === status : this.aberto(s));
      const [pedidos, solicitacoes] = await Promise.all([
        firstValueFrom(this.ras.pedidosReposicao()),
        firstValueFrom(status ? this.ras.solicitacoes(status) : this.ras.solicitacoes()),
      ]);
      const entregas = solicitacoes.filter((s) => !ehReposicao(s) && naSituacao(s.status));
      const visiveis = pedidos.filter((p) => naSituacao(p.status));
      this.quantidades = Object.fromEntries(
        [...entregas, ...visiveis.flatMap((p) => p.itens)].map((s) => [s.id, sugestaoBaixa(s) || saldo(s)]),
      );
      this.pedidos.set(visiveis);
      this.entregas.set(entregas);
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }

  /** Receber (reposição: soma ao estoque) ou entregar (à linha: tira do estoque) a quantidade informada. */
  protected atender(s: Solicitacao): Promise<void> {
    const qtd = Number(this.quantidades[s.id]);
    if (!Number.isInteger(qtd) || qtd < 1) {
      this.erro.set('Informe uma quantidade inteira maior que zero.');
      return Promise.resolve();
    }
    const mensagem = ehReposicao(s)
      ? `Recebidas ${qtd} × ${s.sku}: o estoque subiu para ${s.estoque + qtd}.`
      : `Entregue ${qtd} × ${s.sku} para ${s.numero_serie}.`;
    return this.executar(this.ras.baixar(s.id, qtd), mensagem);
  }

  protected receberTudo(p: PedidoReposicao): Promise<void> {
    return this.executar(this.ras.receberPedido(p.id), `Pedido nº ${p.id} recebido: as quantidades entraram no estoque.`);
  }

  protected cancelarPedido(p: PedidoReposicao): Promise<void> {
    if (!confirm(`Cancelar o pedido de reposição nº ${p.id}? O que já foi recebido continua no estoque.`)) return Promise.resolve();
    return this.executar(this.ras.cancelarPedido(p.id), `Pedido nº ${p.id} cancelado.`);
  }

  protected cancelar(s: Solicitacao): Promise<void> {
    if (!confirm(`Cancelar a solicitação nº ${s.id} (${s.sku} para ${s.numero_serie})?`)) return Promise.resolve();
    return this.executar(this.ras.alterarSolicitacao(s.id, { quantidade: s.quantidade, cancelada: true }), `Solicitação nº ${s.id} cancelada.`);
  }

  protected alterarBaixa(b: Baixa): Promise<void> {
    const oque = b.tipo === 'ENTRADA' ? 'do recebimento' : 'da entrega';
    const texto = prompt(`Nova quantidade ${oque} de ${b.sku}:`, String(b.quantidade));
    if (texto === null) return Promise.resolve();
    const qtd = Number(texto);
    if (!Number.isInteger(qtd) || qtd < 1) {
      this.erro.set('Informe uma quantidade inteira maior que zero.');
      return Promise.resolve();
    }
    return this.executar(this.ras.alterarBaixa(b.id, qtd), 'Movimentação alterada; a diferença foi corrigida no estoque.');
  }

  protected excluirBaixa(b: Baixa): Promise<void> {
    const efeito = b.tipo === 'ENTRADA' ? 'sai do estoque' : 'volta ao estoque';
    if (!confirm(`Excluir ${b.tipo === 'ENTRADA' ? 'o recebimento' : 'a entrega'} de ${b.quantidade} × ${b.sku}? A quantidade ${efeito}.`)) {
      return Promise.resolve();
    }
    return this.executar(this.ras.excluirBaixa(b.id), `Movimentação excluída; a quantidade ${efeito}.`);
  }

  private async executar(acao: Observable<unknown>, mensagem: string): Promise<void> {
    this.ocupado.set(true);
    this.erro.set(null);
    this.aviso.set(null);
    try {
      await firstValueFrom(acao);
      this.aviso.set(mensagem);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
