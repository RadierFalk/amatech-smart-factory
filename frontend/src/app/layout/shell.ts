import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

import { AuthService } from '../core/auth/auth.service';
import { IdModulo, PERSONAS_DEMO_LISTA, PersonaDemoInfo } from '../core/modelos';
import { Marca } from '../shared/marca';
import { AlertasService } from './alertas.service';
import { Sino } from './sino';

@Component({
  selector: 'am-seletor-persona',
  imports: [],
  template: `
    <div class="seletor-container" role="region" aria-label="Troca rápida de persona industrial">
      <div class="seletor-rotulo" title="Alternância instantânea de perfis para avaliação PIM">
        <svg class="icone-troca" viewBox="0 0 24 24" fill="currentColor" width="14" height="14" aria-hidden="true">
          <path d="M6.99 11L3 15l3.99 4v-3H14v-2H6.99v-3zM21 9l-3.99-4v3H10v2h7.01v3L21 9z"/>
        </svg>
        <span class="texto-rotulo">Persona:</span>
      </div>

      <div class="grade-personas" role="toolbar" aria-label="Personas PIM disponíveis">
        @for (p of personas; track p.matricula) {
          <button
            type="button"
            class="btn-persona"
            [class.ativo]="ehAtivo(p.matricula)"
            [disabled]="ocupado() !== null"
            (click)="trocar(p)"
            [title]="p.nome + ' · ' + p.perfil + ' (' + p.matricula + ')\n' + p.descricao"
            [attr.aria-pressed]="ehAtivo(p.matricula)"
          >
            <span class="sigla">{{ p.sigla }}</span>
            @if (ocupado() === p.matricula) {
              <span class="indicador-carregando" aria-hidden="true">…</span>
            }
          </button>
        }
      </div>

      @if (auth.usuario(); as u) {
        <div class="usuario-badge-container">
          <span class="badge-matricula codigo">{{ u.matricula }}</span>
          <span class="badge-perfil">{{ u.perfil }}</span>
        </div>
      }
    </div>
  `,
  styles: `
    :host {
      display: block;
      width: 100%;
    }
    .seletor-container {
      display: flex;
      align-items: center;
      gap: var(--space-3);
      width: 100%;
      overflow-x: auto;
      padding: var(--space-1) 0;
      white-space: nowrap;
      &::-webkit-scrollbar {
        height: 4px;
      }
      &::-webkit-scrollbar-thumb {
        background: var(--linha);
        border-radius: var(--radius-pill);
      }
    }
    .seletor-rotulo {
      display: flex;
      align-items: center;
      gap: var(--space-1);
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--tinta-2);
      flex-shrink: 0;
    }
    .icone-troca {
      color: var(--sinal);
    }
    .grade-personas {
      display: flex;
      align-items: center;
      gap: 4px;
      flex-shrink: 0;
    }
    .btn-persona {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 2px;
      height: 28px;
      min-width: 44px;
      padding: 0 var(--space-2);
      border: 1px solid var(--linha-forte);
      border-radius: var(--radius-sm);
      background: var(--superficie);
      color: var(--tinta);
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease-in-out;
      &:hover:not(:disabled) {
        background: var(--superficie-2);
        border-color: var(--sinal);
      }
      &.ativo {
        background: var(--noite);
        color: var(--led);
        border-color: var(--led);
        box-shadow: 0 0 0 1px var(--led);
      }
      &:disabled {
        opacity: 0.6;
        cursor: not-allowed;
      }
    }
    .indicador-carregando {
      font-size: 12px;
      line-height: 1;
      animation: piscar 1s infinite alternate;
    }
    @keyframes piscar {
      0% { opacity: 0.3; }
      100% { opacity: 1; }
    }
    .usuario-badge-container {
      margin-left: auto;
      display: flex;
      align-items: center;
      gap: var(--space-2);
      flex-shrink: 0;
    }
    .badge-matricula {
      background: var(--noite-2);
      color: var(--on-noite);
      padding: 2px 8px;
      border-radius: var(--radius-sm);
      font-size: 12px;
    }
    .badge-perfil {
      background: var(--sinal-suave);
      color: var(--sinal-forte);
      padding: 2px 8px;
      border-radius: var(--radius-sm);
      font-size: 12px;
      font-weight: 600;
    }
    @media (max-width: 900px) {
      .usuario-badge-container {
        display: none;
      }
    }
  `,
})
export class SeletorPersonaComponent {
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly alertas = inject(AlertasService);

  protected readonly personas = PERSONAS_DEMO_LISTA;
  protected readonly ocupado = signal<string | null>(null);

  protected ehAtivo(matricula: string): boolean {
    return this.auth.usuario()?.matricula === matricula;
  }

  protected async trocar(p: PersonaDemoInfo): Promise<void> {
    if (this.ehAtivo(p.matricula) || this.ocupado() !== null) {
      return;
    }
    this.ocupado.set(p.matricula);

    try {
      await this.auth.trocarPersona(p.matricula);
      const modulos = this.auth.modulos() ?? [];
      void this.alertas.atualizar();

      const urlAtual = this.router.url;
      const partes = urlAtual.split('/').filter(Boolean);
      const moduloAtual = partes[0] as IdModulo;

      if (moduloAtual && !modulos.some((m) => m.id === moduloAtual)) {
        await this.router.navigateByUrl('/');
      } else if (moduloAtual) {
        await this.router.navigateByUrl('/', { skipLocationChange: true });
        await this.router.navigateByUrl(urlAtual);
      }
    } catch (e) {
      console.error('Falha na alternância de persona:', e);
    } finally {
      this.ocupado.set(null);
    }
  }
}

/** Casca de todas as telas autenticadas: barra lateral `noite` com usuário, módulos e saída. */
@Component({
  selector: 'am-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Marca, Sino, SeletorPersonaComponent],
  templateUrl: './shell.html',
  styleUrl: './shell.scss',
})
export class Shell implements OnInit, OnDestroy {
  protected readonly auth = inject(AuthService);
  private readonly alertas = inject(AlertasService);
  protected readonly menuAberto = signal(false);

  ngOnInit(): void {
    // Erros (ex.: 401) já são tratados pelo interceptor; aqui só evitamos promessa sem catch.
    this.auth.carregarModulos().catch(() => undefined);
    this.alertas.iniciar();
  }

  ngOnDestroy(): void {
    this.alertas.parar();
  }

  protected alternarMenu(): void {
    this.menuAberto.update((v) => !v);
  }

  protected fecharMenu(): void {
    this.menuAberto.set(false);
  }
}
