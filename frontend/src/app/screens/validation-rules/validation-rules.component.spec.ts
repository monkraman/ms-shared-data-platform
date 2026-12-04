import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ValidationRule } from '../../core/api/contracts';
import { ValidationRulesComponent } from './validation-rules.component';

const rule: ValidationRule = {
  code: 'V25',
  dp: 'DP09',
  name: 'Weight above zero',
  description: '',
  kind: 'range',
  on: 'component',
  field: 'weight_g',
  params: { min: 0 },
  scope: 'All 7 markets',
  severity: 'error',
  fail: null,
  tags: [],
  active: true,
};

describe('ValidationRulesComponent', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ValidationRulesComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify({ ignoreCancelled: true }));

  it('lists rules and turns one off', async () => {
    const fixture = TestBed.createComponent(ValidationRulesComponent);
    fixture.detectChanges();
    http.expectOne((r) => r.method === 'GET' && r.url.endsWith('/api/v1/admin/validation-rules')).flush([rule]);
    for (const r of http.match((r) => r.url.includes('/api/v1/admin/tenants'))) r.flush([]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Weight above zero');

    el.querySelector<HTMLInputElement>('.switch input')!.click();
    const req = http.expectOne((r) => r.method === 'PATCH' && r.url.endsWith('/api/v1/admin/validation-rules/V25'));
    expect(req.request.body).toEqual({ active: false });
    req.flush({ ...rule, active: false });
  });
});
