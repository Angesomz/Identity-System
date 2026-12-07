import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../services/api';
import { errorMessage } from '../services/useRequest';

const size = 10;
export default function Records({ role }) {
    const [search, setSearch] = useState(''), [filter, setFilter] = useState('all'), [page, setPage] = useState(0);
    const [data, setData] = useState(null), [error, setError] = useState(''), [revision, setRevision] = useState(0);
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        const control = new AbortController();
        const delay = setTimeout(async () => {
            try {
                const params = { skip: page * size, limit: size, search, active: filter === 'all' ? undefined : filter === 'active' };
                const res = await api.get('/identities', { params, signal: control.signal });
                if (!control.signal.aborted) { setData(res.data); setError(''); }
            } catch (e) { if (!control.signal.aborted) { setData(null); setError(errorMessage(e)); } }
        }, 150);
        return () => { clearTimeout(delay); control.abort(); };
    }, [search, filter, page, revision]);
    async function deactivate(person) {
        if (!window.confirm('Deactivate ' + person.full_name + ' (' + person.national_id + ')?')) return;
        setBusy(true);
        try {
            await api.delete('/identities/' + encodeURIComponent(person.national_id));
            setData(null); setPage(0); setRevision(n => n + 1);
        } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
    }
    function change(setter, value) { setData(null); setPage(0); setter(value); }
    return <div className="operator-page"><h1>Identity records</h1>
        <div className="actions"><label>Search name or ID<input value={search} onChange={e => change(setSearch, e.target.value)} /></label>
        <label>Status<select value={filter} onChange={e => change(setFilter, e.target.value)}>
            <option value="all">All</option><option value="active">Active</option><option value="inactive">Inactive</option></select></label></div>
        {error && <p role="alert">{error}</p>}{data && <><p>{data.count} matching records</p><div className="table-scroll"><table>
        <thead><tr><th>Name</th><th>National ID</th><th>Status</th><th>Face template</th>{role === 'admin' && <th>Action</th>}</tr></thead>
        <tbody>{data.identities.map(p => <tr key={p.id}><td>{p.full_name}</td><td>{p.national_id}</td>
            <td>{p.is_active ? 'Active' : 'Inactive'}</td><td>{p.template_available ? 'Stored' : p.is_active && role === 'admin' ?
                <Link to="/enroll" state={{ recoveryId: p.national_id }}>Recover template</Link> : 'Awaiting review'}</td>{role === 'admin' && <td>{p.is_active &&
                <button disabled={busy} onClick={() => deactivate(p)}>Deactivate</button>}</td>}</tr>)}</tbody></table></div>
        <div className="actions"><button disabled={page === 0} onClick={() => { setData(null); setPage(page - 1); }}>Previous</button>
            <span>Page {page + 1}</span><button disabled={(page + 1) * size >= data.count} onClick={() => { setData(null); setPage(page + 1); }}>Next</button></div></>}</div>;
}
