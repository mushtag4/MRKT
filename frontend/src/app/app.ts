import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MrktApiService } from './core/services/mrkt-api.service';
import { PreferencesService } from './core/services/preferences.service';

interface NavItem {
  path: string;
  label: string;
  short: string;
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

  readonly prefs = this.prefsService.prefs;
  readonly mobileNavOpen = signal(false);
  readonly backendOnline = signal<boolean | null>(null);

  readonly navItems: NavItem[] = [
    { path: '/dashboard', label: 'لوحة القيادة', short: 'DB' },
    { path: '/listings', label: 'إدراجات السوق', short: 'LS' },
    { path: '/floors', label: 'أقل الأسعار (Floors)', short: 'FL' },
    { path: '/comparison', label: 'المقارنة العابرة', short: 'CM' },
    { path: '/history', label: 'سجل الأسعار', short: 'PH' },
    { path: '/opportunities', label: 'محرك الفرص (Dry-run)', short: 'OP' },
    { path: '/monitoring', label: 'مراقبة المصادر', short: 'MN' },
    { path: '/settings', label: 'الإعدادات', short: 'ST' },
  ];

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
}
