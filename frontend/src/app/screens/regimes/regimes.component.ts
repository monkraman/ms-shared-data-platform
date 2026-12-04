import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { AdminRegime, FxDay, RateSet } from '../../core/api/contracts';
import { PlatformApi } from '../../core/api/platform-api';
import { Problem, toProblem } from '../../core/api/problem';
import { load } from '../../core/api/resource';
import { ToastService } from '../../core/services/toast.service';
import {
  DialogComponent,
  EmptyStateComponent,
  ErrorStateComponent,
  FormFieldComponent,
  PageHeaderComponent,
  StatusChipComponent,
} from '../../shared/ui';

type Tone = 'green' | 'amber' | 'red';
const RATINGS = ['Green', 'Amber', 'Red', ''] as const;

/** P0-4: SuperAdmin keeps the fee regimes, their rates per period, and the FX rates fee totals use. */
@Component({
  selector: 'app-regimes',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    FormsModule,
    DecimalPipe,
    PageHeaderComponent,
    StatusChipComponent,
    DialogComponent,
    FormFieldComponent,
    EmptyStateComponent,
    ErrorStateComponent,
  ],
  template: `
    <app-page-header title="Regimes and rates">
      <button type="button" class="btn btn-secondary" (click)="openFx()">Set FX rates</button>
    </app-page-header>

    @if (regimes.error(); as problem) {
      <app-error-state [problem]="problem" (retry)="regimes.reload()" />
    } @else if (!regimes.loading() && !(regimes.value() ?? []).length) {
      <app-empty-state title="No regimes yet">Load them once with <span class="mono">python -m app.seed regimes</span>.</app-empty-state>
    } @else {
      @for (r of regimes.value() ?? []; track r.id) {
        <section class="card regime">
          <header class="regime-head">
            <div>
              <h2>{{ r.name }} <span class="mono muted">{{ r.id }}</span></h2>
              <div class="muted">{{ r.country }} · {{ r.currency }} per {{ r.unit }} · {{ kindLabel(r.kind) }} · charges {{ r.charges }}</div>
              @if (r.source) { <div class="muted small">{{ r.source }}</div> }
            </div>
            <button type="button" class="btn btn-primary" (click)="openRates(r)">New rates</button>
          </header>
          @if (!r.rate_sets.length) {
            <p class="muted">No rates yet: fees for this regime are 0 until rates are added.</p>
          }
          @for (s of r.rate_sets.slice().reverse(); track s.id) {
            <details class="period" [open]="$first">
              <summary>
                <b>{{ s.valid_from }}</b> → {{ s.valid_to ?? 'open' }}
                <app-status-chip [tone]="statusTone(s.status)">{{ s.status }}</app-status-chip>
                @if (s.rating) { <span class="muted small">rating {{ s.rating }}</span> }
              </summary>
              @if (s.note) { <p class="muted small">{{ s.note }}</p> }
              <table class="rates">
                <thead><tr><th>Material</th>@for (k of ratingCols(s); track k) { <th>{{ k || 'Rate' }}</th> }</tr></thead>
                <tbody>
                  @for (m of materials(s); track m) {
                    <tr>
                      <td>{{ m }}</td>
                      @for (k of ratingCols(s); track k) { <td class="num">{{ s.rates[m][k] ?? '' | number: '1.0-2' }}</td> }
                    </tr>
                  }
                </tbody>
              </table>
              @if (s.modulation) {
                <p class="muted small">Modulation: @for (e of entries(s.modulation); track e[0]) { {{ e[0] }} +{{ e[1] * 100 | number: '1.0-1' }}% }</p>
              }
            </details>
          }
        </section>
      }
    }

    <section class="card">
      <h2>FX rates (per 1 EUR)</h2>
      @if (fx.value()?.length) {
        <table class="rates">
          <thead><tr><th>Date</th>@for (c of fxCurrencies(); track c) { <th>{{ c }}</th> }<th>Source</th></tr></thead>
          <tbody>
            @for (d of fx.value() ?? []; track d.on; let i = $index) {
              <tr [class.latest]="i === 0">
                <td>{{ d.on }}@if (i === 0) { <span class="muted small"> (used)</span> }</td>
                @for (c of fxCurrencies(); track c) { <td class="num">{{ d.per_eur[c] ?? '' }}</td> }
                <td class="muted small">{{ d.source }}</td>
              </tr>
            }
          </tbody>
        </table>
      } @else {
        <p class="muted">No FX rates yet.</p>
      }
    </section>

    <app-dialog [open]="!!ratesFor()" [title]="'New rates · ' + (ratesFor()?.name ?? '')" [width]="640" (closed)="ratesFor.set(null)">
      <p class="muted small">
        Rates already added never change. The open period ends on the new start date; past filings keep their rates.
      </p>
      <div class="form-grid">
        <app-form-field label="Applies from" for="rs-from" [error]="problem()?.fields['valid_from']">
          <input id="rs-from" type="date" [(ngModel)]="rates.validFrom" />
        </app-form-field>
        <app-form-field label="Status" for="rs-status">
          <select id="rs-status" [(ngModel)]="rates.status">
            <option value="published">Published</option>
            <option value="illustrative">Illustrative</option>
            <option value="indicative">Indicative</option>
            <option value="placeholder">Placeholder</option>
          </select>
        </app-form-field>
        <app-form-field label="Note" for="rs-note" class="wide">
          <input id="rs-note" [(ngModel)]="rates.note" placeholder="Where these rates come from" />
        </app-form-field>
      </div>
      <app-form-field label="Rates per material" for="rs-rates" [error]="problem()?.fields['rates']">
        <table class="rates edit">
          <thead><tr><th>Material</th>@for (k of ratingKeys; track k) { <th>{{ k || 'Unrated' }}</th> }</tr></thead>
          <tbody>
            @for (row of rates.rows; track $index) {
              <tr>
                <td><input [(ngModel)]="row.material" [attr.aria-label]="'Material ' + ($index + 1)" /></td>
                @for (k of ratingKeys; track k) {
                  <td><input type="number" min="0" [(ngModel)]="row.values[k]" [attr.aria-label]="(row.material || 'material') + ' ' + (k || 'unrated')" /></td>
                }
              </tr>
            }
          </tbody>
        </table>
      </app-form-field>
      <button type="button" class="btn btn-ghost" (click)="rates.rows.push(blankRow())">Add material</button>
      @if (problem(); as p) { @if (!p.fields['rates'] && !p.fields['valid_from']) { <p class="error">{{ p.detail }}</p> } }
      <ng-container actions>
        <button type="button" class="btn btn-secondary" (click)="ratesFor.set(null)">Cancel</button>
        <button type="button" class="btn btn-primary" [disabled]="!rates.validFrom" (click)="saveRates()">Add rates</button>
      </ng-container>
    </app-dialog>

    <app-dialog [open]="fxOpen()" title="Set FX rates" [width]="480" (closed)="fxOpen.set(false)">
      <div class="form-grid">
        <app-form-field label="Date" for="fx-on" [error]="problem()?.fields['on']">
          <input id="fx-on" type="date" [(ngModel)]="fxDraft.on" />
        </app-form-field>
        <app-form-field label="Source" for="fx-src">
          <input id="fx-src" [(ngModel)]="fxDraft.source" placeholder="ECB reference rates" />
        </app-form-field>
        @for (c of fxCurrencies(); track c) {
          @if (c !== 'EUR') {
            <app-form-field [label]="c + ' per EUR'" [for]="'fx-' + c">
              <input [id]="'fx-' + c" type="number" min="0" step="0.0001" [(ngModel)]="fxDraft.rates[c]" />
            </app-form-field>
          }
        }
      </div>
      @if (problem(); as p) { <p class="error">{{ p.fields['per_eur'] ?? (p.fields['on'] ? '' : p.detail) }}</p> }
      <ng-container actions>
        <button type="button" class="btn btn-secondary" (click)="fxOpen.set(false)">Cancel</button>
        <button type="button" class="btn btn-primary" [disabled]="!fxDraft.on" (click)="saveFx()">Save</button>
      </ng-container>
    </app-dialog>
  `,
  styles: `
    .regime { margin-bottom: 16px; }
    .regime-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
    h2 { margin: 0 0 4px; font-size: 1rem; }
    .muted { color: var(--text-muted, #667); }
    .small { font-size: 0.85em; }
    .period { margin-top: 12px; border-top: 1px solid var(--border, #e3e6ea); padding-top: 8px; }
    .period summary { cursor: pointer; display: flex; gap: 8px; align-items: center; }
    .rates { border-collapse: collapse; margin-top: 8px; }
    .rates th, .rates td { padding: 4px 10px; text-align: left; border-bottom: 1px solid var(--border, #e3e6ea); }
    .rates .num { text-align: right; font-variant-numeric: tabular-nums; }
    .rates.edit input { width: 100%; min-width: 70px; }
    .latest td { font-weight: 600; }
    .error { color: var(--danger, #b42318); }
  `,
})
export class RegimesComponent {
  private readonly api = inject(PlatformApi);
  private readonly toast = inject(ToastService);

