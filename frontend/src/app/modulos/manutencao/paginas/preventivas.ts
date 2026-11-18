import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { firstValueFrom } from 'rxjs';

import { AuthService } from '../../../core/auth/auth.service';
import { mensagemDeErro } from '../../../core/erros';
import { Etiqueta } from '../../../shared/etiqueta';
import {
  Chamado,
  Equipamento,
  FUSO_FABRICA,
  PlanoPreventiva,
  Prioridade,
  ROTULO_PRIORIDADE,
  TpmRegistro,
} from '../mnt.modelos';
import { MntService } from '../mnt.service';
import { TabelaChamados } from '../tabela-chamados';

/** Preventivas, Planos Periódicos com Checklist e Checklist Diário TPM 1º Escalão (ESD / 5S). */
@Component({
  selector: 'am-preventivas',
  imports: [ReactiveFormsModule, DatePipe, Etiqueta, TabelaChamados],
  template: `
    <div class="pagina">
      <div>
        <h1 class="titulo-tela">Preventivas &amp; TPM 1º Escalão</h1>
        <p class="legenda">
          Checklist diário ESD/5S da estação no início do turno, planos periódicos com bloqueio por passo obrigatório e OS preventivas.
        </p>
      </div>

      <div class="abas" role="tablist">
        <button type="button" role="tab" [class.ativa]="aba() === 'tpm'" (click)="aba.set('tpm')">
          Checklist Diário TPM (ESD / 5S)
        </button>
        <button type="button" role="tab" [class.ativa]="aba() === 'planos'" (click)="aba.set('planos')">
          Planos Periódicos ({{ planos().length }})
        </button>
        <button type="button" role="tab" [class.ativa]="aba() === 'os'" (click)="aba.set('os')">
          OS Preventivas ({{ lista().length }})
        </button>
      </div>

      <div aria-live="polite">
        @if (erro(); as m) { <div class="aviso erro" role="alert">{{ m }}</div> }
        @if (sucesso(); as m) { <div class="aviso sucesso">{{ m }}</div> }
      </div>

      @if (aba() === 'tpm') {
        @if (podeRegistrarTpm()) {
          <form class="cartao formulario" [formGroup]="formTpm" (ngSubmit)="registrarTpm()" novalidate>
            <h2 class="titulo-secao largura-total">Registrar Checklist Autônomo TPM (Início de Turno)</h2>
            <label class="campo">
              <span>Estação / Posto</span>
              <select formControlName="estacao_id">
                <option [ngValue]="0" disabled>Selecione…</option>
                @for (es of estacoes(); track es.id) { <option [ngValue]="es.id">{{ es.nome }}</option> }
              </select>
            </label>
            <label class="campo">
              <span>Equipamento (opcional)</span>
              <select formControlName="equipamento_id">
                <option [ngValue]="0">Nenhum específico</option>
                @for (m of maquinas(); track m.id) { <option [ngValue]="m.id">{{ m.codigo_tag }} · {{ m.nome }}</option> }
              </select>
            </label>
            <div class="checks largura-total">
              <label><input type="checkbox" formControlName="pulseira_esd_ok" /> Pulseira antiestática (ESD) testada</label>
              <label><input type="checkbox" formControlName="aterramento_bancada_ok" /> Aterramento da bancada conforme</label>
              <label><input type="checkbox" formControlName="organizacao_5s_ok" /> Organização e limpeza 5S OK</label>
              <label><input type="checkbox" formControlName="instrumentos_calibrados_ok" /> Selo de calibração válido</label>
            </div>
            <label class="campo largura-total">
              <span>Observação (se houver reprovação, abre chamado automático)</span>
              <input formControlName="observacao" placeholder="Condição da estação ou não conformidade observada" />
            </label>
            <div class="largura-total">
              <button type="submit" class="btn primario" [disabled]="enviando()">Salvar Checklist TPM</button>
            </div>
          </form>
        }

        <section class="cartao tabela-rolagem">
          <h2 class="titulo-secao">Histórico TPM Recente</h2>
          @if (registrosTpm().length) {
            <table class="tabela">
              <thead>
                <tr>
                  <th scope="col">Data</th><th scope="col">Operador</th><th scope="col">Máquina</th>
                  <th scope="col">ESD / Aterr. / 5S / Calib.</th><th scope="col">Status</th><th scope="col">OS Gerada</th>
                </tr>
              </thead>
              <tbody>
                @for (t of registrosTpm(); track t.id) {
                  <tr>
                    <td>{{ t.registrado_em | date: 'dd/MM HH:mm' : fuso }}</td>
                    <td>{{ t.operador_nome }}</td>
                    <td class="codigo">{{ t.equipamento_tag ?? ('Estação #' + t.estacao_id) }}</td>
                    <td>
                      {{ t.pulseira_esd_ok ? 'OK' : 'NOK' }} /
                      {{ t.aterramento_bancada_ok ? 'OK' : 'NOK' }} /
                      {{ t.organizacao_5s_ok ? 'OK' : 'NOK' }} /
                      {{ t.instrumentos_calibrados_ok ? 'OK' : 'NOK' }}
                    </td>
                    <td><am-etiqueta [texto]="t.status" [tom]="t.status === 'APROVADO' ? 'ok' : 'critico'" /></td>
                    <td>{{ t.chamado_gerado_id ? 'OS #' + t.chamado_gerado_id : '—' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          } @else {
            <p class="legenda">Nenhum checklist TPM registrado.</p>
          }
        </section>
      }

      @if (aba() === 'planos') {
        @if (podeCriarPlano()) {
          <form class="cartao formulario" [formGroup]="formPlano" (ngSubmit)="criarPlano()" novalidate>
            <h2 class="titulo-secao largura-total">Novo Plano Preventivo Periódico</h2>
            <label class="campo">
              <span>Máquina</span>
              <select formControlName="equipamento_id">
                <option [ngValue]="0" disabled>Selecione…</option>
                @for (e of maquinas(); track e.id) { <option [ngValue]="e.id">{{ e.codigo_tag }} · {{ e.nome }}</option> }
              </select>
            </label>
            <label class="campo"><span>Nome do plano</span><input formControlName="nome" placeholder="Preventiva Quinzenal FCT" /></label>
            <label class="campo"><span>Periodicidade (dias)</span><input type="number" min="1" formControlName="periodicidade_dias" /></label>
            <label class="campo"><span>Limite de ciclos (opcional)</span><input type="number" min="1" formControlName="limite_ciclos" /></label>
            <label class="campo largura-total">
              <span>Passos do checklist (separados por ";")</span>
              <input formControlName="passos_texto" placeholder="Verificar sondas de contato; Limpar sensores óticos; Validar torque dos pinos" />
            </label>
            <div class="largura-total">
              <button type="submit" class="btn primario" [disabled]="enviando()">Cadastrar Plano Preventivo</button>
            </div>
          </form>
        }

        <section class="cartao tabela-rolagem">
          <h2 class="titulo-secao">Planos Ativos</h2>
          @if (planos().length) {
            <table class="tabela">
              <thead>
                <tr>
                  <th scope="col">Máquina</th><th scope="col">Plano</th><th scope="col">Periodicidade</th>
                  <th scope="col">Próxima Execução</th><th scope="col">Situação</th>
                  @if (podeAtender()) { <th scope="col"><span class="so-leitor">Ação</span></th> }
                </tr>
              </thead>
              <tbody>
                @for (p of planos(); track p.id) {
                  <tr>
                    <td class="codigo">{{ p.equipamento_tag }}</td>
                    <td>{{ p.nome }} <span class="legenda">({{ p.itens.length }} passo(s))</span></td>
                    <td>{{ p.periodicidade_dias }} dia(s){{ p.limite_ciclos ? ' · ' + p.ciclos_atuais + '/' + p.limite_ciclos + ' ciclos' : '' }}</td>
                    <td>{{ p.proxima_execucao_em | date: 'dd/MM/yyyy' : fuso }}</td>
                    <td><am-etiqueta [texto]="p.vencido ? 'Vencido' : 'Em dia'" [tom]="p.vencido ? 'critico' : 'ok'" /></td>
                    @if (podeAtender()) {
                      <td>
                        <button type="button" class="btn pequeno" [disabled]="enviando()" (click)="gerarOsPlano(p.id)">
                          Gerar OS
                        </button>
                      </td>
                    }
                  </tr>
                }
              </tbody>
            </table>
          } @else {
            <p class="legenda">Nenhum plano preventivo cadastrado.</p>
          }
        </section>
      }

      @if (aba() === 'os') {
        <div class="contadores">
          <div class="cartao"><span class="rotulo">Preventivas</span><span class="numero">{{ lista().length }}</span></div>
          <div class="cartao"><span class="rotulo">Aguardando</span><span class="numero">{{ contar('ABERTO') }}</span></div>
          <div class="cartao"><span class="rotulo">Concluídas</span><span class="numero">{{ contar('CONCLUIDO') }}</span></div>
        </div>

        @if (podeAtender()) {
          <form class="cartao formulario" [formGroup]="form" (ngSubmit)="programar()" novalidate>
            <h2 class="titulo-secao">Programar preventiva avulsa</h2>
            <label class="campo">
              <span>Máquina</span>
              <select formControlName="equipamento_id">
                <option [ngValue]="0" disabled>Selecione…</option>
                @for (e of disponiveis(); track e.id) { <option [ngValue]="e.id">{{ e.codigo_tag }} · {{ e.nome }}</option> }
              </select>
            </label>
            <label class="campo">
              <span>Prioridade</span>
              <select formControlName="prioridade">
                @for (p of prioridades; track p) { <option [value]="p">{{ rotulos[p] }}</option> }
              </select>
            </label>
            <label class="campo largura-total">
              <span>Plano / atividades</span>
              <input formControlName="descricao_falha" placeholder="Ex.: lubrificação dos trilhos e troca de filtros" />
            </label>
            <div class="largura-total"><button type="submit" class="btn primario" [disabled]="enviando()">Programar</button></div>
          </form>
        }

        <section class="cartao">
          <h2 class="titulo-secao">Preventivas registradas</h2>
          <am-tabela-chamados [chamados]="lista()" [colunas]="['os', 'maquina', 'prioridade', 'status', 'falha', 'abertura', 'tecnico']"
                              vazio="Nenhuma preventiva registrada." />
        </section>
      }
    </div>
  `,
  styles: `
    .abas { display: flex; flex-wrap: wrap; gap: var(--space-1); border-bottom: 1px solid var(--linha); }
    .abas button {
      background: none; border: 0; border-bottom: 3px solid transparent; padding: var(--space-2) var(--space-4);
      font: inherit; font-weight: 600; color: var(--tinta-2); cursor: pointer;
      &.ativa { color: var(--sinal); border-bottom-color: var(--sinal); }
    }
    .contadores { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: var(--space-4); }
    .contadores .cartao { display: grid; gap: var(--space-1); }
    .numero { font-family: var(--font-display); font-size: 32px; line-height: 36px; font-weight: 600; }
    .formulario { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: var(--space-4); }
    .formulario h2, .largura-total { grid-column: 1 / -1; }
    .checks { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: var(--space-2);
      label { display: flex; align-items: center; gap: var(--space-2); font-size: 13px; cursor: pointer; } }
  `,
})
export class Preventivas implements OnInit {
  private readonly mnt = inject(MntService);
  private readonly auth = inject(AuthService);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly fuso = FUSO_FABRICA;
  protected readonly prioridades: Prioridade[] = ['BAIXA', 'MEDIA', 'ALTA', 'CRITICA'];
  protected readonly rotulos = ROTULO_PRIORIDADE;
  protected readonly aba = signal<'tpm' | 'planos' | 'os'>('tpm');

