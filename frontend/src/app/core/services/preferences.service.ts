import { Injectable, signal } from '@angular/core';
import { UiPreferences } from '../models/market.models';

const STORAGE_KEY = 'mrkt.ui.preferences.v1';

const DEFAULT_PREFERENCES: UiPreferences = {
  apiBaseUrl: '/api/v1',
  includeMock: false,
  includeStale: false,
  defaultPageSize: 20,
  compactTables: false,
  sidebarCollapsed: false,
};

@Injectable({ providedIn: 'root' })
export class PreferencesService {
  readonly prefs = signal<UiPreferences>(this.load());

  update(patch: Partial<UiPreferences>): void {
    const next: UiPreferences = {
      ...this.prefs(),
      ...patch,
    };
    if (next.apiBaseUrl) {
      next.apiBaseUrl = next.apiBaseUrl.trim().replace(/\/+$/, '');
    }
    this.prefs.set(next);
    this.save(next);
  }

  reset(): void {
    this.prefs.set({ ...DEFAULT_PREFERENCES });
    this.save(DEFAULT_PREFERENCES);
  }

  private load(): UiPreferences {
    try {
      const raw = globalThis.localStorage?.getItem(STORAGE_KEY);
      if (!raw) return { ...DEFAULT_PREFERENCES };
      const parsed = JSON.parse(raw) as Partial<UiPreferences>;
      const merged = { ...DEFAULT_PREFERENCES, ...parsed };
      if (
        merged.apiBaseUrl === 'http://127.0.0.1:8000/api/v1' ||
        merged.apiBaseUrl === 'http://localhost:8000/api/v1'
      ) {
        merged.apiBaseUrl = '/api/v1';
      }
      return merged;
    } catch {
      return { ...DEFAULT_PREFERENCES };
    }
  }

  private save(value: UiPreferences): void {
    try {
      globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify(value));
    } catch {
      // Ignore storage errors in restricted environments
    }
  }
}
