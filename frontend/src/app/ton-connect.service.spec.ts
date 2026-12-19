import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ConnectedWallet, TonConnectUiCreateOptions, WalletsModalState } from '@tonconnect/ui';
import { AuthUser, RoleCode } from './core/models/auth.models';
import { LinkedTonWalletItem, TonChallengeResponse } from './core/models/ton-wallet.models';
import { AuthService } from './core/services/auth.service';
import { PreferencesService } from './core/services/preferences.service';
import {
  TON_CONNECT_UI_FACTORY,
  TonConnectService,
  TonConnectUiLike,
} from './core/services/ton-connect.service';

class MockTonConnectUi implements TonConnectUiLike {
  connected = false;
  account: { address: string } | null = null;
  statusCallback: ((wallet: ConnectedWallet | null) => void) | null = null;
  modalCallback: ((state: WalletsModalState) => void) | null = null;
  readonly unsubscribeStatusSpy = vi.fn();
  readonly unsubscribeModalSpy = vi.fn();
  readonly disconnectSpy = vi.fn(async () => {
    this.connected = false;
    this.account = null;
    this.statusCallback?.(null);
  });
  readonly openModalSpy = vi.fn(async () => {
    this.modalCallback?.({ status: 'opened', closeReason: null });
  });
  readonly setParamsSpy = vi.fn();

  setConnectRequestParameters = this.setParamsSpy;
  openModal = this.openModalSpy;
  disconnect = this.disconnectSpy;

  onStatusChange(callback: (wallet: ConnectedWallet | null) => void): () => void {
    this.statusCallback = callback;
    return () => {
      this.unsubscribeStatusSpy();
      this.statusCallback = null;
    };
  }

  onModalStateChange(onChange: (state: WalletsModalState) => void): () => void {
    this.modalCallback = onChange;
    return () => {
      this.unsubscribeModalSpy();
      this.modalCallback = null;
    };
  }
}

function makeUser(id: number, role: RoleCode = 'OPERATOR'): AuthUser {
  return {
    id,
    email: `user${id}@mrkt.local`,
    username: `user_${id}`,
    is_active: true,
    roles: [role],
  };
}

function setAuthUser(auth: AuthService, user: AuthUser | null): void {
  if (user === null) {
    auth.clearMemorySession();
    return;
  }
  const internal = auth as unknown as {
    applyTokenResponse: (res: {
      access_token: string;
      token_type: string;
      expires_in: number;
      csrf_token: string;
      user: AuthUser;
    }) => void;
  };
  internal.applyTokenResponse({
    access_token: `jwt-${user.id}`,
    token_type: 'bearer',
    expires_in: 900,
    csrf_token: `csrf-${user.id}`,
    user,
  });
}

