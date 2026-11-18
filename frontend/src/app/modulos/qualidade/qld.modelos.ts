/** Contratos de /api/qld (espelham backend/app/modulos/qualidade/esquemas.py) e rótulos de tela. */
import { Tom } from '../../shared/etiqueta';
import { StatusChamado, StatusEquipamento } from '../manutencao/mnt.modelos';

export type Classificacao = 'CRITICO' | 'MAIOR' | 'MENOR';
export type SituacaoProduto = 'APROVADO' | 'REPROVADO' | 'EM_REPROCESSO';
export type StatusOcorrencia = 'ABERTA' | 'EM_ANALISE' | 'RESOLVIDA';

export interface PermissoesQld {
  registrar: boolean;
  editar: boolean;
  ocultar: boolean;
  abrir_chamado: boolean;
  cadastros: boolean;
}

export interface OpcoesQld {
  classificacoes: Record<Classificacao, string>;
  situacoes: Record<SituacaoProduto, string>;
  status: Record<StatusOcorrencia, string>;
  permissoes: PermissoesQld;
}

/** Notebook que já teve ocorrência (espelho da produção) ou do histórico do sistema antigo (sem produção). */
export interface Produto {
  id: number;
  numero_serie: string;
  modelo: string;
  ativo: boolean;
  producao_id: number | null;
}

/** Produção da Rastreabilidade que pode receber ocorrência (`id` = producao_id). */
export interface Notebook {
  id: number;
  numero_serie: string;
  modelo: string;
  etapa: string;
}

/** Estação ou tipo de defeito. */
export interface ItemCadastro {
  id: number;
  nome: string;
  descricao: string | null;
  ativo: boolean;
}

export interface Maquina {
  id: number;
  codigo_tag: string;
  nome: string;
  setor: string;
  status_operacional: StatusEquipamento;
}

export interface Ocorrencia {
  id: number;
  ocorrida_em: string;
  classificacao: Classificacao;
  situacao_produto: SituacaoProduto;
  status: StatusOcorrencia;
  disposicao?: DisposicaoOcorrencia;
  observacao: string;
  acao_realizada: string;
  produto_id: number;
  producao_id: number | null;
  numero_serie: string;
  modelo: string;
  estacao_id: number;
  estacao_nome: string;
  tipo_defeito_id: number;
  tipo_defeito_nome: string;
  equipamento_id: number;
  equipamento_tag: string;
  equipamento_nome: string;
  responsavel_id: number;
  responsavel_nome: string;
  chamado_id: number | null;
  chamado_status: StatusChamado | null;
}

/**
 * Corpo do registro/edição. `ocorrida_em` sem fuso = hora da fábrica (Manaus).
 * O notebook vai em `producao_id` (Rastreabilidade); `produto_id` só para os do histórico, sem produção.
 */
export interface OcorrenciaEntrada {
  ocorrida_em: string;
  classificacao: Classificacao;
  situacao_produto: SituacaoProduto;
  status: StatusOcorrencia;
  disposicao?: DisposicaoOcorrencia;
  observacao: string;
  acao_realizada: string;
  producao_id: number | null;
  produto_id: number | null;
  estacao_id: number;
  tipo_defeito_id: number;
  equipamento_id: number;
}

export interface AvisoIntegracao {
  tipo: 'sucesso' | 'aviso';
  mensagem: string;
}

export interface RegistroSaida {
  ocorrencia: Ocorrencia;
  avisos: AvisoIntegracao[];
}

export interface Contagem {
  rotulo: string;
  ocorrencias: number;
}

export interface IndicadoresQld {
  total_ocorrencias: number;
  ocorrencias_abertas: number;
  ocorrencias_em_analise: number;
  produtos_reprovados: number;
  criticas: number;
  estacao_critica: string | null;
  por_tipo_defeito: Contagem[];
  por_estacao: Contagem[];
  por_maquina: Contagem[];
  por_classificacao: Contagem[];
  por_dia: { data: string; ocorrencias: number }[];
}

export const ROTULO_CLASSIFICACAO: Record<Classificacao, string> = { CRITICO: 'Crítico', MAIOR: 'Maior', MENOR: 'Menor' };
export const TOM_CLASSIFICACAO: Record<Classificacao, Tom> = { CRITICO: 'critico', MAIOR: 'atencao', MENOR: 'neutro' };

