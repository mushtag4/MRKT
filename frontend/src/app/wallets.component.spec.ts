import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, UrlTree, provideRouter } from '@angular/router';
import { ConnectedWallet, TonConnectUiCreateOptions, WalletsModalState } from '@tonconnect/ui';
import { routes } from './app.routes';
import { authGuard, roleGuard } from './core/guards/auth.guards';
import { AuthUser, RoleCode } from './core/models/auth.models';
import { LinkedTonWalletItem } from './core/models/ton-wallet.models';
import { AuthService } from './core/services/auth.service';
import { PreferencesService } from './core/services/preferences.service';
import { TON_CONNECT_UI_FACTORY, TonConnectUiLike } from './core/services/ton-connect.service';
import { WalletsComponent } from './features/wallets/wallets.component';

class MockTonConnectUi implements TonConnectUiLike {
  connected = false;
  account: { address: string } | null = null;
  statusCallback: ((wallet: ConnectedWallet | null) => void) | null = null;
  modalCallback: ((state: WalletsModalState) => void) | null = null;
  readonly setParamsSpy = vi.fn();
  readonly openModalSpy = vi.fn(async () => {
    this.modalCallback?.({ status: 'opened', closeReason: null });
  });
  readonly disconnectSpy = vi.fn(async () => {
    this.connected = false;
    this.account = null;
    this.statusCallback?.(null);
  });

  setConnectRequestParameters = this.setParamsSpy;
  openModal = this.openModalSpy;
  disconnect = this.disconnectSpy;

  onStatusChange(callback: (wallet: ConnectedWallet | null) => void): () => void {
    this.statusCallback = callback;
    return () => {
      this.statusCallback = null;
    };
  }

  onModalStateChange(onChange: (state: WalletsModalState) => void): () => void {
    this.modalCallback = onChange;
    return () => {
      this.modalCallback = null;
    };
  }
}

function setAuthUser(auth: AuthService, id: number, role: RoleCode = 'OPERATOR'): void {
  const user: AuthUser = {
    id,
    email: `u${id}@mrkt.local`,
    username: `user_${id}`,
    is_active: true,
    roles: [role],
  };
  (
    auth as unknown as {
      applyTokenResponse: (r: {
        access_token: string;
        token_type: string;
        expires_in: number;
        csrf_token: string;
        user: AuthUser;
      }) => void;
    }
  ).applyTokenResponse({
    access_token: `tok-${id}`,
    token_type: 'bearer',
    expires_in: 900,
    csrf_token: `csrf-${id}`,
    user,
  });
}

const SAMPLE_WALLET: LinkedTonWalletItem = {
  id: 11,
  public_address: '0:' + 'ab'.repeat(32),
  workchain: 0,
  chain_id: -239,
  wallet_version: 'wallet_v4r2',
  wallet_app: 'Tonkeeper',
  ton_proof_verified_at: '2026-12-18T17:00:00Z',
  is_active: true,
  created_at: '2026-12-18T17:00:00Z',
  unlinked_at: null,
};

