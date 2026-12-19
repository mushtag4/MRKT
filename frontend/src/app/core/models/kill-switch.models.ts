export interface KillSwitchState {
  kill_switch_enabled: boolean;
  reason: string | null;
  updated_by_user_id: number | null;
  updated_at: string;
}

export interface KillSwitchUpdateRequest {
  enabled: boolean;
  reason?: string | null;
}
