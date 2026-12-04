import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AdminMilestone, AdminObligation, ObligationCreate } from '../../core/api/contracts';
import { PlatformApi } from '../../core/api/platform-api';
import { Problem, toProblem } from '../../core/api/problem';
import { load } from '../../core/api/resource';
import { ToastService } from '../../core/services/toast.service';
import {
  Column,
  DataTableComponent,
  DialogComponent,
  ErrorStateComponent,
  FormFieldComponent,
  PageHeaderComponent,
  StatusChipComponent,
} from '../../shared/ui';

const MODULES = ['EPR', 'PPWR', 'DPP', 'LCA'];
const KINDS: ObligationCreate['kind'][] = ['filing', 'data', 'rule', 'review'];

/** P0-5: SuperAdmin keeps the obligation library and the horizon milestones every workspace sees. */
@Component({
  selector: 'app-obligations',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    FormsModule,
    PageHeaderComponent,
    DataTableComponent,
    StatusChipComponent,
    DialogComponent,
    FormFieldComponent,
    ErrorStateComponent,
  ],
  template: `
    <app-page-header title="Obligations and horizon">
      <button type="button" class="btn btn-secondary" (click)="openObligation(null)">New obligation</button>
      <button type="button" class="btn btn-primary" (click)="openMilestone()">New milestone</button>
    </app-page-header>

    <h2>Horizon milestones</h2>
    @if (milestones.error(); as problem) {
      <app-error-state [problem]="problem" (retry)="milestones.reload()" />
    } @else {
      <app-data-table [columns]="msColumns" [rows]="milestones.value() ?? []" [loading]="milestones.loading()" [trackBy]="byId">
        <ng-template #cell let-row let-key="key" let-value="value">
          @switch (key) {
            @case ('title') { <b>{{ row.title }}</b> }
            @case ('module') { <app-status-chip tone="blue">{{ row.module }}</app-status-chip> }
            @case ('active') {
              <label class="switch" [attr.aria-label]="(row.active ? 'Turn off ' : 'Turn on ') + row.id">
                <input type="checkbox" [checked]="row.active" (change)="toggleMilestone(row)" />
                <span class="track" aria-hidden="true"></span>
              </label>
            }
            @default { {{ value }} }
          }
        </ng-template>
      </app-data-table>
    }

    <h2>Obligations</h2>
    @if (obligations.error(); as problem) {
      <app-error-state [problem]="problem" (retry)="obligations.reload()" />
    } @else {
      <app-data-table [columns]="obColumns" [rows]="obligations.value() ?? []" [loading]="obligations.loading()"
                      [clickable]="true" [trackBy]="byId" (rowClick)="openObligation($event)">
        <ng-template #cell let-row let-key="key" let-value="value">
          @switch (key) {
            @case ('id') { <span class="mono">{{ row.id }}</span> }
            @case ('title') { <b>{{ row.title }}</b> }
            @default { {{ value }} }
          }
        </ng-template>
      </app-data-table>
    }

    <app-dialog [open]="obOpen()" [title]="obEditing ? 'Obligation · ' + ob.id : 'New obligation'" [width]="560" (closed)="obOpen.set(false)">
      <div class="form-grid">
        @if (!obEditing) {
          <app-form-field label="Id" for="o-id" [error]="problem()?.fields['id']"><input id="o-id" class="mono" [(ngModel)]="ob.id" /></app-form-field>
        }
        <app-form-field label="Regime" for="o-regime"><input id="o-regime" [(ngModel)]="ob.regime" placeholder="EPR UK" /></app-form-field>
        <app-form-field label="Kind" for="o-kind">
          <select id="o-kind" [(ngModel)]="ob.kind">@for (k of kinds; track k) { <option [value]="k">{{ k }}</option> }</select>
        </app-form-field>
        <app-form-field label="Title" for="o-title" class="wide" [error]="problem()?.fields['title']"><input id="o-title" [(ngModel)]="ob.title" /></app-form-field>
        <app-form-field label="To" for="o-to"><input id="o-to" [(ngModel)]="ob.to_whom" /></app-form-field>
        <app-form-field label="Deadline" for="o-rule"><input id="o-rule" [(ngModel)]="ob.deadline_rule" placeholder="1 Oct each year" /></app-form-field>
      </div>
      @if (problem(); as p) { <p class="error">{{ p.detail }}</p> }
      <ng-container actions>
        <button type="button" class="btn btn-secondary" (click)="obOpen.set(false)">Cancel</button>
        <button type="button" class="btn btn-primary" [disabled]="!ob.title.trim() || !ob.regime.trim() || !ob.id.trim()" (click)="saveObligation()">Save</button>
      </ng-container>
    </app-dialog>

    <app-dialog [open]="msOpen()" title="New milestone" [width]="560" (closed)="msOpen.set(false)">
      <div class="form-grid">
        <app-form-field label="Id" for="m-id" [error]="problem()?.fields['id']"><input id="m-id" class="mono" [(ngModel)]="ms.id" placeholder="ppwr-2030" /></app-form-field>
        <app-form-field label="Date" for="m-date"><input id="m-date" type="date" [(ngModel)]="ms.date" /></app-form-field>
        <app-form-field label="Title" for="m-title" class="wide"><input id="m-title" [(ngModel)]="ms.title" /></app-form-field>
        <app-form-field label="Regulation" for="m-reg"><input id="m-reg" [(ngModel)]="ms.regulation" /></app-form-field>
        <app-form-field label="Module" for="m-module">
          <select id="m-module" [(ngModel)]="ms.module">@for (m of modules; track m) { <option [value]="m">{{ m }}</option> }</select>
        </app-form-field>
        <app-form-field label="Countries" for="m-countries" [error]="problem()?.fields['countries']"><input id="m-countries" [(ngModel)]="ms.countries" placeholder="EU, UK" /></app-form-field>
        <app-form-field label="Data points" for="m-dps" [error]="problem()?.fields['data_points']"><input id="m-dps" class="mono" [(ngModel)]="ms.dataPoints" placeholder="DP09, DP26" /></app-form-field>
        <app-form-field label="Note" for="m-note" class="wide"><input id="m-note" [(ngModel)]="ms.note" /></app-form-field>
      </div>
      @if (problem(); as p) { @if (!p.fields['countries'] && !p.fields['data_points'] && !p.fields['id']) { <p class="error">{{ p.detail }}</p> } }
      <ng-container actions>
        <button type="button" class="btn btn-secondary" (click)="msOpen.set(false)">Cancel</button>
        <button type="button" class="btn btn-primary" [disabled]="!ms.id.trim() || !ms.date || !ms.title.trim()" (click)="saveMilestone()">Add milestone</button>
      </ng-container>
    </app-dialog>
  `,
  styles: `
    h2 { font-size: 1rem; margin: 20px 0 8px; }
    .error { color: var(--danger, #b42318); }
  `,
})
export class ObligationsComponent {
  private readonly api = inject(PlatformApi);
  private readonly toast = inject(ToastService);

