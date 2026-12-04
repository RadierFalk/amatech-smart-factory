import { DatePipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';

import { Etiqueta } from '../../../shared/etiqueta';
import { BarrasHorizontais, ColunasTempo, PontoGrafico } from '../../../shared/graficos';
import { FUSO_FABRICA, duracao } from '../../manutencao/mnt.modelos';
import { diaMes, numero, percentual } from '../dsh.modelos';
import { EstadoPainel, Kpi } from './painel';

const SEM_LAUDO = 'Em diagnóstico / aguardando laudo';

/** Aba Manutenção: chamados do período, tempo de máquina parada e confiabilidade (fórmulas da Manutenção). */
@Component({
  selector: 'am-aba-manutencao',
  imports: [DatePipe, Kpi, Etiqueta, BarrasHorizontais, ColunasTempo],
  template: `
    @if (estado.dados(); as d) {
      <div class="cabecalho-aba">
        <h1 class="titulo-tela titulo-aba">Manutenção</h1>
        <p class="legenda">Da Manutenção: chamados abertos no período, tempo de máquina parada e indicadores de confiabilidade
          sobre o tempo de turno. O filtro de modelo não se aplica: chamados não têm modelo.</p>
      </div>

      @for (p of d.paradas_em_andamento; track p.chamado_id) {
        <div class="aviso erro parada-agora paradas" role="status">
          <strong>Parada agora</strong>
          <span><span class="codigo">{{ p.maquina }}</span> {{ p.nome }} · setor {{ p.setor }} · OS #{{ p.chamado_id }} ·
            desde {{ p.desde | date: 'dd/MM HH:mm' : fuso }} ({{ duracao(p.minutos) }}) · {{ p.motivo }}</span>
        </div>
      }

      <section class="kpis" aria-label="Indicadores da manutenção">
        <am-kpi rotulo="Disponibilidade das máquinas" [valor]="percentual(m().disponibilidade)" legenda="do tempo de turno, sem parada" />
        <am-kpi rotulo="MTTR" [valor]="duracao(arred(m().mttr_minutos))" legenda="tempo médio de reparo" />
        <am-kpi rotulo="MTBF" [valor]="duracao(arred(m().mtbf_minutos))" legenda="tempo médio entre falhas" />
        <am-kpi rotulo="MTTA" [valor]="duracao(arred(m().mtta_minutos))" legenda="até o técnico assumir" />
        <am-kpi rotulo="Tempo parado" [valor]="duracao(d.tempo_parada.minutos)"
          [legenda]="d.tempo_parada.paradas + ' parada(s)'" [tom]="d.tempo_parada.em_andamento ? 'critico' : null"
          [etiqueta]="d.tempo_parada.em_andamento ? d.tempo_parada.em_andamento + ' em andamento' : null" />
        <am-kpi rotulo="Chamados" [valor]="numero(m().chamados)" legenda="não cancelados"
          [etiqueta]="m().chamados_ativos ? m().chamados_ativos + ' aberto(s)' : null" [tom]="m().chamados_ativos ? 'atencao' : null" />
      </section>

      <div class="duas">
        <section class="cartao">
          <am-barras-horizontais titulo="Tempo parado por setor" [subtitulo]="resumoSetor()" [pontos]="porSetor()"
            rotuloCategoria="Setor" rotuloValor="Tempo parado" [formatar]="formatarMin" />
        </section>
        <section class="cartao">
          <am-barras-horizontais titulo="Tempo parado por máquina" subtitulo="As máquinas com mais tempo parado"
            [pontos]="porMaquina()" rotuloCategoria="Máquina" rotuloValor="Tempo parado" [formatar]="formatarMin" />
          @if (temParadaAgora()) { <p class="chave-cor"><i></i>Vermelho = parada agora</p> }
        </section>
      </div>

      <div class="duas">
        <section class="cartao">
          <am-colunas-tempo titulo="Tempo parado por dia"
            [subtitulo]="'Pelo dia de abertura do chamado' + (estado.incluiHoje() ? ' · hoje é parcial (hachurado)' : '')"
            [pontos]="porDia()" rotuloValor="Tempo parado" [formatar]="formatarMin" />
        </section>
        <section class="cartao">
          <am-barras-horizontais titulo="Chamados por causa raiz" [subtitulo]="numero(m().chamados) + ' chamado(s) no período'"
            [pontos]="porCausa()" rotuloCategoria="Causa raiz" rotuloValor="Chamados" />
        </section>
      </div>

      <div class="cabecalho-aba">
        <h2 class="titulo-secao">Manutenção planejada, peças e TPM</h2>
        <p class="legenda">Preventivas e peças de manutenção (MRO) são a situação de agora; checklists TPM são os do período.</p>
      </div>
      <section class="kpis" aria-label="Indicadores da manutenção planejada">
        <am-kpi rotulo="Preventivas vencidas" [valor]="numero(mp().preventivas_vencidas.length)"
          [legenda]="'de ' + numero(mp().preventivas_ativas) + ' plano(s) ativo(s)'"
          [tom]="mp().preventivas_vencidas.length ? 'critico' : null" />
        <am-kpi rotulo="Preventivas na semana" [valor]="numero(mp().preventivas_proximos_7_dias)" legenda="vencem nos próximos 7 dias" />
        <am-kpi rotulo="Peças MRO abaixo do mínimo" [valor]="numero(mp().pecas_abaixo_minimo.length)" legenda="estoque de manutenção"
          [tom]="mp().pecas_abaixo_minimo.length ? 'atencao' : null" />
        <am-kpi rotulo="Checklists TPM" [valor]="numero(mp().tpm_checklists)" legenda="no período"
          [etiqueta]="mp().tpm_anomalias ? mp().tpm_anomalias + ' com anomalia' : null"
          [tom]="mp().tpm_anomalias ? 'atencao' : null" />
      </section>

      <div class="duas">
        <section class="cartao">
          <div class="cab"><div><h2 class="titulo-secao">Preventivas vencidas</h2>
            <p class="legenda">Planos ativos com a próxima execução já passada</p></div></div>
          @if (mp().preventivas_vencidas.length) {
            <div class="tabela-rolagem">
              <table class="tabela">
                <thead><tr><th scope="col">Máquina</th><th scope="col">Plano</th><th scope="col">Venceu em</th><th scope="col">Atraso</th></tr></thead>
                <tbody>
                  @for (v of mp().preventivas_vencidas; track v.plano + v.maquina) {
                    <tr>
                      <td><span class="codigo">{{ v.maquina }}</span><br /><span class="legenda">{{ v.nome }}</span></td>
                      <td>{{ v.plano }}</td>
                      <td>{{ v.venceu_em | date: 'dd/MM/yy' : fuso }}</td>
                      <td><am-etiqueta [texto]="v.dias_atraso + ' dia(s)'" [tom]="v.dias_atraso > 7 ? 'critico' : 'atencao'" /></td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else { <p class="legenda">Nenhuma preventiva vencida.</p> }
        </section>
        <section class="cartao">
          <div class="cab"><div><h2 class="titulo-secao">Peças MRO abaixo do mínimo</h2>
            <p class="legenda">Peças de manutenção com estoque menor que o mínimo cadastrado</p></div></div>
          @if (mp().pecas_abaixo_minimo.length) {
            <div class="tabela-rolagem">
              <table class="tabela">
                <thead><tr><th scope="col">Código</th><th scope="col">Peça</th><th scope="col" class="num">Estoque</th>
                  <th scope="col" class="num">Mínimo</th></tr></thead>
                <tbody>
                  @for (x of mp().pecas_abaixo_minimo; track x.codigo) {
                    <tr>
                      <td class="codigo">{{ x.codigo }}</td>
                      <td>{{ x.nome }}</td>
                      <td class="num"><strong>{{ numero(x.estoque) }}</strong> {{ x.unidade }}</td>
                      <td class="num">{{ numero(x.minimo) }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else { <p class="legenda">Nenhuma peça abaixo do mínimo.</p> }
        </section>
      </div>

      <div class="duas">
        <section class="cartao">
          <am-barras-horizontais titulo="Tempo parado por turno" subtitulo="Pelo turno de abertura do chamado"
            [pontos]="porTurno()" rotuloCategoria="Turno" rotuloValor="Tempo parado" [formatar]="formatarMin" />
        </section>
        <section class="cartao">
          <div class="cab"><div><h2 class="titulo-secao">Anomalias no TPM</h2>
            <p class="legenda">Checklists com item reprovado no período (as 5 mais recentes)</p></div></div>
          @if (mp().tpm_anomalias_recentes.length) {
            <ul class="lista-tpm">
              @for (a of mp().tpm_anomalias_recentes; track a.quando + a.estacao) {
                <li><strong>{{ a.estacao }}</strong>@if (a.maquina) { · <span class="codigo">{{ a.maquina }}</span> }
                  <span class="legenda"> · {{ a.quando | date: 'dd/MM HH:mm' : fuso }}
                    @if (a.chamado_id) { · abriu OS #{{ a.chamado_id }} }</span>
                  @if (a.observacao) { <br /><span class="legenda">{{ a.observacao }}</span> }</li>
              }
            </ul>
          } @else { <p class="legenda">Nenhuma anomalia no período.</p> }
        </section>
      </div>
    }
  `,
  styleUrl: './abas.scss',
  styles: `
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .lista-tpm { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-3); font-size: 13px; }
  `,
})
export class AbaManutencao {
  protected readonly estado = inject(EstadoPainel);
  protected readonly fuso = FUSO_FABRICA;
  protected readonly numero = numero;
  protected readonly percentual = percentual;
  protected readonly duracao = duracao;
  protected readonly formatarMin = (v: number) => duracao(Math.round(v));

  protected readonly m = computed(() => this.estado.dados()!.manutencao);
  protected readonly mp = computed(() => this.estado.dados()!.manutencao_planejada);

  protected readonly porTurno = computed<PontoGrafico[]>(() =>
    (this.estado.dados()?.graficos.parada_por_turno ?? []).map((t) => ({ rotulo: t.rotulo, valor: t.minutos })));

  protected arred(v: number | null): number | null {
    return v === null ? null : Math.round(v);
  }

  protected readonly porSetor = computed<PontoGrafico[]>(() =>
    this.m().por_setor.map((s) => ({ rotulo: s.setor, valor: s.minutos, detalhe: `${s.paradas} parada(s)` })),
  );

  protected readonly resumoSetor = computed(() => {
    const lista = this.m().por_setor;
    const total = lista.reduce((s, x) => s + x.minutos, 0);
    if (!lista.length || !total) return 'Soma das paradas das máquinas de cada setor';
    return `Soma das paradas das máquinas de cada setor · ${lista[0].setor} concentra ${numero((lista[0].minutos / total) * 100, 0)}%`;
  });

  protected readonly porMaquina = computed<PontoGrafico[]>(() =>
    this.m().por_maquina.map((x) => ({
      rotulo: `${x.maquina} · ${x.setor}`, valor: x.minutos, tom: x.parada_agora ? 'critico' : undefined,
      detalhe: `${x.nome} · ${x.paradas} parada(s)${x.parada_agora ? ' · parada agora' : ''}`,
    })),
  );

  protected readonly temParadaAgora = computed(() => this.m().por_maquina.some((x) => x.parada_agora));

  protected readonly porDia = computed<PontoGrafico[]>(() => {
    const lista = this.m().por_dia;
    return lista.map((d, i) => ({
      rotulo: diaMes(d.data), valor: d.minutos, parcial: this.estado.incluiHoje() && i === lista.length - 1,
    }));
  });

  protected readonly porCausa = computed<PontoGrafico[]>(() =>
    this.m().por_causa.map((c) => ({ rotulo: c.rotulo, valor: c.quantidade, tom: c.rotulo === SEM_LAUDO ? 'neutro' : undefined })),
  );
}
