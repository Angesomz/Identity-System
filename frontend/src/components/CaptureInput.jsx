import { useEffect, useId, useRef, useState } from 'react';
import Webcam from 'react-webcam';
import { resizeImage } from '../utils/image';

export default function CaptureInput({ label = 'Subject photo', value, onChange, disabled = false }) {
    const [camera, setCamera] = useState(false);
    const [error, setError] = useState('');
    const sequence = useRef(0);
    const webcam = useRef(null);
    const file = useRef(null);
    const id = useId();
    useEffect(() => () => { sequence.current++; }, []);

    function clear() {
        sequence.current++;
        setError('');
        onChange(null);
        if (file.current) file.current.value = '';
    }

    async function upload(event) {
        const selected = event.target.files?.[0];
        if (!selected) return;
        clear();
        const ticket = sequence.current;
        try {
            if (selected.size > 8 * 1024 * 1024) throw new Error('Choose a file smaller than 8 MB.');
            const image = await resizeImage(selected, 1600, 1200);
            if (ticket === sequence.current) onChange(image);
        } catch (e) {
            if (ticket === sequence.current) setError(e.message || 'Unable to read this image.');
        }
    }

    return <fieldset disabled={disabled} className="capture-box">
        <legend>{label}</legend>
        {value ? <img className="capture-preview" src={value} alt={label + ' for this request'} /> :
            camera && <Webcam ref={webcam} audio={false} screenshotFormat="image/jpeg" className="capture-preview"
                onUserMediaError={() => { setError('Camera unavailable. Check camera permission or upload a photo.'); setCamera(false); }}
                videoConstraints={{ facingMode: 'user', width: 1280, height: 720 }} />}
        <div className="actions">
            <label htmlFor={id}>Upload image</label>
            <input id={id} type="file" ref={file} accept="image/jpeg,image/webp,image/png" onChange={upload} />
            {camera && !value ? <button type="button" onClick={() => {
                const image = webcam.current?.getScreenshot();
                if (image) { clear(); setCamera(false); onChange(image); }
                else setError('Camera is starting. Try again when a preview appears.');
            }}>Capture photo</button> : <button type="button" onClick={() => { clear(); setCamera(true); }}>Use camera</button>}
            {(value || camera) && <button type="button" onClick={() => { clear(); setCamera(false); }}>Clear photo</button>}
        </div>
        {error && <p role="alert">{error}</p>}
    </fieldset>;
}
