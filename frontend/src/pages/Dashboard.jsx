import { useEffect, useState } from 'react';
import api from '../services/api';
import { errorMessage } from '../services/useRequest';

export default function Dashboard() {
    const [status, setStatus] = useState(null), [error, setError] = useState('');
    useEffect(() => {
        const controller = new AbortController();
        Promise.all(['/health', '/gallery/status'].map(url => api.get(url, { signal: controller.signal })))
            .then(([health, gallery]) => { if (!controller.signal.aborted) setStatus({ ...gallery.data, version: health.data.version }); })
            .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)); });
        return () => controller.abort();
    }, []);
    return <div className="operator-page"><h1>Gallery overview</h1>{error && <p role="alert">{error}</p>}
        {status ? <><dl className="counts">{[['Active identities', status.active], ['Stored templates', status.with_template],
            ['Awaiting recovery', status.pending_review]].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            <p>{status.pending_review ? 'Identification is unavailable until every active record has a reviewed template. Individual verification is available for recovered records.'
            : 'All active identity records have a stored template.'}</p><small>Gateway {status.version}</small></> : !error && <p>Loading gallery status…</p>}</div>;
}
