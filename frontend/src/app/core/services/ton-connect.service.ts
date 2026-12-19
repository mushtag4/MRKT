import { DestroyRef, Injectable, InjectionToken, effect, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  ConnectedWallet,
  Loadable,
  TonConnectUI,
  TonConnectUiCreateOptions,
  TonProofItemReply,
  WalletsModalState,
} from '@tonconnect/ui';
import {
  LinkedTonWalletItem,
  TonChainId,
  TonChallengeResponse,
  TonVerifyRequest,
  TonWalletBalanceResponse,
} from '../models/ton-wallet.models';
import { AuthService } from './auth.service';
import { ApiErrorInfo, MrktApiService } from './mrkt-api.service';

export type TonLinkingState =
  | 'idle'
  | 'challenging'
  | 'awaiting_wallet'
  | 'verifying'
  | 'linked'
  | 'error';

export type TonLinkingError = ApiErrorInfo | { message: string; code?: string };

/** Minimal structural interface matching `@tonconnect/ui@6.2.1` `TonConnectUI`. */
export interface TonConnectUiLike {
  readonly connected: boolean;
  readonly account: { address: string; chain?: string; publicKey?: string; walletStateInit?: string } | null;
  setConnectRequestParameters(params: Loadable<{ tonProof: string }> | undefined | null): void;
  onStatusChange(callback: (wallet: ConnectedWallet | null) => void): () => void;
  onModalStateChange(onChange: (state: WalletsModalState) => void): () => void;
  openModal(): Promise<void>;
  disconnect(): Promise<void>;
}

export type TonConnectUiFactory = (options: TonConnectUiCreateOptions) => TonConnectUiLike;

export const TON_CONNECT_UI_FACTORY = new InjectionToken<TonConnectUiFactory>(
  'TON_CONNECT_UI_FACTORY',
  {
    providedIn: 'root',
    factory: () => (options: TonConnectUiCreateOptions) => new TonConnectUI(options),
  },
);

@Injectable({ providedIn: 'root' })
export class TonConnectService {
  private readonly api = inject(MrktApiService);
  private readonly authService = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly sdkFactory = inject(TON_CONNECT_UI_FACTORY);

  // Public readonly signals
  private readonly _sdkInitialized = signal(false);
  private readonly _sdkInitError = signal<string | null>(null);
  private readonly _sdkConnected = signal(false);
  private readonly _sdkAccountAddress = signal<string | null>(null);
  private readonly _linkingState = signal<TonLinkingState>('idle');
  private readonly _linkingError = signal<TonLinkingError | null>(null);
  private readonly _linkedWallets = signal<LinkedTonWalletItem[]>([]);
  private readonly _walletsLoading = signal(false);
  private readonly _walletsError = signal<ApiErrorInfo | null>(null);
  private readonly _lastWalletsUpdatedAt = signal<string | null>(null);
  private readonly _selectedWalletId = signal<number | null>(null);
  private readonly _selectedBalance = signal<TonWalletBalanceResponse | null>(null);
  private readonly _balanceLoading = signal(false);
  private readonly _balanceError = signal<ApiErrorInfo | null>(null);
  private readonly _balancesByWalletId = signal<Record<number, TonWalletBalanceResponse>>({});
  private readonly _balanceLoadingByWalletId = signal<Record<number, boolean>>({});
  private readonly _balanceErrorByWalletId = signal<Record<number, ApiErrorInfo>>({});
  private readonly _unlinkingWalletId = signal<number | null>(null);
  private readonly _unlinkError = signal<ApiErrorInfo | null>(null);

  readonly sdkInitialized = this._sdkInitialized.asReadonly();
  readonly sdkInitError = this._sdkInitError.asReadonly();
  readonly sdkConnected = this._sdkConnected.asReadonly();
  readonly sdkAccountAddress = this._sdkAccountAddress.asReadonly();
  readonly linkingState = this._linkingState.asReadonly();
  readonly linkingError = this._linkingError.asReadonly();
  readonly linkedWallets = this._linkedWallets.asReadonly();
  readonly walletsLoading = this._walletsLoading.asReadonly();
  readonly walletsError = this._walletsError.asReadonly();
  readonly lastWalletsUpdatedAt = this._lastWalletsUpdatedAt.asReadonly();
  readonly selectedWalletId = this._selectedWalletId.asReadonly();
  readonly selectedBalance = this._selectedBalance.asReadonly();
  readonly balanceLoading = this._balanceLoading.asReadonly();
  readonly balanceError = this._balanceError.asReadonly();
  readonly balancesByWalletId = this._balancesByWalletId.asReadonly();
  readonly balanceLoadingByWalletId = this._balanceLoadingByWalletId.asReadonly();
  readonly balanceErrorByWalletId = this._balanceErrorByWalletId.asReadonly();
  readonly unlinkingWalletId = this._unlinkingWalletId.asReadonly();
  readonly unlinkError = this._unlinkError.asReadonly();

