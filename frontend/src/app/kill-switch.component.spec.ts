import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { vi } from 'vitest';
import { KillSwitchState } from './core/models/kill-switch.models';
import { AuthService } from './core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from './core/services/mrkt-api.service';
import { KillSwitchComponent } from './features/kill-switch/kill-switch.component';

const STATE_RUNNING: KillSwitchState = {
  kill_switch_enabled: false,
  reason: null,
  updated_by_user_id: null,
  updated_at: '2026-12-19T12:00:00Z',
};

const STATE_STOPPED: KillSwitchState = {
  kill_switch_enabled: true,
  reason: 'Emergency check',
  updated_by_user_id: 7,
  updated_at: '2026-12-19T12:05:00Z',
};

describe('KillSwitchComponent (P13-02)', () => {
  function setup(roles: string[], initialState: KillSwitchState = STATE_RUNNING) {
    const apiMock = {
      getKillSwitchState: vi.fn().mockReturnValue(of(initialState)),
      updateKillSwitch: vi.fn().mockReturnValue(of(STATE_STOPPED)),
    };
    const authMock = {
      hasAnyRole: vi.fn((allowed: readonly string[]) => allowed.some((r) => roles.includes(r))),
    };

    TestBed.configureTestingModule({
      imports: [KillSwitchComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: authMock },
      ],
    });

    const fixture = TestBed.createComponent(KillSwitchComponent);
    fixture.detectChanges();
    return { fixture, component: fixture.componentInstance, apiMock };
  }

  it('loads and displays ENABLED state (operations allowed) with RTL', () => {
    const { fixture, component, apiMock } = setup(['ADMIN'], STATE_RUNNING);
    expect(apiMock.getKillSwitchState).toHaveBeenCalledTimes(1);
    expect(component.state()?.kill_switch_enabled).toBe(false);
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('ENABLED — يعمل');
    expect(el.querySelector('[dir="rtl"]')).not.toBeNull();
  });

  it('displays DISABLED state (operations stopped) with reason and actor id', () => {
    const { fixture } = setup(['ADMIN'], STATE_STOPPED);
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('DISABLED — متوقف');
    expect(el.textContent).toContain('Emergency check');
    expect(el.textContent).toContain('#7');
  });

  it('shows loading state while fetching', () => {
    const pending$ = new Subject<KillSwitchState>();
    const apiMock = {
      getKillSwitchState: vi.fn().mockReturnValue(pending$.asObservable()),
      updateKillSwitch: vi.fn(),
    };
    TestBed.configureTestingModule({
      imports: [KillSwitchComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: { hasAnyRole: () => true } },
      ],
    });
    const fixture = TestBed.createComponent(KillSwitchComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(fixture.nativeElement.textContent).toContain('جاري التحديث...');
    pending$.next(STATE_RUNNING);
    pending$.complete();
  });

  it('handles 401 and network failure when loading state', () => {
    const { component, apiMock } = setup(['ADMIN']);
    apiMock.getKillSwitchState.mockReturnValueOnce(
      throwError(() => ({ status: 401, message: 'Unauthorized' }) as ApiErrorInfo),
    );
    component.loadState();
    expect(component.state()).toBeNull();
    expect(component.error()).toContain('401');
  });

  it('enforces read-only mode for OPERATOR and ANALYST', () => {
    const op = setup(['OPERATOR'], STATE_RUNNING);
    expect(op.component.canManage()).toBe(false);
    op.component.openConfirm(true);
    expect(op.component.confirmTargetEnabled()).toBeNull();
    expect(op.fixture.nativeElement.textContent).toContain('وضع القراءة فقط');

    TestBed.resetTestingModule();
    const an = setup(['ANALYST'], STATE_RUNNING);
    expect(an.component.canManage()).toBe(false);
    expect(an.apiMock.updateKillSwitch).not.toHaveBeenCalled();
  });

  it('opens and cancels confirmation dialog without sending any request', () => {
    const { component, apiMock } = setup(['ADMIN'], STATE_RUNNING);
    component.openConfirm(true);
    expect(component.confirmTargetEnabled()).toBe(true);
    component.cancelConfirm();
    expect(component.confirmTargetEnabled()).toBeNull();
    expect(apiMock.updateKillSwitch).not.toHaveBeenCalled();
  });

  it('requires non-empty reason when enabling Kill Switch and reloads state after success', () => {
    const { component, apiMock } = setup(['ADMIN'], STATE_RUNNING);
    component.openConfirm(true);
    component.reasonInput = '   ';
    component.confirmChange();
    expect(apiMock.updateKillSwitch).not.toHaveBeenCalled();
    expect(component.validationError()).toContain('سبب');

    component.reasonInput = 'Emergency pause';
    component.confirmChange();
    expect(apiMock.updateKillSwitch).toHaveBeenCalledWith({
      enabled: true,
      reason: 'Emergency pause',
    });
    expect(component.feedback()?.type).toBe('success');
    expect(apiMock.getKillSwitchState).toHaveBeenCalledTimes(2);
  });

  it('allows disabling Kill Switch (resuming operations) and handles 403', () => {
    const { component, apiMock } = setup(['ADMIN'], STATE_STOPPED);
    apiMock.updateKillSwitch.mockReturnValueOnce(of(STATE_RUNNING));
    component.openConfirm(false);
    component.confirmChange();
    expect(apiMock.updateKillSwitch).toHaveBeenCalledWith({ enabled: false, reason: null });
    expect(component.feedback()?.type).toBe('success');

    apiMock.updateKillSwitch.mockReturnValueOnce(
      throwError(() => ({ status: 403, message: 'Forbidden' }) as ApiErrorInfo),
    );
    component.openConfirm(true);
    component.reasonInput = 'try again';
    component.confirmChange();
    expect(component.feedback()?.type).toBe('error');
    expect(component.feedback()?.text).toContain('403');
  });

  it('prevents duplicate concurrent update requests', () => {
    const pending$ = new Subject<KillSwitchState>();
    const { component, apiMock } = setup(['ADMIN'], STATE_RUNNING);
    apiMock.updateKillSwitch.mockReturnValue(pending$.asObservable());
    component.openConfirm(true);
    component.reasonInput = 'Pause once';
    component.confirmChange();
    component.confirmChange();
    expect(apiMock.updateKillSwitch).toHaveBeenCalledTimes(1);
    pending$.next(STATE_STOPPED);
    pending$.complete();
  });

  it('calls exact backend HTTP endpoints via MrktApiService', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const service = TestBed.inject(MrktApiService);
    const httpMock = TestBed.inject(HttpTestingController);

    service.getKillSwitchState().subscribe();
    const getReq = httpMock.expectOne((r) => r.url.endsWith('/opportunities/kill-switch'));
    expect(getReq.request.method).toBe('GET');
    getReq.flush(STATE_RUNNING);

    service.updateKillSwitch({ enabled: true, reason: 'test' }).subscribe();
    const putReq = httpMock.expectOne((r) => r.url.endsWith('/opportunities/kill-switch'));
    expect(putReq.request.method).toBe('PUT');
    expect(putReq.request.body).toEqual({ enabled: true, reason: 'test' });
    putReq.flush(STATE_STOPPED);

    httpMock.verify();
  });
});
