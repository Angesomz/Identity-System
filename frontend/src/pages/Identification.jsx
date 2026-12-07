import { useState } from 'react';
import CaptureInput from '../components/CaptureInput';
import MatchResult from '../components/MatchResult';
import api from '../services/api';
import useRequest from '../services/useRequest';

export default function Identification() {
    const [image, setImage] = useState(null);
    const request = useRequest();
    return <div className="operator-page"><h1>Identify a person</h1>
        <p>Compare a single face with the active enrollment gallery.</p>
        <CaptureInput value={image} onChange={value => { request.clear(); setImage(value); }} />
        <button disabled={!image || request.busy} onClick={() => request.run(signal =>
            api.post('/search/identify', { image_base64: image, top_k: 5 }, { signal }))}>Search gallery</button>
        <div aria-live="polite">{request.busy && 'Searching active templates…'}
            {request.error && <p role="alert">{request.error}</p>}
            {request.data && <MatchResult key={request.data.request_id} result={request.data} />}</div>
    </div>;
}
