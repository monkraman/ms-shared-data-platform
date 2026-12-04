import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { FieldAdmin, FieldCreate } from '../../core/api/contracts';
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
} from '../../shared/ui';

const LEVELS = ['Product', 'Passport', 'Component', 'Sales', 'Market', 'Company'] as const;
const TYPES: FieldCreate['type'][] = ['Text', 'Number', 'Code', 'List', 'Yes/No', 'Date', 'URL', 'Email'];

/** P0-1: SuperAdmin keeps the field catalogue: what is collected, at which level, and what values it accepts. */
@Component({
  selector: 'app-fields',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    FormsModule,
    PageHeaderComponent,
    DataTableComponent,
    DialogComponent,
    FormFieldComponent,
    EmptyStateComponent,
    ErrorStateComponent,
  ],
  template: `
    <app-page-header title="Fields">
      <button type="button" class="btn btn-primary" (click)="openNew()">New field</button>
    </app-page-header>

    <div class="toolbar">
      <input type="search" placeholder="Search" aria-label="Search fields" [ngModel]="q()" (ngModelChange)="q.set($event)" />
      <select aria-label="Level" [ngModel]="level()" (ngModelChange)="level.set($event)">
        <option value="">All levels</option>
        @for (l of levels; track l) { <option [value]="l">{{ l }}</option> }
      </select>
      <span class="spacer"></span>
      <span class="muted">{{ rows().length }} of {{ (fields.value() ?? []).length }}</span>
    </div>

    @if (fields.error(); as problem) {
      <app-error-state [problem]="problem" (retry)="fields.reload()" />
    } @else if (!fields.loading() && !rows().length) {
      <app-empty-state title="No fields match" />
    } @else {
      <app-data-table [columns]="columns" [rows]="rows()" [loading]="fields.loading()" [clickable]="true"
                      [trackBy]="byKey" (rowClick)="openEdit($event)">
        <ng-template #cell let-row let-key="key" let-value="value">
          @switch (key) {
            @case ('key') { <span class="mono">{{ row.key }}</span> }
            @case ('label') { <b>{{ row.label }}</b> }
            @case ('active') {
              <label class="switch" [attr.aria-label]="(row.active ? 'Retire ' : 'Bring back ') + row.key" (click)="$event.stopPropagation()">
                <input type="checkbox" [checked]="row.active" (change)="toggle(row)" />
                <span class="track" aria-hidden="true"></span>
              </label>
            }
            @default { {{ value }} }
          }
        </ng-template>
      </app-data-table>
    }

    <app-dialog [open]="dialog() !== null" [title]="dialog() === 'new' ? 'New field' : 'Field · ' + draft.key" [width]="560" (closed)="dialog.set(null)">
      <div class="form-grid">
        @if (dialog() === 'new') {
          <app-form-field label="Key" for="f-key" [error]="problem()?.fields['key']">
            <input id="f-key" class="mono" [(ngModel)]="draft.key" placeholder="recycled_cert_ref" />
          </app-form-field>
        }
        <app-form-field label="Label" for="f-label" [error]="problem()?.fields['label']">
          <input id="f-label" [(ngModel)]="draft.label" />
        </app-form-field>
        <app-form-field label="Data point" for="f-dp" [error]="problem()?.fields['dp']">
          <input id="f-dp" class="mono" [(ngModel)]="draft.dp" placeholder="DP09" />
        </app-form-field>
        <app-form-field label="Level" for="f-level" [error]="problem()?.fields['level']">
          <select id="f-level" [(ngModel)]="draft.level">
            @for (l of levels; track l) { <option [value]="l">{{ l }}</option> }
          </select>
        </app-form-field>
        <app-form-field label="Type" for="f-type">
          <select id="f-type" [(ngModel)]="draft.type">
            @for (t of types; track t) { <option [value]="t">{{ t }}</option> }
          </select>
        </app-form-field>
        <app-form-field label="Allowed values" for="f-allowed" class="wide" [error]="problem()?.fields['allowed']">
          <input id="f-allowed" [(ngModel)]="draft.allowed" placeholder="0–100, or A; B; C" />
        </app-form-field>
      </div>
      @if (problem(); as p) { @if (!hasFieldError(p)) { <p class="error">{{ p.detail }}</p> } }
      <ng-container actions>
        <button type="button" class="btn btn-secondary" (click)="dialog.set(null)">Cancel</button>
        <button type="button" class="btn btn-primary" [disabled]="!draft.label.trim() || (dialog() === 'new' && !draft.key.trim())" (click)="save()">
          {{ dialog() === 'new' ? 'Add field' : 'Save' }}
        </button>
      </ng-container>
    </app-dialog>
  `,
  styles: `
    .error { color: var(--danger, #b42318); }
  `,
})
export class FieldsComponent {
  private readonly api = inject(PlatformApi);
  private readonly toast = inject(ToastService);