  protected readonly lista = signal<Chamado[]>([]);
  protected readonly planos = signal<PlanoPreventiva[]>([]);
  protected readonly registrosTpm = signal<TpmRegistro[]>([]);
  protected readonly maquinas = signal<Equipamento[]>([]);
  protected readonly estacoes = signal<{ id: number; nome: string }[]>([]);
  protected readonly disponiveis = computed(() =>
    this.maquinas().filter((e) => e.status_operacional === 'OPERACIONAL' && !e.os_ativa),
  );
  protected readonly enviando = signal(false);
  protected readonly erro = signal<string | null>(null);
  protected readonly sucesso = signal<string | null>(null);

  protected readonly podeAtender = computed(() => !!this.mnt.opcoes()?.permissoes.atender);
  protected readonly podeCriarPlano = computed(() => {
    const p = this.mnt.opcoes()?.permissoes;
    return !!p?.atender || !!p?.concluir_qualquer;
  });
  protected readonly podeRegistrarTpm = computed(() => {
    const p = this.auth.usuario()?.perfil;
    return (
      !!p &&
      [
        'Operador de Produção',
        'Líder de Produção',
        'Técnico de Manutenção',
        'Supervisor / Gestor',
        'Administrador',
      ].includes(p)
    );
  });

  protected readonly form = this.fb.group({
    equipamento_id: [0, Validators.min(1)],
    prioridade: this.fb.control<Prioridade>('BAIXA'),
    descricao_falha: [
      'Manutenção preventiva programada conforme plano de manutenção do ativo.',
      [Validators.required, Validators.minLength(5)],
    ],
  });