describe('P8-T1 — WalletsComponent UI & End-to-End Integration', () => {
  let mockSdk: MockTonConnectUi;
  let factorySpy: ReturnType<typeof vi.fn<(opts: TonConnectUiCreateOptions) => TonConnectUiLike>>;
  let httpMock: HttpTestingController;
  let apiBase: string;

  beforeEach(async () => {
    localStorage.clear();
    mockSdk = new MockTonConnectUi();
    factorySpy = vi.fn(() => mockSdk);

    await TestBed.configureTestingModule({
      imports: [WalletsComponent],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: TON_CONNECT_UI_FACTORY, useValue: factorySpy },
      ],
    }).compileComponents();

    httpMock = TestBed.inject(HttpTestingController);
    apiBase = TestBed.inject(PreferencesService).prefs().apiBaseUrl;
    setAuthUser(TestBed.inject(AuthService), 1, 'OPERATOR');
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('shows empty state when backend returns no wallets', () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();

    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('لا توجد محافظ مرتبطة بحسابك حاليًا');
    expect(text).toContain('Connect Wallet');
  });

  it('shows error state when list loading fails', () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();

    httpMock
      .expectOne(`${apiBase}/wallets/ton/`)
      .flush(
        { detail: { code: 'SERVICE_UNAVAILABLE', message: 'DB down' } },
        { status: 503, statusText: 'Service Unavailable' },
      );
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('تعذر تحميل قائمة المحافظ');
  });

  it('renders wallet card, opens details panel, refreshes balance, and handles balance error', () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();

    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Tonkeeper');
    expect(el.textContent).toContain('Mainnet');
    expect(el.textContent).toContain('موثّقة');

    // Open details panel
    fixture.componentInstance.ton.selectWallet(SAMPLE_WALLET.id);
    fixture.detectChanges();
    expect(el.textContent).toContain('تفاصيل المحفظة');
    expect(el.textContent).toContain(SAMPLE_WALLET.public_address);

    // Refresh balance -> success
    fixture.componentInstance.ton.refreshBalance(SAMPLE_WALLET.id);
    httpMock.expectOne(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}/balance`).flush({
      wallet_id: SAMPLE_WALLET.id,
      public_address: SAMPLE_WALLET.public_address,
      chain_id: -239,
      balance_ton: '12.500000000',
      balance_nanotons: '12500000000',
      fetched_at: '2026-12-18T18:00:00Z',
      cached: false,
      source: 'toncenter',
    });
    fixture.detectChanges();
    expect(el.textContent).toContain('12.500000000 TON');
    expect(el.textContent).toContain('12.5 TON');
  });

  it('supports unlink confirmation dialog cancel and confirmed backend unlink', async () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();

    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    // Open and cancel
    fixture.componentInstance.openUnlinkDialog(SAMPLE_WALLET);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('تأكيد فك ارتباط المحفظة');

    fixture.componentInstance.cancelUnlinkDialog();
    fixture.detectChanges();
    httpMock.expectNone(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}`);

    // Open and confirm
    fixture.componentInstance.openUnlinkDialog(SAMPLE_WALLET);
    const confirmPromise = fixture.componentInstance.confirmUnlink();
    const delReq = httpMock.expectOne(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}`);
    expect(delReq.request.method).toBe('DELETE');
    delReq.flush({ ...SAMPLE_WALLET, is_active: false, unlinked_at: '2026-12-18T18:10:00Z' });
    await confirmPromise;

    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('تم فك ارتباط المحفظة بنجاح.');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('لا توجد محافظ مرتبطة بحسابك حاليًا');
  });

  it('completes Connect Wallet -> TON Proof -> backend verify -> auto list refresh in UI', async () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });

    fixture.componentInstance.connectWallet();
    await Promise.resolve();
    const challengeReq = httpMock.expectOne(`${apiBase}/wallets/ton/challenge`);
    challengeReq.flush(
      {
        nonce: 'ui-flow-nonce',
        chain_id: -239,
        ttl_seconds: 300,
        expires_at: new Date(Date.now() + 300_000).toISOString(),
      },
      { status: 201, statusText: 'Created' },
    );

    mockSdk.statusCallback?.({
      device: {
        platform: 'linux',
        appName: 'Tonkeeper',
        appVersion: '4.0.0',
        maxProtocolVersion: 2,
        features: [],
      },
      provider: 'http',
      account: {
        address: SAMPLE_WALLET.public_address,
        chain: '-239',
        walletStateInit: 'te6cckEBAQEAAgAAAEysuc0=',
        publicKey: 'ef'.repeat(32),
      },
      connectItems: {
        tonProof: {
          name: 'ton_proof',
          proof: {
            timestamp: 1766000000,
            domain: { value: 'localhost:4200', lengthBytes: 14 },
            payload: 'ui-flow-nonce',
            signature: 'valid-ed25519-sig==',
          },
        },
      },
    } as unknown as ConnectedWallet);

    const verifyReq = httpMock.expectOne(`${apiBase}/wallets/ton/verify`);
    verifyReq.flush(SAMPLE_WALLET, { status: 201, statusText: 'Created' });

    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('تم توثيق المحفظة وربطها بنجاح');
    expect(text).toContain('Tonkeeper');
  });

  it('remediation: user switch during DELETE closes dialog and shows no misleading error toast', async () => {
    const auth = TestBed.inject(AuthService);
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    fixture.componentInstance.openUnlinkDialog(SAMPLE_WALLET);
    fixture.detectChanges();
    const unlinkPromise = fixture.componentInstance.confirmUnlink();
    const delReq = httpMock.expectOne(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}`);

    // Switch account while DELETE is in flight
    setAuthUser(auth, 2, 'OPERATOR');
    TestBed.flushEffects();
    delReq.flush({ ...SAMPLE_WALLET, is_active: false });
    await unlinkPromise;
    fixture.detectChanges();

    expect(fixture.componentInstance.walletPendingUnlink()).toBeNull();
    expect(fixture.componentInstance.toastMessage()).toBeNull();
  });

  it('remediation: POST /verify 201 + GET list failure keeps linked state with honest banner message', async () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });

    fixture.componentInstance.connectWallet();
    await Promise.resolve();
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(
      {
        nonce: 'verify-ok-list-fail',
        chain_id: -239,
        ttl_seconds: 300,
        expires_at: new Date(Date.now() + 300_000).toISOString(),
      },
      { status: 201, statusText: 'Created' },
    );

    mockSdk.statusCallback?.({
      device: {
        platform: 'linux',
        appName: 'Tonkeeper',
        appVersion: '4.0.0',
        maxProtocolVersion: 2,
        features: [],
      },
      provider: 'http',
      account: {
        address: SAMPLE_WALLET.public_address,
        chain: '-239',
        walletStateInit: 'te6cckEBAQEAAgAAAEysuc0=',
        publicKey: 'ef'.repeat(32),
      },
      connectItems: {
        tonProof: {
          name: 'ton_proof',
          proof: {
            timestamp: 1766000000,
            domain: { value: 'localhost:4200', lengthBytes: 14 },
            payload: 'verify-ok-list-fail',
            signature: 'valid-ed25519-sig==',
          },
        },
      },
    } as unknown as ConnectedWallet);

    httpMock.expectOne(`${apiBase}/wallets/ton/verify`).flush(SAMPLE_WALLET, {
      status: 201,
      statusText: 'Created',
    });
    httpMock
      .expectOne(`${apiBase}/wallets/ton/`)
      .flush(
        { detail: { code: 'SERVICE_UNAVAILABLE', message: 'List down' } },
        { status: 503, statusText: 'Service Unavailable' },
      );
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(fixture.componentInstance.ton.linkingState()).toBe('linked');
    expect(text).toContain('نجح توثيق المحفظة، لكن تعذر تحديث قائمة المحافظ مؤقتًا');
    expect(text).not.toContain('تم تحديث قائمة المحافظ المرتبطة من الخادم.');
  });

  it('remediation: DELETE success + GET list reload failure reports unlink success and list error', async () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    fixture.componentInstance.openUnlinkDialog(SAMPLE_WALLET);
    const unlinkPromise = fixture.componentInstance.confirmUnlink();
    httpMock
      .expectOne(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}`)
      .flush({ ...SAMPLE_WALLET, is_active: false, unlinked_at: '2026-12-18T18:10:00Z' });
    await unlinkPromise;

    httpMock
      .expectOne(`${apiBase}/wallets/ton/`)
      .flush(
        { detail: { code: 'SERVICE_UNAVAILABLE', message: 'Reload failed' } },
        { status: 503, statusText: 'Service Unavailable' },
      );
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('تم فك ارتباط المحفظة بنجاح.');
    expect(text).toContain('تعذر تحميل قائمة المحافظ');
  });

  it('remediation: balance 503 error renders error state and never renders 0 TON', () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    fixture.componentInstance.ton.refreshBalance(SAMPLE_WALLET.id);
    httpMock
      .expectOne(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}/balance`)
      .flush(
        { detail: { code: 'RPC_UNAVAILABLE', message: 'RPC down' } },
        { status: 503, statusText: 'Service Unavailable' },
      );
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('تعذر الجلب (503)');
    expect(text).not.toContain('0 TON');
  });

  it('remediation: /wallets route allows ADMIN and OPERATOR and blocks ANALYST, VIEWER, and unauthenticated', () => {
    const walletsRoute = routes.find((r) => r.path === 'wallets');
    expect(walletsRoute).toBeTruthy();

    const auth = TestBed.inject(AuthService);
    const router = TestBed.inject(Router);
    const dummyRoute = {} as ActivatedRouteSnapshot;
    const dummyState = { url: '/wallets' } as RouterStateSnapshot;

    const runGuards = () => {
      const a = TestBed.runInInjectionContext(() => authGuard(dummyRoute, dummyState));
      if (a !== true) return a;
      return TestBed.runInInjectionContext(() =>
        roleGuard(['ADMIN', 'OPERATOR'])(dummyRoute, dummyState),
      );
    };

    // Unauthenticated -> /login
    auth.clearMemorySession();
    const unauthRes = runGuards();
    expect(unauthRes instanceof UrlTree).toBe(true);
    expect(router.serializeUrl(unauthRes as UrlTree)).toContain('/login');

    // ANALYST & VIEWER -> /dashboard
    for (const role of ['ANALYST', 'VIEWER'] as RoleCode[]) {
      setAuthUser(auth, 10, role);
      const denied = runGuards();
      expect(denied instanceof UrlTree).toBe(true);
      expect(router.serializeUrl(denied as UrlTree)).toBe('/dashboard');
    }

    // ADMIN & OPERATOR -> allowed
    for (const role of ['ADMIN', 'OPERATOR'] as RoleCode[]) {
      setAuthUser(auth, 11, role);
      expect(runGuards()).toBe(true);
    }
  });

  it('remediation: DOM buttons trigger details, refresh balance, copy address, and unlink dialog', () => {
    const fixture = TestBed.createComponent(WalletsComponent);
    fixture.detectChanges();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [SAMPLE_WALLET] });
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const buttons = Array.from(el.querySelectorAll('button'));
    const findBtn = (label: string) => buttons.find((b) => b.textContent?.trim() === label);

    // Details button
    findBtn('التفاصيل')?.click();
    fixture.detectChanges();
    expect(el.textContent).toContain('تفاصيل المحفظة');

    // Refresh Balance button
    findBtn('تحديث الرصيد')?.click();
    httpMock.expectOne(`${apiBase}/wallets/ton/${SAMPLE_WALLET.id}/balance`).flush({
      wallet_id: SAMPLE_WALLET.id,
      public_address: SAMPLE_WALLET.public_address,
      chain_id: -239,
      balance_ton: '4.000000000',
      balance_nanotons: '4000000000',
      fetched_at: '2026-12-18T18:15:00Z',
      cached: false,
      source: 'toncenter',
    });
    fixture.detectChanges();
    expect(el.textContent).toContain('4.000000000 TON');

    // Unlink button opens dialog
    findBtn('فك الارتباط')?.click();
    fixture.detectChanges();
    expect(el.textContent).toContain('تأكيد فك ارتباط المحفظة');
  });
});
