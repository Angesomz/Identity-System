import { useState } from 'react';
import CaptureInput from '../components/CaptureInput';
import MatchResult from '../components/MatchResult';
import api from '../services/api';
import useRequest from '../services/useRequest';

export default function VerifyPage() {
    const [claim, setClaim] = useState('');
    const [card, setCard] = useState(null);
    const [face, setFace] = useState(null);
    const scan = useRequest(), registry = useRequest(), comparison = useRequest();
    function changeClaim(value) {
        registry.clear(); comparison.clear(); setFace(null); setClaim(value);
    }
    async function readCard() {
        const data = await scan.run(signal => api.post('/ocr/scan-id', { image_base64: card }, { signal }));
        if (data) changeClaim(data.id_number || '');
    }
    const id = claim.trim();
    const eligible = registry.data?.is_active && registry.data?.is_enrolled && registry.data?.template_available;
    return <div className="operator-page"><h1>Verify a claimed identity</h1>
        <details><summary>Read ID from a document</summary>
            <CaptureInput label="Identity document" value={card} onChange={value => {
                scan.clear(); setCard(value); changeClaim('');
            }} />
            <button disabled={!card || scan.busy} onClick={readCard}>Read document</button>
            {scan.data && <p>Review the extracted ID before looking it up.{scan.data.full_name && ' Document name: ' + scan.data.full_name}</p>}
            {scan.error && <p role="alert">{scan.error}</p>}
        </details>
        <form onSubmit={e => { e.preventDefault(); comparison.clear(); setFace(null);
            registry.run(signal => api.get('/national-id/' + encodeURIComponent(id), { signal })); }}>
            <label>Claimed national ID<input value={claim} required maxLength={128} onChange={e => {scan.clear(); changeClaim(e.target.value);}} /></label>
            <button disabled={!id || registry.busy}>Look up identity</button>
        </form>
        {registry.error && <p role="alert">{registry.error}</p>}
        {registry.data && <section><h2>Registry record</h2><p>{registry.data.full_name} · {registry.data.national_id} · {registry.data.source}</p>
            {!eligible && <p role="status">{registry.data.is_active && registry.data.is_enrolled ? 'Template recovery required before verification.' : 'This record has no active local enrollment.'}</p>}</section>}
        {eligible && <><CaptureInput value={face} onChange={value => { comparison.clear(); setFace(value); }} />
            <button disabled={!face || comparison.busy} onClick={() => comparison.run(signal =>
                api.post('/verify', { national_id: id, image_base64: face }, { signal }))}>Compare with claimed identity</button></>}
        <div aria-live="polite">{comparison.busy && 'Comparing templates…'}{comparison.error && <p role="alert">{comparison.error}</p>}
            {comparison.data && <MatchResult key={comparison.data.request_id} result={comparison.data} />}</div></div>;
}
