import {
  Component,
  DestroyRef,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';

import { DemoTourService } from './demo-tour.service';

interface CaixaRecorte {
  top: number;
  left: number;
  width: number;
  height: number;
}

type LadoCaixa = 'direita' | 'esquerda' | 'abaixo' | 'acima' | 'sobreposto';

interface PosicaoCaixa {
  top: number;
  left: number;
  lado: LadoCaixa;
}

const PADDING_RECORTE = 8;
const LARGURA_MAX_CARD = 410;
const ALTURA_ESTIMADA_CARD = 390;

/**
 * Tutorial de Onboarding Animado "Um Dia na Fábrica":
 * projeta filtro escuro com recorte claro (spotlight) sobre o componente manipulado pela persona
 * e posiciona a caixa de relato flutuante ao lado do componente em foco.
 */
@Component({
  selector: 'am-demo-narrador',
  template: `
    @if (demo.ativo()) {
      @if (recorte(); as box) {
        <div class="demo-mascara-onboarding" aria-hidden="true">
          <div
            class="demo-spotlight-recorte"
            [style.top.px]="box.top"
            [style.left.px]="box.left"
            [style.width.px]="box.width"
            [style.height.px]="box.height"
          >
            @if (demo.passoAtual(); as passo) {
              <span class="selo-foco">🎯 Foco: {{ passo.etiquetaComponente }}</span>
            }
          </div>
        </div>
      } @else {
        <div class="demo-mascara-onboarding demo-backdrop-fallback" aria-hidden="true"></div>
      }

      <aside
        #caixaNarrador
        class="narrador"
        [attr.data-lado]="posicaoCaixa().lado"
        [style.top.px]="posicaoCaixa().top"
        [style.left.px]="posicaoCaixa().left"
        role="region"
        aria-label="Narrador da demonstração guiada"
      >
        <div class="topo">
          <div class="titulo-wrap">
            <span class="selo-demo">MODO DEMO · 1 DIA NA FÁBRICA</span>
            <span class="progresso-num">Ato {{ demo.atoAtual() }} de {{ demo.totalAtos() }}</span>
            @if (demo.passoAtual(); as p) {
              <span class="badge-foco">Foco {{ p.indice }}/{{ p.totalNoAto }}</span>
            }
          </div>
          <button type="button" class="btn-fechar" (click)="demo.sair()" title="Fechar narrador (mantém sessão atual)">
            Sair da demo ✕
          </button>
        </div>

        <div
          class="barra"
          role="progressbar"
          [attr.aria-valuenow]="demo.atoAtual()"
          aria-valuemin="0"
          [attr.aria-valuemax]="demo.totalAtos()"
        >
          <div class="preenchimento" [style.width.%]="progressoPct()"></div>
        </div>

        @if (demo.atoInfo(); as ato) {
          <div class="conteudo">
            <div class="persona-linha">
              <span class="badge-modulo">{{ ato.modulo }}</span>
              <strong>{{ demo.passoAtual()?.personaNome ?? ato.persona_nome }}</strong>
              <span class="codigo">{{ demo.passoAtual()?.personaMatricula ?? ato.persona_matricula }}</span>
              <span class="perfil">· {{ demo.passoAtual()?.perfil ?? ato.perfil }}</span>
            </div>
            <h2 class="ato-titulo">{{ ato.titulo }}</h2>
            @if (demo.passoAtual(); as passo) {
              <p class="ato-narracao">{{ passo.relato }}</p>
              <div class="box-manipulacao">
                <span class="manip-rotulo">⚡ Manipulando agora ({{ passo.etiquetaComponente }}):</span>
                <p class="manip-texto">{{ passo.acaoManipulacao }}</p>
              </div>
              <p class="ato-contexto">{{ ato.narracao }}</p>
            } @else {
              <p class="ato-narracao">{{ ato.narracao }}</p>
              <p class="ato-contexto"><strong>Ação executada no ERP:</strong> {{ ato.acao_resumo }}</p>
            }
          </div>
        } @else {
          <p class="ato-narracao">Preparando ambiente integrado e lote piloto...</p>
        }

        @if (demo.erro(); as msg) {
          <div class="erro-demo" role="alert">{{ msg }}</div>
        }

        <div class="passos">
          @for (item of demo.roteiro(); track item.ato) {
            <button
              type="button"
              class="passo"
              [class.atual]="item.ato === demo.atoAtual()"
              [class.feito]="item.ato < demo.atoAtual()"
              [disabled]="demo.carregando()"
              [title]="'Ato ' + item.ato + ': ' + item.titulo"
              (click)="demo.irParaAto(item.ato)"
            >
              {{ item.ato }}
            </button>
          }
        </div>

        <div class="controles">
          <button
            type="button"
            class="btn-ctrl"
            (click)="demo.voltarFoco()"
            [disabled]="demo.carregando() || (demo.atoAtual() <= 1 && demo.passoIndice() <= 0)"
          >
            ← Anterior
          </button>
          <button
            type="button"
            class="btn-ctrl"
            (click)="demo.alternarReproducao()"
            [disabled]="demo.carregando() || demo.concluido()"
          >
            {{ demo.reproduzindo() ? '⏸ Pausar' : '▶ Continuar' }}
          </button>
          <button
            type="button"
            class="btn-ctrl primario"
            (click)="demo.avancarFoco()"
            [disabled]="demo.carregando() || demo.concluido()"
          >
            {{ demo.carregando() ? 'Manipulando UI…' : (demo.concluido() ? 'Concluído ✓' : 'Próximo foco →') }}
          </button>
          <button type="button" class="btn-ctrl" (click)="demo.reiniciar()" [disabled]="demo.carregando()">
            ↻ Reiniciar
          </button>
        </div>
      </aside>

      @if (demo.cursorPos().visivel) {
        <div class="demo-cursor-camada" aria-hidden="true">
          @if (demo.cliqueOnda(); as onda) {
            @for (item of [onda.seq]; track item) {
              <span class="demo-clique-onda" [style.left.px]="onda.x" [style.top.px]="onda.y"></span>
            }
          }
          <div
            class="demo-cursor-ponteiro"
            [attr.data-estado]="demo.cursorEstado()"
            [style.left.px]="demo.cursorPos().x"
            [style.top.px]="demo.cursorPos().y"
          >
            <svg class="demo-cursor-svg" viewBox="0 0 28 28" fill="none">
              <path
                d="M4.5 2.5L23 13.8L14.3 15.8L10.2 24L4.5 2.5Z"
                fill="#0f172a"
                stroke="#38bdf8"
                stroke-width="2"
                stroke-linejoin="round"
              />
            </svg>
            @if (demo.cursorEtiqueta(); as etq) {
              <span class="demo-cursor-etiqueta">{{ etq }}</span>
            }
          </div>
        </div>
      }
    }
  `,
  styles: `
    .narrador {
      position: fixed; z-index: 1200; width: min(410px, calc(100vw - 24px));
      max-height: calc(100vh - 24px); overflow-y: auto; background: var(--noite, #0f172a);
      color: var(--on-noite, #f8fafc); border: 1px solid var(--led, #38bdf8); border-radius: 12px;
      padding: 14px 16px; box-shadow: 0 20px 48px rgba(2, 6, 23, 0.58);
      display: grid; gap: 9px; font-size: 13px; transition: top 260ms ease, left 260ms ease;
      &::before {
        content: ''; position: absolute; width: 12px; height: 12px;
        background: var(--noite, #0f172a); transform: rotate(45deg); display: none;
      }
      &[data-lado='direita']::before {
        display: block; left: -7px; top: 28px;
        border-left: 1px solid var(--led, #38bdf8); border-bottom: 1px solid var(--led, #38bdf8);
      }
      &[data-lado='esquerda']::before {
        display: block; right: -7px; top: 28px;
        border-right: 1px solid var(--led, #38bdf8); border-top: 1px solid var(--led, #38bdf8);
      }
      &[data-lado='abaixo']::before {
        display: block; top: -7px; left: 40px;
        border-left: 1px solid var(--led, #38bdf8); border-top: 1px solid var(--led, #38bdf8);
      }
      &[data-lado='acima']::before {
        display: block; bottom: -7px; left: 40px;
        border-right: 1px solid var(--led, #38bdf8); border-bottom: 1px solid var(--led, #38bdf8);
      }
    }
    .topo, .titulo-wrap, .persona-linha, .controles { display: flex; align-items: center; gap: 6px; }
    .topo { justify-content: space-between; gap: 8px; }
    .titulo-wrap, .persona-linha, .controles { flex-wrap: wrap; }
    .persona-linha { font-size: 12px; }
    .selo-demo, .badge-modulo { font-family: var(--font-mono, monospace); font-weight: 700; font-size: 11px; color: var(--led, #38bdf8); }
    .selo-demo { letter-spacing: 0.04em; }
    .progresso-num { font-size: 12px; color: var(--on-noite-suave, #cbd5e1); font-weight: 600; }
    .badge-foco {
      background: rgba(56, 189, 248, 0.18); color: #bae6fd;
      border: 1px solid rgba(56, 189, 248, 0.45); border-radius: 999px;
      padding: 1px 7px; font-size: 11px; font-weight: 700;
    }
    .btn-fechar {
      background: transparent; border: 1px solid rgba(148, 163, 184, 0.35);
      color: var(--on-noite-suave, #cbd5e1); border-radius: 6px; padding: 3px 8px;
      font: inherit; font-size: 11px; cursor: pointer; white-space: nowrap;
      &:hover { border-color: #fff; color: #fff; }
    }
    .barra { height: 5px; background: rgba(148, 163, 184, 0.25); border-radius: 999px; overflow: hidden; }
    .preenchimento { height: 100%; background: var(--led, #38bdf8); transition: width 320ms ease; }
    .conteudo { display: grid; gap: 6px; }
    .badge-modulo { background: rgba(56, 189, 248, 0.16); padding: 2px 6px; border-radius: 4px; }
    .perfil { color: var(--on-noite-suave, #cbd5e1); }
    .ato-titulo { margin: 0; font-size: 15px; line-height: 1.3; color: #fff; }
    .ato-narracao { margin: 0; line-height: 1.45; color: #e2e8f0; }
    .box-manipulacao {
      background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.4);
      border-left: 3px solid var(--led, #38bdf8); border-radius: 8px; padding: 7px 10px;
      display: grid; gap: 2px;
    }
    .manip-rotulo { font-size: 11px; font-weight: 700; color: var(--led, #38bdf8); letter-spacing: 0.02em; }
    .manip-texto { margin: 0; font-size: 12px; line-height: 1.4; color: #f8fafc; }
    .ato-contexto { margin: 0; font-size: 11.5px; line-height: 1.4; color: var(--on-noite-suave, #94a3b8); }
    .erro-demo {
      background: rgba(239, 68, 68, 0.18); border: 1px solid rgba(248, 113, 113, 0.5);
      color: #fecaca; border-radius: 6px; padding: 6px 8px; font-size: 12px;
    }
    .passos { display: grid; grid-template-columns: repeat(12, 1fr); gap: 4px; }
    .passo {
      border: 1px solid rgba(148, 163, 184, 0.35); background: transparent; color: #cbd5e1;
      border-radius: 4px; padding: 3px 0; font-size: 11px; font-weight: 600; cursor: pointer;
      &.feito { background: rgba(34, 197, 94, 0.22); border-color: #22c55e; color: #dcfce7; }
      &.atual { background: var(--led, #38bdf8); border-color: var(--led, #38bdf8); color: #0f172a; }
    }
    .btn-ctrl {
      flex: 1 1 auto; padding: 6px 9px; border-radius: 6px;
      border: 1px solid rgba(148, 163, 184, 0.35); background: rgba(255, 255, 255, 0.06);
      color: #f8fafc; font: inherit; font-size: 12px; font-weight: 600; cursor: pointer;
      &:disabled { opacity: 0.5; cursor: not-allowed; }
      &.primario { background: var(--led, #38bdf8); border-color: var(--led, #38bdf8); color: #0f172a; }
    }
  `,
})
export class DemoNarradorOverlay {
  protected readonly demo = inject(DemoTourService);
  private readonly host = inject(ElementRef<HTMLElement>);
  private readonly destroyRef = inject(DestroyRef);
  private readonly caixaRef = viewChild<ElementRef<HTMLElement>>('caixaNarrador');

  protected readonly recorte = signal<CaixaRecorte | null>(null);
  protected readonly posicaoCaixa = signal<PosicaoCaixa>({ top: 24, left: 24, lado: 'sobreposto' });

  private ultimoAlvoRolado: Element | null = null;
  private rafId: number | null = null;

  protected readonly progressoPct = computed(() => {
    const totalAtos = this.demo.totalAtos();
    if (!totalAtos) return 0;
    const atual = this.demo.atoAtual();
    const totalPassos = this.demo.passosDoAto().length || 1;
    const passo = Math.min(this.demo.passoIndice() + 1, totalPassos);
    if (atual <= 0) return 0;
    const unidade = (atual - 1 + passo / totalPassos) / totalAtos;
    return Math.min(100, Math.round(unidade * 100));
  });

  constructor() {
    effect(() => {
      const ativo = this.demo.ativo();
      const passo = this.demo.passoAtual();
      this.demo.focoAtualizadoSeq();

      if (!ativo || !passo) {
        this.limparDestaqueAnterior();
        this.recorte.set(null);
        this.posicaoCaixa.set(this.posicaoPadraoCanto());
        return;
      }

      this.atualizarGeometria(passo.seletor, true);
    });

    if (typeof window !== 'undefined' && typeof document !== 'undefined') {
      const agendar = (): void => {
        if (!this.demo.ativo() || !this.demo.passoAtual()) return;
        if (this.rafId !== null) return;
        this.rafId = requestAnimationFrame(() => {
          this.rafId = null;
          const passo = this.demo.passoAtual();
          if (this.demo.ativo() && passo) {
            this.atualizarGeometria(passo.seletor, false);
          }
        });
      };

      window.addEventListener('scroll', agendar, { passive: true, capture: true });
      window.addEventListener('resize', agendar, { passive: true });

      const obs = new MutationObserver((mutacoes) => {
        const hostEl = this.host.nativeElement;
        const externa = mutacoes.some((m) => !hostEl.contains(m.target));
        if (externa) agendar();
      });
      if (document.body) {
        obs.observe(document.body, { childList: true, subtree: true });
      }

      this.destroyRef.onDestroy(() => {
        window.removeEventListener('scroll', agendar, true);
        window.removeEventListener('resize', agendar);
        obs.disconnect();
        if (this.rafId !== null) cancelAnimationFrame(this.rafId);
        this.limparDestaqueAnterior();
      });
    }
  }

  private limparDestaqueAnterior(): void {
    if (this.ultimoAlvoRolado) {
      this.ultimoAlvoRolado.classList.remove('demo-alvo-em-foco');
      this.ultimoAlvoRolado = null;
    }
    if (typeof document !== 'undefined') {
      document.querySelectorAll('.demo-alvo-em-foco').forEach((el) => el.classList.remove('demo-alvo-em-foco'));
    }
  }

  private localizarAlvo(seletor: string): Element | null {
    if (typeof document === 'undefined') return null;
    const candidatos = seletor
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const temLayoutReal = document.body ? document.body.getBoundingClientRect().width > 0 : false;

    for (const sel of candidatos) {
      const el = document.querySelector(sel);
      if (!el) continue;
      if (!temLayoutReal) return el;
      const r = el.getBoundingClientRect();
      if (r.width > 10 && r.height > 10) return el;
    }
    return null;
  }

  private atualizarGeometria(seletor: string, permitirScroll: boolean): void {
    const alvo = this.localizarAlvo(seletor);
    if (!alvo) {
      this.limparDestaqueAnterior();
      this.recorte.set(null);
      this.posicaoCaixa.set(this.posicaoPadraoCanto());
      return;
    }

    if (this.ultimoAlvoRolado !== alvo) {
      this.limparDestaqueAnterior();
      alvo.classList.add('demo-alvo-em-foco');
      this.ultimoAlvoRolado = alvo;
      if (permitirScroll && typeof (alvo as HTMLElement).scrollIntoView === 'function') {
        try {
          (alvo as HTMLElement).scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
        } catch {
          /* ambientes sem options em scrollIntoView */
        }
      }
    }

    const vw = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 1280;
    const vh = typeof window !== 'undefined' && window.innerHeight ? window.innerHeight : 800;
    const temLayoutReal = typeof document !== 'undefined' && document.body.getBoundingClientRect().width > 0;
    const r = alvo.getBoundingClientRect();

    let box: CaixaRecorte;
    if (temLayoutReal) {
      const top = Math.max(10, Math.min(vh - 60, r.top - PADDING_RECORTE));
      const left = Math.max(10, Math.min(vw - 60, r.left - PADDING_RECORTE));
      const bottom = Math.min(vh - 10, r.bottom + PADDING_RECORTE);
      const right = Math.min(vw - 10, r.right + PADDING_RECORTE);
      box = {
        top,
        left,
        width: Math.max(48, right - left),
        height: Math.max(40, bottom - top),
      };
    } else {
      box = {
        top: Math.max(16, r.top),
        left: Math.max(16, r.left),
        width: r.width > 0 ? r.width + PADDING_RECORTE * 2 : 340,
        height: r.height > 0 ? r.height + PADDING_RECORTE * 2 : 180,
      };
    }

    this.recorte.set(box);
    this.posicaoCaixa.set(this.calcularPosicaoAoLado(box, vw, vh));
  }

  private calcularPosicaoAoLado(box: CaixaRecorte, vw: number, vh: number): PosicaoCaixa {
    const cardW = Math.min(LARGURA_MAX_CARD, Math.max(260, vw - 24));
    const measuredH = this.caixaRef()?.nativeElement?.offsetHeight ?? 0;
    const cardH = Math.min(vh - 24, measuredH > 120 ? measuredH : ALTURA_ESTIMADA_CARD);
    const gap = 16;

    const espacoDireita = vw - (box.left + box.width);
    const espacoEsquerda = box.left;
    const espacoAbaixo = vh - (box.top + box.height);
    const espacoAcima = box.top;

    if (espacoDireita >= cardW + gap + 12) {
      return {
        lado: 'direita',
        left: box.left + box.width + gap,
        top: this.limitar(box.top, 12, vh - cardH - 12),
      };
    }

    if (espacoEsquerda >= cardW + gap + 12) {
      return {
        lado: 'esquerda',
        left: box.left - cardW - gap,
        top: this.limitar(box.top, 12, vh - cardH - 12),
      };
    }

    const leftCentro = this.limitar(box.left + (box.width - cardW) / 2, 12, vw - cardW - 12);

    if (espacoAbaixo >= cardH + gap + 12) {
      return {
        lado: 'abaixo',
        left: leftCentro,
        top: box.top + box.height + gap,
      };
    }

    if (espacoAcima >= cardH + gap + 12) {
      return {
        lado: 'acima',
        left: leftCentro,
        top: box.top - cardH - gap,
      };
    }

    return {
      lado: 'sobreposto',
      left: Math.max(12, vw - cardW - 16),
      top: Math.max(12, vh - cardH - 16),
    };
  }

  private posicaoPadraoCanto(): PosicaoCaixa {
    const vw = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 1280;
    const vh = typeof window !== 'undefined' && window.innerHeight ? window.innerHeight : 800;
    const cardW = Math.min(LARGURA_MAX_CARD, Math.max(260, vw - 24));
    const cardH = Math.min(vh - 24, ALTURA_ESTIMADA_CARD);
    return {
      lado: 'sobreposto',
      left: Math.max(12, vw - cardW - 20),
      top: Math.max(12, vh - cardH - 20),
    };
  }

  private limitar(valor: number, min: number, max: number): number {
    if (max < min) return min;
    return Math.max(min, Math.min(max, valor));
  }
}
