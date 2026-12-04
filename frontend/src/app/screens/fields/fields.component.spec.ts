import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { FieldAdmin } from '../../core/api/contracts';
import { FieldsComponent } from './fields.component';

const f = (over: Partial<FieldAdmin> = {}): FieldAdmin => ({
  key: 'weight_g',
  label: 'Weight (g)',
  dp: 'DP09',
  level: 'Component',
  type: 'Number',
  allowed: '>0',
  active: true,
  ...over,
});

describe('FieldsComponent', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [FieldsComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify({ ignoreCancelled: true }));

  it('lists fields and retires one with its switch', async () => {
    const fixture = TestBed.createComponent(FieldsComponent);
    fixture.detectChanges();
    http.expectOne((r) => r.method === 'GET' && r.url.endsWith('/api/v1/admin/fields')).flush([f(), f({ key: 'gtin', label: 'GTIN', level: 'Product' })]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Weight (g)');
    expect(el.textContent).toContain('GTIN');

    el.querySelector<HTMLInputElement>('.switch input')!.click();
    const req = http.expectOne((r) => r.method === 'PATCH' && r.url.includes('/api/v1/admin/fields/'));
    expect(req.request.body).toEqual({ active: false });
    req.flush(f({ active: false }));
  });
});
