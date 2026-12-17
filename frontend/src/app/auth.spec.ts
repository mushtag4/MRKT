import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, UrlTree, provideRouter } from '@angular/router';
import { forkJoin } from 'rxjs';
import { routes } from './app.routes';
import { authGuard, guestGuard, roleGuard } from './core/guards/auth.guards';
import { authInterceptor } from './core/interceptors/auth.interceptor';
import { AuthUser, RoleCode } from './core/models/auth.models';
import { AuthService } from './core/services/auth.service';
import { LoginComponent } from './features/login/login.component';

function _user(role: RoleCode): AuthUser {
  return {
    id: 1,
    email: `${role.toLowerCase()}@example.com`,
    username: `user_${role.toLowerCase()}`,
    is_active: true,
    roles: [role],
  };
}

describe('Phase 07 Step 5: Angular Authentication, Interceptor & Guards', () => {
  beforeEach(async () => {
    localStorage.clear();
    sessionStorage.clear();
    await TestBed.configureTestingModule({
      imports: [LoginComponent],
      providers: [
        provideRouter(routes),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    }).compileComponents();
  });

  afterEach(() => {
    TestBed.inject(HttpTestingController).verify();
  });

  it('1,3,4: login stores access/csrf in memory ONLY and never writes tokens to localStorage/sessionStorage', () => {
    const auth = TestBed.inject(AuthService);
    const httpMock = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const navSpy = vi.spyOn(router, 'navigateByUrl').mockResolvedValue(true);

    const fixture = TestBed.createComponent(LoginComponent);
    fixture.detectChanges();
    fixture.componentInstance.identifier = 'admin@example.com';
    fixture.componentInstance.password = 'StrongPass!2026';
    fixture.componentInstance.submit();

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login');
    expect(req.request.method).toBe('POST');
    expect(req.request.withCredentials).toBe(true);
    req.flush({
      access_token: 'mem-access-jwt',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'mem-csrf-tok',
      user: _user('ADMIN'),
    });

    expect(auth.isAuthenticated()).toBe(true);
    expect(auth.getAccessToken()).toBe('mem-access-jwt');
    expect(auth.getCsrfToken()).toBe('mem-csrf-tok');
    expect(navSpy).toHaveBeenCalled();

    // No tokens in localStorage or sessionStorage
    expect(JSON.stringify(localStorage)).not.toContain('mem-access-jwt');
    expect(JSON.stringify(localStorage)).not.toContain('mem-csrf-tok');
    expect(JSON.stringify(sessionStorage)).not.toContain('mem-access-jwt');
    expect(JSON.stringify(sessionStorage)).not.toContain('mem-csrf-tok');
  });

  it('1b: failed login shows Arabic error message and leaves session unauthenticated', () => {
    const auth = TestBed.inject(AuthService);
    const httpMock = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(LoginComponent);
    fixture.detectChanges();

    fixture.componentInstance.identifier = 'bad@example.com';
    fixture.componentInstance.password = 'wrong';
    fixture.componentInstance.submit();

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login');
    req.flush({ detail: 'Invalid credentials.' }, { status: 401, statusText: 'Unauthorized' });

    expect(auth.isAuthenticated()).toBe(false);
    expect(fixture.componentInstance.errorMessage()).toBe('بيانات الدخول غير صحيحة.');
  });

  it('2,5,6: restoreSession sends HttpOnly cookie + X-CSRF-Token on refresh and restores user', () => {
    const auth = TestBed.inject(AuthService);
    const httpMock = TestBed.inject(HttpTestingController);

    document.cookie = 'mrkt_csrf_token=cookie-csrf-123; path=/';
    let done = false;
    auth.restoreSession().subscribe(() => (done = true));

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/refresh');
    expect(req.request.withCredentials).toBe(true);
    expect(req.request.headers.get('X-CSRF-Token')).toBe('cookie-csrf-123');
    req.flush({
      access_token: 'restored-jwt',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'new-csrf-456',
      user: _user('OPERATOR'),
    });

    expect(done).toBe(true);
    expect(auth.isAuthenticated()).toBe(true);
    expect(auth.getAccessToken()).toBe('restored-jwt');
  });

  it('8,9: multiple concurrent 401 responses trigger ONLY ONE refresh request and retry all original requests', () => {
    const auth = TestBed.inject(AuthService);
    const http = TestBed.inject(HttpClient);
    const httpMock = TestBed.inject(HttpTestingController);

    auth.login({ identifier: 'u', password: 'p' }).subscribe();
    httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login').flush({
      access_token: 'expired-jwt',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'csrf-a',
      user: _user('ADMIN'),
    });

    let results: unknown[] = [];
    forkJoin([
      http.get('http://127.0.0.1:8000/api/v1/listings'),
      http.get('http://127.0.0.1:8000/api/v1/monitoring/overview'),
      http.get('http://127.0.0.1:8000/api/v1/opportunities/wallets'),
    ]).subscribe((res) => (results = res));

    const r1 = httpMock.expectOne('http://127.0.0.1:8000/api/v1/listings');
    const r2 = httpMock.expectOne('http://127.0.0.1:8000/api/v1/monitoring/overview');
    const r3 = httpMock.expectOne('http://127.0.0.1:8000/api/v1/opportunities/wallets');

    r1.flush({ detail: 'expired' }, { status: 401, statusText: 'Unauthorized' });
    r2.flush({ detail: 'expired' }, { status: 401, statusText: 'Unauthorized' });
    r3.flush({ detail: 'expired' }, { status: 401, statusText: 'Unauthorized' });

    // Exactly ONE refresh request must be issued
    const refreshReq = httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/refresh');
    expect(refreshReq.request.headers.get('X-CSRF-Token')).toBe('csrf-a');
    refreshReq.flush({
      access_token: 'fresh-jwt',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'csrf-b',
      user: _user('ADMIN'),
    });

    // All 3 original requests retried with fresh-jwt
    const retry1 = httpMock.expectOne('http://127.0.0.1:8000/api/v1/listings');
    const retry2 = httpMock.expectOne('http://127.0.0.1:8000/api/v1/monitoring/overview');
    const retry3 = httpMock.expectOne('http://127.0.0.1:8000/api/v1/opportunities/wallets');
    expect(retry1.request.headers.get('Authorization')).toBe('Bearer fresh-jwt');
    expect(retry2.request.headers.get('Authorization')).toBe('Bearer fresh-jwt');
    expect(retry3.request.headers.get('Authorization')).toBe('Bearer fresh-jwt');

    retry1.flush({ items: [] });
    retry2.flush({ active_listings_total: 0 });
    retry3.flush([]);
    expect(results.length).toBe(3);
  });

  it('7,10: failed refresh clears session and redirects to /login without loops', () => {
    const auth = TestBed.inject(AuthService);
    const http = TestBed.inject(HttpClient);
    const httpMock = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const navSpy = vi.spyOn(router, 'navigate').mockResolvedValue(true);

    auth.login({ identifier: 'u', password: 'p' }).subscribe();
    httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login').flush({
      access_token: 'old-jwt',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'csrf-x',
      user: _user('VIEWER'),
    });

    let failedStatus = 0;
    http.get('http://127.0.0.1:8000/api/v1/listings').subscribe({
      error: (err) => (failedStatus = err.status),
    });

    httpMock
      .expectOne('http://127.0.0.1:8000/api/v1/listings')
      .flush({ detail: 'expired' }, { status: 401, statusText: 'Unauthorized' });

    httpMock
      .expectOne('http://127.0.0.1:8000/api/v1/auth/refresh')
      .flush({ detail: 'reuse' }, { status: 401, statusText: 'Unauthorized' });

    expect(failedStatus).toBe(401);
    expect(auth.isAuthenticated()).toBe(false);
    expect(navSpy).toHaveBeenCalledWith(['/login']);
  });

  it('11,12: authGuard, guestGuard, and roleGuard enforce all four roles', () => {
    const auth = TestBed.inject(AuthService);
    const httpMock = TestBed.inject(HttpTestingController);
    const dummyRoute = {} as ActivatedRouteSnapshot;
    const dummyState = { url: '/monitoring' } as RouterStateSnapshot;

    // Unauthenticated: authGuard redirects to /login?returnUrl=/monitoring, guestGuard allows
    const unauthTree = TestBed.runInInjectionContext(() => authGuard(dummyRoute, dummyState));
    expect(unauthTree instanceof UrlTree).toBe(true);
    expect((unauthTree as UrlTree).toString()).toContain('/login');
    expect(TestBed.runInInjectionContext(() => guestGuard(dummyRoute, dummyState))).toBe(true);

    // Login as VIEWER
    auth.login({ identifier: 'v', password: 'p' }).subscribe();
    httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login').flush({
      access_token: 'v-jwt',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'v-csrf',
      user: _user('VIEWER'),
    });

    expect(TestBed.runInInjectionContext(() => authGuard(dummyRoute, dummyState))).toBe(true);
    const guestTree = TestBed.runInInjectionContext(() => guestGuard(dummyRoute, dummyState));
    expect((guestTree as UrlTree).toString()).toBe('/dashboard');

    // VIEWER blocked by roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])
    const guardFn = roleGuard(['ADMIN', 'OPERATOR', 'ANALYST']);
    const viewerBlocked = TestBed.runInInjectionContext(() => guardFn(dummyRoute, dummyState));
    expect((viewerBlocked as UrlTree).toString()).toBe('/dashboard');

    // ADMIN, OPERATOR, ANALYST allowed
    for (const role of ['ADMIN', 'OPERATOR', 'ANALYST'] as const) {
      auth.login({ identifier: role, password: 'p' }).subscribe();
      httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login').flush({
        access_token: `${role}-jwt`,
        token_type: 'bearer',
        expires_in: 900,
        csrf_token: `${role}-csrf`,
        user: _user(role),
      });
      expect(TestBed.runInInjectionContext(() => guardFn(dummyRoute, dummyState))).toBe(true);
    }
  });

  it('13: logout sends X-CSRF-Token + withCredentials, clears memory, and redirects to /login', () => {
    const auth = TestBed.inject(AuthService);
    const httpMock = TestBed.inject(HttpTestingController);
    const router = TestBed.inject(Router);
    const navSpy = vi.spyOn(router, 'navigate').mockResolvedValue(true);

    auth.login({ identifier: 'a', password: 'p' }).subscribe();
    httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/login').flush({
      access_token: 'jwt-1',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'csrf-logout',
      user: _user('ADMIN'),
    });

    auth.logout(true).subscribe();
    const outReq = httpMock.expectOne('http://127.0.0.1:8000/api/v1/auth/logout');
    expect(outReq.request.withCredentials).toBe(true);
    expect(outReq.request.headers.get('X-CSRF-Token')).toBe('csrf-logout');
    outReq.flush(null, { status: 204, statusText: 'No Content' });

    expect(auth.isAuthenticated()).toBe(false);
    expect(auth.getAccessToken()).toBeNull();
    expect(navSpy).toHaveBeenCalledWith(['/login']);
  });
});