  // Internal lifecycle & session-isolation state
  private sdk: TonConnectUiLike | null = null;
  private unsubscribeStatus: (() => void) | null = null;
  private unsubscribeModal: (() => void) | null = null;
  private sessionEpoch = 0;
  private lastUserId: number | null = this.authService.user()?.id ?? null;
  private disconnectInFlight: Promise<void> | null = null;
  private inFlightLinking = false;
  private pendingChallenge: TonChallengeResponse | null = null;
  private challengeTimerId: ReturnType<typeof setTimeout> | null = null;
  private readonly verifySubmittedNonces = new Set<string>();
  private activeChallengeEpoch = 0;
  private activeLinkingUserId: number | null = null;
  private activeLinkingChainId: TonChainId | null = null;
  private listRequestEpoch = 0;
  private balanceRequestEpochs: Record<number, number> = {};
  private unlinkRequestEpoch = 0;
  private modalEpoch = 0;
  private destroyed = false;

  constructor() {
    effect(() => {
      const currentUserId = this.authService.user()?.id ?? null;
      if (currentUserId === this.lastUserId) {
        return;
      }
      const previousUserId = this.lastUserId;
      this.lastUserId = currentUserId;

      // Initial auth restoration (null -> user) syncs identity without auto-verifying any SDK wallet.
      if (previousUserId === null && currentUserId !== null) {
        return;
      }

      // Logout or user switch: invalidate all prior async work & clear wallet signals.
      this.invalidateSessionState();
      if (this.sdk?.connected) {
        void this.disconnectSdk();
      }
    });

    this.destroyRef.onDestroy(() => {
      this.destroyed = true;
      this.sessionEpoch += 1;
      this.listRequestEpoch += 1;
      this.balanceRequestEpochs = {};
      this.unlinkRequestEpoch += 1;
      this.clearChallengeTimer();
      this.unsubscribeStatus?.();
      this.unsubscribeStatus = null;
      this.unsubscribeModal?.();
      this.unsubscribeModal = null;
    });
  }

  /** Lazily initialize TonConnectUI once in browser context with lifecycle subscriptions. */
  ensureSdkInitialized(manifestUrl?: string): TonConnectUiLike | null {
    if (this.destroyed) {
      return null;
    }
    if (this.sdk) {
      return this.sdk;
    }
    if (typeof window === 'undefined' || typeof document === 'undefined') {
      this._sdkInitError.set('TON Connect متاح فقط في بيئة المتصفح.');
      return null;
    }

    const resolvedManifestUrl =
      manifestUrl ?? `${window.location.origin.replace(/\/+$/, '')}/tonconnect-manifest.json`;

    try {
      const instance = this.sdkFactory({ manifestUrl: resolvedManifestUrl });
      this.sdk = instance;
      this._sdkInitError.set(null);
      this._sdkInitialized.set(true);
      this._sdkConnected.set(instance.connected);
      this._sdkAccountAddress.set(instance.account?.address ?? null);

      this.unsubscribeStatus = instance.onStatusChange((wallet) => {
        this.handleSdkStatusChange(wallet);
      });
      this.unsubscribeModal = instance.onModalStateChange((state) => {
        this.handleModalStateChange(state);
      });
      return instance;
    } catch {
      this.sdk = null;
      this._sdkInitialized.set(false);
      this._sdkInitError.set('تعذر تهيئة واجهة TON Connect في المتصفح.');
      return null;
    }
  }

