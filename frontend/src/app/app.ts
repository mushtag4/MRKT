import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { RoleCode } from './core/models/auth.models';
import { AuthService } from './core/services/auth.service';
import { MrktApiService } from './core/services/mrkt-api.service';
import { PreferencesService } from './core/services/preferences.service';

interface NavItem {
  path: string;
  label: string;
  short: string;
  allowedRoles?: readonly RoleCode[];
}

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);
  readonly auth = inject(AuthService);

  readonly prefs = this.prefsService.prefs;
  readonly mobileNavOpen = signal(false);
  readonly backendOnline = signal<boolean | null>(null);

  private readonly allNavItems: NavItem[] = [
    { path: '/dashboard', label: 'لوحة القيادة', short: 'DB' },
    { path: '/listings', label: 'إدراجات السوق', short: 'LS' },
    { path: '/floors', label: 'أقل الأسعار (Floors)', short: 'FL' },
    { path: '/comparison', label: 'المقارنة العابرة', short: 'CM' },
    { path: '/history', label: 'سجل الأسعار', short: 'PH' },
    {
      path: '/opportunities',
      label: 'قواعد الاقتناص والفرص',
      short: 'OP',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/telegram-accounts',
      label: 'حسابات Telegram',
      short: 'TA',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/purchases',
      label: 'المشتريات والملكية',
      short: 'PR',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/monitoring',
      label: 'مراقبة المصادر',
      short: 'MN',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/telegram-monitoring',
      label: 'مراقبة سوق Telegram',
      short: 'TG',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/kill-switch',
      label: 'إيقاف الطوارئ',
      short: 'KS',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    { path: '/settings', label: 'الإعدادات', short: 'ST' },
  ];

  readonly visibleNavItems = computed(() =>
    this.allNavItems.filter(
      (item) => !item.allowedRoles || this.auth.hasAnyRole(item.allowedRoles),
    ),
  );

  ngOnInit(): void {
    this.checkHealth();
  }

  toggleSidebar(): void {
    this.prefsService.update({ sidebarCollapsed: !this.prefs().sidebarCollapsed });
  }

  toggleMobileNav(): void {
    this.mobileNavOpen.set(!this.mobileNavOpen());
  }

  closeMobileNav(): void {
    this.mobileNavOpen.set(false);
  }

  checkHealth(): void {
    this.api.getHealth().subscribe({
      next: () => this.backendOnline.set(true),
      error: () => this.backendOnline.set(false),
    });
  }

  logout(): void {
    this.auth.logout(true).subscribe();
  }
}