describe('P8-T1 Step 2 — Substep 2.1: TonConnectService SDK Lifecycle & Session Isolation', () => {
  let mockSdk: MockTonConnectUi;
  let factorySpy: ReturnType<typeof vi.fn<(opts: TonConnectUiCreateOptions) => TonConnectUiLike>>;

  beforeEach(() => {
    localStorage.clear();
    mockSdk = new MockTonConnectUi();
    factorySpy = vi.fn(() => mockSdk);

    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: TON_CONNECT_UI_FACTORY, useValue: factorySpy },
      ],
    });
  });

  it('S2-TC-01 & S2-TC-03: initializes TonConnectUI once with manifestUrl and prevents duplicate init', () => {
    const svc = TestBed.inject(TonConnectService);
    const first = svc.ensureSdkInitialized('http://localhost:4200/tonconnect-manifest.json');
    const second = svc.ensureSdkInitialized('http://localhost:4200/tonconnect-manifest.json');

    expect(first).toBe(mockSdk);
    expect(second).toBe(mockSdk);
    expect(factorySpy).toHaveBeenCalledTimes(1);
    expect(factorySpy).toHaveBeenCalledWith({
      manifestUrl: 'http://localhost:4200/tonconnect-manifest.json',
    });
    expect(svc.sdkInitialized()).toBe(true);
    expect(svc.sdkInitError()).toBeNull();
  });

  it('S2-TC-02: handles SDK initialization failure cleanly without crashing', () => {
    const failingFactory = vi.fn(() => {
      throw new Error('SDK init boom');
    });
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: TON_CONNECT_UI_FACTORY, useValue: failingFactory },
      ],
    });

    const svc = TestBed.inject(TonConnectService);
    const res = svc.ensureSdkInitialized();

    expect(res).toBeNull();
    expect(svc.sdkInitialized()).toBe(false);
    expect(svc.sdkInitError()).toBeTruthy();
  });

  it('S2-TC-04: initial auth restoration syncs user without auto-verifying an SDK wallet', () => {
    const auth = TestBed.inject(AuthService);
    const svc = TestBed.inject(TonConnectService);
    mockSdk.connected = true;
    mockSdk.account = { address: '0:' + 'ab'.repeat(32) };
    svc.ensureSdkInitialized();

    setAuthUser(auth, makeUser(10));
    TestBed.flushEffects();

    expect(svc.sdkConnected()).toBe(true);
    expect(svc.linkedWallets()).toEqual([]);
    expect(mockSdk.disconnectSpy).not.toHaveBeenCalled();
  });

  it('S2-TC-05 & S2-TC-07: user logout clears wallet state, bumps sessionEpoch, and repeated logout is idempotent', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1));
    const svc = TestBed.inject(TonConnectService);
    mockSdk.connected = true;
    mockSdk.account = { address: '0:' + 'ab'.repeat(32) };
    svc.ensureSdkInitialized();
    const epochBefore = svc.currentSessionEpoch;

    setAuthUser(auth, null);
    TestBed.flushEffects();
    await Promise.resolve();

    expect(svc.currentSessionEpoch).toBeGreaterThan(epochBefore);
    expect(svc.linkedWallets()).toEqual([]);
    expect(svc.selectedBalance()).toBeNull();
    expect(svc.linkingState()).toBe('idle');
    expect(mockSdk.disconnectSpy).toHaveBeenCalledTimes(1);

    // Repeated logout does not re-trigger disconnect
    setAuthUser(auth, null);
    TestBed.flushEffects();
    await Promise.resolve();
    expect(mockSdk.disconnectSpy).toHaveBeenCalledTimes(1);
  });

  it('S2-TC-06: switching user A -> user B invalidates session and disconnects prior SDK session', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1));
    const svc = TestBed.inject(TonConnectService);
    mockSdk.connected = true;
    svc.ensureSdkInitialized();
    const epochA = svc.currentSessionEpoch;

    setAuthUser(auth, makeUser(2));
    TestBed.flushEffects();
    await Promise.resolve();

    expect(svc.currentSessionEpoch).toBeGreaterThan(epochA);
    expect(mockSdk.disconnectSpy).toHaveBeenCalledTimes(1);
    expect(svc.linkedWallets()).toEqual([]);
  });

  it('S2-TC-14: modal dismissal with action-cancelled resets linkingState to idle without marking linked', () => {
    const svc = TestBed.inject(TonConnectService);
    svc.ensureSdkInitialized();

    mockSdk.modalCallback?.({ status: 'opened', closeReason: null });
    mockSdk.modalCallback?.({ status: 'closed', closeReason: 'action-cancelled' });

    expect(svc.linkingState()).toBe('idle');
    expect(svc.linkedWallets()).toEqual([]);
  });

  it('S2-TC-15: disconnect failure does not wedge subsequent sessions or leave disconnectInFlight stuck', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1));
    const svc = TestBed.inject(TonConnectService);
    mockSdk.connected = true;
    mockSdk.disconnectSpy.mockRejectedValueOnce(new Error('bridge error'));
    svc.ensureSdkInitialized();

    setAuthUser(auth, null);
    TestBed.flushEffects();
    await Promise.resolve();
    await Promise.resolve();

    expect(svc.sdkConnected()).toBe(false);
    expect(svc.linkingState()).toBe('idle');
    const ok = await svc.awaitDisconnectIfPending(svc.currentSessionEpoch);
    expect(ok).toBe(true);
  });

  it('S2-TC-16: serialized disconnectInFlight makes User B wait for User A slow disconnect and checks epoch', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1));
    const svc = TestBed.inject(TonConnectService);
    mockSdk.connected = true;
    let resolveDisconnect!: () => void;
    mockSdk.disconnectSpy.mockImplementationOnce(
      () =>
        new Promise<void>((resolve) => {
          resolveDisconnect = resolve;
        }),
    );
    svc.ensureSdkInitialized();

    // User A logs out -> slow disconnect starts
    setAuthUser(auth, makeUser(2));
    TestBed.flushEffects();
    const epochB = svc.currentSessionEpoch;

    let readyResolved = false;
    const gatePromise = svc.awaitDisconnectIfPending(epochB).then((valid) => {
      readyResolved = true;
      return valid;
    });

    await Promise.resolve();
    expect(readyResolved).toBe(false);

    resolveDisconnect();
    const valid = await gatePromise;
    expect(readyResolved).toBe(true);
    expect(valid).toBe(true);
  });

  it('S2-TC-19 & S2-TC-20: service destruction unsubscribes SDK listeners and ignores late callbacks', async () => {
    const svc = TestBed.inject(TonConnectService);
    svc.ensureSdkInitialized();
    const epochBeforeDestroy = svc.currentSessionEpoch;

    TestBed.resetTestingModule();

    expect(mockSdk.unsubscribeStatusSpy).toHaveBeenCalledTimes(1);
    expect(mockSdk.unsubscribeModalSpy).toHaveBeenCalledTimes(1);
    expect(svc.currentSessionEpoch).toBeGreaterThan(epochBeforeDestroy);

    const stillValid = await svc.awaitDisconnectIfPending(epochBeforeDestroy);
    expect(stillValid).toBe(false);
  });
});