export const ROTULO_SITUACAO: Record<SituacaoProduto, string> = {
  APROVADO: 'Aprovado',
  REPROVADO: 'Reprovado',
  EM_REPROCESSO: 'Em reprocesso',
};
export const TOM_SITUACAO: Record<SituacaoProduto, Tom> = { APROVADO: 'ok', REPROVADO: 'critico', EM_REPROCESSO: 'atencao' };

export const ROTULO_STATUS: Record<StatusOcorrencia, string> = { ABERTA: 'Aberta', EM_ANALISE: 'Em análise', RESOLVIDA: 'Resolvida' };
export const TOM_STATUS: Record<StatusOcorrencia, Tom> = { ABERTA: 'critico', EM_ANALISE: 'atencao', RESOLVIDA: 'ok' };

export const CLASSIFICACOES: Classificacao[] = ['CRITICO', 'MAIOR', 'MENOR'];
export const SITUACOES: SituacaoProduto[] = ['REPROVADO', 'EM_REPROCESSO', 'APROVADO'];
export const STATUS: StatusOcorrencia[] = ['ABERTA', 'EM_ANALISE', 'RESOLVIDA'];

// ---- Fase 3: Bancada de Reparo (910/920), US-REP-05, Reteste (930), MRB (940/990) e Planos 8D/5W2H

export type DisposicaoOcorrencia =
  | 'AGUARDANDO_TRIAGEM'
  | 'EM_REPARO'
  | 'AGUARDANDO_COMPONENTE'
  | 'RETRABALHADO_RETESTE'
  | 'AGUARDANDO_MRB'
  | 'SCRAP_APROVADO'
  | 'LIBERADO_CONCESSAO'
  | 'APROVADO_RETESTE';

export type CausaDefeitoReparo =
  | 'PROCESSO_MONTAGEM'
  | 'COMPONENTE_DEFEITUOSO'
  | 'FALHA_MAQUINA'
  | 'DANO_IRRECUPERAVEL';

export type ParecerReparo = 'ENVIAR_RETESTE' | 'SOLICITAR_SCRAP';
export type ResultadoReteste = 'APROVADO' | 'REPROVADO';
export type DecisaoMRBTipo = 'APROVAR_SCRAP' | 'RETORNAR_REPARO' | 'APROVAR_CONCESSAO';
export type CausaRaiz6M = 'METODO' | 'MAQUINA' | 'MATERIAL' | 'MAO_DE_OBRA' | 'MEDIDA' | 'MEIO_AMBIENTE';
export type StatusPlanoAcao = 'ABERTO' | 'EM_ANDAMENTO' | 'AGUARDANDO_VERIFICACAO' | 'CONCLUIDO_EFICAZ' | 'INEFICAZ_REABERTO';
export type StatusAcao5W2H = 'PENDENTE' | 'EM_EXECUCAO' | 'CONCLUIDA';

export interface LaudoReparo {
  id: number;
  ocorrencia_id: number;
  producao_id: number;
  numero_serie: string;
  modelo: string;
  etapa_atual: string;
  qtd_retrabalhos: number;
  disposicao: DisposicaoOcorrencia;
  tecnico_reparo_id: number;
  tecnico_reparo_nome: string;
  diagnostico_defeito: string;
  causa_defeito: CausaDefeitoReparo | null;
  acao_reparo: string;
  componente_substituido_id: number | null;
  componente_sku: string | null;
  componente_nome: string | null;
  quantidade_componente: number;
  solicitacao_id: number | null;
  solicitacao_status: string | null;
  lote_insumo: string | null;
  parecer_reparo: ParecerReparo | null;
  iniciado_em: string;
  concluido_em: string | null;
  retestado_por_id: number | null;
  retestado_por_nome: string | null;
  resultado_reteste: ResultadoReteste | null;
  observacao_reteste: string | null;
  retestado_em: string | null;
}

export interface PainelReparo {
  fila: Ocorrencia[];
  laudos: LaudoReparo[];
}

export interface SolicitacaoReparoSaida {
  laudo: LaudoReparo;
  solicitacao_id: number;
  solicitacao_status: string;
}

