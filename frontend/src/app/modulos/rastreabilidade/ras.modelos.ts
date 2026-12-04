/** Contratos de /api/ras (espelham backend/app/modulos/rastreabilidade/esquemas.py) e rótulos de tela. */
import { Tom } from '../../shared/etiqueta';

export const FUSO_FABRICA = '-0400';

export type StatusSolicitacao = 'PENDENTE' | 'PARCIAL' | 'ATENDIDA' | 'CANCELADA';

export type StatusOP =
  | 'PLANEJADA'
  | 'AGUARDANDO_KITTING'
  | 'AGUARDANDO_ABASTECIMENTO'
  | 'LIBERADA_SETUP'
  | 'EM_PRODUCAO'
  | 'CONCLUIDA'
  | 'CANCELADA';

export const ROTULO_OP: Record<StatusOP, string> = {
  PLANEJADA: 'Planejada',
  AGUARDANDO_KITTING: 'Aguardando Kitting (ALM)',
  AGUARDANDO_ABASTECIMENTO: 'Aguardando Abastecimento (ALI)',
  LIBERADA_SETUP: 'Liberada para Setup / FAI',
  EM_PRODUCAO: 'Em Produção',
  CONCLUIDA: 'Concluída',
  CANCELADA: 'Cancelada',
};

export const TOM_OP: Record<StatusOP, Tom> = {
  PLANEJADA: 'neutro',
  AGUARDANDO_KITTING: 'atencao',
  AGUARDANDO_ABASTECIMENTO: 'info',
  LIBERADA_SETUP: 'atencao',
  EM_PRODUCAO: 'ok',
  CONCLUIDA: 'ok',
  CANCELADA: 'critico',
};

export type OrigemFiscal = 'PPB_ZFM' | 'NACIONAL' | 'IMPORTADO';

export type MotivoSolicitacao =
  | 'KITTING_OP'
  | 'REPOSICAO_PERDA_LINHA'
  | 'REPOSICAO_REPARO'
  | 'UNITARIA'
  | 'REPOSICAO_ESTOQUE';

/** Motivo da solicitação, em palavras. Reposição de estoque soma ao receber; os demais entregam à linha. */
export const ROTULO_MOTIVO: Record<MotivoSolicitacao, string> = {
  KITTING_OP: 'Kitting da OP',
  REPOSICAO_PERDA_LINHA: 'Perda na linha',
  REPOSICAO_REPARO: 'Reparo',
  UNITARIA: 'Avulsa',
  REPOSICAO_ESTOQUE: 'Reposição de estoque',
};

export interface ItemCTB {
  componente_id: number;
  sku: string;
  nome: string;
  quantidade_unitaria: number;
  quantidade_necessaria: number;
  estoque_atual: number;
  disponivel: boolean;
  deficit: number;
  subconjunto_ppb: boolean;
  origem_fiscal: string;
}

export interface CTBResposta {
  aprovado: boolean;
  modelo_id: number;
  modelo_codigo: string;
  modelo_nome: string;
  quantidade: number;
  percentual_ppb: number;
  itens: ItemCTB[];
  gargalos: string[];
}

export interface UnidadeSerialSaida {
  id: number;
  numero_serie: string;
}

export interface OrdemProducao {
  id: number;
  codigo_op: string;
  modelo_id: number;
  modelo_nome: string | null;
  modelo_codigo: string | null;
  quantidade_meta: number;
  status_op: StatusOP;
  ctb_aprovado: boolean;
  data_planejada: string | null;
  data_abastecimento: string | null;
  confirmado_alimentador_por_id: number | null;
  data_fai: string | null;
  fai_aprovado_por_id: number | null;
  turno_id: number | null;
  criado_por_id: number | null;
  unidades: UnidadeSerialSaida[];
  criada_em: string;
  atualizada_em: string;
}

export interface OrdemProducaoCriar {
  modelo_id: number;
  quantidade_meta: number;
  data_planejada?: string | null;
  turno_id?: number | null;
  codigo_op?: string | null;
}

export interface KittingEntrada {
  lote_insumo: string;
}

export interface BaixarSolicitacaoEntrada {
  quantidade: number;
  lote_insumo: string;
  origem_fiscal?: string | null;
}

export interface RecusarSolicitacaoEntrada {
  motivo_recusa: string;
}

export interface PermissoesRas {
  producao: boolean;
  excluir_producao: boolean;
  solicitar: boolean;
  baixar: boolean;
  componentes: boolean;
  modelos_etapas: boolean;
}

export interface Etapa {
  id: number;
  nome: string;
  ordem: number;
}

export interface Responsavel {
  id: number;
  nome: string;
  matricula: string;
}

export interface OpcoesRas {
  etapas: Etapa[];
  /** Turnos da fábrica (do Dashboard): a OP com data e turno vira a meta desse dia e turno. */
  turnos: { id: number; nome: string; hora_inicio: string; hora_fim: string }[];
  responsaveis: Responsavel[];
  status_solicitacao: StatusSolicitacao[];
  limite_estoque_critico: number;
  permissoes: PermissoesRas;
}

