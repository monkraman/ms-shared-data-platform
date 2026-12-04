import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { AdminRegime } from '../../core/api/contracts';
import { RegimesComponent } from './regimes.component';

const uk: AdminRegime = {
  id: 'epr-uk',
  name: 'EPR UK',
  country: 'UK',
  module: 'EPR',
  currency: 'GBP',
  kind: 'weight_rate_by_rating',
  unit: 'tonne',
  rating: 'uk',
  charges: 'household',
  source: 'DEFRA',
  sort: 0,
  rate_sets: [
    {
      id: 's1',
      valid_from: '2025-04-01',
      valid_to: '2026-04-01',
      status: 'published',
      note: '',
      rates: { Plastic: { '': 423 } },
      modulation: null,
      rating: null,
    },
    {
      id: 's2',
      valid_from: '2026-04-01',
      valid_to: null,
      status: 'illustrative',
      note: 'Year 2',
      rates: { Plastic: { Green: 415, Amber: 455, Red: 545 } },
      modulation: null,
      rating: null,
    },
  ],
};

describe('RegimesComponent', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [RegimesComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify({ ignoreCancelled: true }));

  async function render() {
    const fixture = TestBed.createComponent(RegimesComponent);
    fixture.detectChanges();
    http.expectOne((r) => r.method === 'GET' && r.url.endsWith('/api/v1/admin/regimes')).flush([uk]);
    http
      .expectOne((r) => r.method === 'GET' && r.url.endsWith('/api/v1/admin/fx-rates'))
      .flush([{ on: '2026-11-11', per_eur: { EUR: 1, GBP: 0.86 }, source: 'ECB' }]);
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture;
  }

  it('shows each regime with its periods, newest first', async () => {
    const el = (await render()).nativeElement as HTMLElement;
    expect(el.querySelector('.regime h2')?.textContent).toContain('EPR UK');
    const periods = [...el.querySelectorAll('.period summary b')].map((b) => b.textContent?.trim());
    expect(periods).toEqual(['2026-04-01', '2025-04-01']);
    expect(el.textContent).toContain('0.86');
  });

  it('adds a rate set starting from the latest rates', async () => {
    const fixture = await render();
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('.regime-head .btn-primary')!.click();
    fixture.detectChanges();
    await fixture.whenStable();
    const from = el.querySelector<HTMLInputElement>('#rs-from')!;
    from.value = '2027-04-01';
    from.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    const add = [...el.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent?.trim() === 'Add rates')!;
    add.click();
    const req = http.expectOne((r) => r.method === 'POST' && r.url.endsWith('/api/v1/admin/regimes/epr-uk/rate-sets'));
    expect(req.request.body.valid_from).toBe('2027-04-01');
    expect(req.request.body.rates).toEqual({ Plastic: { Green: 415, Amber: 455, Red: 545 } });
    req.flush(uk);
  });
});
