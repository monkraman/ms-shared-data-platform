import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RuleDryRun, ValidationRule } from '../../core/api/contracts';
import { PlatformApi } from '../../core/api/platform-api';
import { Problem, toProblem } from '../../core/api/problem';
import { load } from '../../core/api/resource';
import { ToastService } from '../../core/services/toast.service';
import {
  Column,
  DataTableComponent,
  DialogComponent,
  EmptyStateComponent,
  ErrorStateComponent,
  FormFieldComponent,
  PageHeaderComponent,
  StatusChipComponent,
} from '../../shared/ui';

/** P0-3: SuperAdmin keeps the validation standard (V codes): what each rule checks, how hard, and on what. */
@Component({
  selector: 'app-validation-rules',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    FormsModule,
    PageHeaderComponent,
    DataTableComponent,
    StatusChipComponent,
    DialogComponent,
    FormFieldComponent,
    EmptyStateComponent,
    ErrorStateComponent,
  ],
  template: `
    <app-page-header title="Validation rules" />

    <div class="toolbar">
      <input type="search" placeholder="Search" aria-label="Search rules" [ngModel]="q()" (ngModelChange)="q.set($event)" />
      <span class="spacer"></span>
      <span class="muted">{{ rows().length }} of {{ (rules.value() ?? []).length }}</span>
    </div>

    @if (rules.error(); as problem) {
      <app-error-state [problem]="problem" (retry)="rules.reload()" />
    } @else if (!rules.loading() && !rows().length) {
      <app-empty-state title="No rules match" />
    } @else {
      <app-data-table [columns]="columns" [rows]="rows()" [loading]="rules.loading()" [clickable]="true"
                      [trackBy]="byCode" (rowClick)="open($event)">
        <ng-template #cell let-row let-key="key" let-value="value">
          @switch (key) {
            @case ('code') { <span class="mono">{{ row.code }}</span> }
            @case ('name') { <b>{{ row.name }}</b> }
            @case ('severity') {
              <app-status-chip [tone]="row.severity === 'error' ? 'red' : 'amber'">{{ row.severity }}</app-status-chip>
            }
            @case ('active') {
              <label class="switch" [attr.aria-label]="(row.active ? 'Turn off ' : 'Turn on ') + row.code" (click)="$event.stopPropagation()">
                <input type="checkbox" [checked]="row.active" (change)="toggle(row)" />
                <span class="track" aria-hidden="true"></span>
              </label>
            }
            @default { {{ value }} }
          }
        </ng-template>
      </app-data-table>
    }

    <app-dialog [open]="!!selected()" [title]="selected() ? selected()!.code + ' · ' + selected()!.name : ''" [width]="640" (closed)="selected.set(null)">
      @if (selected(); as r) {
        @if (r.description) { <p class="muted">{{ r.description }}</p> }
        <div class="form-grid">
          <app-form-field label="Name" for="v-name" class="wide" [error]="problem()?.fields['name']">
            <input id="v-name" [(ngModel)]="draft.name" />
          </app-form-field>
          <app-form-field label="Severity" for="v-sev">
            <select id="v-sev" [(ngModel)]="draft.severity">
              <option value="error">Error</option>
              <option value="warning">Warning</option>
            </select>
          </app-form-field>
          <app-form-field label="Scope" for="v-scope">
            <input id="v-scope" [(ngModel)]="draft.scope" />
          </app-form-field>
          <app-form-field label="Parameters (JSON)" for="v-params" class="wide" [error]="problem()?.fields['params'] || paramsError()">
            <textarea id="v-params" rows="4" class="mono" [(ngModel)]="draft.params"></textarea>
          </app-form-field>
        </div>
        <div class="muted small">Check {{ r.kind }} on {{ r.on }}.{{ r.field }}@if (r.dp) { · {{ r.dp }} }</div>

        <div class="section-label">Try on a workspace</div>
        <div class="toolbar">
          <select aria-label="Workspace" [(ngModel)]="tenantId">
            @for (w of workspaces.value() ?? []; track w.id) { <option [value]="w.id">{{ w.name }}</option> }
          </select>
          <button type="button" class="btn btn-secondary" [disabled]="!tenantId || testing()" (click)="test(r)">Test</button>
        </div>
        @if (dryRun(); as d) {
          <p><b>{{ d.findings_count }}</b> {{ d.findings_count === 1 ? 'finding' : 'findings' }}</p>
          @if (d.findings.length) {
            <table class="findings">
              <thead><tr><th>Market</th><th>SKU</th><th>Record</th><th>Value</th><th>Message</th></tr></thead>
              <tbody>
                @for (f of d.findings.slice(0, 20); track $index) {
                  <tr><td>{{ f['market'] }}</td><td class="mono">{{ f['sku'] }}</td><td class="mono">{{ f['rid'] }}</td><td>{{ f['value'] }}</td><td>{{ f['msg'] }}</td></tr>
                }
              </tbody>
            </table>
          }
        }
        @if (problem(); as p) { @if (!p.fields['name'] && !p.fields['params']) { <p class="error">{{ p.detail }}</p> } }
      }
      <ng-container actions>
        <button type="button" class="btn btn-secondary" (click)="selected.set(null)">Cancel</button>
        <button type="button" class="btn btn-primary" [disabled]="!draft.name.trim() || !!paramsError()" (click)="save()">Save</button>
      </ng-container>
    </app-dialog>
  `,
  styles: `
    .small { font-size: 0.85em; }
    .error { color: var(--danger, #b42318); }
    textarea { width: 100%; }
    .findings { border-collapse: collapse; width: 100%; font-size: 0.9em; }
    .findings th, .findings td { padding: 4px 8px; text-align: left; border-bottom: 1px solid var(--border, #e3e6ea); }
  `,
})
export class ValidationRulesComponent {
  private readonly api = inject(PlatformApi);
  private readonly toast = inject(ToastService);

