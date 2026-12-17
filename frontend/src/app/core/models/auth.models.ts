export type RoleCode = 'ADMIN' | 'OPERATOR' | 'ANALYST' | 'VIEWER';

export interface AuthUser {
  id: number;
  email: string;
  username: string;
  is_active: boolean;
  roles: RoleCode[];
}

export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  csrf_token: string;
  user: AuthUser;
}