function makeChallenge(overrides: Partial<TonChallengeResponse> = {}): TonChallengeResponse {
  return {
    nonce: 'nonce-abc-123-exact-value',
    chain_id: -239,
    ttl_seconds: 300,
    expires_at: new Date(Date.now() + 300_000).toISOString(),
    ...overrides,
  };
}

function makeConnectedWallet(overrides: {
  address?: string;
  chain?: string;
  walletStateInit?: string;
  publicKey?: string;
  nonce?: string;
  signature?: string;
  domainValue?: string;
  domainLengthBytes?: number;
  timestamp?: number;
  appName?: string;
  tonProofError?: boolean;
  omitTonProof?: boolean;
} = {}): ConnectedWallet {
  const tonProof = overrides.omitTonProof
    ? undefined
    : overrides.tonProofError
      ? ({ name: 'ton_proof', error: { code: 0, message: 'User rejected' } } as unknown as NonNullable<
          ConnectedWallet['connectItems']
        >['tonProof'])
      : {
          name: 'ton_proof' as const,
          proof: {
            timestamp: overrides.timestamp ?? 1766000000,
            domain: {
              value: overrides.domainValue ?? 'localhost:4200',
              lengthBytes: overrides.domainLengthBytes ?? 14,
            },
            payload: overrides.nonce ?? 'nonce-abc-123-exact-value',
            signature: overrides.signature ?? 'exact-base64-ed25519-signature-==',
          },
        };

  return {
    device: {
      platform: 'linux',
      appName: overrides.appName ?? 'Tonkeeper',
      appVersion: '4.0.0',
      maxProtocolVersion: 2,
      features: [],
    },
    provider: 'http',
    account: {
      address: overrides.address ?? '0:' + 'cd'.repeat(32),
      chain: (overrides.chain ?? '-239') as ConnectedWallet['account']['chain'],
      walletStateInit: overrides.walletStateInit ?? 'te6cckEBAQEAAgAAAEysuc0=',
      publicKey: overrides.publicKey ?? 'ef'.repeat(32),
    },
    connectItems: tonProof ? { tonProof } : {},
  } as unknown as ConnectedWallet;
}