  protected readonly obligations = load(() => this.api.adminObligations());
  protected readonly milestones = load(() => this.api.adminMilestones());
  protected readonly problem = signal<Problem | null>(null);
  protected readonly obOpen = signal(false);
  protected readonly msOpen = signal(false);
  protected readonly modules = MODULES;
  protected readonly kinds = KINDS;
  protected obEditing = false;
  protected ob = blankOb();
  protected ms = blankMs();

  protected readonly msColumns: Column<AdminMilestone>[] = [
    { key: 'date', label: 'Date' },
    { key: 'title', label: 'Milestone' },
    { key: 'regulation', label: 'Regulation' },
    { key: 'module', label: 'Module' },
    { key: 'countries', label: 'Countries', value: (m) => m.countries.join(', ') },
    { key: 'dps', label: 'Data points', value: (m) => (m.data_points ? m.data_points.join(', ') : `from ${m.dp_applies_from}`) },
    { key: 'active', label: 'On' },
  ];
  protected readonly obColumns: Column<AdminObligation>[] = [
    { key: 'id', label: 'Id' },
    { key: 'regime', label: 'Regime' },
    { key: 'kind', label: 'Kind' },
    { key: 'title', label: 'Obligation' },
    { key: 'to_whom', label: 'To' },
    { key: 'deadline_rule', label: 'Deadline' },
  ];

  protected readonly byId = (r: { id: string }) => r.id;

  protected openObligation(o: AdminObligation | null): void {
    this.problem.set(null);
    this.obEditing = !!o;
    this.ob = o
      ? { id: o.id, regime: o.regime, kind: o.kind as ObligationCreate['kind'], title: o.title, to_whom: o.to_whom, deadline_rule: o.deadline_rule }
      : blankOb();
    this.obOpen.set(true);
  }

  protected saveObligation(): void {
    const { id, ...rest } = this.ob;
    this.problem.set(null);
    const call = this.obEditing ? this.api.updateObligation(id, rest) : this.api.createObligation({ id: id.trim(), route: '', ...rest });
    call.subscribe({
      next: (saved) => {
        const list = this.obligations.value() ?? [];
        this.obligations.set(list.some((o) => o.id === saved.id) ? list.map((o) => (o.id === saved.id ? saved : o)) : [...list, saved]);
        this.obOpen.set(false);
        this.toast.show(`${saved.id} saved`);
      },
      error: (e: unknown) => this.problem.set(toProblem(e)),
    });
  }

  protected openMilestone(): void {
    this.problem.set(null);
    this.ms = blankMs();
    this.msOpen.set(true);
  }

  protected saveMilestone(): void {
    const list = (s: string) => s.split(',').map((x) => x.trim()).filter(Boolean);
    this.problem.set(null);
    this.api
      .createMilestone({
        id: this.ms.id.trim(),
        date: this.ms.date,
        title: this.ms.title.trim(),
        regulation: this.ms.regulation.trim(),
        module: this.ms.module,
        countries: list(this.ms.countries),
        data_points: list(this.ms.dataPoints),
        note: this.ms.note,
      })
      .subscribe({
        next: (saved) => {
          this.milestones.set([...(this.milestones.value() ?? []), saved].sort((a, b) => a.date.localeCompare(b.date)));
          this.msOpen.set(false);
          this.toast.show(`${saved.title} added`);
        },
        error: (e: unknown) => this.problem.set(toProblem(e)),
      });
  }

  protected toggleMilestone(m: AdminMilestone): void {
    this.api.updateMilestone(m.id, { active: !m.active }).subscribe({
      next: (saved) => {
        this.milestones.set((this.milestones.value() ?? []).map((x) => (x.id === saved.id ? saved : x)));
        this.toast.show(`${saved.title} ${saved.active ? 'on' : 'off'}`);
      },
      error: (e: unknown) => this.toast.show(toProblem(e).detail, 'error'),
    });
  }
}

function blankOb() {
  return { id: '', regime: '', kind: 'filing' as ObligationCreate['kind'], title: '', to_whom: '', deadline_rule: '' };
}

function blankMs() {
  return { id: '', date: '', title: '', regulation: '', module: 'PPWR', countries: 'EU', dataPoints: '', note: '' };
}
