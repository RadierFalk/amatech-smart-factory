import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';

import { DemoNarradorOverlay } from './core/demo/demo-narrador';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, DemoNarradorOverlay],
  template: '<router-outlet /><am-demo-narrador />',
})
export class App {}
