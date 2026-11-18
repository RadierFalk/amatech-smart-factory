import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, firstValueFrom } from 'rxjs';

import { AuthService } from '../../core/auth/auth.service';

import {
  Auditoria,
  Chamado,
  Equipamento,
  Graficos,
  Indicadores,
  OpcoesMnt,
  Peca,
  PermissoesMnt,
  PlanoPreventiva,
  Prioridade,
  StatusChamado,
  TipoManutencao,
  TpmRegistro,
} from './mnt.modelos';

export interface FiltroChamados {
  status?: StatusChamado[];
  tipo?: TipoManutencao;
  prioridade?: Prioridade;
  setor?: string;
  meus_abertos?: boolean;
  meus_atendimentos?: boolean;
  de?: string;
  ate?: string;
  busca?: string;
}

export interface FiltroPeriodo {
  periodo_dias?: number | null;
  setor?: string | null;
}

/** Chamadas a /api/mnt. As permissões vêm do servidor em /opcoes e ficam em cache na sessão. */
@Injectable({ providedIn: 'root' })
export class MntService {
  private readonly http = inject(HttpClient);
  private readonly base = '/api/mnt';
  private readonly auth = inject(AuthService);
  private readonly _opcoes = signal<OpcoesMnt | null>(null);
  private donoDoCache: number | null = null;
  readonly opcoes = this._opcoes.asReadonly();

  async carregarOpcoes(): Promise<OpcoesMnt> {
    // O cache vale só para quem o carregou: outro login no mesmo navegador busca de novo.
    const usuarioId = this.auth.usuario()?.id ?? null;
    const emCache = this._opcoes();
    if (emCache && this.donoDoCache === usuarioId) return emCache;
    const opcoes = await firstValueFrom(this.http.get<OpcoesMnt>(`${this.base}/opcoes`));
    this._opcoes.set(opcoes);
    this.donoDoCache = usuarioId;
    return opcoes;
  }

  async pode(permissao: keyof PermissoesMnt): Promise<boolean> {
    return (await this.carregarOpcoes()).permissoes[permissao];
  }

  // ---- máquinas e peças
  equipamentos(setor?: string | null, incluirInativos = false): Observable<Equipamento[]> {
    let params = new HttpParams();
    if (setor) params = params.set('setor', setor);
    if (incluirInativos) params = params.set('incluir_inativos', 'true');
    return this.http.get<Equipamento[]>(`${this.base}/equipamentos`, { params });
  }

  criarEquipamento(dados: { codigo_tag: string; nome: string; setor: string; posto_trabalho?: string | null }) {
    return this.http.post<Equipamento>(`${this.base}/equipamentos`, dados);
  }

  alterarEquipamento(id: number, dados: Partial<Pick<Equipamento, 'nome' | 'setor' | 'posto_trabalho' | 'ativo'>>) {
    return this.http.patch<Equipamento>(`${this.base}/equipamentos/${id}`, dados);
  }

  pecas(incluirInativas = false): Observable<Peca[]> {
    const params = incluirInativas ? new HttpParams().set('incluir_inativas', 'true') : undefined;
    return this.http.get<Peca[]>(`${this.base}/pecas`, { params });
  }

  criarPeca(dados: {
    codigo_peca: string;
    nome: string;
    unidade_medida: string;
    estoque_atual?: number;
    estoque_minimo?: number;
  }) {
    return this.http.post<Peca>(`${this.base}/pecas`, dados);
  }

  alterarPeca(
    id: number,
    dados: Partial<Pick<Peca, 'nome' | 'unidade_medida' | 'ativo' | 'estoque_atual' | 'estoque_minimo'>>,
  ) {
    return this.http.patch<Peca>(`${this.base}/pecas/${id}`, dados);
  }

  reporPeca(id: number, quantidade: number) {
    return this.http.post<Peca>(`${this.base}/pecas/${id}/repor`, { quantidade });
  }

  // ---- chamados
  abrirChamado(dados: { equipamento_id: number; prioridade: Prioridade; descricao_falha: string }) {
    return this.http.post<Chamado>(`${this.base}/chamados`, dados);
  }

  programarPreventiva(dados: { equipamento_id: number; prioridade: Prioridade; descricao_falha: string }) {
    return this.http.post<Chamado>(`${this.base}/preventivas`, dados);
  }

  fila(setor?: string | null): Observable<Chamado[]> {
    const params = setor ? new HttpParams().set('setor', setor) : undefined;
    return this.http.get<Chamado[]>(`${this.base}/chamados/fila`, { params });
  }

  chamados(filtro: FiltroChamados = {}): Observable<Chamado[]> {
    let params = new HttpParams();
    for (const [chave, valor] of Object.entries(filtro)) {
      if (valor === undefined || valor === null || valor === '' || valor === false) continue;
      if (Array.isArray(valor)) valor.forEach((v) => (params = params.append(chave, v)));
      else params = params.set(chave, String(valor));
    }
    return this.http.get<Chamado[]>(`${this.base}/chamados`, { params });
  }

