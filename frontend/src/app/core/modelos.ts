/** Contratos da API (espelham backend/app/modulos/usuarios/esquemas.py e backend/app/core/rbac.py). */

export const PERFIS = [
  'Administrador',
  'Supervisor / Gestor',
  'Analista de PCPM',
  'Almoxarife',
  'Alimentador de Linha',
  'Líder de Produção',
  'Operador de Produção',
  'Inspetor de Qualidade',
  'Técnico de Reparo',
  'Engenheiro de Processo e Qualidade',
  'Técnico de Manutenção',
] as const;

export type Perfil = (typeof PERFIS)[number];

export const PREFIXOS_MATRICULA: Record<Perfil, string> = {
  'Administrador': 'ADM',
  'Supervisor / Gestor': 'GES',
  'Analista de PCPM': 'PCP',
  'Almoxarife': 'ALM',
  'Alimentador de Linha': 'ALI',
  'Líder de Produção': 'LID',
  'Operador de Produção': 'OPE',
  'Inspetor de Qualidade': 'QUA',
  'Técnico de Reparo': 'REP',
  'Engenheiro de Processo e Qualidade': 'ENG',
  'Técnico de Manutenção': 'TEC',
};

export type IdModulo = 'rastreabilidade' | 'qualidade' | 'manutencao' | 'dashboard' | 'usuarios' | 'auditoria';

export interface Usuario {
  id: number;
  matricula: string;
  nome: string;
  perfil: Perfil;
  ativo: boolean;
  criado_em: string;
}

export interface ModuloERP {
  id: IdModulo;
  sigla: string;
  nome: string;
  descricao: string;
}

export interface RespostaLogin {
  access_token: string;
  token_type: 'bearer';
  usuario: Usuario;
}

export interface PersonaDemoInfo {
  sigla: string;
  rotulo: string;
  matricula: string;
  nome: string;
  perfil: Perfil;
  cor: string;
  descricao: string;
}

export const PERSONAS_DEMO_LISTA: PersonaDemoInfo[] = [
  { sigla: 'ADM', rotulo: 'Admin', matricula: 'ADM-0001', nome: 'Ana Souza', perfil: 'Administrador', cor: 'var(--sinal)', descricao: 'Gestão geral, acessos e auditoria' },
  { sigla: 'GES', rotulo: 'Supervisor', matricula: 'GES-0001', nome: 'Orlando Vandres', perfil: 'Supervisor / Gestor', cor: 'var(--sinal-forte)', descricao: 'Supervisão de fábrica e metas operacionais' },
  { sigla: 'PCPM', rotulo: 'PCPM', matricula: 'PCP-0001', nome: 'Paulo Castro', perfil: 'Analista de PCPM', cor: 'var(--setor-ras)', descricao: 'Ordens de Produção (OP) e Clear-to-Build (CTB)' },
  { sigla: 'ALM', rotulo: 'Almoxarife', matricula: 'ALM-0001', nome: 'Carlos Oliveira', perfil: 'Almoxarife', cor: 'var(--atencao)', descricao: 'Kitting por lote, reserva de componentes e baixas' },
  { sigla: 'ALI', rotulo: 'Alimentador', matricula: 'ALI-0001', nome: 'Aline Costa', perfil: 'Alimentador de Linha', cor: 'var(--atencao-sinal)', descricao: 'Abastecimento da linha e liberação de setup' },
  { sigla: 'LID', rotulo: 'Líder', matricula: 'LID-0001', nome: 'Lucas Dantas', perfil: 'Líder de Produção', cor: 'var(--led)', descricao: 'Liderança de linha, aprovação FAI e triagem' },
  { sigla: 'OPE', rotulo: 'Operador', matricula: 'OPE-0001', nome: 'João Silva', perfil: 'Operador de Produção', cor: 'var(--tinta-2)', descricao: 'Responsabilidade pela máquina (TPM/Andon) e pedido de material de processo' },
  { sigla: 'QUA', rotulo: 'Inspetor QLD', matricula: 'QUA-0001', nome: 'Maria Santos', perfil: 'Inspetor de Qualidade', cor: 'var(--setor-qld)', descricao: 'Inspeção de qualidade OQC e aprovação formal FAI' },
  { sigla: 'REP', rotulo: 'Reparador', matricula: 'REP-0001', nome: 'Renato Peixoto', perfil: 'Técnico de Reparo', cor: 'var(--critico)', descricao: 'Diagnóstico de placas, reprocesso e solicitações' },
  { sigla: 'ENG', rotulo: 'Engenheiro', matricula: 'ENG-0001', nome: 'Eduardo Nogueira', perfil: 'Engenheiro de Processo e Qualidade', cor: 'var(--ok)', descricao: 'Engenharia de processos PPB, BOM e Golden Samples' },
  { sigla: 'TEC', rotulo: 'Técnico MNT', matricula: 'TEC-2001', nome: 'João Lima Silva', perfil: 'Técnico de Manutenção', cor: 'var(--setor-mnt)', descricao: 'Manutenção de máquinas, bancadas e preventivas' },
];
