import { DatePipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';

import { Etiqueta } from '../../../shared/etiqueta';
import { BarrasHorizontais, ColunasTempo, PontoGrafico } from '../../../shared/graficos';
import { FUSO_FABRICA, duracao } from '../../manutencao/mnt.modelos';
import {
  Contagem,
  ROTULO_CAUSA_REPARO,
  ROTULO_DECISAO_MRB,
  ROTULO_SEMAFORO,
  ROTULO_STATUS_OCORRENCIA,
  TOM_SEMAFORO,
  TOM_STATUS_OCORRENCIA,
  diaMes,
  numero,
  percentual,
} from '../dsh.modelos';
import { EstadoPainel, Kpi } from './painel';

/** Aba Qualidade: ocorrências, bancada de reparo, MRB e 8D; o índice de defeitos usa a produção da Rastreabilidade. */
@Component({
  selector: 'am-aba-qualidade',
  imports: [DatePipe, Kpi, Etiqueta, BarrasHorizontais, ColunasTempo],
  template: `
    @if (estado.dados(); as d) {
      <div class="cabecalho-aba">
        <h1 class="titulo-tela titulo-aba">Qualidade</h1>
        <p class="legenda">Da Qualidade: ocorrências registradas nas estações. O índice de defeitos é calculado sobre os
          {{ numero(d.producao.realizada) }} produzidos.</p>
      </div>

      <section class="kpis" aria-label="Indicadores da qualidade">
        <am-kpi rotulo="Ocorrências" [valor]="numero(q().ocorrencias)" legenda="no período" />
        <am-kpi rotulo="Índice de defeitos" [valor]="percentual(d.indice_defeitos.valor)"
          [legenda]="numero(d.indice_defeitos.com_defeito) + ' notebook(s) com defeito'"
          [etiqueta]="d.indice_defeitos.semaforo ? rotulo[d.indice_defeitos.semaforo] : null"
          [tom]="d.indice_defeitos.semaforo ? tom[d.indice_defeitos.semaforo] : null" />
        <am-kpi rotulo="Abertas" [valor]="numero(q().abertas)" legenda="aguardando análise" />
        <am-kpi rotulo="Em análise" [valor]="numero(q().em_analise)" legenda="com responsável" />
        <am-kpi rotulo="Retrabalho" [valor]="percentual(d.indice_retrabalho.valor)"
          [legenda]="numero(d.indice_retrabalho.retrabalho) + ' voltaram à linha após reprovação'"
          [etiqueta]="d.indice_retrabalho.semaforo ? rotulo[d.indice_retrabalho.semaforo] : null"
          [tom]="d.indice_retrabalho.semaforo ? tom[d.indice_retrabalho.semaforo] : null" />
        <am-kpi rotulo="Críticas" [valor]="numero(q().criticas)" legenda="gravidade crítica"
          [etiqueta]="q().criticas_pendentes ? q().criticas_pendentes + ' sem resolução' : null"
          [tom]="q().criticas_pendentes ? 'critico' : null" />
      </section>

      <div class="duas">
        <section class="cartao">
          <am-barras-horizontais titulo="Defeitos por tipo" [subtitulo]="resumoTipos()" [pontos]="porTipo()"
            rotuloCategoria="Tipo de defeito" rotuloValor="Ocorrências" />
        </section>
        <section class="cartao">
          <am-barras-horizontais titulo="Ocorrências por estação" subtitulo="Onde o defeito foi encontrado"
            [pontos]="contagem(d.graficos.defeitos_por_estacao)" rotuloCategoria="Estação" rotuloValor="Ocorrências" />
        </section>
      </div>

      <div class="duas">
        <section class="cartao">
          <am-colunas-tempo titulo="Ocorrências por dia" [subtitulo]="estado.incluiHoje() ? 'Hoje é parcial (hachurado)' : ''"
            [pontos]="porDia()" rotuloValor="Ocorrências" />
        </section>
        <section class="cartao">
          <div class="cab"><div><h2 class="titulo-secao">Críticas recentes</h2>
            <p class="legenda">As 5 últimas de gravidade crítica no período</p></div></div>
          @if (q().criticas_recentes.length) {
            <div class="tabela-rolagem">
              <table class="tabela">
                <thead><tr><th scope="col">Nº</th><th scope="col">Quando</th><th scope="col">Defeito · série</th>
                  <th scope="col">Estação</th><th scope="col">Situação</th></tr></thead>
                <tbody>
                  @for (c of q().criticas_recentes; track c.id) {
                    <tr>
                      <td class="codigo">#{{ c.id }}</td>
                      <td>{{ c.ocorrida_em | date: 'dd/MM HH:mm' : fuso }}</td>
                      <td><strong>{{ c.defeito }}</strong><br /><span class="codigo legenda">{{ c.numero_serie }}</span> {{ c.modelo }}</td>
                      <td>{{ c.estacao }}</td>
                      <td><am-etiqueta [texto]="rotuloStatus[c.status]" [tom]="tomStatus[c.status]" /></td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else {
            <p class="legenda">Nenhuma ocorrência crítica no período.</p>
          }
        </section>
      </div>

      <section class="cartao">
        <am-barras-horizontais titulo="Ocorrências por máquina" subtitulo="Máquina apontada em cada ocorrência no período"
          [pontos]="contagem(q().por_maquina)" rotuloCategoria="Máquina" rotuloValor="Ocorrências" />
      </section>

      <div class="cabecalho-aba">
        <h2 class="titulo-secao">Bancada de reparo, MRB e 8D</h2>
        <p class="legenda">Laudos concluídos e retestes do período; o que está na bancada, no MRB e nos planos 8D é a situação de agora.</p>
      </div>
      <section class="kpis" aria-label="Indicadores da bancada de reparo">
        <am-kpi rotulo="Reparos concluídos" [valor]="numero(b().reparos_concluidos)"
          [legenda]="'tempo médio ' + duracao(b().tempo_medio_reparo_min)"
          [etiqueta]="b().enviados_scrap ? b().enviados_scrap + ' pediram scrap' : null" [tom]="b().enviados_scrap ? 'atencao' : null" />
        <am-kpi rotulo="Na bancada agora" [valor]="numero(b().na_bancada_agora)"
          [legenda]="numero(b().aguardando_reteste_agora) + ' aguardando reteste'" />
        <am-kpi rotulo="Reteste" [valor]="numero(b().reteste_aprovados) + ' / ' + numero(b().reteste_reprovados)"
          legenda="aprovados / reprovados no período"
          [tom]="b().reteste_reprovados ? 'atencao' : null" />
        <am-kpi rotulo="Aguardando MRB" [valor]="numero(b().mrb_aguardando_agora)"
          [legenda]="numero(totalMrb()) + ' decisão(ões) no período'" [tom]="b().mrb_aguardando_agora ? 'atencao' : null" />
        <am-kpi rotulo="Planos 8D abertos" [valor]="numero(b().planos_8d_abertos)"
          [legenda]="numero(b().planos_8d_aguardando_verificacao) + ' aguardando verificação de eficácia'" />
        <am-kpi rotulo="Ações 5W2H" [valor]="numero(b().acoes_5w2h_pendentes)" legenda="pendentes nos planos abertos"
          [etiqueta]="b().total_acoes_atrasadas ? b().total_acoes_atrasadas + ' atrasada(s)' : null"
          [tom]="b().total_acoes_atrasadas ? 'critico' : null" />
      </section>

      <div class="duas">
        <section class="cartao">
          <am-barras-horizontais titulo="Causa do defeito (laudos)" subtitulo="Causa apontada pelo técnico nos reparos concluídos"
            [pontos]="causas()" rotuloCategoria="Causa" rotuloValor="Reparos" />
          @if (b().mrb_decisoes.length) {
            <p class="legenda">Decisões do MRB no período: {{ decisoesMrb() }}</p>
          }
        </section>
        <section class="cartao">
          <div class="cab"><div><h2 class="titulo-secao">Ações 5W2H atrasadas</h2>
            <p class="legenda">Ações não concluídas com prazo vencido (as 5 mais antigas)</p></div></div>
          @if (b().acoes_5w2h_atrasadas.length) {
            <ul class="lista-atrasos">
              @for (a of b().acoes_5w2h_atrasadas; track a.plano_id + a.o_que) {
                <li><span><strong>{{ a.o_que }}</strong><br />
                  <span class="legenda">Plano 8D #{{ a.plano_id }} · {{ a.quem }} · prazo {{ a.quando | date: 'dd/MM' : fuso }}</span></span>
                  <am-etiqueta [texto]="a.dias_atraso + ' dia(s)'" tom="critico" /></li>
              }
            </ul>
          } @else {
            <p class="legenda">Nenhuma ação atrasada.</p>
          }
        </section>
      </div>
    }
  `,
  styleUrl: './abas.scss',
  styles: `
    .lista-atrasos { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-3); font-size: 13px;
      li { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-2); } }
  `,
})
export class AbaQualidade {
  protected readonly estado = inject(EstadoPainel);
  protected readonly fuso = FUSO_FABRICA;
  protected readonly numero = numero;
  protected readonly percentual = percentual;
  protected readonly rotulo = ROTULO_SEMAFORO;
  protected readonly tom = TOM_SEMAFORO;
  protected readonly rotuloStatus = ROTULO_STATUS_OCORRENCIA;
  protected readonly tomStatus = TOM_STATUS_OCORRENCIA;

  protected readonly duracao = duracao;
  protected readonly q = computed(() => this.estado.dados()!.qualidade);
  protected readonly b = computed(() => this.estado.dados()!.bancada);

  protected readonly causas = computed<PontoGrafico[]>(() =>
    this.b().por_causa.map((c) => ({ rotulo: ROTULO_CAUSA_REPARO[c.rotulo] ?? c.rotulo, valor: c.quantidade })));

  protected readonly totalMrb = computed(() => this.b().mrb_decisoes.reduce((s, d) => s + d.quantidade, 0));

  protected readonly decisoesMrb = computed(() =>
    this.b().mrb_decisoes.map((d) => `${ROTULO_DECISAO_MRB[d.rotulo] ?? d.rotulo}: ${d.quantidade}`).join(' · '));

  protected readonly porTipo = computed<PontoGrafico[]>(() => {
    const total = this.q().ocorrencias;
    return this.q().por_tipo.slice(0, 10).map((t) => ({
      rotulo: t.rotulo, valor: t.quantidade, detalhe: total ? `${numero((t.quantidade / total) * 100, 0)}% das ocorrências` : undefined,
    }));
  });

  protected readonly resumoTipos = computed(() => {
    const [a, b] = this.q().por_tipo;
    const total = this.q().ocorrencias;
    if (!a || !total) return 'Ocorrências no período';
    const soma = a.quantidade + (b?.quantidade ?? 0);
    return `Ocorrências no período · ${b ? `${a.rotulo} e ${b.rotulo} somam` : `${a.rotulo} é`} ${numero((soma / total) * 100, 0)}%`;
  });

  protected readonly porDia = computed<PontoGrafico[]>(() => {
    const lista = this.q().por_dia;
    return lista.map((d, i) => ({
      rotulo: diaMes(d.data), valor: d.quantidade, parcial: this.estado.incluiHoje() && i === lista.length - 1,
    }));
  });

  protected contagem(lista: Contagem[]): PontoGrafico[] {
    return lista.slice(0, 10).map((c) => ({ rotulo: c.rotulo, valor: c.quantidade }));
  }
}
