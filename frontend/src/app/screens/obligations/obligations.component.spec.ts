import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { AdminMilestone } from '../../core/api/contracts';
import { ObligationsComponent } from './obligations.component';

const ms: AdminMilestone = {
  id: 'ppwr-2026',
  date: '2026-08-12',
  title: 'PPWR applies',
  regulation: 'PPWR',
  module: 'PPWR',
  countries: ['EU'],
  data_points: null,
  dp_applies_from: '12 Aug 2026',
  note: '',
  active: true,
};

describe('ObligationsComponent', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ObligationsComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify({ ignoreCancelled: true }));

  it('lists milestones and obligations, and turns a milestone off', async () => {
    const fixture = TestBed.createComponent(ObligationsComponent);
    fixture.detectChanges();
    http.expectOne((r) => r.url.endsWith('/api/v1/admin/obligations')).flush([
      { id: 'O1', regime: 'EPR UK', kind: 'filing', title: 'Packaging data return', to_whom: 'Regulator', deadline_rule: '1 Oct', route: '', needs: [] },
    ]);
    http.expectOne((r) => r.url.endsWith('/api/v1/admin/horizon-milestones')).flush([ms]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('PPWR applies');
    expect(el.textContent).toContain('Packaging data return');

    el.querySelector<HTMLInputElement>('.switch input')!.click();
    const req = http.expectOne((r) => r.method === 'PATCH' && r.url.endsWith('/api/v1/admin/horizon-milestones/ppwr-2026'));
    expect(req.request.body).toEqual({ active: false });
    req.flush({ ...ms, active: false });
  });
});