  protected readonly fields = load(() => this.api.adminFields());
  protected readonly q = signal('');
  protected readonly level = signal('');
  protected readonly dialog = signal<'new' | 'edit' | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly levels = LEVELS;
  protected readonly types = TYPES;
  protected draft = blank();

  protected readonly rows = computed(() => {
    const q = this.q().trim().toLowerCase();
    const level = this.level();
    return (this.fields.value() ?? []).filter(
      (f) =>
        (!level || f.level === level) &&
        (!q || f.key.includes(q) || f.label.toLowerCase().includes(q) || (f.dp ?? '').toLowerCase().includes(q)),
    );
  });

  protected readonly columns: Column<FieldAdmin>[] = [
    { key: 'key', label: 'Key' },
    { key: 'label', label: 'Label' },
    { key: 'dp', label: 'Data point', value: (f) => f.dp ?? '' },
    { key: 'level', label: 'Level' },
    { key: 'type', label: 'Type' },
    { key: 'allowed', label: 'Allowed', value: (f) => f.allowed ?? '' },
    { key: 'active', label: 'On' },
  ];

  protected readonly byKey = (f: FieldAdmin) => f.key;
  protected hasFieldError = (p: Problem) => Object.keys(p.fields ?? {}).length > 0;

  protected openNew(): void {
    this.draft = blank();
    this.problem.set(null);
    this.dialog.set('new');
  }

  protected openEdit(f: FieldAdmin): void {
    this.draft = { key: f.key, label: f.label, dp: f.dp ?? '', level: f.level, type: f.type as FieldCreate['type'], allowed: f.allowed ?? '' };
    this.problem.set(null);
    this.dialog.set('edit');
  }

  protected save(): void {
    const d = this.draft;
    const body = {
      label: d.label.trim(),
      dp: d.dp.trim() || null,
      level: d.level,
      type: d.type,
      allowed: d.allowed.trim() || null,
    };
    this.problem.set(null);
    const call =
      this.dialog() === 'new'
        ? this.api.createField({ key: d.key.trim(), ...body })
        : this.api.updateField(d.key, body);
    call.subscribe({
      next: (saved) => {
        const list = this.fields.value() ?? [];
        this.fields.set(list.some((f) => f.key === saved.key) ? list.map((f) => (f.key === saved.key ? saved : f)) : [...list, saved]);
        this.dialog.set(null);
        this.toast.show(`${saved.key} saved`);
      },
      error: (e: unknown) => this.problem.set(toProblem(e)),
    });
  }

  protected toggle(f: FieldAdmin): void {
    this.api.updateField(f.key, { active: !f.active }).subscribe({
      next: (saved) => {
        this.fields.set((this.fields.value() ?? []).map((x) => (x.key === saved.key ? saved : x)));
        this.toast.show(`${saved.key} ${saved.active ? 'back in use' : 'retired'}`);
      },
      error: (e: unknown) => this.toast.show(toProblem(e).detail, 'error'),
    });
  }
}

function blank() {
  return { key: '', label: '', dp: '', level: 'Product' as string, type: 'Text' as FieldCreate['type'], allowed: '' };
}
