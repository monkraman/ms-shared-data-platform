import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { AssessmentRulesComponent } from './assessment-rules.component';

describe('AssessmentRulesComponent', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [AssessmentRulesComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify({ ignoreCancelled: true }));

  it('shows each section and saves it whole', async () => {
    const fixture = TestBed.createComponent(AssessmentRulesComponent);
    fixture.detectChanges();
    const data = { status: 'published', note: 'From 2030', other: 35 };
    http.expectOne((r) => r.url.endsWith('/api/v1/admin/assessment-rules')).flush([{ section: 'recycled_content', data }]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Recycled content 2030');
    expect(el.querySelector('textarea')!.value).toContain('"other": 35');

    [...el.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent?.trim() === 'Save')!.click();
    const req = http.expectOne((r) => r.method === 'PUT' && r.url.endsWith('/api/v1/admin/assessment-rules/recycled_content'));
    expect(req.request.body).toEqual(data);
    req.flush({ section: 'recycled_content', data });
  });
});
