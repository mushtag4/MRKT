import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    redirectTo: 'dashboard',
  },
  {
    path: 'dashboard',
    loadComponent: () =>
      import('./features/dashboard/dashboard.component').then((m) => m.DashboardComponent),
  },
  {
    path: 'listings',
    loadComponent: () =>
      import('./features/listings/listings.component').then((m) => m.ListingsComponent),
  },
  {
    path: 'floors',
    loadComponent: () =>
      import('./features/floors/floors.component').then((m) => m.FloorsComponent),
  },
  {
    path: 'comparison',
    loadComponent: () =>
      import('./features/comparison/comparison.component').then((m) => m.ComparisonComponent),
  },
  {
    path: 'history',
    loadComponent: () =>
      import('./features/history/history.component').then((m) => m.HistoryComponent),
  },
  {
    path: 'monitoring',
    loadComponent: () =>
      import('./features/monitoring/monitoring.component').then((m) => m.MonitoringComponent),
  },
  {
    path: 'opportunities',
    loadComponent: () =>
      import('./features/opportunities/opportunities.component').then((m) => m.OpportunitiesComponent),
  },
  {
    path: 'settings',
    loadComponent: () =>
      import('./features/settings/settings.component').then((m) => m.SettingsComponent),
  },
  {
    path: '**',
    redirectTo: 'dashboard',
  },
];