export interface Componente {
  id: number;
  sku: string;
  nome: string;
  estoque: number;
  ativo: boolean;
  estoque_critico: boolean;
  pendente: number;
}

export interface ItemLista {
  componente_id: number;
  sku: string;
  nome: string;
  estoque: number;
  quantidade: number;
}

export interface Modelo {
  id: number;
  codigo: string;
  nome: string;
  meta: number | null;
  ativo: boolean;
  producoes: number;
  componentes: ItemLista[];
}

export interface Producao {
  id: number;
  numero_serie: string;
  id_unica: string;
  modelo_id: number;
  modelo_nome: string;
  modelo_codigo: string;
  etapa_id: number;
  etapa_nome: string;
  etapa_ordem: number;
  responsavel_id: number;
  responsavel_nome: string;
  criado_por_nome: string;
  iniciada_em: string;
  atualizada_em: string;
  ordem_producao_id?: number | null;
  qtd_retrabalhos?: number;
  aprovado_primeira_vez?: boolean;
  golden_sample?: boolean;
}

export interface Passagem {
  id: number;
  etapa_nome: string;
  usuario_nome: string;
  responsavel_nome: string | null;
  registrada_em: string;
  origem: string;
}

export interface NaoConformidade {
  id: number;
  descricao_falha: string;
  motivo_reprovacao: string;
  usuario_nome: string;
  registrada_em: string;
  origem_sistema: string | null;
  id_externo: string | null;
}

export interface Solicitacao {
  id: number;
  pedido_id?: number | null;
  producao_id: number | null;
  numero_serie: string | null;
  ordem_producao_id?: number | null;
  componente_id: number;
  componente_nome: string;
  sku: string;
  estoque: number;
  quantidade: number;
  quantidade_baixada: number;
  status: StatusSolicitacao;
  motivo_solicitacao?: string;
  motivo_recusa?: string | null;
  lote_insumo?: string | null;
  origem_fiscal?: string | null;
  solicitante_nome: string;
  criada_em: string;
}

export interface Baixa {
  id: number;
  solicitacao_id: number;
  /** ENTRADA: recebimento de reposição (soma ao estoque); SAIDA: entrega à linha (tira do estoque). */
  tipo: 'ENTRADA' | 'SAIDA';
  motivo_solicitacao: MotivoSolicitacao;
  numero_serie: string | null;
  componente_nome: string;
  sku: string;
  quantidade: number;
  lote_insumo?: string | null;
  origem_fiscal?: string | null;
  usuario_nome: string;
  registrada_em: string;
}

/** Pedido de reposição de estoque: os itens gerados por um clique em "Solicitar a lista do modelo". */
export interface PedidoReposicao {
  id: number;
  producao_id: number | null;
  numero_serie: string | null;
  status: StatusSolicitacao;
  solicitante_nome: string;
  criado_em: string;
  itens: Solicitacao[];
}

export interface SolicitarListaResposta {
  pedido_id: number | null;
  itens: number;
  com_estoque: number;
}

/** O que o notebook consumiu do estoque ao terminar a produção (Expedição ou Scrap). */
export interface Consumo {
  id: number;
  producao_id: number;
  numero_serie: string;
  componente_id: number;
  sku: string;
  componente_nome: string;
  quantidade: number;
  lote_insumo: string | null;
  origem_fiscal: string | null;
  usuario_nome: string;
  registrado_em: string;
}

export interface ProducaoDetalhe extends Producao {
  passagens: Passagem[];
  nao_conformidades: NaoConformidade[];
  solicitacoes: Solicitacao[];
  consumos: Consumo[];
  materiais_pendentes: number;
  mesmo_modelo: Producao[];
  proxima_etapa_id: number | null;
}

export interface PainelRas {
  kpis: {
    iniciadas_hoje: number;
    em_producao: number;
    aprovados: number;
    reprovados: number;
    solicitacoes_pendentes: number;
    estoque_critico: number;
  };
  por_etapa: { etapa: string; ordem: number; quantidade: number }[];
  ultimos_dias: { data: string; quantidade: number }[];
  estoque_critico: { id: number; sku: string; nome: string; estoque: number }[];
  limite_estoque_critico: number;
}

export interface ColunaRelatorio {
  chave: string;
  titulo: string;
  formato: 'texto' | 'numero' | 'data';
}

export interface Relatorio {
  tipo: string;
  titulo: string;
  colunas: ColunaRelatorio[];
  linhas: Record<string, string | number | null>[];
}

export const ROTULO_SOLICITACAO: Record<StatusSolicitacao, string> = {
  PENDENTE: 'Pendente',
  PARCIAL: 'Parcial',
  ATENDIDA: 'Atendida',
  CANCELADA: 'Cancelada',
};
export const TOM_SOLICITACAO: Record<StatusSolicitacao, Tom> = {
  PENDENTE: 'atencao',
  PARCIAL: 'atencao',
  ATENDIDA: 'ok',
  CANCELADA: 'neutro',
};

/** Origem da passagem de etapa, em palavras. */
export function rotuloOrigem(origem: string): string {
  return { MANUAL: 'Manual', 'MAQUINA/IOT': 'Máquina', QUALIDADE: 'Qualidade' }[origem] ?? origem;
}