  protected readonly regimes = load(() => this.api.adminRegimes());
  protected readonly fx = load(() => this.api.fxRates());
  protected readonly problem = signal<Problem | null>(null);
  protected readonly ratesFor = signal<AdminRegime | null>(null);
  protected readonly fxOpen = signal(false);
  protected readonly ratingKeys = RATINGS;
  protected rates = blankRates();
  protected fxDraft = { on: today(), source: '', rates: {} as Record<string, number | null> };

  /** Every currency a regime uses or a stored day has, EUR first. */
  protected readonly fxCurrencies = computed(() => {
    const set = new Set<string>(['EUR']);
    (this.regimes.value() ?? []).forEach((r) => set.add(r.currency));
    (this.fx.value() ?? []).forEach((d) => Object.keys(d.per_eur).forEach((c) => set.add(c)));
    return [...set];
  });

  protected kindLabel = (k: string) =>
    k === 'weight_rate_by_rating' ? 'rate by rating' : k === 'weight_rate_modulated' ? 'base rate + modulation' : k;
  protected statusTone = (s: string): Tone =>
    s === 'published' ? 'green' : s === 'placeholder' ? 'red' : 'amber';
  protected materials = (s: RateSet) => Object.keys(s.rates);
  protected ratingCols = (s: RateSet) => RATINGS.filter((k) => Object.values(s.rates).some((r) => k in r));
  protected entries = (o: Record<string, number>) => Object.entries(o);
  protected blankRow = () => ({ material: '', values: {} as Record<string, number | null> });