export interface ComponenteAproveitado {
  componente_id: number;
  quantidade: number;
}

export interface DecisaoMRB {
  id: number;
  ocorrencia_id: number;
  producao_id: number;
  numero_serie: string;
  engenheiro_id: number;
  engenheiro_nome: string;
  decisao: DecisaoMRBTipo;
  justificativa_tecnica: string;
  componentes_aproveitados: ComponenteAproveitado[];
  decidido_em: string;
}

export interface PainelMRB {
  pendentes: Ocorrencia[];
  decisoes: DecisaoMRB[];
}

export interface Acao5W2H {
  id: number;
  plano_id: number;
  o_que: string;
  por_que: string;
  onde: string;
  quando: string | null;
  quem_id: number;
  quem_nome: string;
  como: string;
  quanto_custa: number;
  status: StatusAcao5W2H;
  concluida_em: string | null;
}

export interface PlanoAcao8D {
  id: number;
  ocorrencia_id: number;
  numero_serie: string;
  defeito_nome: string;
  engenheiro_id: number;
  engenheiro_nome: string;
  acao_contencao_d3: string;
  causa_raiz_6m: CausaRaiz6M;
  cinco_porques: string;
  status: StatusPlanoAcao;
  eficacia_verificada_por_id: number | null;
  eficacia_verificada_por_nome: string | null;
  parecer_eficacia: string | null;
  verificado_em: string | null;
  criado_em: string;
  acoes: Acao5W2H[];
}

export interface ComponenteResumoRas {
  id: number;
  sku: string;
  nome: string;
  estoque: number;
  ativo: boolean;
}

export interface OpcoesRasResumo {
  etapas: { id: number; nome: string; ordem: number }[];
  responsaveis: { id: number; nome: string; matricula: string }[];
}

export const ROTULO_DISPOSICAO: Record<DisposicaoOcorrencia, string> = {
  AGUARDANDO_TRIAGEM: 'Aguardando Triagem (910)',
  EM_REPARO: 'Em Reparo (920)',
  AGUARDANDO_COMPONENTE: 'Aguardando Componente',
  RETRABALHADO_RETESTE: 'Aguardando Reteste (930)',
  AGUARDANDO_MRB: 'Quarentena MRB (940)',
  SCRAP_APROVADO: 'Sucateado / Scrap (990)',
  LIBERADO_CONCESSAO: 'Concessão MRB',
  APROVADO_RETESTE: 'Liberado Reteste',
};

export const TOM_DISPOSICAO: Record<DisposicaoOcorrencia, Tom> = {
  AGUARDANDO_TRIAGEM: 'atencao',
  EM_REPARO: 'info',
  AGUARDANDO_COMPONENTE: 'critico',
  RETRABALHADO_RETESTE: 'atencao',
  AGUARDANDO_MRB: 'critico',
  SCRAP_APROVADO: 'critico',
  LIBERADO_CONCESSAO: 'ok',
  APROVADO_RETESTE: 'ok',
};

export const ROTULO_CAUSA_REPARO: Record<CausaDefeitoReparo, string> = {
  PROCESSO_MONTAGEM: 'Processo de montagem',
  COMPONENTE_DEFEITUOSO: 'Componente defeituoso',
  FALHA_MAQUINA: 'Falha de máquina',
  DANO_IRRECUPERAVEL: 'Dano irrecuperável',
};

export const ROTULO_6M: Record<CausaRaiz6M, string> = {
  METODO: 'Método',
  MAQUINA: 'Máquina',
  MATERIAL: 'Material',
  MAO_DE_OBRA: 'Mão de obra',
  MEDIDA: 'Medida',
  MEIO_AMBIENTE: 'Meio ambiente',
};

export const ROTULO_STATUS_PLANO: Record<StatusPlanoAcao, string> = {
  ABERTO: 'Aberto',
  EM_ANDAMENTO: 'Em andamento',
  AGUARDANDO_VERIFICACAO: 'Aguardando verificação',
  CONCLUIDO_EFICAZ: 'Concluído (Eficaz)',
  INEFICAZ_REABERTO: 'Ineficaz / Reaberto',
};