  /** Serialized SDK disconnect that never blocks local signal reset on failure. */
  async disconnectSdk(): Promise<void> {
    if (this.disconnectInFlight) {
      await this.disconnectInFlight;
      return;
    }

    const instance = this.sdk;
    if (!instance || !instance.connected) {
      if (!this.destroyed) {
        this._sdkConnected.set(false);
        this._sdkAccountAddress.set(null);
      }
      return;
    }

    const run = (async () => {
      try {
        await instance.disconnect();
      } catch {
        // Never allow SDK disconnect failure to wedge subsequent user sessions.
      } finally {
        if (!this.destroyed) {
          this._sdkConnected.set(false);
          this._sdkAccountAddress.set(null);
        }
        this.disconnectInFlight = null;
      }
    })();

    this.disconnectInFlight = run;
    await run;
  }

  /** Wait for any pending disconnect and confirm the captured sessionEpoch is still current. */
  async awaitDisconnectIfPending(capturedEpoch: number): Promise<boolean> {
    if (this.disconnectInFlight) {
      await this.disconnectInFlight;
    }
    return !this.destroyed && capturedEpoch === this.sessionEpoch;
  }

  /** Current session epoch (read-only accessor for Substep 2.2/2.3 & tests). */
  get currentSessionEpoch(): number {
    return this.sessionEpoch;
  }

