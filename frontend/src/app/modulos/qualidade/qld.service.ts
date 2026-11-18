import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, firstValueFrom } from 'rxjs';

import { AuthService } from '../../core/auth/auth.service';
import {
  Acao5W2H,
  CausaDefeitoReparo,
  CausaRaiz6M,
  Classificacao,
  ComponenteAproveitado,
  ComponenteResumoRas,
  DecisaoMRB,
  DecisaoMRBTipo,
  DisposicaoOcorrencia,
  IndicadoresQld,
  ItemCadastro,
  LaudoReparo,
  Maquina,
  Notebook,
  Ocorrencia,
  OcorrenciaEntrada,
  OpcoesQld,
  OpcoesRasResumo,
  PainelMRB,
  PainelReparo,
  ParecerReparo,
  PermissoesQld,
  PlanoAcao8D,
  Produto,
  RegistroSaida,
  ResultadoReteste,
  SituacaoProduto,
  SolicitacaoReparoSaida,
  StatusAcao5W2H,
  StatusOcorrencia,
} from './qld.modelos';

export interface FiltroOcorrencias {
  busca?: string;
  classificacao?: Classificacao;
  situacao?: SituacaoProduto;
  status?: StatusOcorrencia;
  estacao_id?: number;
  tipo_defeito_id?: number;
  equipamento_id?: number;
  de?: string;
  ate?: string;
}

/** Estações e tipos de defeito usam as mesmas rotas e o mesmo formato. */
export type TipoItem = 'estacoes' | 'tipos-defeito';

