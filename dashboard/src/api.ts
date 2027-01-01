/** Typed API client for the FastAPI backend (all calls tenant-scoped). */
export interface Slot { iso: string; doctor_name: string; label_hi: string; label_en: string; }
export interface Appointment {
  appointment_id: string; doctor_id: string; starts_at: string; ends_at: string;
  status: string; confirmation: string; patient_name: string; patient_phone: string; language: string;
}
export interface CallRecord {
  id: string; at: string; direction: string; language: string; intent: string;
  outcome: string; turns: number; tokens_in: number; tokens_out: number;
  cost_inr: number; duration_s: number; recording_url: string; summary?: string;
}
export interface HistoryEvent {
  id: string; appointment_id: string; type: string; actor: string;
  old_starts_at: string | null; new_starts_at: string | null; at: string;
}
export interface PatientHistory {
  patient: { id: string; phone: string; name: string; preferred_lang: string; consent: boolean };
  appointments: Appointment[]; calls: CallRecord[]; events: HistoryEvent[];
}
export interface Overview {
  total_appointments: number; confirmed_appointments: number; cancelled_appointments: number;
  total_calls: number; booked_calls: number; handoff_calls: number;
  tokens_in: number; tokens_out: number; cost_inr: number; language_mix: Record<string, number>;
}
export interface Tenant {
  id: string; name: string; phone_number: string; timezone: string;
  slot_minutes: number; agent_name: string; languages: string[]; fallback_number?: string;
}

const TOKEN_KEY = 'clinica_api_token';

export function getApiToken(): string {
  try { return localStorage.getItem(TOKEN_KEY) || ''; } catch { return ''; }
}

export function setApiToken(token: string): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch { /* storage unavailable */ }
}

export interface TokenInfo { role?: string; tenant_id?: string; crossTenant: boolean; }

export function tokenInfo(token: string): TokenInfo {
  if (!token) return { crossTenant: true }; // local dev / no auth
  const parts = token.split('.');
  if (parts.length !== 3) return { role: 'platform_admin', crossTenant: true }; // ADMIN_API_TOKEN
  try {
    const b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const json = JSON.parse(atob(b64.padEnd(Math.ceil(b64.length / 4) * 4, '=')));
    const role = typeof json.role === 'string' ? json.role : undefined;
    const tenant_id = typeof json.tenant_id === 'string' ? json.tenant_id : undefined;
    return { role, tenant_id, crossTenant: role === 'platform_admin' };
  } catch {
    return { crossTenant: true };
  }
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const token = getApiToken();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
}

async function get<T>(path: string, params?: Record<string, string>): Promise<T> {
  const qs = params ? '?' + new URLSearchParams(params).toString() : '';
  const res = await fetch(`/v1${path}${qs}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = {
  overview: (tenant_id: string) => get<Overview>('/analytics/overview', { tenant_id }),
  appointments: (tenant_id: string) => get<{ items: Appointment[] }>('/appointments', { tenant_id }),
  calls: (tenant_id: string) => get<{ items: CallRecord[] }>('/calls', { tenant_id }),
  handoffs: (tenant_id: string) => get<{ items: CallRecord[] }>('/handoffs', { tenant_id }),
  history: (tenant_id: string, phone: string) => get<PatientHistory>('/history', { tenant_id, phone }),
  tenants: () => get<Tenant[]>('/tenants'),
  availability: (tenant_id: string, lang: string) =>
    get<{ slots: Slot[] }>('/availability', { tenant_id, lang }),
  updateConfig: async (tenant_id: string, patch: Record<string, unknown>) => {
    const res = await fetch(`/v1/tenants/${tenant_id}/config`, {
      method: 'PATCH', headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(patch),
    });
    if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
    return res.json();
  },
};
