import { HttpHeaders, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { TonConnectUI } from '@tonconnect/ui';
import {
  LinkedTonWalletItem,
  TonChallengeResponse,
  TonVerifyRequest,
  TonWalletBalanceResponse,
} from './core/models/ton-wallet.models';
import { ApiErrorInfo, MrktApiService } from './core/services/mrkt-api.service';

describe('P8-T1 Step 1: @tonconnect/ui Resolution, Models & TON Wallet API Client', () => {
  let api: MrktApiService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    api = TestBed.inject(MrktApiService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('resolves TonConnectUI export from @tonconnect/ui cleanly', () => {
    expect(typeof TonConnectUI).toBe('function');
  });

  it('POST /wallets/ton/challenge sends chain_id and parses TonChallengeResponse', () => {
    let result: TonChallengeResponse | undefined;
    api.createTonChallenge({ chain_id: -239 }).subscribe((res) => (result = res));

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/wallets/ton/challenge');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ chain_id: -239 });

    const mockRes: TonChallengeResponse = {
      nonce: 'abc123nonce',
      chain_id: -239,
      ttl_seconds: 300,
      expires_at: '2026-12-18T18:35:00Z',
    };
    req.flush(mockRes, { status: 201, statusText: 'Created' });
    expect(result).toEqual(mockRes);
  });

  it('POST /wallets/ton/verify sends exact TonVerifyRequest without user_id', () => {
    const payload: TonVerifyRequest = {
      address: '0:' + 'ab'.repeat(32),
      chain_id: -239,
      account_chain_id: -239,
      account_public_key: 'cd'.repeat(32),
      wallet_state_init: 'te6ccgEBAQEAAgAAAA==',
      timestamp: 1766071500,
      domain_value: 'staging.mrkt.local',
      domain_length_bytes: 18,
      payload: 'abc123nonce',
      signature: 'sigBase64==',
      wallet_app: 'tonkeeper',
    };

    let result: LinkedTonWalletItem | undefined;
    api.verifyTonWallet(payload).subscribe((res) => (result = res));

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/wallets/ton/verify');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(payload);
    expect('user_id' in req.request.body).toBe(false);

    const mockWallet: LinkedTonWalletItem = {
      id: 7,
      public_address: '0:' + 'ab'.repeat(32),
      workchain: 0,
      chain_id: -239,
      wallet_version: 'wallet_v4r2',
      wallet_app: 'tonkeeper',
      ton_proof_verified_at: '2026-12-18T18:30:05Z',
      is_active: true,
      created_at: '2026-12-18T18:30:05Z',
      unlinked_at: null,
    };
    req.flush(mockWallet, { status: 201, statusText: 'Created' });
    expect(result).toEqual(mockWallet);
  });

  it('GET /wallets/ton/ supports default and query params (include_inactive, user_id)', () => {
    let itemsCount = -1;
    api.listTonWallets({ include_inactive: true, user_id: 4 }).subscribe((res) => {
      itemsCount = res.items.length;
    });

    const req = httpMock.expectOne(
      'http://127.0.0.1:8000/api/v1/wallets/ton/?include_inactive=true&user_id=4',
    );
    expect(req.request.method).toBe('GET');
    req.flush({ items: [] });
    expect(itemsCount).toBe(0);
  });

  it('DELETE /wallets/ton/{wallet_id} unlinks wallet and returns LinkedTonWalletItem', () => {
    let unlinked: LinkedTonWalletItem | undefined;
    api.unlinkTonWallet(12).subscribe((res) => (unlinked = res));

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/wallets/ton/12');
    expect(req.request.method).toBe('DELETE');
    req.flush({
      id: 12,
      public_address: '0:' + 'ab'.repeat(32),
      workchain: 0,
      chain_id: -3,
      wallet_version: 'wallet_v5r1',
      wallet_app: null,
      ton_proof_verified_at: '2026-12-18T18:30:05Z',
      is_active: false,
      created_at: '2026-12-18T18:30:05Z',
      unlinked_at: '2026-12-18T18:32:00Z',
    });
    expect(unlinked?.is_active).toBe(false);
    expect(unlinked?.unlinked_at).toBeTruthy();
  });

  it('GET /wallets/ton/{wallet_id}/balance returns fixed 9-decimal balance_ton string', () => {
    let bal: TonWalletBalanceResponse | undefined;
    api.getTonWalletBalance(12).subscribe((res) => (bal = res));

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/wallets/ton/12/balance');
    expect(req.request.method).toBe('GET');
    req.flush({
      wallet_id: 12,
      public_address: '0:' + 'ab'.repeat(32),
      chain_id: -239,
      balance_ton: '0.000000001',
      balance_nanotons: '1',
      fetched_at: '2026-12-18T18:33:00Z',
      cached: false,
      source: 'toncenter',
    });
    expect(bal?.balance_ton).toBe('0.000000001');
    expect(bal?.balance_nanotons).toBe('1');
  });

  it('extracts structured FastAPI detail.code, detail.message, and Retry-After on 429', () => {
    let captured: ApiErrorInfo | undefined;
    api.getTonWalletBalance(12).subscribe({
      error: (err: ApiErrorInfo) => (captured = err),
    });

    const req = httpMock.expectOne('http://127.0.0.1:8000/api/v1/wallets/ton/12/balance');
    req.flush(
      { detail: { code: 'RATE_LIMITED', message: 'Too many requests. Please retry later.' } },
      {
        status: 429,
        statusText: 'Too Many Requests',
        headers: new HttpHeaders({ 'Retry-After': '17' }),
      },
    );
    expect(captured?.status).toBe(429);
    expect(captured?.code).toBe('RATE_LIMITED');
    expect(captured?.detail).toBe('Too many requests. Please retry later.');
    expect(captured?.retryAfterSeconds).toBe(17);
  });
});