describe('P8-T1 Step 2 — Substep 2.2: Challenge, TON Proof Validation & Verify Flow', () => {
  let mockSdk: MockTonConnectUi;
  let factorySpy: ReturnType<typeof vi.fn<(opts: TonConnectUiCreateOptions) => TonConnectUiLike>>;
  let httpMock: HttpTestingController;
  let apiBase: string;

  beforeEach(() => {
    localStorage.clear();
    mockSdk = new MockTonConnectUi();
    factorySpy = vi.fn(() => mockSdk);

    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: TON_CONNECT_UI_FACTORY, useValue: factorySpy },
      ],
    });

    httpMock = TestBed.inject(HttpTestingController);
    apiBase = TestBed.inject(PreferencesService).prefs().apiBaseUrl;
  });

  afterEach(() => {
    vi.useRealTimers();
    httpMock.verify();
  });

  it('S2-TC-08: successful challenge request sets loading->ready params, opens modal, and locks duplicate clicks', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    await svc.startLinking(-239);

    expect(svc.linkingState()).toBe('challenging');
    expect(mockSdk.setParamsSpy).toHaveBeenCalledWith({ state: 'loading' });

    const reqs = httpMock.match(`${apiBase}/wallets/ton/challenge`);
    expect(reqs).toHaveLength(1);
    expect(reqs[0].request.method).toBe('POST');
    expect(reqs[0].request.body).toEqual({ chain_id: -239 });

    const challenge = makeChallenge();
    reqs[0].flush(challenge, { status: 201, statusText: 'Created' });

    expect(mockSdk.setParamsSpy).toHaveBeenCalledWith({
      state: 'ready',
      value: { tonProof: challenge.nonce },
    });
    expect(mockSdk.openModalSpy).toHaveBeenCalledTimes(1);
    expect(svc.linkingState()).toBe('awaiting_wallet');
  });

  it('S2-TC-09: challenge 429 failure clears request params, records retryAfterSeconds, and releases lock', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);

    const req = httpMock.expectOne(`${apiBase}/wallets/ton/challenge`);
    req.flush(
      { detail: { code: 'RATE_LIMITED', message: 'Too many requests' } },
      { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '12' } },
    );

    expect(svc.linkingState()).toBe('error');
    expect(svc.linkingError()).toMatchObject({
      status: 429,
      code: 'RATE_LIMITED',
      retryAfterSeconds: 12,
    });
    expect(mockSdk.setParamsSpy).toHaveBeenLastCalledWith(null);

    // Lock released: subsequent attempt can issue a new challenge
    await svc.startLinking(-239);
    const retryReq = httpMock.expectOne(`${apiBase}/wallets/ton/challenge`);
    retryReq.flush(makeChallenge(), { status: 201, statusText: 'Created' });
    expect(svc.linkingState()).toBe('awaiting_wallet');
  });

  it('S2-TC-10: valid TON Proof submits exact proof fields to POST /verify and transitions to linked on 201', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    const challenge = makeChallenge({ nonce: 'exact-nonce-value-999' });
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(challenge, {
      status: 201,
      statusText: 'Created',
    });

    const wallet = makeConnectedWallet({
      nonce: 'exact-nonce-value-999',
      signature: 'exact-sig-no-truncation-==',
      walletStateInit: 'exact-state-init-boc',
      domainValue: 'mrkt.example.com',
      domainLengthBytes: 16,
      timestamp: 1766001234,
      appName: 'A'.repeat(70), // >64 chars omitted as null without touching signed fields
    });
    mockSdk.connected = true;
    mockSdk.statusCallback?.(wallet);

    // Duplicate callback with same nonce must NOT trigger a second /verify request
    mockSdk.statusCallback?.(wallet);

    expect(svc.linkingState()).toBe('verifying');
    const verifyReq = httpMock.expectOne(`${apiBase}/wallets/ton/verify`);
    expect(verifyReq.request.method).toBe('POST');
    expect(verifyReq.request.body).toEqual({
      address: wallet.account.address,
      chain_id: -239,
      account_chain_id: -239,
      account_public_key: wallet.account.publicKey,
      wallet_state_init: 'exact-state-init-boc',
      timestamp: 1766001234,
      domain_value: 'mrkt.example.com',
      domain_length_bytes: 16,
      payload: 'exact-nonce-value-999',
      signature: 'exact-sig-no-truncation-==',
      wallet_app: null,
    });

    const linkedItem: LinkedTonWalletItem = {
      id: 42,
      public_address: wallet.account.address,
      workchain: 0,
      chain_id: -239,
      wallet_version: 'wallet_v4r2',
      wallet_app: null,
      ton_proof_verified_at: '2026-12-18T17:00:00Z',
      is_active: true,
      created_at: '2026-12-18T17:00:00Z',
      unlinked_at: null,
    };
    verifyReq.flush(linkedItem, { status: 201, statusText: 'Created' });

    expect(svc.linkingState()).toBe('linked');
    expect(svc.linkingError()).toBeNull();
    expect(mockSdk.setParamsSpy).toHaveBeenLastCalledWith(null);

    // Auto-refreshes authoritative list from backend after 201 verification
    const listReq = httpMock.expectOne(`${apiBase}/wallets/ton/`);
    expect(listReq.request.method).toBe('GET');
    listReq.flush({ items: [linkedItem] }, { status: 200, statusText: 'OK' });
    expect(svc.linkedWallets()).toEqual([linkedItem]);
  });

  it('S2-TC-11: missing walletStateInit or tonProof error is rejected locally with zero /verify calls', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });

    // Missing walletStateInit
    mockSdk.statusCallback?.(makeConnectedWallet({ walletStateInit: '   ' }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('error');

    // Retry with tonProof error object
    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });
    mockSdk.statusCallback?.(makeConnectedWallet({ tonProofError: true }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('error');
    expect(mockSdk.setParamsSpy).toHaveBeenLastCalledWith(null);
  });

  it('S2-TC-12: unsupported chain from wallet or startLinking is rejected locally with zero /verify calls', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });

    mockSdk.statusCallback?.(makeConnectedWallet({ chain: '999' }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('error');
    expect(svc.linkingError()).toMatchObject({ code: 'UNSUPPORTED_CHAIN' });
  });

  it('S2-TC-13: challenge expiration while modal is open clears request parameters and prevents /verify', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-18T17:00:00.000Z'));

    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    const expiresAt = new Date(Date.now() + 300_000).toISOString();
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(
      makeChallenge({ ttl_seconds: 300, expires_at: expiresAt }),
      { status: 201, statusText: 'Created' },
    );
    expect(svc.linkingState()).toBe('awaiting_wallet');

    vi.advanceTimersByTime(301_000);

    expect(svc.linkingState()).toBe('error');
    expect(svc.linkingError()).toMatchObject({ code: 'CHALLENGE_EXPIRED' });
    expect(mockSdk.setParamsSpy).toHaveBeenLastCalledWith(null);
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
  });

  it('S2-TC-17: late proof callback after expiration or session invalidation is ignored without /verify', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-18T17:00:00.000Z'));

    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    const challenge = makeChallenge({ expires_at: new Date(Date.now() + 10_000).toISOString() });
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(challenge, {
      status: 201,
      statusText: 'Created',
    });

    // Logout invalidates sessionEpoch
    setAuthUser(auth, null);
    TestBed.flushEffects();
    expect(svc.linkingState()).toBe('idle');

    // Late proof callback arrives
    mockSdk.statusCallback?.(makeConnectedWallet({ nonce: challenge.nonce }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('idle');
    expect(svc.linkedWallets()).toEqual([]);
  });

  it('S2-TC-18: late POST /verify 201 response after user switch cannot mutate User B state', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    await svc.startLinking(-239);
    const challenge = makeChallenge({ nonce: 'user-a-nonce' });
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(challenge, {
      status: 201,
      statusText: 'Created',
    });

    mockSdk.statusCallback?.(makeConnectedWallet({ nonce: 'user-a-nonce' }));
    expect(svc.linkingState()).toBe('verifying');

    const verifyReq = httpMock.expectOne(`${apiBase}/wallets/ton/verify`);

    // Switch to User B before /verify flushes
    setAuthUser(auth, makeUser(2, 'OPERATOR'));
    TestBed.flushEffects();
    expect(svc.linkingState()).toBe('idle');
    expect(svc.linkedWallets()).toEqual([]);

    // User A's /verify returns 201 late
    verifyReq.flush(
      {
        id: 99,
        public_address: '0:' + 'cd'.repeat(32),
        workchain: 0,
        chain_id: -239,
        wallet_version: 'wallet_v4r2',
        wallet_app: 'Tonkeeper',
        ton_proof_verified_at: '2026-12-18T17:00:00Z',
        is_active: true,
        created_at: '2026-12-18T17:00:00Z',
        unlinked_at: null,
      },
      { status: 201, statusText: 'Created' },
    );

    expect(svc.linkingState()).toBe('idle');
    expect(svc.linkedWallets()).toEqual([]);
  });

  it('remediation 1: late openModal rejection does not overwrite verifying/linked/idle/error state', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    let rejectModal!: (reason?: unknown) => void;
    mockSdk.openModalSpy.mockImplementationOnce(
      () =>
        new Promise<void>((_, reject) => {
          rejectModal = reject;
        }),
    );

    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });
    expect(svc.linkingState()).toBe('awaiting_wallet');

    // Proof arrives and transitions to verifying before openModal rejects
    mockSdk.statusCallback?.(makeConnectedWallet());
    expect(svc.linkingState()).toBe('verifying');

    rejectModal(new Error('late modal failure'));
    await Promise.resolve();
    await Promise.resolve();

    expect(svc.linkingState()).toBe('verifying');

    // Complete verification -> linked
    httpMock.expectOne(`${apiBase}/wallets/ton/verify`).flush(
      {
        id: 55,
        public_address: '0:' + 'cd'.repeat(32),
        workchain: 0,
        chain_id: -239,
        wallet_version: 'wallet_v4r2',
        wallet_app: 'Tonkeeper',
        ton_proof_verified_at: '2026-12-18T17:00:00Z',
        is_active: true,
        created_at: '2026-12-18T17:00:00Z',
        unlinked_at: null,
      },
      { status: 201, statusText: 'Created' },
    );
    expect(svc.linkingState()).toBe('linked');
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });
  });

  it('remediation 2: rejects non-integer timestamp and out-of-range domain.lengthBytes without calling /verify', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    // Non-integer timestamp
    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });
    mockSdk.statusCallback?.(makeConnectedWallet({ timestamp: 1766000000.5 }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('error');
    expect(svc.linkingError()).toMatchObject({ code: 'INVALID_PROOF_TIMESTAMP' });

    // Non-integer domain.lengthBytes
    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });
    mockSdk.statusCallback?.(makeConnectedWallet({ domainLengthBytes: 14.5 }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('error');
    expect(svc.linkingError()).toMatchObject({ code: 'INVALID_PROOF_DOMAIN' });

    // domain.lengthBytes > 128
    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });
    mockSdk.statusCallback?.(makeConnectedWallet({ domainLengthBytes: 129 }));
    httpMock.expectNone(`${apiBase}/wallets/ton/verify`);
    expect(svc.linkingState()).toBe('error');
    expect(svc.linkingError()).toMatchObject({ code: 'INVALID_PROOF_DOMAIN' });
  });

  it('remediation 3: late action-cancelled does not overwrite verifying or linked state, while active cancellation resets to idle', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    // Normal cancellation while awaiting_wallet resets to idle
    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge(), {
      status: 201,
      statusText: 'Created',
    });
    expect(svc.linkingState()).toBe('awaiting_wallet');
    mockSdk.modalCallback?.({ status: 'closed', closeReason: 'action-cancelled' });
    expect(svc.linkingState()).toBe('idle');
    expect(mockSdk.setParamsSpy).toHaveBeenLastCalledWith(null);

    // Late action-cancelled during verifying or after linked is ignored
    await svc.startLinking(-239);
    httpMock.expectOne(`${apiBase}/wallets/ton/challenge`).flush(makeChallenge({ nonce: 'cancel-guard-nonce' }), {
      status: 201,
      statusText: 'Created',
    });
    mockSdk.statusCallback?.(makeConnectedWallet({ nonce: 'cancel-guard-nonce' }));
    expect(svc.linkingState()).toBe('verifying');

    mockSdk.modalCallback?.({ status: 'closed', closeReason: 'action-cancelled' });
    expect(svc.linkingState()).toBe('verifying');

    httpMock.expectOne(`${apiBase}/wallets/ton/verify`).flush(
      {
        id: 77,
        public_address: '0:' + 'cd'.repeat(32),
        workchain: 0,
        chain_id: -239,
        wallet_version: 'wallet_v4r2',
        wallet_app: 'Tonkeeper',
        ton_proof_verified_at: '2026-12-18T17:00:00Z',
        is_active: true,
        created_at: '2026-12-18T17:00:00Z',
        unlinked_at: null,
      },
      { status: 201, statusText: 'Created' },
    );
    expect(svc.linkingState()).toBe('linked');
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });

    mockSdk.modalCallback?.({ status: 'closed', closeReason: 'action-cancelled' });
    expect(svc.linkingState()).toBe('linked');
  });
});