/** Chamadas a /api/qld. As permissões vêm do servidor em /opcoes e ficam em cache na sessão. */
@Injectable({ providedIn: 'root' })
export class QldService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly base = '/api/qld';
  private readonly _opcoes = signal<OpcoesQld | null>(null);
  private donoDoCache: number | null = null;
  readonly opcoes = this._opcoes.asReadonly();

  async carregarOpcoes(): Promise<OpcoesQld> {
    // O cache vale só para quem o carregou: outro login no mesmo navegador busca de novo.
    const usuarioId = this.auth.usuario()?.id ?? null;
    const emCache = this._opcoes();
    if (emCache && this.donoDoCache === usuarioId) return emCache;
    const opcoes = await firstValueFrom(this.http.get<OpcoesQld>(`${this.base}/opcoes`));
    this._opcoes.set(opcoes);
    this.donoDoCache = usuarioId;
    return opcoes;
  }

  async pode(permissao: keyof PermissoesQld): Promise<boolean> {
    return (await this.carregarOpcoes()).permissoes[permissao];
  }

  // ---- cadastros
  maquinas(): Observable<Maquina[]> {
    return this.http.get<Maquina[]>(`${this.base}/maquinas`);
  }

  /** Produções da Rastreabilidade ainda não expedidas (as mexidas por último primeiro). */
  notebooks(busca = ''): Observable<Notebook[]> {
    const params = busca.trim() ? new HttpParams().set('busca', busca.trim()) : undefined;
    return this.http.get<Notebook[]>(`${this.base}/notebooks`, { params });
  }

  /** Notebooks que já tiveram ocorrência e os do histórico. Só consulta: eles vêm da Rastreabilidade. */
  produtos(incluirInativos = false): Observable<Produto[]> {
    return this.http.get<Produto[]>(`${this.base}/produtos`, { params: this.inativos(incluirInativos) });
  }

  itens(tipo: TipoItem, incluirInativos = false): Observable<ItemCadastro[]> {
    return this.http.get<ItemCadastro[]>(`${this.base}/${tipo}`, { params: this.inativos(incluirInativos) });
  }

  criarItem(tipo: TipoItem, dados: { nome: string; descricao: string | null }) {
    return this.http.post<ItemCadastro>(`${this.base}/${tipo}`, dados);
  }

  alterarItem(tipo: TipoItem, id: number, dados: Partial<Pick<ItemCadastro, 'nome' | 'descricao' | 'ativo'>>) {
    return this.http.patch<ItemCadastro>(`${this.base}/${tipo}/${id}`, dados);
  }

  // ---- ocorrências
  ocorrencias(filtro: FiltroOcorrencias = {}): Observable<Ocorrencia[]> {
    let params = new HttpParams();
    for (const [chave, valor] of Object.entries(filtro)) {
      if (valor === undefined || valor === null || valor === '') continue;
      params = params.set(chave, String(valor));
    }
    return this.http.get<Ocorrencia[]>(`${this.base}/ocorrencias`, { params });
  }

  ocorrencia(id: number): Observable<Ocorrencia> {
    return this.http.get<Ocorrencia>(`${this.base}/ocorrencias/${id}`);
  }

  registrar(dados: OcorrenciaEntrada & { abrir_chamado: boolean }) {
    return this.http.post<RegistroSaida>(`${this.base}/ocorrencias`, dados);
  }

  editar(id: number, dados: OcorrenciaEntrada) {
    return this.http.put<Ocorrencia>(`${this.base}/ocorrencias/${id}`, dados);
  }

  ocultar(id: number) {
    return this.http.post<void>(`${this.base}/ocorrencias/${id}/ocultar`, {});
  }

  abrirChamado(id: number) {
    return this.http.post<RegistroSaida>(`${this.base}/ocorrencias/${id}/chamado`, {});
  }

  // ---- painel
  indicadores(de?: string | null, ate?: string | null): Observable<IndicadoresQld> {
    let params = new HttpParams();
    if (de) params = params.set('de', de);
    if (ate) params = params.set('ate', ate);
    return this.http.get<IndicadoresQld>(`${this.base}/indicadores`, { params });
  }

  // ---- Fase 3: Bancada de Reparo (910/920), US-REP-05, Reteste (930), MRB (940/990) e 8D/5W2H
  reparos(disposicao?: DisposicaoOcorrencia | null): Observable<PainelReparo> {
    const params = disposicao ? new HttpParams().set('disposicao', disposicao) : undefined;
    return this.http.get<PainelReparo>(`${this.base}/reparos`, { params });
  }

  assumirReparo(ocorrenciaId: number) {
    return this.http.post<LaudoReparo>(`${this.base}/reparos/${ocorrenciaId}/assumir`, {});
  }

  solicitarComponenteReparo(
    laudoId: number,
    dados: { componente_id: number; quantidade: number; justificativa: string },
  ) {
    return this.http.post<SolicitacaoReparoSaida>(`${this.base}/reparos/${laudoId}/solicitar-componente`, dados);
  }

  concluirReparo(
    laudoId: number,
    dados: {
      diagnostico_defeito: string;
      causa_defeito: CausaDefeitoReparo;
      acao_reparo: string;
      parecer_reparo: ParecerReparo;
      componente_substituido_id?: number | null;
      quantidade_componente?: number;
      lote_insumo?: string | null;
    },
  ) {
    return this.http.post<LaudoReparo>(`${this.base}/reparos/${laudoId}/concluir`, dados);
  }

  registrarReteste(
    laudoId: number,
    dados: { resultado: ResultadoReteste; observacao: string; estacao_retorno_id?: number | null },
  ) {
    return this.http.post<LaudoReparo>(`${this.base}/reparos/${laudoId}/reteste`, dados);
  }

  mrb(): Observable<PainelMRB> {
    return this.http.get<PainelMRB>(`${this.base}/mrb`);
  }

  decidirMrb(
    ocorrenciaId: number,
    dados: {
      decisao: DecisaoMRBTipo;
      justificativa_tecnica: string;
      componentes_aproveitados: ComponenteAproveitado[];
    },
  ) {
    return this.http.post<DecisaoMRB>(`${this.base}/mrb/${ocorrenciaId}/decidir`, dados);
  }

  planosAcao(): Observable<PlanoAcao8D[]> {
    return this.http.get<PlanoAcao8D[]>(`${this.base}/planos-acao`);
  }

  criarPlanoAcao(dados: {
    ocorrencia_id: number;
    acao_contencao_d3: string;
    causa_raiz_6m: CausaRaiz6M;
    cinco_porques: string;
  }) {
    return this.http.post<PlanoAcao8D>(`${this.base}/planos-acao`, dados);
  }

  adicionarAcao5w2h(
    planoId: number,
    dados: {
      o_que: string;
      por_que: string;
      onde: string;
      quando?: string | null;
      quem_id: number;
      como: string;
      quanto_custa: number;
    },
  ) {
    return this.http.post<PlanoAcao8D>(`${this.base}/planos-acao/${planoId}/acoes`, dados);
  }

  atualizarAcao5w2h(planoId: number, acaoId: number, status: StatusAcao5W2H) {
    return this.http.patch<PlanoAcao8D>(`${this.base}/planos-acao/${planoId}/acoes/${acaoId}`, { status });
  }

  verificarEficacia(planoId: number, dados: { eficaz: boolean; parecer_eficacia: string }) {
    return this.http.post<PlanoAcao8D>(`${this.base}/planos-acao/${planoId}/verificar-eficacia`, dados);
  }

  componentesRas(): Observable<ComponenteResumoRas[]> {
    return this.http.get<ComponenteResumoRas[]>('/api/ras/componentes');
  }

  opcoesRas(): Observable<OpcoesRasResumo> {
    return this.http.get<OpcoesRasResumo>('/api/ras/opcoes');
  }

  private inativos(incluir: boolean): HttpParams | undefined {
    return incluir ? new HttpParams().set('incluir_inativos', 'true') : undefined;
  }
}
