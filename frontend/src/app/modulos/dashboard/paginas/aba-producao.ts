import { DatePipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';

import { Etiqueta } from '../../../shared/etiqueta';
import { BarrasHorizontais, PontoGrafico } from '../../../shared/graficos';
import { duracao } from '../../manutencao/mnt.modelos';
import { ROTULO_OP, TOM_OP } from '../../rastreabilidade/ras.modelos';
import { ROTULO_SEMAFORO, TOM_SEMAFORO, numero, percentual, somarDias } from '../dsh.modelos';
import { DshService } from '../dsh.service';
import { MatrizMeta, ProducaoMetaDia } from './graficos-dsh';
import { EstadoPainel, Kpi } from './painel';

/** Aba Produção: da Rastreabilidade (passagens pelo OQC e por Reprovado, etapa atual, chegada na Expedição e OPs). */
@Component({
  selector: 'am-aba-producao',
  imports: [DatePipe, RouterLink, Kpi, Etiqueta, BarrasHorizontais, ProducaoMetaDia, MatrizMeta],
  template: `
    @if (estado.dados(); as d) {
      <div class="cabecalho-aba">
        <h1 class="titulo-tela titulo-aba">Produção</h1>
        <p class="legenda">Da Rastreabilidade: notebooks aprovados na inspeção (OQC) ou reprovados, etapa atual de cada
          produção, tempo até a expedição e andamento das ordens de produção. A meta vem das OPs planejadas para o dia e o
          turno; sem OP, vale a meta lançada no Dashboard.</p>
      </div>

      <section class="kpis" aria-label="Indicadores da produção">
        <am-kpi rotulo="Produzidos" [valor]="numero(d.producao.realizada) + ' un.'" legenda="aprovados + reprovados · cada notebook conta uma vez" />
        <am-kpi rotulo="Atendimento da meta" [valor]="percentual(d.atendimento_meta.valor)"
          [legenda]="d.producao.meta ? 'meta ' + numero(d.producao.meta) : 'sem meta no período'"
          [etiqueta]="d.atendimento_meta.semaforo ? rotulo[d.atendimento_meta.semaforo] : 'Sem meta'"
          [tom]="d.atendimento_meta.semaforo ? tom[d.atendimento_meta.semaforo] : 'neutro'" />
        <am-kpi rotulo="Lead time médio" [valor]="duracao(d.lead_time.minutos)"
          [legenda]="d.lead_time.expedidos + ' expedido(s) · início → expedição'" />
        <am-kpi rotulo="Produtividade" [valor]="d.produtividade.valor === null ? '—' : numero(d.produtividade.valor, 1) + ' un/h'"
          [legenda]="duracao(d.produtividade.minutos_produtivos) + ' produtivos'" />
        <am-kpi rotulo="Em produção agora" [valor]="numero(d.em_producao.total)" legenda="ainda não expedidos" />
        <am-kpi rotulo="Aprovados" [valor]="numero(d.producao.aprovada)"
          [etiqueta]="d.producao.realizada ? percentual((d.producao.aprovada / d.producao.realizada) * 100) : null"
          tom="ok" legenda="passaram da inspeção (OQC)" />
      </section>

      <section class="cartao">
        <am-producao-meta-dia [dias]="d.graficos.producao_por_dia" [parcial]="estado.incluiHoje()" [limites]="limites()" />
      </section>

      <div class="duas">
        <section class="cartao">
          <am-barras-horizontais titulo="Em produção agora, por etapa"
            [subtitulo]="numero(d.em_producao.total) + ' notebooks ainda não expedidos · a etapa com mais notebooks é o gargalo'"
            [pontos]="etapas()" rotuloCategoria="Etapa" rotuloValor="Notebooks" [formatar]="formatarNumero" />
          <p class="chave-cor"><i></i>Vermelho = fora do fluxo (Parado, Reprovado)</p>
        </section>
        <section class="cartao">
          <am-barras-horizontais titulo="Lead time por modelo" subtitulo="Tempo médio do início da produção até a expedição"
            [pontos]="leadTime()" rotuloCategoria="Modelo" rotuloValor="Lead time" rotuloReferencia="Média da fábrica"
            [formatar]="formatarMin" />
        </section>
      </div>

      <section class="cartao">
        <am-matriz-meta [linhas]="d.producao_por_turno" [dias]="dias()" [turnos]="turnos()" [parcial]="estado.incluiHoje()"
          [limites]="limites()" />
        @if (metasPorOp()) {
          <p class="legenda">{{ metasPorOp() }} de {{ d.producao_por_turno.length }} combinação(ões) de dia, turno e modelo com meta
            vinda das OPs planejadas.</p>
        }
      </section>

      <div class="duas">
        <section class="cartao">
          <div class="cab"><div><h2 class="titulo-secao">Ordens de produção</h2>
            <p class="legenda">{{ numero(d.ordens.abertas) }} em aberto agora{{ resumoOps() }} · e as planejadas para o período</p></div>
            <a class="ver" routerLink="/rastreabilidade/ordens">Ver OPs →</a></div>
          @if (d.ordens.lista.length) {
            <div class="tabela-rolagem">
              <table class="tabela">
                <thead><tr><th scope="col">OP</th><th scope="col">Situação</th><th scope="col">Planejada</th>
                  <th scope="col">Andamento</th><th scope="col" class="num">Linha</th><th scope="col" class="num">Reparo</th>
                  <th scope="col" class="num">Scrap</th></tr></thead>
                <tbody>
                  @for (o of d.ordens.lista; track o.id) {
                    <tr>
                      <td><span class="codigo">{{ o.codigo }}</span><br /><span class="legenda">{{ o.modelo }}</span></td>
                      <td><am-etiqueta [texto]="rotuloOp[o.status]" [tom]="tomOp[o.status]" /></td>
                      <td class="nowrap">@if (o.data_planejada) { {{ o.data_planejada | date: 'dd/MM' : 'UTC' }}
                        @if (o.turno) { <br /><span class="legenda">{{ o.turno }}</span> } } @else { <span class="legenda">—</span> }</td>
                      <td>
                        <span class="cobertura"><span class="trilho"><span [style.width.%]="o.progresso ?? 0"></span></span>
                          <span class="legenda">{{ numero(o.aprovadas) }}/{{ numero(o.meta) }}</span></span>
                      </td>
                      <td class="num">{{ numero(o.em_linha) }}</td>
                      <td class="num">{{ numero(o.reparo) }}</td>
                      <td class="num">{{ numero(o.scrap) }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else {
            <p class="legenda">Nenhuma OP em aberto nem planejada para o período.</p>
          }
        </section>
        <section class="cartao">
          <am-barras-horizontais titulo="Motivos de reprovação" subtitulo="Não conformidades registradas na Rastreabilidade no período"
            [pontos]="motivos()" rotuloCategoria="Motivo" rotuloValor="Reprovações" [formatar]="formatarNumero" />
        </section>
      </div>
    }
  `,
  styleUrl: './abas.scss',
  styles: `
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .nowrap { white-space: nowrap; }
    .cobertura { display: flex; align-items: center; gap: var(--space-2); min-width: 140px; }
    .trilho { flex: 1; height: 8px; background: var(--neutro-suave); border-radius: 4px; display: flex;
      span { height: 100%; border-radius: 4px; background: var(--ok); } }
  `,
})
export class AbaProducao {
  protected readonly estado = inject(EstadoPainel);
  private readonly dsh = inject(DshService);
  protected readonly numero = numero;
  protected readonly percentual = percentual;
  protected readonly duracao = duracao;
  protected readonly rotulo = ROTULO_SEMAFORO;
  protected readonly tom = TOM_SEMAFORO;
  protected readonly formatarNumero = (v: number) => numero(v);
  protected readonly formatarMin = (v: number) => duracao(Math.round(v));
  protected readonly limites = computed(() => this.dsh.opcoes()?.limites ?? []);
  protected readonly rotuloOp = ROTULO_OP;
  protected readonly tomOp = TOM_OP;

  protected readonly metasPorOp = computed(() =>
    (this.estado.dados()?.producao_por_turno ?? []).filter((l) => l.meta_origem === 'OP').length);

  /** Ex.: " · 2 esperando kitting, 1 no FAI". */
  protected readonly resumoOps = computed(() => {
    const s = this.estado.dados()?.ordens.por_status;
    if (!s) return '';
    const partes = [
      [s.AGUARDANDO_KITTING, 'esperando kitting'], [s.AGUARDANDO_ABASTECIMENTO, 'esperando abastecimento'],
      [s.LIBERADA_SETUP, 'no setup/FAI'], [s.EM_PRODUCAO, 'em produção'],
    ].filter(([n]) => n).map(([n, t]) => `${n} ${t}`);
    return partes.length ? ' (' + partes.join(', ') + ')' : '';
  });

  protected readonly motivos = computed<PontoGrafico[]>(() =>
    (this.estado.dados()?.reprovacoes_por_motivo ?? []).map((m) => ({ rotulo: m.rotulo, valor: m.quantidade })));

  /** Com o filtro de turno, a matriz mostra só esse turno. */
  protected readonly turnos = computed(() => {
    const todos = this.dsh.opcoes()?.turnos ?? [];
    const id = this.estado.filtro()?.turno_id;
    return id ? todos.filter((t) => t.id === id) : todos;
  });

  protected readonly dias = computed(() => {
    const f = this.estado.filtro();
    if (!f) return [];
    const lista: string[] = [];
    for (let d = f.de; d <= f.ate; d = somarDias(d, 1)) lista.push(d);
    return lista;
  });

  protected readonly etapas = computed<PontoGrafico[]>(() =>
    (this.estado.dados()?.em_producao.por_etapa ?? []).map((e) => ({
      rotulo: e.rotulo, valor: e.quantidade, tom: e.lateral ? 'critico' : undefined,
    })),
  );

  protected readonly leadTime = computed<PontoGrafico[]>(() => {
    const lt = this.estado.dados()?.lead_time;
    return (lt?.por_modelo ?? []).map((m) => ({
      rotulo: m.modelo, valor: m.minutos, referencia: lt?.minutos ?? undefined, detalhe: `${m.expedidos} expedido(s)`,
    }));
  });
}
