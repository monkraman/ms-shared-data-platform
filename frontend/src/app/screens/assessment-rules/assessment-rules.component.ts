import { ChangeDetectionStrategy, Component, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AssessmentSection } from '../../core/api/contracts';
import { PlatformApi } from '../../core/api/platform-api';
import { Problem, toProblem } from '../../core/api/problem';
import { load } from '../../core/api/resource';
import { ToastService } from '../../core/services/toast.service';
import { ErrorStateComponent, PageHeaderComponent, StatusChipComponent } from '../../shared/ui';

type SectionId = 'ram' | 'ppwr_grade' | 'recycled_content';
const TITLES: Record<SectionId, string> = {
  ram: 'UK RAM rating',
  ppwr_grade: 'PPWR recyclability grade',
  recycled_content: 'Recycled content 2030',
};

/** P0-6: SuperAdmin keeps the thresholds the per-SKU assessment uses. Each section is saved whole. */
@Component({
  selector: 'app-assessment-rules',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, PageHeaderComponent, StatusChipComponent, ErrorStateComponent],
  template: `
    <app-page-header title="Assessment rules" />

    @if (sections.error(); as problem) {
      <app-error-state [problem]="problem" (retry)="sections.reload()" />
    } @else {
      @for (s of sections.value() ?? []; track s.section) {
        <section class="card">
          <header class="head">
            <h2>{{ title(s.section) }}</h2>
            <app-status-chip [tone]="s.data['status'] === 'published' ? 'green' : 'amber'">{{ s.data['status'] }}</app-status-chip>
          </header>
          <p class="muted small">{{ s.data['note'] }}</p>
          <label class="sr-only" [for]="'a-' + s.section">{{ title(s.section) }} JSON</label>
          <textarea [id]="'a-' + s.section" class="mono" rows="10" [(ngModel)]="drafts[s.section]"></textarea>
          @if (errors()[s.section]; as e) {
            <ul class="error">@for (line of e; track line) { <li>{{ line }}</li> }</ul>
          }
          <div class="actions">
            <button type="button" class="btn btn-secondary" (click)="reset(s)">Reset</button>
            <button type="button" class="btn btn-primary" (click)="save(s.section)">Save</button>
          </div>
        </section>
      }
    }
  `,
  styles: `
    .card { margin-bottom: 16px; }
    .head { display: flex; gap: 8px; align-items: center; }
    h2 { margin: 0; font-size: 1rem; }
    .small { font-size: 0.85em; }
    textarea { width: 100%; font-size: 0.85em; }
    .actions { display: flex; gap: 8px; justify-content: flex-end; margin-top: 8px; }
    .error { color: var(--danger, #b42318); margin: 6px 0 0; }
    .sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  `,
})
export class AssessmentRulesComponent {
  private readonly api = inject(PlatformApi);
  private readonly toast = inject(ToastService);

  protected drafts: Record<string, string> = {};
  protected readonly errors = signal<Record<string, string[]>>({});
  protected readonly sections = load(() => this.api.assessmentRules());

  constructor() {
    // Fill each section's editor once, from what the server holds.
    effect(() => {
      for (const s of this.sections.value() ?? []) this.drafts[s.section] ??= pretty(s.data);
    });
  }

  protected title = (id: string) => TITLES[id as SectionId] ?? id;

  protected reset(s: AssessmentSection): void {
    this.drafts[s.section] = pretty(s.data);
    this.errors.set({ ...this.errors(), [s.section]: [] });
  }

  protected save(section: string): void {
    let data: Record<string, unknown>;
    try {
      data = JSON.parse(this.drafts[section]) as Record<string, unknown>;
    } catch {
      this.errors.set({ ...this.errors(), [section]: ['Not valid JSON.'] });
      return;
    }
    this.api.saveAssessmentRules(section as SectionId, data).subscribe({
      next: (saved) => {
        this.sections.set((this.sections.value() ?? []).map((s) => (s.section === saved.section ? saved : s)));
        this.errors.set({ ...this.errors(), [section]: [] });
        this.toast.show(`${this.title(section)} saved`);
      },
      error: (e: unknown) => {
        const p: Problem = toProblem(e);
        const lines = Object.entries(p.fields).map(([k, v]) => `${k}: ${v}`);
        this.errors.set({ ...this.errors(), [section]: lines.length ? lines : [p.detail] });
      },
    });
  }
}

function pretty(data: unknown): string {
  return JSON.stringify(data, null, 2);
}
