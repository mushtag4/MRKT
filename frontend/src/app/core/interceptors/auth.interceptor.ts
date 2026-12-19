import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, switchMap, throwError } from 'rxjs';
import { AuthService } from '../services/auth.service';
import { PreferencesService } from '../services/preferences.service';

const AUTH_SKIP_PATHS = ['/auth/login', '/auth/refresh', '/auth/logout', '/health'];

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const prefs = inject(PreferencesService);
  const router = inject(Router);

  const apiBase = prefs.prefs().apiBaseUrl;
  if (!req.url.startsWith(apiBase)) {
    return next(req);
  }

  const apiPath = req.url.slice(apiBase.length).split('?')[0];
  const isAuthBypass = AUTH_SKIP_PATHS.includes(apiPath);
  const token = auth.getAccessToken();

  let outReq = req.clone({ withCredentials: true });
  if (token && !isAuthBypass) {
    outReq = outReq.clone({
      setHeaders: {
        Authorization: `Bearer ${token}`,
      },
    });
  }

  return next(outReq).pipe(
    catchError((err: unknown) => {
      if (
        err instanceof HttpErrorResponse &&
        err.status === 401 &&
        !isAuthBypass
      ) {
        return auth.refresh().pipe(
          switchMap((res) => {
            const retried = req.clone({
              withCredentials: true,
              setHeaders: {
                Authorization: `Bearer ${res.access_token}`,
              },
            });
            return next(retried);
          }),
          catchError((refreshErr) => {
            auth.clearMemorySession();
            void router.navigate(['/login']);
            return throwError(() => refreshErr);
          }),
        );
      }
      return throwError(() => err);
    }),
  );
};
