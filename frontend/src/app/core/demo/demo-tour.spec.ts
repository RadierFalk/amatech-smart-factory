import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';

import { AuthService } from '../auth/auth.service';
import { Login } from '../../paginas/login/login';
import { DemoNarradorOverlay } from './demo-narrador';
import { AtoRoteiroDemo, DemoTourService } from './demo-tour.service';

const ATO_1: AtoRoteiroDemo = {
  ato: 1,
  titulo: 'Engenharia, Metas & Setup PPB/SUFRAMA',
  persona_matricula: 'ENG-0001',
  persona_nome: 'Eduardo Nogueira',
  perfil: 'Engenheiro de Processo e Qualidade',
  modulo: 'RAS',
  rota_frontend: '/rastreabilidade/cadastros',
  acao_resumo: 'Confere BOM PPB-ZFM e registra meta diária + plano preventivo.',
  narracao: '07:00 — O Engenheiro Eduardo confere a estrutura PPB/SUFRAMA.',
};

const ATO_2: AtoRoteiroDemo = {
  ato: 2,
  titulo: 'PCP, Criação da OP & CTB de Componentes',
  persona_matricula: 'PCP-0001',
  persona_nome: 'Carla Mendes',
  perfil: 'PCP',
  modulo: 'RAS',
  rota_frontend: '/rastreabilidade/ordens',
  acao_resumo: 'Cria a OP-DEMO-DIA e gera o CTB de componentes.',
  narracao: '07:35 — A analista de PCP Carla cria a ordem e valida o estoque.',
};

async function tick(): Promise<void> {
  await new Promise((r) => setTimeout(r));
}

