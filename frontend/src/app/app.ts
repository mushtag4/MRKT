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
  group: 'daily' | 'market' | 'admin';
  allowedRoles?: readonly RoleCode[];
}

interface NavGroup {
  key: 'daily' | 'market' | 'admin';
  title: string;
  items: NavItem[];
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
    // Daily Operations
    { path: '/dashboard', label: 'لوحة القيادة', short: 'DB', group: 'daily' },
    {
      path: '/opportunities',
      label: 'الاقتناص والفرص',
      short: 'OP',
      group: 'daily',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/telegram-accounts',
      label: 'حسابات Telegram',
      short: 'TA',
      group: 'daily',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/purchases',
      label: 'المشتريات والملكية',
      short: 'PR',
      group: 'daily',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    // Market Discovery
    { path: '/listings', label: 'عروض السوق', short: 'LS', group: 'market' },
    { path: '/floors', label: 'أقل الأسعار', short: 'FL', group: 'market' },
    { path: '/comparison', label: 'مقارنة الأسعار', short: 'CM', group: 'market' },
    { path: '/history', label: 'سجل الأسعار', short: 'PH', group: 'market' },
    // Administration & Monitoring
    {
      path: '/telegram-monitoring',
      label: 'مراقبة سوق Telegram',
      short: 'TG',
      group: 'admin',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/monitoring',
      label: 'مراقبة المصادر',
      short: 'MN',
      group: 'admin',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    {
      path: '/kill-switch',
      label: 'إيقاف الطوارئ',
      short: 'KS',
      group: 'admin',
      allowedRoles: ['ADMIN', 'OPERATOR', 'ANALYST'],
    },
    { path: '/settings', label: 'الإعدادات', short: 'ST', group: 'admin' },
  ];

  readonly visibleNavItems = computed(() =>
    this.allNavItems.filter(
      (item) => !item.allowedRoles || this.auth.hasAnyRole(item.allowedRoles),
    ),
  );

  readonly visibleNavGroups = computed<NavGroup[]>(() => {
    const items = this.visibleNavItems();
    const defs: Array<{ key: 'daily' | 'market' | 'admin'; title: string }> = [
      { key: 'daily', title: 'العمليات اليومية' },
      { key: 'market', title: 'استكشاف السوق' },
      { key: 'admin', title: 'الإدارة والمراقبة' },
    ];
    return defs
      .map((d) => ({
        key: d.key,
        title: d.title,
        items: items.filter((it) => it.group === d.key),
      }))
      .filter((g) => g.items.length > 0);
  });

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

  roleLabel(roles: readonly RoleCode[]): string {
    const map: Record<RoleCode, string> = {
      ADMIN: 'مدير النظام',
      OPERATOR: 'مشغّل',
      ANALYST: 'محلّل',
      VIEWER: 'مشاهد',
    };
    return roles.map((r) => map[r] ?? r).join('، ');
  }
}