  chamado(id: number): Observable<Chamado> {
    return this.http.get<Chamado>(`${this.base}/chamados/${id}`);
  }

  assumir(id: number) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/assumir`, {});
  }

  salvarLaudo(id: number, dados: { diagnostico_tecnico: string; causa_raiz: string; tipo_manutencao: TipoManutencao }) {
    return this.http.put<Chamado>(`${this.base}/chamados/${id}/laudo`, dados);
  }

  adicionarPeca(id: number, pecaId: number, quantidade: number) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/pecas`, { peca_id: pecaId, quantidade });
  }

  removerPeca(id: number, itemId: number) {
    return this.http.delete<Chamado>(`${this.base}/chamados/${id}/pecas/${itemId}`);
  }

  concluir(id: number, dados: { diagnostico_tecnico: string; causa_raiz: string; tipo_manutencao: TipoManutencao }) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/concluir`, dados);
  }

  cancelar(id: number, motivo: string) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/cancelar`, { motivo });
  }

  // ---- Fase 4: Try-out, Espera de peça MRO, Planos de Preventiva com Checklist e TPM 1º Escalão
  aguardarPeca(id: number, observacao?: string | null) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/aguardar-peca`, { observacao: observacao || null });
  }

  retomarAtendimento(id: number) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/retomar`, {});
  }

  concluirTecnico(id: number, dados: { diagnostico_tecnico: string; causa_raiz: string; tipo_manutencao: TipoManutencao }) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/concluir-tecnico`, dados);
  }

  validarLiberacao(
    id: number,
    dados: { perfil_validacao: 'OPERACAO' | 'QUALIDADE'; aprovado: boolean; observacao?: string | null },
  ) {
    return this.http.post<Chamado>(`${this.base}/chamados/${id}/validar-liberacao`, dados);
  }

  marcarChecklist(id: number, itemId: number, concluido: boolean, observacao?: string | null) {
    return this.http.put<Chamado>(`${this.base}/chamados/${id}/checklist/${itemId}`, {
      concluido,
      observacao: observacao || null,
    });
  }

  planosPreventiva(equipamentoId?: number | null): Observable<PlanoPreventiva[]> {
    const params = equipamentoId ? new HttpParams().set('equipamento_id', equipamentoId) : undefined;
    return this.http.get<PlanoPreventiva[]>(`${this.base}/planos-preventiva`, { params });
  }

  criarPlanoPreventiva(dados: {
    equipamento_id: number;
    nome: string;
    periodicidade_dias: number;
    limite_ciclos?: number | null;
    itens: { ordem: number; descricao_passo: string; obrigatorio: boolean }[];
  }) {
    return this.http.post<PlanoPreventiva>(`${this.base}/planos-preventiva`, dados);
  }

  gerarOsPreventiva(planoId: number) {
    return this.http.post<Chamado>(`${this.base}/planos-preventiva/${planoId}/gerar-os`, {});
  }

  listarTpm(equipamentoId?: number | null): Observable<TpmRegistro[]> {
    const params = equipamentoId ? new HttpParams().set('equipamento_id', equipamentoId) : undefined;
    return this.http.get<TpmRegistro[]>(`${this.base}/tpm`, { params });
  }

  registrarTpm(dados: {
    estacao_id: number;
    equipamento_id?: number | null;
    pulseira_esd_ok: boolean;
    aterramento_bancada_ok: boolean;
    organizacao_5s_ok: boolean;
    instrumentos_calibrados_ok: boolean;
    observacao?: string | null;
  }) {
    return this.http.post<TpmRegistro>(`${this.base}/tpm`, dados);
  }

  estacoesQld(): Observable<{ id: number; nome: string }[]> {
    return this.http.get<{ id: number; nome: string }[]>(`${this.base}/estacoes`);
  }

  // ---- gestão
  indicadores(filtro: FiltroPeriodo): Observable<Indicadores> {
    return this.http.get<Indicadores>(`${this.base}/indicadores`, { params: this.paramsPeriodo(filtro) });
  }

  graficos(filtro: FiltroPeriodo): Observable<Graficos> {
    return this.http.get<Graficos>(`${this.base}/graficos`, { params: this.paramsPeriodo(filtro) });
  }

  auditoria(equipamentoId?: number | null, limite = 200): Observable<Auditoria[]> {
    let params = new HttpParams().set('limite', limite);
    if (equipamentoId) params = params.set('equipamento_id', equipamentoId);
    return this.http.get<Auditoria[]>(`${this.base}/auditoria`, { params });
  }

  private paramsPeriodo(filtro: FiltroPeriodo): HttpParams {
    let params = new HttpParams();
    if (filtro.periodo_dias) params = params.set('periodo_dias', filtro.periodo_dias);
    if (filtro.setor) params = params.set('setor', filtro.setor);
    return params;
  }
}