describe('Modo Demonstração Guiada · Um Dia na Fábrica', () => {
  let http: HttpTestingController;
  let tour: DemoTourService;
  let auth: AuthService;
  let router: Router;
  let domStub: HTMLElement | null = null;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'rastreabilidade/cadastros', component: Login },
          { path: 'rastreabilidade/ordens', component: Login },
          { path: 'manutencao/preventivas', component: Login },
        ]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    tour = TestBed.inject(DemoTourService);
    auth = TestBed.inject(AuthService);
    router = TestBed.inject(Router);
  });

  afterEach(() => {
    tour.sair();
    domStub?.remove();
    domStub = null;
    http.verify();
  });

  it('botão na tela de login inicia o tour, reseta, aplica JWT e navega para manipulação visual', async () => {
    const loginFixture = TestBed.createComponent(Login);
    const narradorFixture = TestBed.createComponent(DemoNarradorOverlay);
    loginFixture.detectChanges();
    narradorFixture.detectChanges();

    const btnDemo = loginFixture.nativeElement.querySelector('.demo-tour-btn') as HTMLButtonElement;
    expect(btnDemo).toBeTruthy();
    expect(btnDemo.textContent).toContain('1 Dia na Fábrica');

    btnDemo.click();
    await tick();

    http.expectOne('/api/demo/dia-fabrica/resetar').flush({ mensagem: 'ok', total_atos: 12 });
    await tick();

    http.expectOne('/api/demo/dia-fabrica/estado').flush({
      codigo_op: 'OP-DEMO-DIA',
      op_criada: false,
      status_op: null,
      atos_concluidos: 0,
      total_atos: 12,
      atos: [{ ato: 1, titulo: ATO_1.titulo, concluido: false }],
      roteiro: [ATO_1],
    });
    await tick();

    const reqTroca = http.expectOne('/api/demo/dia-fabrica/trocar-persona');
    expect(reqTroca.request.body).toEqual({ matricula: 'ENG-0001' });
    reqTroca.flush({
      access_token: 'jwt-eng-demo',
      token_type: 'bearer',
      usuario: {
        id: 10,
        matricula: 'ENG-0001',
        nome: 'Eduardo Nogueira',
        perfil: 'Engenheiro de Processo e Qualidade',
        ativo: true,
      },
      modulos: [
        { id: 'rastreabilidade', sigla: 'RAS', nome: 'Rastreabilidade', descricao: '' },
      ],
    });
    await tick();
    await tick();

    expect(auth.token()).toBe('jwt-eng-demo');
    expect(auth.usuario()?.matricula).toBe('ENG-0001');
    expect(router.url).toBe('/rastreabilidade/cadastros');

    narradorFixture.detectChanges();
    const textoNarrador = narradorFixture.nativeElement.textContent as string;
    expect(textoNarrador).toContain('Ato 1 de 12');
    expect(textoNarrador).toContain('Eduardo Nogueira');
    expect(textoNarrador).toContain('07:00 — O Engenheiro Eduardo confere a estrutura PPB/SUFRAMA.');
  });

  it('destaca componente em foco com spotlight, alterna focos do ato e avança para o ato seguinte', async () => {
    domStub = document.createElement('am-cadastros-ras');
    domStub.innerHTML = `
      <form class="grade-form"></form>
      <section class="tabela-rolagem">
        <table class="tabela">
          <tbody>
            <tr><td>AMT-DEMO-N14</td><td><button type="button">Editar</button></td></tr>
          </tbody>
        </table>
      </section>
    `;
    document.body.appendChild(domStub);

    const narradorFixture = TestBed.createComponent(DemoNarradorOverlay);
    narradorFixture.detectChanges();

    const promInicio = tour.iniciarDemonstracao();
    await tick();

    http.expectOne('/api/demo/dia-fabrica/resetar').flush({ mensagem: 'ok', total_atos: 12 });
    await tick();

    http.expectOne('/api/demo/dia-fabrica/estado').flush({
      codigo_op: 'OP-DEMO-DIA',
      op_criada: false,
      status_op: null,
      atos_concluidos: 0,
      total_atos: 12,
      atos: [
        { ato: 1, titulo: ATO_1.titulo, concluido: false },
        { ato: 2, titulo: ATO_2.titulo, concluido: false },
      ],
      roteiro: [ATO_1, ATO_2],
    });
    await tick();

    const reqTroca1 = http.expectOne('/api/demo/dia-fabrica/trocar-persona');
    expect(reqTroca1.request.body).toEqual({ matricula: 'ENG-0001' });
    reqTroca1.flush({
      access_token: 'jwt-eng-demo',
      token_type: 'bearer',
      usuario: {
        id: 10,
        matricula: 'ENG-0001',
        nome: 'Eduardo Nogueira',
        perfil: 'Engenheiro de Processo e Qualidade',
        ativo: true,
      },
      modulos: [
        { id: 'rastreabilidade', sigla: 'RAS', nome: 'Rastreabilidade', descricao: '' },
      ],
    });
    await promInicio;
    tour.pausar();
    await tick();
    await tick();
    narradorFixture.detectChanges();

    const rootEl = narradorFixture.nativeElement as HTMLElement;
    expect(rootEl.querySelector('.demo-spotlight-recorte')).toBeTruthy();
    expect(rootEl.querySelector('.selo-foco')).toBeTruthy();
    expect(rootEl.querySelector('.demo-cursor-ponteiro')).toBeTruthy();
    const boxManipulacao = rootEl.querySelector('.box-manipulacao');
    expect(boxManipulacao).toBeTruthy();
    expect(boxManipulacao?.textContent).toContain('Manipulando agora');
    expect(rootEl.querySelector('aside.narrador[data-lado]')).toBeTruthy();
    expect(rootEl.textContent).toContain('Foco 1/3');
    expect(domStub.querySelector('form.grade-form.demo-alvo-em-foco')).toBeTruthy();

    const estadoAto1Pendente = {
      codigo_op: 'OP-DEMO-DIA',
      op_criada: false,
      status_op: null,
      atos_concluidos: 0,
      total_atos: 12,
      atos: [
        { ato: 1, titulo: ATO_1.titulo, concluido: false },
        { ato: 2, titulo: ATO_2.titulo, concluido: false },
      ],
      roteiro: [ATO_1, ATO_2],
    };

    const promFoco2 = tour.avancarFoco();
    await tick();
    http.expectOne('/api/demo/dia-fabrica/estado').flush(estadoAto1Pendente);
    await promFoco2;
    tour.pausar();
    await tick();
    narradorFixture.detectChanges();

    expect(tour.passoIndice()).toBe(1);
    expect(rootEl.textContent).toContain('Foco 2/3');
    expect(domStub.querySelector('form.grade-form.demo-alvo-em-foco')).toBeNull();
    expect(
      domStub.querySelector('tr[data-demo-alvo="ativo"].demo-alvo-em-foco, section.tabela-rolagem.demo-alvo-em-foco'),
    ).toBeTruthy();

    const promFoco3 = tour.avancarFoco();
    await tick();
    http.expectOne('/api/demo/dia-fabrica/estado').flush(estadoAto1Pendente);
    await tick();

    const reqTrocaTec = http.expectOne('/api/demo/dia-fabrica/trocar-persona');
    expect(reqTrocaTec.request.body).toEqual({ matricula: 'TEC-2001' });
    reqTrocaTec.flush({
      access_token: 'jwt-tec-demo',
      token_type: 'bearer',
      usuario: {
        id: 12,
        matricula: 'TEC-2001',
        nome: 'João Lima Silva',
        perfil: 'Técnico de Manutenção',
        ativo: true,
      },
      modulos: [
        { id: 'manutencao', sigla: 'MNT', nome: 'Manutenção', descricao: '' },
      ],
    });
    await tick();
    await tick();
    http.expectOne('/api/demo/dia-fabrica/estado').flush(estadoAto1Pendente);
    await promFoco3;
    tour.pausar();
    await tick();
    narradorFixture.detectChanges();

    expect(tour.passoIndice()).toBe(2);
    expect(rootEl.textContent).toContain('Foco 3/3');
    expect(router.url).toBe('/manutencao/preventivas');
    expect(auth.usuario()?.matricula).toBe('TEC-2001');

    const promAto2 = tour.avancarFoco();
    await tick();

    http.expectOne('/api/demo/dia-fabrica/executar-ato/1').flush({
      ato: ATO_1,
      ja_executado: false,
      detalhes: {},
      estado: {
        codigo_op: 'OP-DEMO-DIA',
        op_criada: false,
        status_op: null,
        atos_concluidos: 1,
        total_atos: 12,
        atos: [
          { ato: 1, titulo: ATO_1.titulo, concluido: true },
          { ato: 2, titulo: ATO_2.titulo, concluido: false },
        ],
        roteiro: [ATO_1, ATO_2],
      },
    });
    await tick();

    const reqTroca2 = http.expectOne('/api/demo/dia-fabrica/trocar-persona');
    expect(reqTroca2.request.body).toEqual({ matricula: 'PCP-0001' });
    reqTroca2.flush({
      access_token: 'jwt-pcp-demo',
      token_type: 'bearer',
      usuario: {
        id: 11,
        matricula: 'PCP-0001',
        nome: 'Carla Mendes',
        perfil: 'PCP',
        ativo: true,
      },
      modulos: [
        { id: 'rastreabilidade', sigla: 'RAS', nome: 'Rastreabilidade', descricao: '' },
      ],
    });
    await promAto2;
    tour.pausar();
    await tick();
    await tick();
    narradorFixture.detectChanges();

    expect(router.url).toBe('/rastreabilidade/ordens');
    expect(tour.atoAtual()).toBe(2);
    expect(tour.passoIndice()).toBe(0);
  });
});
