import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

import { AuthService } from '../../core/auth/auth.service';
import { Perfil } from '../../core/modelos';
import { mensagemDeErro } from '../../core/erros';
import { PermissoesRas } from './ras.modelos';
import { RasService } from './ras.service';

interface Aba {
  rota: string;
  rotulo: string;
  /** Mostra a aba se a persona tiver qualquer uma destas permissões. */
  permissoes?: (keyof PermissoesRas)[];
  /** Mostra a aba se o perfil do usuário for um dos autorizados. */
  perfis?: Perfil[];
}

const ABAS: Aba[] = [
  { rota: 'painel', rotulo: 'Painel' },
  {
    rota: 'ordens',
    rotulo: 'Ordens de Produção (OP)',
    perfis: [
      'Analista de PCPM',
      'Supervisor / Gestor',
      'Administrador',
      'Líder de Produção',
      'Almoxarife',
      'Alimentador de Linha',
      'Inspetor de Qualidade',
      'Engenheiro de Processo e Qualidade',
      'Técnico de Reparo',
    ],
  },
  {
    rota: 'kitting',
    rotulo: 'Kitting & Abastecimento',
    perfis: [
      'Almoxarife',
      'Alimentador de Linha',
      'Líder de Produção',
      'Supervisor / Gestor',
      'Administrador',
      'Inspetor de Qualidade',
    ],
  },
  { rota: 'producoes', rotulo: 'Produções' },
  { rota: 'materiais', rotulo: 'Materiais' },
  { rota: 'relatorios', rotulo: 'Relatórios' },
  { rota: 'cadastros', rotulo: 'Cadastros', permissoes: ['componentes', 'modelos_etapas'] },
];

/** Cabeçalho do módulo RAS + abas filtradas pelas permissões da persona. */
@Component({
  selector: 'am-layout-ras',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    <div class="topo">
      <div>
        <span class="selo-setor ras">RAS</span>
        <span class="titulo-modulo">Rastreabilidade e Materiais</span>
      </div>
      <nav class="abas" aria-label="Telas da rastreabilidade">
        @for (a of abas(); track a.rota) {
          <a [routerLink]="a.rota" routerLinkActive="ativa">{{ a.rotulo }}</a>
        }
      </nav>
    </div>
    @if (erro(); as m) {
      <div class="pagina"><div class="aviso erro" role="alert">{{ m }}</div></div>
    }
    <router-outlet />
  `,
  styles: `
    .topo {
      background: var(--superficie);
      border-bottom: 1px solid var(--linha);
      padding: var(--space-4) var(--space-6) 0;
      display: grid;
      gap: var(--space-3);
    }
    .titulo-modulo { margin-left: var(--space-2); font-weight: 600; }
    .abas { display: flex; flex-wrap: wrap; }
    .abas a {
      padding: var(--space-2) var(--space-3);
      color: var(--tinta-2);
      text-decoration: none;
      border-bottom: 3px solid transparent;
      font-weight: 600;
      &:hover { color: var(--tinta); }
      &.ativa { color: var(--sinal); border-bottom-color: var(--sinal); }
    }
  `,
})
export class LayoutRas implements OnInit {
  private readonly ras = inject(RasService);
  private readonly auth = inject(AuthService);
  protected readonly erro = signal<string | null>(null);

  protected readonly abas = computed(() => {
    const p = this.ras.opcoes()?.permissoes;
    const perfil = this.auth.usuario()?.perfil;
    if (!p) return [];

    return ABAS.filter((a) => {
      if (a.permissoes && !a.permissoes.some((k) => p[k])) {
        return false;
      }
      if (a.perfis && (!perfil || !a.perfis.includes(perfil))) {
        return false;
      }
      return true;
    });
  });

  ngOnInit(): void {
    this.ras.carregarOpcoes().catch((e) => this.erro.set(mensagemDeErro(e)));
  }
}