describe('P8-T1 Step 2 — Substep 2.3: List, Balance & Unlink Epoch Isolation', () => {
  let mockSdk: MockTonConnectUi;
  let factorySpy: ReturnType<typeof vi.fn<(opts: TonConnectUiCreateOptions) => TonConnectUiLike>>;
  let httpMock: HttpTestingController;
  let apiBase: string;

  const sampleWallet: LinkedTonWalletItem = {
    id: 101,
    public_address: '0:' + 'aa'.repeat(32),
    workchain: 0,
    chain_id: -239,
    wallet_version: 'wallet_v4r2',
    wallet_app: 'Tonkeeper',
    ton_proof_verified_at: '2026-12-18T17:00:00Z',
    is_active: true,
    created_at: '2026-12-18T17:00:00Z',
    unlinked_at: null,
  };

  beforeEach(() => {
    localStorage.clear();
    mockSdk = new MockTonConnectUi();
    factorySpy = vi.fn(() => mockSdk);

    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: TON_CONNECT_UI_FACTORY, useValue: factorySpy },
      ],
    });

    httpMock = TestBed.inject(HttpTestingController);
    apiBase = TestBed.inject(PreferencesService).prefs().apiBaseUrl;
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('FE-TC-15: refreshBalance ignores stale balance response after selecting another wallet or switching user', () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    svc.selectWallet(101);
    svc.refreshBalance(101);
    // Duplicate call for same wallet is blocked while loading
    svc.refreshBalance(101);
    const req1 = httpMock.expectOne(`${apiBase}/wallets/ton/101/balance`);

    // Switch selection to 102 and start balance fetch
    svc.selectWallet(102);
    svc.refreshBalance(102);
    const req2 = httpMock.expectOne(`${apiBase}/wallets/ton/102/balance`);

    // Old response for 101 arrives late -> must NOT overwrite selectedBalance for 102
    req1.flush({
      wallet_id: 101,
      public_address: sampleWallet.public_address,
      chain_id: -239,
      balance_ton: '1.000000000',
      balance_nanotons: '1000000000',
      fetched_at: '2026-12-18T18:00:00Z',
      cached: false,
      source: 'toncenter',
    });
    expect(svc.selectedBalance()).toBeNull();
    expect(svc.balancesByWalletId()[101]?.balance_ton).toBe('1.000000000');

    // Switch user -> late response for 102 must be completely discarded
    setAuthUser(auth, makeUser(2, 'OPERATOR'));
    TestBed.flushEffects();
    req2.flush({
      wallet_id: 102,
      public_address: '0:' + 'bb'.repeat(32),
      chain_id: -239,
      balance_ton: '9.000000000',
      balance_nanotons: '9000000000',
      fetched_at: '2026-12-18T18:01:00Z',
      cached: false,
      source: 'toncenter',
    });
    expect(svc.selectedBalance()).toBeNull();
    expect(svc.balancesByWalletId()).toEqual({});
  });

  it('FE-TC-16: balance 503 error never renders or stores zero balance', () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    svc.selectWallet(101);
    svc.refreshBalance(101);
    httpMock
      .expectOne(`${apiBase}/wallets/ton/101/balance`)
      .flush(
        { detail: { code: 'RPC_UNAVAILABLE', message: 'TON RPC unavailable' } },
        { status: 503, statusText: 'Service Unavailable' },
      );

    expect(svc.selectedBalance()).toBeNull();
    expect(svc.balancesByWalletId()[101]).toBeUndefined();
    expect(svc.balanceError()).toMatchObject({ status: 503, code: 'RPC_UNAVAILABLE' });
    expect(svc.balanceLoading()).toBe(false);
  });

  it('FE-TC-17: unlinkWallet keeps list until backend confirms 200 and refreshes on success; preserves on error', async () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    svc.loadLinkedWallets();
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [sampleWallet] });
    expect(svc.linkedWallets()).toHaveLength(1);

    // Failure keeps wallet intact
    const failPromise = svc.unlinkWallet(101);
    httpMock
      .expectOne(`${apiBase}/wallets/ton/101`)
      .flush(
        { detail: { code: 'SERVICE_UNAVAILABLE', message: 'Failed' } },
        { status: 503, statusText: 'Service Unavailable' },
      );
    expect(await failPromise).toBe(false);
    expect(svc.linkedWallets()).toHaveLength(1);
    expect(svc.unlinkError()).toMatchObject({ status: 503 });

    // Success waits for backend 200 then reloads list
    const okPromise = svc.unlinkWallet(101);
    // Duplicate unlink while in flight is ignored
    expect(await svc.unlinkWallet(101)).toBe(false);
    const delReq = httpMock.expectOne(`${apiBase}/wallets/ton/101`);
    expect(delReq.request.method).toBe('DELETE');
    expect(svc.linkedWallets()).toHaveLength(1);

    delReq.flush({ ...sampleWallet, is_active: false, unlinked_at: '2026-12-18T18:05:00Z' });
    expect(await okPromise).toBe(true);
    httpMock.expectOne(`${apiBase}/wallets/ton/`).flush({ items: [] });
    expect(svc.linkedWallets()).toEqual([]);
  });

  it('remediation: loadLinkedWallets ignores stale responses after epoch bump or user switch', () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    svc.loadLinkedWallets();
    const staleReq = httpMock.expectOne(`${apiBase}/wallets/ton/`);

    // Newer list request supersedes older listRequestEpoch
    svc.loadLinkedWallets();
    const newerReq = httpMock.expectOne(`${apiBase}/wallets/ton/`);

    newerReq.flush({ items: [sampleWallet] });
    expect(svc.linkedWallets()).toEqual([sampleWallet]);

    staleReq.flush({ items: [] });
    expect(svc.linkedWallets()).toEqual([sampleWallet]);

    // User switch discards late response from previous user
    svc.loadLinkedWallets();
    const userAReq = httpMock.expectOne(`${apiBase}/wallets/ton/`);
    setAuthUser(auth, makeUser(2, 'OPERATOR'));
    TestBed.flushEffects();
    userAReq.flush({ items: [sampleWallet] });
    expect(svc.linkedWallets()).toEqual([]);
  });

  it('remediation: concurrent balance refreshes update wallet 101 details when re-selected after wallet 102 started', () => {
    const auth = TestBed.inject(AuthService);
    setAuthUser(auth, makeUser(1, 'OPERATOR'));
    const svc = TestBed.inject(TonConnectService);

    svc.selectWallet(101);
    svc.refreshBalance(101);
    const req101 = httpMock.expectOne(`${apiBase}/wallets/ton/101/balance`);

    svc.selectWallet(102);
    svc.refreshBalance(102);
    const req102 = httpMock.expectOne(`${apiBase}/wallets/ton/102/balance`);

    // Return to wallet 101 before its balance request resolves
    svc.selectWallet(101);
    expect(svc.balanceLoading()).toBe(true);

    req101.flush({
      wallet_id: 101,
      public_address: sampleWallet.public_address,
      chain_id: -239,
      balance_ton: '3.250000000',
      balance_nanotons: '3250000000',
      fetched_at: '2026-12-18T18:10:00Z',
      cached: false,
      source: 'toncenter',
    });
    expect(svc.selectedBalance()?.balance_ton).toBe('3.250000000');
    expect(svc.balanceLoading()).toBe(false);

    // Wallet 102 completes later -> updates map only, not wallet 101 selectedBalance
    req102.flush({
      wallet_id: 102,
      public_address: '0:' + 'bb'.repeat(32),
      chain_id: -239,
      balance_ton: '7.500000000',
      balance_nanotons: '7500000000',
      fetched_at: '2026-12-18T18:11:00Z',
      cached: true,
      source: 'toncenter',
    });
    expect(svc.selectedBalance()?.balance_ton).toBe('3.250000000');
    expect(svc.balancesByWalletId()[102]?.balance_ton).toBe('7.500000000');
  });
});