  protected openRates(r: AdminRegime): void {
    this.problem.set(null);
    const latest = r.rate_sets[r.rate_sets.length - 1];
    // Start from the latest rates, so a new period is a few edits, not a re-type.
    this.rates = blankRates();
    if (latest) {
      this.rates.rows = Object.entries(latest.rates).map(([material, byRating]) => ({
        material,
        values: { ...byRating } as Record<string, number | null>,
      }));
    }
    this.ratesFor.set(r);
  }

  protected saveRates(): void {
    const regime = this.ratesFor();
    if (!regime) return;
    const rates: Record<string, Record<string, number>> = {};
    for (const row of this.rates.rows) {
      const material = row.material.trim();
      const values = Object.fromEntries(
        Object.entries(row.values).filter(([, v]) => v !== null && v !== undefined && `${v}` !== ''),
      ) as Record<string, number>;
      if (material && Object.keys(values).length) rates[material] = values;
    }
    this.problem.set(null);
    this.api
      .addRateSet(regime.id, { valid_from: this.rates.validFrom, status: this.rates.status, note: this.rates.note, rates })
      .subscribe({
        next: (updated) => {
          this.regimes.set((this.regimes.value() ?? []).map((r) => (r.id === updated.id ? updated : r)));
          this.ratesFor.set(null);
          this.toast.show(`New ${updated.name} rates from ${this.rates.validFrom}`);
        },
        error: (e: unknown) => this.problem.set(toProblem(e)),
      });
  }

  protected openFx(): void {
    this.problem.set(null);
    const latest: FxDay | undefined = (this.fx.value() ?? [])[0];
    this.fxDraft = { on: today(), source: '', rates: { ...(latest?.per_eur ?? {}) } };
    this.fxOpen.set(true);
  }

  protected saveFx(): void {
    const perEur: Record<string, number> = { EUR: 1 };
    for (const c of this.fxCurrencies()) {
      const v = this.fxDraft.rates[c];
      if (c !== 'EUR' && v !== null && v !== undefined && `${v}` !== '') perEur[c] = Number(v);
    }
    this.problem.set(null);
    this.api.setFx({ on: this.fxDraft.on, per_eur: perEur, source: this.fxDraft.source }).subscribe({
      next: () => {
        this.fx.reload();
        this.fxOpen.set(false);
        this.toast.show(`FX rates for ${this.fxDraft.on} saved`);
      },
      error: (e: unknown) => this.problem.set(toProblem(e)),
    });
  }
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function blankRates() {
  return {
    validFrom: '',
    status: 'published' as 'published' | 'illustrative' | 'indicative' | 'placeholder',
    note: '',
    rows: [{ material: '', values: {} as Record<string, number | null> }],
  };
}
