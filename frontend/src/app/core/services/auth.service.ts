import { HttpBackend, HttpClient, HttpHeaders } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import {
  Observable,
  catchError,
  finalize,
  map,
  of,
  shareReplay,
  tap,
  throwError,
} from 'rxjs';
import { AuthUser, LoginRequest, RoleCode, TokenResponse } from '../models/auth.models';
import { PreferencesService } from './preferences.service';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly httpBackend = inject(HttpBackend);
  // Dedicated HttpClient bypassing interceptors to prevent circular refresh loops
  private readonly rawHttp = new HttpClient(this.httpBackend);
  private readonly prefsService = inject(PreferencesService);
  private readonly router = inject(Router);

  // Access token & CSRF token stored strictly in memory (never localStorage/sessionStorage)
  private readonly _accessToken = signal<string | null>(null);
  private readonly _csrfToken = signal<string | null>(null);
  private readonly _user = signal<AuthUser | null>(null);
  private readonly _initialized = signal(false);

  private refreshInFlight$: Observable<TokenResponse> | null = null;

  readonly user = this._user.asReadonly();
  readonly isAuthenticated = computed(() => this._accessToken() !== null && this._user() !== null);
  readonly initialized = this._initialized.asReadonly();

  private get baseUrl(): string {
    return this.prefsService.prefs().apiBaseUrl;
  }

  getAccessToken(): string | null {
    return this._accessToken();
  }

  getCsrfToken(): string | null {
    const inMem = this._csrfToken();
    if (inMem) return inMem;
    return this.readCsrfFromCookie();
  }

  hasAnyRole(allowed: readonly RoleCode[]): boolean {
    const u = this._user();
    if (!u) return false;
    return u.roles.some((r) => allowed.includes(r));
  }

  restoreSession(): Observable<void> {
    return this.refresh().pipe(
      map(() => void 0),
      catchError(() => {
        this.clearMemorySession();
        return of(void 0);
      }),
      finalize(() => this._initialized.set(true)),
    );
  }

  login(payload: LoginRequest): Observable<AuthUser> {
    return this.rawHttp
      .post<TokenResponse>(`${this.baseUrl}/auth/login`, payload, {
        withCredentials: true,
      })
      .pipe(
        tap((res) => this.applyTokenResponse(res)),
        map((res) => res.user),
      );
  }

  refresh(): Observable<TokenResponse> {
    if (this.refreshInFlight$) {
      return this.refreshInFlight$;
    }

    let headers = new HttpHeaders();
    const csrf = this.getCsrfToken();
    if (csrf) {
      headers = headers.set('X-CSRF-Token', csrf);
    }

    this.refreshInFlight$ = this.rawHttp
      .post<TokenResponse>(
        `${this.baseUrl}/auth/refresh`,
        {},
        {
          withCredentials: true,
          headers,
        },
      )
      .pipe(
        tap((res) => this.applyTokenResponse(res)),
        catchError((err) => {
          this.clearMemorySession();
          return throwError(() => err);
        }),
        finalize(() => {
          this.refreshInFlight$ = null;
        }),
        shareReplay(1),
      );

    return this.refreshInFlight$;
  }

  loadMe(): Observable<AuthUser> {
    const token = this._accessToken();
    const headers = token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : new HttpHeaders();
    return this.rawHttp
      .get<AuthUser>(`${this.baseUrl}/auth/me`, { headers, withCredentials: true })
      .pipe(tap((u) => this._user.set(u)));
  }

  logout(redirectToLogin = true): Observable<void> {
    let headers = new HttpHeaders();
    const csrf = this.getCsrfToken();
    if (csrf) {
      headers = headers.set('X-CSRF-Token', csrf);
    }

    return this.rawHttp
      .post<void>(
        `${this.baseUrl}/auth/logout`,
        {},
        {
          withCredentials: true,
          headers,
        },
      )
      .pipe(
        catchError(() => of(void 0)),
        finalize(() => {
          this.clearMemorySession();
          if (redirectToLogin) {
            void this.router.navigate(['/login']);
          }
        }),
      );
  }

  clearMemorySession(): void {
    this._accessToken.set(null);
    this._csrfToken.set(null);
    this._user.set(null);
  }

  private applyTokenResponse(res: TokenResponse): void {
    this._accessToken.set(res.access_token);
    this._csrfToken.set(res.csrf_token);
    this._user.set(res.user);
    this._initialized.set(true);
  }

  private readCsrfFromCookie(): string | null {
    try {
      const cookies = globalThis.document?.cookie;
      if (!cookies) return null;
      for (const part of cookies.split(';')) {
        const [k, ...rest] = part.trim().split('=');
        if (k === 'mrkt_csrf_token') {
          return decodeURIComponent(rest.join('='));
        }
      }
      return null;
    } catch {
      return null;
    }
  }
}