  protected readonly formPlano = this.fb.group({
    equipamento_id: [0, Validators.min(1)],
    nome: ['', [Validators.required, Validators.minLength(2)]],
    periodicidade_dias: [15, [Validators.required, Validators.min(1)]],
    limite_ciclos: [0],
    passos_texto: ['Inspeção visual geral; Conferir sensores e aterramento'],
  });

  protected readonly formTpm = this.fb.group({
    estacao_id: [0, Validators.min(1)],
    equipamento_id: [0],
    pulseira_esd_ok: [true],
    aterramento_bancada_ok: [true],
    organizacao_5s_ok: [true],
    instrumentos_calibrados_ok: [true],
    observacao: [''],
  });

  ngOnInit(): void {
    void this.carregar();
  }

  protected contar(status: Chamado['status_chamado']): number {
    return this.lista().filter((c) => c.status_chamado === status).length;
  }

  protected async programar(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.erro.set('Escolha a máquina e descreva o plano (mínimo de 5 caracteres).');
      return;
    }
    this.enviando.set(true);
    this.erro.set(null);
    this.sucesso.set(null);
    try {
      const os = await firstValueFrom(this.mnt.programarPreventiva(this.form.getRawValue()));
      this.sucesso.set(`Preventiva OS #${os.id} programada para ${os.equipamento_tag}.`);
      this.form.controls.equipamento_id.reset();
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.enviando.set(false);
    }
  }

  protected async criarPlano(): Promise<void> {
    if (this.formPlano.invalid) {
      this.erro.set('Selecione a máquina, nome do plano e periodicidade.');
      return;
    }
    const v = this.formPlano.getRawValue();
    const passos = v.passos_texto
      .split(';')
      .map((s) => s.trim())
      .filter((s) => s.length >= 2)
      .map((descricao_passo, idx) => ({ ordem: idx + 1, descricao_passo, obrigatorio: true }));
    this.enviando.set(true);
    this.erro.set(null);
    this.sucesso.set(null);
    try {
      const pl = await firstValueFrom(
        this.mnt.criarPlanoPreventiva({
          equipamento_id: v.equipamento_id,
          nome: v.nome,
          periodicidade_dias: v.periodicidade_dias,
          limite_ciclos: v.limite_ciclos > 0 ? v.limite_ciclos : null,
          itens: passos,
        }),
      );
      this.sucesso.set(`Plano "${pl.nome}" cadastrado com ${pl.itens.length} item(ns).`);
      this.formPlano.reset({
        equipamento_id: 0,
        nome: '',
        periodicidade_dias: 15,
        limite_ciclos: 0,
        passos_texto: 'Inspeção visual geral; Conferir sensores e aterramento',
      });
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.enviando.set(false);
    }
  }

  protected async gerarOsPlano(planoId: number): Promise<void> {
    this.enviando.set(true);
    this.erro.set(null);
    this.sucesso.set(null);
    try {
      const os = await firstValueFrom(this.mnt.gerarOsPreventiva(planoId));
      this.sucesso.set(`Preventiva OS #${os.id} gerada a partir do plano para ${os.equipamento_tag}.`);
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.enviando.set(false);
    }
  }

  protected async registrarTpm(): Promise<void> {
    if (this.formTpm.invalid) {
      this.erro.set('Selecione a estação de trabalho.');
      return;
    }
    const v = this.formTpm.getRawValue();
    this.enviando.set(true);
    this.erro.set(null);
    this.sucesso.set(null);
    try {
      const r = await firstValueFrom(
        this.mnt.registrarTpm({
          estacao_id: v.estacao_id,
          equipamento_id: v.equipamento_id || null,
          pulseira_esd_ok: v.pulseira_esd_ok,
          aterramento_bancada_ok: v.aterramento_bancada_ok,
          organizacao_5s_ok: v.organizacao_5s_ok,
          instrumentos_calibrados_ok: v.instrumentos_calibrados_ok,
          observacao: v.observacao.trim() || null,
        }),
      );
      this.sucesso.set(
        r.chamado_gerado_id
          ? `Checklist TPM reprovado: OS #${r.chamado_gerado_id} aberta automaticamente.`
          : 'Checklist TPM aprovado! Posto liberado.',
      );
      await this.carregar();
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    } finally {
      this.enviando.set(false);
    }
  }

  private async carregar(): Promise<void> {
    try {
      await this.mnt.carregarOpcoes();
      const [lista, maquinas, planos, tpm] = await Promise.all([
        firstValueFrom(this.mnt.chamados({ tipo: 'PREVENTIVA' })),
        firstValueFrom(this.mnt.equipamentos()),
        firstValueFrom(this.mnt.planosPreventiva()),
        firstValueFrom(this.mnt.listarTpm()),
      ]);
      this.lista.set(lista);
      this.maquinas.set(maquinas);
      this.planos.set(planos);
      this.registrosTpm.set(tpm);
      try {
        this.estacoes.set(await firstValueFrom(this.mnt.estacoesQld()));
      } catch {
        /* perfil sem acesso a /api/qld/estacoes mantém lista vazia */
      }
    } catch (e) {
      this.erro.set(mensagemDeErro(e));
    }
  }
}
