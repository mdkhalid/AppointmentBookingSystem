import { useEffect, useState } from 'react';
import { api, getApiToken, setApiToken, tokenInfo, type Appointment, type CallRecord, type HistoryEvent,
         type Overview, type PatientHistory, type Tenant } from './api';
import { t, type Lang } from './i18n';

type Panel = 'overview' | 'live' | 'appointments' | 'patients' | 'calls' | 'handoffs' | 'analytics' | 'settings';
const DEFAULT_TENANT = 't_demo';

export default function App() {
  const [lang, setLang] = useState<Lang>('en');
  const [panel, setPanel] = useState<Panel>('overview');
  const [tenantId, setTenantId] = useState(DEFAULT_TENANT);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [calls, setCalls] = useState<CallRecord[]>([]);
  const [handoffs, setHandoffs] = useState<CallRecord[]>([]);
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [phone, setPhone] = useState('+919876543210');
  const [history, setHistory] = useState<PatientHistory | null>(null);
  const [config, setConfig] = useState({ agent_name: 'Sahayika', slot_minutes: 15, fallback_number: '' });
  const [apiToken, setApiTokenValue] = useState(getApiToken());
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const tr = (key: Parameters<typeof t>[1]) => t(lang, key);

  async function refresh(targetTenant = tenantId) {
    setLoading(true); setError('');
    try {
      const tn = await api.tenants();
      setTenants(tn);
      const ids = tn.map(t => t.id);
      const effective = ids.includes(targetTenant) ? targetTenant : (ids[0] || DEFAULT_TENANT);
      if (effective !== targetTenant) setTenantId(effective);
      const [ov, ap, cl, ho] = await Promise.all([
        api.overview(effective), api.appointments(effective), api.calls(effective),
        api.handoffs(effective),
      ]);
      setOverview(ov); setAppointments(ap.items); setCalls(cl.items); setHandoffs(ho.items);
      const current = tn.find(x => x.id === effective);
      if (current) setConfig({ agent_name: current.agent_name, slot_minutes: current.slot_minutes,
                               fallback_number: current.fallback_number || '' });
      else setConfig({ agent_name: 'Sahayika', slot_minutes: 15, fallback_number: '' });
      setHistory(null);
    } catch (e) { setError(String(e)); }
    finally { setLoading(false); }
  }

  useEffect(() => { void refresh(tenantId); }, [tenantId]);
  useEffect(() => { if (panel === 'patients' && history) void searchPatient(); }, [lang]);

  async function searchPatient() {
    setError('');
    try { setHistory(await api.history(tenantId, phone)); }
    catch (e) { setError(String(e)); }
  }

  async function saveConfig() {
    setError('');
    try { await api.updateConfig(tenantId, config); await refresh(tenantId); }
    catch (e) { setError(String(e)); }
  }

  function saveToken() {
    setApiToken(apiToken.trim());
    void refresh();
  }

  const info = tokenInfo(apiToken);
  const role = info.role || (apiToken ? 'platform_admin' : 'dev');
  const roleRank: Record<string, number> = { dev: 99, agent: 1, manager: 2, admin: 3, platform_admin: 4 };
  const can = (min: 'agent'|'manager'|'admin') => (roleRank[role] ?? 0) >= roleRank[min];
  const nav: Array<[Panel, Parameters<typeof t>[1]]> = [
    ['overview', 'overview'], ['live', 'live'], ['appointments', 'appointments'],
    ...(can('manager') ? ([['patients', 'patients']] as Array<[Panel, Parameters<typeof t>[1]]>) : []),
    ['calls', 'calls'], ['handoffs', 'handoffs'],
    ...(can('manager') ? ([['analytics', 'analytics']] as Array<[Panel, Parameters<typeof t>[1]]>) : []),
    ...(can('admin') ? ([['settings', 'settings']] as Array<[Panel, Parameters<typeof t>[1]]>) : []),
  ];

  useEffect(() => { if (!nav.find(([id]) => id === panel)) setPanel('overview'); }, [role, panel]);

  const callTable = (rows: CallRecord[], showSummary = false) => (
    <table>
      <thead><tr><th>ID</th><th>{tr('time')}</th><th>{tr('language')}</th>
        <th>{tr('intent')}</th><th>{tr('outcome')}</th><th>{tr('duration')}</th>
        <th>Tokens</th>{showSummary && <th>Summary</th>}</tr></thead>
      <tbody>{rows.map(c => <tr key={c.id}>
        <td>{c.id}</td><td>{c.at.slice(0, 16).replace('T', ' ')}</td><td>{c.language}</td>
        <td>{c.intent || '—'}</td><td><span className={`badge ${c.outcome}`}>{c.outcome}</span></td>
        <td>{c.duration_s}</td><td>{c.tokens_in}/{c.tokens_out}</td>
        {showSummary && <td>{c.summary || '—'}</td>}
      </tr>)}</tbody>
    </table>
  );

  const apptTable = (rows: Appointment[]) => (
    <table>
      <thead><tr><th>{tr('doctor')}</th><th>{tr('time')}</th><th>{tr('status')}</th>
        <th>Code</th><th>Patient</th><th>Phone</th></tr></thead>
      <tbody>{rows.map(a => <tr key={a.appointment_id}>
        <td>{a.doctor_id}</td><td>{a.starts_at.slice(0, 16).replace('T', ' ')}</td>
        <td><span className={`badge ${a.status}`}>{a.status}</span></td>
        <td>{a.confirmation}</td><td>{a.patient_name}</td><td>{a.patient_phone}</td>
      </tr>)}</tbody>
    </table>
  );

  const eventTable = (rows: HistoryEvent[]) => (
    <table>
      <thead><tr><th>{tr('time')}</th><th>Event</th><th>Actor</th><th>Old</th><th>New</th></tr></thead>
      <tbody>{rows.map(e => <tr key={e.id}>
        <td>{e.at.slice(0, 16).replace('T', ' ')}</td>
        <td><span className={`badge ${e.type}`}>{e.type}</span></td><td>{e.actor}</td>
        <td>{e.old_starts_at ? e.old_starts_at.slice(0, 16).replace('T', ' ') : '—'}</td>
        <td>{e.new_starts_at ? e.new_starts_at.slice(0, 16).replace('T', ' ') : '—'}</td>
      </tr>)}</tbody>
    </table>
  );

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">{tr('title')}<small>{tr('subtitle')}</small></div>
        <nav className="nav">
          {nav.map(([id, label]) => (
            <button key={id} className={panel === id ? 'active' : ''} onClick={() => setPanel(id)}>
              {tr(label)}
            </button>
          ))}
        </nav>
      </aside>
      <main className="main">
        <div className="topbar">
          <div><h1>{tr(nav.find(([id]) => id === panel)![1])}</h1>
            <p>{(tenants.find(t => t.id === tenantId) || tenants[0])?.name || 'Clinic'} | {tenantId} | {loading ? tr('loading') : ''} | role: {role}{info.tenant_id ? ' (' + info.tenant_id + ')' : ''}</p></div>
          <div className="controls">
            <label className="muted" style={{display:'flex',alignItems:'center',gap:8}}>
              <span>{tr('clinicName')}</span>
              <select value={tenantId} onChange={e => setTenantId(e.target.value)} disabled={!info.crossTenant && !!info.tenant_id} style={{padding:'8px 10px',borderRadius:8,border:'1px solid #d6deea', background:'#fff'}}>
                {(tenants.length ? tenants : [{id:tenantId,name:tenantId} as Tenant]).map(t => (
                  <option key={t.id} value={t.id}>{t.name} ({t.id})</option>
                ))}
              </select>
            </label>
            <button className="btn secondary" onClick={() => setLang(lang === 'en' ? 'hi' : 'en')}>
              {lang === 'en' ? '?????' : 'English'}
            </button>
            <button className="btn" onClick={() => void refresh(tenantId)}>{tr('refresh')}</button>
          </div>
        </div>
        {error && <div className="error">{tr('error')}: {error}</div>}

        {panel === 'overview' && <>
          <div className="cards">
            <div className="card"><div className="label">{tr('totalCalls')}</div><div className="value">{overview?.total_calls ?? 0}</div></div>
            <div className="card"><div className="label">{tr('bookings')}</div><div className="value">{overview?.confirmed_appointments ?? 0}</div></div>
            <div className="card"><div className="label">{tr('handoffsCount')}</div><div className="value">{overview?.handoff_calls ?? 0}</div></div>
            <div className="card"><div className="label">{tr('cost')}</div><div className="value">₹{overview?.cost_inr ?? 0}</div></div>
          </div>
          <div className="panel"><h2>{tr('callHistory')}</h2>{calls.length ? callTable(calls.slice(0, 10)) : <p className="muted">{tr('noData')}</p>}</div>
        </>}

        {panel === 'live' && <div className="panel">
          <h2>{tr('live')}</h2>
          <p className="muted">{tr('listen')}</p>
          {callTable(calls.slice(0, 10))}
        </div>}

        {panel === 'appointments' && <div className="panel">
          <h2>{tr('appointmentHistory')}</h2>
          {appointments.length ? apptTable(appointments) : <p className="muted">{tr('noData')}</p>}
        </div>}

        {panel === 'patients' && <>
          <div className="panel"><h2>{tr('patient')}</h2>
            <div className="row">
              <input value={phone} onChange={e => setPhone(e.target.value)} placeholder={tr('searchPhone')} />
              <button className="btn" onClick={() => void searchPatient()}>{tr('search')}</button>
            </div>
            {history && <>
              <p className="muted">{history.patient.name || '—'} · {history.patient.phone} ·
                {history.patient.consent ? ' ✓ consent' : ' ✗ no consent'}</p>
              <h3>{tr('appointmentHistory')}</h3>
              {history.appointments.length ? apptTable(history.appointments) : <p className="muted">{tr('noHistory')}</p>}
              <h3>{tr('callHistory')}</h3>
              {history.calls.length ? callTable(history.calls) : <p className="muted">{tr('noData')}</p>}
              <h3>{tr('changeTrail')}</h3>
              {history.events.length ? eventTable(history.events) : <p className="muted">{tr('noData')}</p>}
            </>}
          </div>
        </>}

        {panel === 'calls' && <div className="panel">
          <h2>{tr('callHistory')}</h2>
          {calls.length ? callTable(calls) : <p className="muted">{tr('noData')}</p>}
        </div>}

        {panel === 'handoffs' && <div className="panel">
          <h2>{tr('handoffs')}</h2>
          {handoffs.length ? callTable(handoffs, true) : <p className="muted">{tr('noData')}</p>}
        </div>}

        {panel === 'analytics' && <>
          <div className="cards">
            <div className="card"><div className="label">{tr('tokens')}</div>
              <div className="value">{overview?.tokens_in ?? 0} / {overview?.tokens_out ?? 0}</div></div>
            <div className="card"><div className="label">{tr('bookings')}</div>
              <div className="value">{overview?.booked_calls ?? 0}</div></div>
            <div className="card"><div className="label">{tr('confirmed')}</div>
              <div className="value">{overview?.confirmed_appointments ?? 0}</div></div>
            <div className="card"><div className="label">{tr('cancelled')}</div>
              <div className="value">{overview?.cancelled_appointments ?? 0}</div></div>
          </div>
          <div className="panel"><h2>{tr('languageMix')}</h2>
            <p className="muted">{JSON.stringify(overview?.language_mix ?? {})}</p>
          </div>
        </>}

        {panel === 'settings' && <div className="panel">
          <h2>{tr('settings')}</h2>
          <div className="form-grid">
            <label>{tr('clinicName')}<input disabled value={(tenants.find(t=>t.id===tenantId) || tenants[0])?.name || tenantId} /></label>
            <label>{tr('agentName')}<input value={config.agent_name}
              onChange={e => setConfig({ ...config, agent_name: e.target.value })} /></label>
            <label>{tr('slotMinutes')}<input type="number" value={config.slot_minutes}
              onChange={e => setConfig({ ...config, slot_minutes: Number(e.target.value) })} /></label>
            <label>{tr('fallback')}<input value={config.fallback_number}
              onChange={e => setConfig({ ...config, fallback_number: e.target.value })} /></label>
          </div>
          <div className="row" style={{ marginTop: 16 }}>
            <button className="btn" onClick={() => void saveConfig()}>{tr('save')}</button>
          </div>
          <div className="form-grid" style={{ marginTop: 24 }}>
            <label>{tr('apiToken')}<input type="password" value={apiToken}
              onChange={e => setApiTokenValue(e.target.value)}
              placeholder="Bearer token (not needed in local dev without secrets)" /></label>
          </div>
          <div className="row" style={{ marginTop: 16 }}>
            <button className="btn secondary" onClick={saveToken}>{tr('saveToken')}</button>
          </div>
        </div>}
      </main>
    </div>
  );
}
