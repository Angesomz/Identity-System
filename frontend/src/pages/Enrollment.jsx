import { useState } from 'react';
import { useLocation } from 'react-router-dom';
import CaptureInput from '../components/CaptureInput';
import api from '../services/api';
import useRequest from '../services/useRequest';

export default function Enrollment({ role }) {
    const location = useLocation();
    const recoveryId = role === 'admin' ? location.state?.recoveryId : '';
    const [confirmed, setConfirmed] = useState(false);
    const [name, setName] = useState(''), [id, setId] = useState(recoveryId || ''), [image, setImage] = useState(null);
    const [generation, setGeneration] = useState(0), [recover, setRecover] = useState(!!recoveryId);
    const request = useRequest();
    function reset() {
        setConfirmed(false); setName(''); setId(''); setImage(null); setGeneration(g => g + 1);
    }
    async function submit(event) {
        event.preventDefault();
        const result = await request.run(signal => api.post(recover ? '/identities/recover-template' : '/enroll',
            { national_id: id.trim(), ...(recover ? {} : { full_name: name.trim() }), image_base64: image }, { signal }));
        if (result) reset();
    }
    return <div className="operator-page"><h1>Enrollment</h1>
        {role === 'admin' && <label>Action<select value={recover ? 'recover' : 'new'} disabled={request.busy}
            onChange={e => { request.clear(); reset(); setRecover(e.target.value === 'recover'); }}>
            <option value="new">Enroll a new identity</option><option value="recover">Recover a missing template</option></select></label>}
        <form onSubmit={submit}><fieldset disabled={request.busy}>
            <label>National ID<input value={id} required maxLength={128} onChange={e => { request.clear(); setConfirmed(false); setId(e.target.value); }} /></label>
            {!recover && <label>Full name<input value={name} required maxLength={200} onChange={e => { request.clear(); setName(e.target.value); }} /></label>}
            <CaptureInput key={generation} value={image} onChange={v => { request.clear(); setConfirmed(false); setImage(v); }} />
            {recover && <label><input type="checkbox" required disabled={!image} checked={confirmed} onChange={e => setConfirmed(e.target.checked)} /> I independently confirmed the subject belongs to this national ID.</label>}
            <button disabled={!image || !id.trim() || (!recover && !name.trim()) || (recover && !confirmed)}>{recover ? 'Save reviewed template' : 'Enroll identity'}</button>
        </fieldset></form>
        <div aria-live="polite">{request.busy && 'Saving enrollment…'}{request.error && <p role="alert">{request.error}</p>}
            {request.data && <p>{recover ? 'Reviewed template saved.' : 'Identity enrolled. Capture a new photo for the next person.'}</p>}</div>
    </div>;
}
