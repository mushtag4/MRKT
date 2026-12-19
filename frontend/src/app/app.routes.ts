import { Routes } from '@angular/router';
import { authGuard, guestGuard, roleGuard } from './core/guards/auth.guards';

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    redirectTo: 'dashboard',
  },
  {
    path: 'login',
    canActivate: [guestGuard],
    loadComponent: () =>
      import('./features/login/login.component').then((m) => m.LoginComponent),
  },
  {
    path: 'dashboard',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/dashboard/dashboard.component').then((m) => m.DashboardComponent),
  },
  {
    path: 'listings',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/listings/listings.component').then((m) => m.ListingsComponent),
  },
  {
    path: 'floors',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/floors/floors.component').then((m) => m.FloorsComponent),
  },
  {
    path: 'comparison',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/comparison/comparison.component').then((m) => m.ComparisonComponent),
  },
  {
    path: 'history',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/history/history.component').then((m) => m.HistoryComponent),
  },
  {
    path: 'monitoring',
    canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])],
    loadComponent: () =>
      import('./features/monitoring/monitoring.component').then((m) => m.MonitoringComponent),
  },
  {
    path: 'telegram-monitoring',
    canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])],
    loadComponent: () =>
      import('./features/telegram-monitoring/telegram-monitoring.component').then(
        (m) => m.TelegramMonitoringComponent,
      ),
  },
  {
    path: 'opportunities',
    canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])],
    loadComponent: () =>
      import('./features/opportunities/opportunities.component').then((m) => m.OpportunitiesComponent),
  },
  {
    path: 'telegram-accounts',
    canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])],
    loadComponent: () =>
      import('./features/telegram-accounts/telegram-accounts.component').then(
        (m) => m.TelegramAccountsComponent,
      ),
  },
  {
    path: 'purchases',
    canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])],
    loadComponent: () =>
      import('./features/purchases/purchases.component').then((m) => m.PurchasesComponent),
  },
  {
    path: 'kill-switch',
    canActivate: [authGuard, roleGuard(['ADMIN', 'OPERATOR', 'ANALYST'])],
    loadComponent: () =>
      import('./features/kill-switch/kill-switch.component').then((m) => m.KillSwitchComponent),
  },
  {
    path: 'settings',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/settings/settings.component').then((m) => m.SettingsComponent),
  },
  {
    path: '**',
    redirectTo: 'dashboard',
  },
];