  /** Initiate TON wallet linking for the authenticated ADMIN/OPERATOR user on `-239` or `-3`. */
  async startLinking(chainId: TonChainId): Promise<void> {
    if (this.destroyed) {
      return;
    }

    if (chainId !== -239 && chainId !== -3) {
      this._linkingError.set({
        message: 'شبكة TON المحددة غير مدعومة.',
        code: 'UNSUPPORTED_CHAIN',
      });
      this._linkingState.set('error');
      return;
    }

    const user = this.authService.user();
    if (!user) {
      this._linkingError.set({
        message: 'يجب تسجيل الدخول قبل ربط محفظة TON.',
        code: 'UNAUTHENTICATED',
      });
      this._linkingState.set('error');
      return;
    }

    if (!this.authService.hasAnyRole(['ADMIN', 'OPERATOR'])) {
      this._linkingError.set({
        message: 'ليس لديك صلاحية ربط محفظة TON.',
        code: 'FORBIDDEN',
      });
      this._linkingState.set('error');
      return;
    }

    if (this.inFlightLinking) {
      return;
    }

    const sdk = this.ensureSdkInitialized();
    if (!sdk) {
      return;
    }

    const capturedEpoch = this.sessionEpoch;
    const capturedUserId = user.id;

    this.inFlightLinking = true;
    this._linkingError.set(null);
    this._linkingState.set('challenging');

    const epochValid = await this.awaitDisconnectIfPending(capturedEpoch);
    if (!epochValid || this.authService.user()?.id !== capturedUserId) {
      if (!this.destroyed && capturedEpoch === this.sessionEpoch) {
        this.inFlightLinking = false;
        this._linkingState.set('idle');
      }
      return;
    }

    this.activeChallengeEpoch = capturedEpoch;
    this.activeLinkingUserId = capturedUserId;
    this.activeLinkingChainId = chainId;
    sdk.setConnectRequestParameters({ state: 'loading' });

    this.api
      .createTonChallenge({ chain_id: chainId })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (challenge) => {
          if (
            this.destroyed ||
            capturedEpoch !== this.sessionEpoch ||
            this.authService.user()?.id !== capturedUserId ||
            !this.inFlightLinking
          ) {
            return;
          }

          const expiresAtMs = Date.parse(challenge.expires_at);
          if (!Number.isFinite(expiresAtMs) || expiresAtMs <= Date.now()) {
            this.handleChallengeExpired(capturedEpoch);
            return;
          }

          this.pendingChallenge = challenge;
          this.clearChallengeTimer();
          const delayMs = Math.max(0, expiresAtMs - Date.now());
          this.challengeTimerId = setTimeout(() => {
            this.handleChallengeExpired(capturedEpoch);
          }, delayMs);

          sdk.setConnectRequestParameters({
            state: 'ready',
            value: { tonProof: challenge.nonce },
          });
          this._linkingState.set('awaiting_wallet');

          void sdk.openModal().catch(() => {
            if (
              this.destroyed ||
              capturedEpoch !== this.sessionEpoch ||
              this.authService.user()?.id !== capturedUserId ||
              !this.inFlightLinking ||
              this._linkingState() !== 'awaiting_wallet'
            ) {
              return;
            }
            this.failProofLocally({
              message: 'تعذر فتح نافذة ربط المحفظة.',
              code: 'MODAL_OPEN_FAILED',
            });
          });
        },
        error: (err: ApiErrorInfo) => {
          if (
            this.destroyed ||
            capturedEpoch !== this.sessionEpoch ||
            this.authService.user()?.id !== capturedUserId
          ) {
            return;
          }
          sdk.setConnectRequestParameters(null);
          this.clearChallengeTimer();
          this.pendingChallenge = null;
          this.inFlightLinking = false;
          this._linkingError.set(err);
          this._linkingState.set('error');
        },
      });
  }

  /** Load linked TON wallets from the authoritative backend endpoint. */
  loadLinkedWallets(options?: { include_inactive?: boolean; user_id?: number }): void {
    if (this.destroyed) {
      return;
    }

    const user = this.authService.user();
    if (!user || !this.authService.hasAnyRole(['ADMIN', 'OPERATOR'])) {
      this._linkedWallets.set([]);
      this._walletsLoading.set(false);
      return;
    }

    const capturedSessionEpoch = this.sessionEpoch;
    const capturedUserId = user.id;
    const capturedListEpoch = ++this.listRequestEpoch;

    this._walletsLoading.set(true);
    this._walletsError.set(null);

    this.api
      .listTonWallets(options)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (res) => {
          if (
            this.destroyed ||
            capturedSessionEpoch !== this.sessionEpoch ||
            capturedListEpoch !== this.listRequestEpoch ||
            this.authService.user()?.id !== capturedUserId
          ) {
            return;
          }
          this._linkedWallets.set(res.items);
          this._lastWalletsUpdatedAt.set(new Date().toISOString());
          this._walletsLoading.set(false);

          const selectedId = this._selectedWalletId();
          if (selectedId !== null && !res.items.some((w) => w.id === selectedId)) {
            this._selectedWalletId.set(null);
            this._selectedBalance.set(null);
            this._balanceError.set(null);
            this._balanceLoading.set(false);
          }
        },
        error: (err: ApiErrorInfo) => {
          if (
            this.destroyed ||
            capturedSessionEpoch !== this.sessionEpoch ||
            capturedListEpoch !== this.listRequestEpoch ||
            this.authService.user()?.id !== capturedUserId
          ) {
            return;
          }
          this._walletsError.set(err);
          this._walletsLoading.set(false);
        },
      });
  }

  /** Select a wallet for detail inspection and sync its cached balance/error signals. */
  selectWallet(walletId: number | null): void {
    this._selectedWalletId.set(walletId);
    if (walletId === null) {
      this._selectedBalance.set(null);
      this._balanceError.set(null);
      this._balanceLoading.set(false);
      return;
    }
    this._selectedBalance.set(this._balancesByWalletId()[walletId] ?? null);
    this._balanceError.set(this._balanceErrorByWalletId()[walletId] ?? null);
    this._balanceLoading.set(Boolean(this._balanceLoadingByWalletId()[walletId]));
  }

  /** Fetch public read-only TON balance for a linked wallet. Never turns errors into 0. */
  refreshBalance(walletId: number): void {
    if (this.destroyed || !Number.isInteger(walletId) || walletId < 1) {
      return;
    }

    const user = this.authService.user();
    if (!user || !this.authService.hasAnyRole(['ADMIN', 'OPERATOR'])) {
      return;
    }

    if (this._balanceLoadingByWalletId()[walletId]) {
      return;
    }

    const capturedSessionEpoch = this.sessionEpoch;
    const capturedUserId = user.id;
    const capturedBalanceEpoch = (this.balanceRequestEpochs[walletId] ?? 0) + 1;
    this.balanceRequestEpochs[walletId] = capturedBalanceEpoch;

    this._balanceLoadingByWalletId.update((prev) => ({ ...prev, [walletId]: true }));
    this._balanceErrorByWalletId.update((prev) => {
      const next = { ...prev };
      delete next[walletId];
      return next;
    });

    if (this._selectedWalletId() === walletId) {
      this._balanceLoading.set(true);
      this._balanceError.set(null);
    }

    this.api
      .getTonWalletBalance(walletId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (balance) => {
          if (
            this.destroyed ||
            capturedSessionEpoch !== this.sessionEpoch ||
            this.authService.user()?.id !== capturedUserId ||
            this.balanceRequestEpochs[walletId] !== capturedBalanceEpoch
          ) {
            return;
          }
          this._balancesByWalletId.update((prev) => ({ ...prev, [walletId]: balance }));
          this._balanceLoadingByWalletId.update((prev) => ({ ...prev, [walletId]: false }));

          if (this._selectedWalletId() === walletId) {
            this._selectedBalance.set(balance);
            this._balanceLoading.set(false);
            this._balanceError.set(null);
          }
        },
        error: (err: ApiErrorInfo) => {
          if (
            this.destroyed ||
            capturedSessionEpoch !== this.sessionEpoch ||
            this.authService.user()?.id !== capturedUserId ||
            this.balanceRequestEpochs[walletId] !== capturedBalanceEpoch
          ) {
            return;
          }
          this._balanceErrorByWalletId.update((prev) => ({ ...prev, [walletId]: err }));
          this._balanceLoadingByWalletId.update((prev) => ({ ...prev, [walletId]: false }));

          if (this._selectedWalletId() === walletId) {
            this._balanceError.set(err);
            this._balanceLoading.set(false);
          }
        },
      });
  }

  /** Soft-unlink a wallet via backend API; only refreshes list after backend confirms 200. */
  unlinkWallet(walletId: number): Promise<boolean> {
    if (this.destroyed || !Number.isInteger(walletId) || walletId < 1) {
      return Promise.resolve(false);
    }

    const user = this.authService.user();
    if (!user || !this.authService.hasAnyRole(['ADMIN', 'OPERATOR'])) {
      return Promise.resolve(false);
    }

    if (this._unlinkingWalletId() !== null) {
      return Promise.resolve(false);
    }

    const capturedSessionEpoch = this.sessionEpoch;
    const capturedUserId = user.id;
    const capturedUnlinkEpoch = ++this.unlinkRequestEpoch;

    this._unlinkingWalletId.set(walletId);
    this._unlinkError.set(null);

    return new Promise<boolean>((resolve) => {
      this.api
        .unlinkTonWallet(walletId)
        .pipe(takeUntilDestroyed(this.destroyRef))
        .subscribe({
          next: () => {
            if (
              this.destroyed ||
              capturedSessionEpoch !== this.sessionEpoch ||
              capturedUnlinkEpoch !== this.unlinkRequestEpoch ||
              this.authService.user()?.id !== capturedUserId
            ) {
              resolve(false);
              return;
            }
            this._unlinkingWalletId.set(null);
            this._unlinkError.set(null);
            this._balancesByWalletId.update((prev) => {
              const next = { ...prev };
              delete next[walletId];
              return next;
            });
            this._balanceErrorByWalletId.update((prev) => {
              const next = { ...prev };
              delete next[walletId];
              return next;
            });
            if (this._selectedWalletId() === walletId) {
              this._selectedWalletId.set(null);
              this._selectedBalance.set(null);
              this._balanceError.set(null);
              this._balanceLoading.set(false);
            }
            this.loadLinkedWallets();
            resolve(true);
          },
          error: (err: ApiErrorInfo) => {
            if (
              this.destroyed ||
              capturedSessionEpoch !== this.sessionEpoch ||
              capturedUnlinkEpoch !== this.unlinkRequestEpoch ||
              this.authService.user()?.id !== capturedUserId
            ) {
              resolve(false);
              return;
            }
            this._unlinkingWalletId.set(null);
            this._unlinkError.set(err);
            resolve(false);
          },
        });
    });
  }

  /** Clear non-active linking error/feedback banner without touching active in-flight flows. */
  clearLinkingFeedback(): void {
    if (this.inFlightLinking) {
      return;
    }
    this._linkingError.set(null);
    if (this._linkingState() === 'error' || this._linkingState() === 'linked') {
      this._linkingState.set('idle');
    }
  }

  clearUnlinkError(): void {
    this._unlinkError.set(null);
  }

  private handleSdkStatusChange(wallet: ConnectedWallet | null): void {
    if (this.destroyed) {
      return;
    }
    this._sdkConnected.set(wallet !== null);
    this._sdkAccountAddress.set(wallet?.account.address ?? null);

    if (!wallet || !this.inFlightLinking || !this.pendingChallenge) {
      return;
    }

    if (this._linkingState() === 'verifying') {
      return;
    }

    if (
      this.activeChallengeEpoch !== this.sessionEpoch ||
      this.activeLinkingUserId === null ||
      this.authService.user()?.id !== this.activeLinkingUserId
    ) {
      return;
    }

    const challenge = this.pendingChallenge;
    const expiresAtMs = Date.parse(challenge.expires_at);
    if (!Number.isFinite(expiresAtMs) || Date.now() >= expiresAtMs) {
      this.failProofLocally({
        message: 'انتهت صلاحية تحدي الربط. يرجى المحاولة مرة أخرى.',
        code: 'CHALLENGE_EXPIRED',
      });
      return;
    }

    const verifyDto = this.validateAndBuildVerifyRequest(wallet, challenge);
    if (!verifyDto) {
      return;
    }

    if (this.verifySubmittedNonces.has(verifyDto.payload)) {
      return;
    }
    this.verifySubmittedNonces.add(verifyDto.payload);

    const verifyEpoch = this.sessionEpoch;
    const verifyUserId = this.activeLinkingUserId;
    this._linkingState.set('verifying');

    this.api
      .verifyTonWallet(verifyDto)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          if (
            this.destroyed ||
            verifyEpoch !== this.sessionEpoch ||
            this.authService.user()?.id !== verifyUserId
          ) {
            return;
          }
          this.clearChallengeTimer();
          this.pendingChallenge = null;
          this.inFlightLinking = false;
          this.sdk?.setConnectRequestParameters(null);
          this._linkingError.set(null);
          this._linkingState.set('linked');
          this.loadLinkedWallets();
        },
        error: (err: ApiErrorInfo) => {
          if (
            this.destroyed ||
            verifyEpoch !== this.sessionEpoch ||
            this.authService.user()?.id !== verifyUserId
          ) {
            return;
          }
          this.clearChallengeTimer();
          this.pendingChallenge = null;
          this.inFlightLinking = false;
          this.sdk?.setConnectRequestParameters(null);
          this._linkingError.set(err);
          this._linkingState.set('error');
          if (this.sdk?.connected) {
            void this.disconnectSdk();
          }
        },
      });
  }

  private validateAndBuildVerifyRequest(
    wallet: ConnectedWallet,
    challenge: TonChallengeResponse,
  ): TonVerifyRequest | null {
    const tonProof: TonProofItemReply | undefined = wallet.connectItems?.tonProof;
    if (!tonProof || 'error' in tonProof || tonProof.name !== 'ton_proof' || !tonProof.proof) {
      this.failProofLocally({
        message: 'لم تُرسل المحفظة إثبات ملكية TON Proof صالحاً.',
        code: 'INVALID_TON_PROOF',
      });
      return null;
    }

    const account = wallet.account;
    if (
      typeof account?.walletStateInit !== 'string' ||
      account.walletStateInit.trim().length === 0 ||
      typeof account?.address !== 'string' ||
      account.address.trim().length === 0
    ) {
      this.failProofLocally({
        message: 'بيانات حساب المحفظة أو StateInit غير مكتملة.',
        code: 'INVALID_WALLET_ACCOUNT',
      });
      return null;
    }

    const walletChainNum = Number(account.chain);
    if (walletChainNum !== -239 && walletChainNum !== -3) {
      this.failProofLocally({
        message: 'شبكة TON المرسلة من المحفظة غير مدعومة.',
        code: 'UNSUPPORTED_CHAIN',
      });
      return null;
    }
    const walletChain: TonChainId = walletChainNum;

    if (
      this.activeLinkingChainId === null ||
      walletChain !== this.activeLinkingChainId ||
      walletChain !== challenge.chain_id
    ) {
      this.failProofLocally({
        message: 'شبكة المحفظة لا تطابق الشبكة المطلوبة لعملية الربط.',
        code: 'CHAIN_MISMATCH',
      });
      return null;
    }

    const { proof } = tonProof;
    if (
      typeof proof.payload !== 'string' ||
      proof.payload.length === 0 ||
      proof.payload !== challenge.nonce
    ) {
      this.failProofLocally({
        message: 'حمولة إثبات TON Proof لا تطابق التحدي النشط.',
        code: 'PROOF_PAYLOAD_MISMATCH',
      });
      return null;
    }

    if (typeof proof.signature !== 'string' || proof.signature.trim().length === 0) {
      this.failProofLocally({
        message: 'توقيع TON Proof مفقود.',
        code: 'MISSING_PROOF_SIGNATURE',
      });
      return null;
    }

    if (
      typeof proof.domain?.value !== 'string' ||
      proof.domain.value.trim().length === 0 ||
      typeof proof.domain?.lengthBytes !== 'number' ||
      !Number.isInteger(proof.domain.lengthBytes) ||
      proof.domain.lengthBytes < 1 ||
      proof.domain.lengthBytes > 128
    ) {
      this.failProofLocally({
        message: 'بيانات نطاق TON Proof غير صالحة.',
        code: 'INVALID_PROOF_DOMAIN',
      });
      return null;
    }

    if (
      typeof proof.timestamp !== 'number' ||
      !Number.isInteger(proof.timestamp) ||
      proof.timestamp <= 0
    ) {
      this.failProofLocally({
        message: 'الطابع الزمني لإثبات TON Proof غير صالح.',
        code: 'INVALID_PROOF_TIMESTAMP',
      });
      return null;
    }

    const rawAppName = wallet.device?.appName;
    const walletApp =
      typeof rawAppName === 'string' && rawAppName.trim().length > 0 && rawAppName.length <= 64
        ? rawAppName
        : null;

    return {
      address: account.address,
      chain_id: this.activeLinkingChainId,
      account_chain_id: walletChain,
      account_public_key: account.publicKey ?? null,
      wallet_state_init: account.walletStateInit,
      timestamp: proof.timestamp,
      domain_value: proof.domain.value,
      domain_length_bytes: proof.domain.lengthBytes,
      payload: proof.payload,
      signature: proof.signature,
      wallet_app: walletApp,
    };
  }

  private handleChallengeExpired(expectedEpoch: number): void {
    if (
      this.destroyed ||
      expectedEpoch !== this.sessionEpoch ||
      !this.inFlightLinking ||
      !this.pendingChallenge
    ) {
      return;
    }
    this.failProofLocally({
      message: 'انتهت صلاحية تحدي الربط. يرجى المحاولة مرة أخرى.',
      code: 'CHALLENGE_EXPIRED',
    });
  }

  private failProofLocally(error: TonLinkingError): void {
    this.clearChallengeTimer();
    this.pendingChallenge = null;
    this.inFlightLinking = false;
    this.sdk?.setConnectRequestParameters(null);
    this._linkingError.set(error);
    this._linkingState.set('error');
  }

  private handleModalStateChange(state: WalletsModalState): void {
    if (this.destroyed) {
      return;
    }
    if (state.status === 'opened') {
      this.modalEpoch = this.sessionEpoch;
      return;
    }
    if (state.status === 'closed') {
      if (this.modalEpoch !== this.sessionEpoch) {
        return;
      }
      const isAwaitingWallet =
        this.inFlightLinking && this._linkingState() === 'awaiting_wallet';
      const cancelled = state.closeReason === 'action-cancelled' && isAwaitingWallet;
      const closedProgrammaticallyOutsideVerify =
        state.closeReason === null && isAwaitingWallet;
      if (cancelled || closedProgrammaticallyOutsideVerify) {
        this.inFlightLinking = false;
        this.pendingChallenge = null;
        this.clearChallengeTimer();
        this.sdk?.setConnectRequestParameters(null);
        this._linkingState.set('idle');
      }
    }
  }

  private invalidateSessionState(): void {
    this.sessionEpoch += 1;
    this.listRequestEpoch += 1;
    this.balanceRequestEpochs = {};
    this.unlinkRequestEpoch += 1;
    this.clearChallengeTimer();
    this.inFlightLinking = false;
    this.pendingChallenge = null;
    this.activeLinkingUserId = null;
    this.activeLinkingChainId = null;
    this.sdk?.setConnectRequestParameters(null);
    if (!this.destroyed) {
      this._linkingState.set('idle');
      this._linkingError.set(null);
      this._linkedWallets.set([]);
      this._walletsLoading.set(false);
      this._walletsError.set(null);
      this._lastWalletsUpdatedAt.set(null);
      this._selectedWalletId.set(null);
      this._selectedBalance.set(null);
      this._balanceLoading.set(false);
      this._balanceError.set(null);
      this._balancesByWalletId.set({});
      this._balanceLoadingByWalletId.set({});
      this._balanceErrorByWalletId.set({});
      this._unlinkingWalletId.set(null);
      this._unlinkError.set(null);
    }
  }

  private clearChallengeTimer(): void {
    if (this.challengeTimerId !== null) {
      clearTimeout(this.challengeTimerId);
      this.challengeTimerId = null;
    }
  }
}
