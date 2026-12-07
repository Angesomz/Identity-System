import { useEffect, useState } from 'react';
import { BrowserRouter, NavLink, Navigate, Route, Routes } from 'react-router-dom';
import ErrorBoundary from './components/ErrorBoundary';
import Dashboard from './pages/Dashboard';
import Enrollment from './pages/Enrollment';
import Identification from './pages/Identification';
import VerifyPage from './pages/VerifyPage';
import Records from './pages/Records';
import api, { refreshSession, setSession } from './services/api';
import { errorMessage } from './services/useRequest';
import './App.css';

export default function App() {
    const [role, setRole] = useState(null), [starting, setStarting] = useState(true);
    const [error, setError] = useState(''), [busy, setBusy] = useState(false);
    useEffect(() => {
        let active = true;
        for (const name of ['access_token', 'refresh_token', 'role', 'display_name']) localStorage.removeItem('insa_' + name);
        refreshSession().then(data => { if (active) setRole(data.role); })
            .catch(e => { if (active && e.response?.status !== 401) setError(errorMessage(e)); })
            .finally(() => { if (active) setStarting(false); });
        const expire = () => { setRole(null); setError('Session expired. Please sign in.'); };
        window.addEventListener('insa-session-ended', expire);
        return () => { active = false; window.removeEventListener('insa-session-ended', expire); };
    }, []);
    async function login(event) {
        event.preventDefault();
        const fields = Object.fromEntries(new FormData(event.currentTarget));
        setBusy(true); setError('');
        try {
            const { data } = await api.post('/auth/login', fields);
            setSession(data.access_token); setRole(data.role);
        } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
    }
    async function logout() {
        try {
            await api.post('/auth/logout'); setSession(null); setRole(null); setError('');
        } catch (e) { setError(errorMessage(e)); }
    }
    if (starting) return <main className="operator-page" role="status">Checking session…</main>;
    if (!role) return <main className="operator-page login-panel"><h1>Operator sign-in</h1><form onSubmit={login}>
        <label>Username<input name="username" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button disabled={busy}>Sign in</button>{error && <p role="alert">{error}</p>}</form></main>;
    const canOperate = role === 'admin' || role === 'operator';
    return <ErrorBoundary><BrowserRouter><nav className="operator-nav" aria-label="Workspace">
        <strong>INSA Identity</strong><NavLink to="/" end>Overview</NavLink>
        {canOperate && <><NavLink to="/identify">Identify</NavLink><NavLink to="/verify">Verify</NavLink>
        <NavLink to="/enroll">Enroll</NavLink></>}<NavLink to="/records">Records</NavLink>
        <span>{role}</span><button onClick={logout}>Sign out</button></nav>
        {error && <p role="alert">{error}</p>}
        <main><Routes><Route path="/" element={<Dashboard />} />
        {canOperate && <><Route path="/identify" element={<Identification />} /><Route path="/verify" element={<VerifyPage />} />
        <Route path="/enroll" element={<Enrollment role={role} />} /></>}
        <Route path="/records" element={<Records role={role} />} /><Route path="*" element={<Navigate replace to="/" />} />
        </Routes></main></BrowserRouter></ErrorBoundary>;
}