  protected readonly rules = load(() => this.api.validationRules());
  protected readonly workspaces = load(() => this.api.workspaces());
  protected readonly q = signal('');
  protected readonly selected = signal<ValidationRule | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly dryRun = signal<RuleDryRun | null>(null);
  protected readonly testing = signal(false);
  protected draft = { name: '', severity: 'error', scope: '', params: '{}' };
  protected tenantId = '';

  protected readonly rows = computed(() => {
    const q = this.q().trim().toLowerCase();
    return (this.rules.value() ?? []).filter(
      (r) => !q || [r.code, r.name, r.field, r.dp, r.kind].some((v) => (v ?? '').toLowerCase().includes(q)),
    );
  });

  protected readonly columns: Column<ValidationRule>[] = [
    { key: 'code', label: 'Rule' },
    { key: 'name', label: 'Name' },
    { key: 'dp', label: 'Data point' },
    { key: 'field', label: 'Field', value: (r) => `${r.on}.${r.field}` },
    { key: 'kind', label: 'Check' },
    { key: 'severity', label: 'Severity' },
    { key: 'scope', label: 'Scope' },
    { key: 'active', label: 'On' },
  ];

  protected readonly byCode = (r: ValidationRule) => r.code;

  protected paramsError(): string {
    try {
      const v: unknown = JSON.parse(this.draft.params || '{}');
      return v && typeof v === 'object' && !Array.isArray(v) ? '' : 'Give a JSON object.';
    } catch {
      return 'Not valid JSON.';
    }
  }

  protected open(r: ValidationRule): void {
    this.draft = { name: r.name, severity: r.severity, scope: r.scope, params: JSON.stringify(r.params ?? {}, null, 2) };
    this.problem.set(null);
    this.dryRun.set(null);
    this.tenantId = this.tenantId || (this.workspaces.value() ?? [])[0]?.id || '';
    this.selected.set(r);
  }

  protected save(): void {
    const r = this.selected();
    if (!r) return;
    this.problem.set(null);
    this.api
      .updateValidationRule(r.code, {
        name: this.draft.name.trim(),
        severity: this.draft.severity,
        scope: this.draft.scope,
        params: JSON.parse(this.draft.params || '{}') as Record<string, unknown>,
      })
      .subscribe({
        next: (saved) => {
          this.replace(saved);
          this.selected.set(null);
          this.toast.show(`${saved.code} saved`);
        },
        error: (e: unknown) => this.problem.set(toProblem(e)),
      });
  }

  protected test(r: ValidationRule): void {
    this.testing.set(true);
    this.problem.set(null);
    this.api.testValidationRule(r.code, this.tenantId).subscribe({
      next: (d) => {
        this.dryRun.set(d);
        this.testing.set(false);
      },
      error: (e: unknown) => {
        this.problem.set(toProblem(e));
        this.testing.set(false);
      },
    });
  }

  protected toggle(r: ValidationRule): void {
    this.api.updateValidationRule(r.code, { active: !r.active }).subscribe({
      next: (saved) => {
        this.replace(saved);
        this.toast.show(`${saved.code} ${saved.active ? 'on' : 'off'}`);
      },
      error: (e: unknown) => this.toast.show(toProblem(e).detail, 'error'),
    });
  }

  private replace(saved: ValidationRule): void {
    this.rules.set((this.rules.value() ?? []).map((x) => (x.code === saved.code ? saved : x)));
  }
}
