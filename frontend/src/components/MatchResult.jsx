import api from '../services/api';
import useRequest from '../services/useRequest';

const labels = {
    'Match Found': 'Candidate matched', Uncertain: 'Manual review required',
    'No reliable match': 'No eligible match', VERIFIED: 'Claim verified',
    UNCERTAIN: 'Manual review required', NOT_VERIFIED: 'Claim did not match'
};
const reasons = {
    EMPTY_GALLERY: 'The active gallery is empty.', BELOW_THRESHOLD: 'Similarity fell below the review threshold.',
    REVIEW_BAND: 'The score falls in the review range.', CLOSE_CANDIDATES: 'Two candidates have similar scores.',
    ABOVE_THRESHOLD: 'The score meets the configured acceptance policy.'
};

export default function MatchResult({ result }) {
    const review = useRequest();
    const uncertain = ['Uncertain', 'UNCERTAIN'].includes(result.status);
    return <section className="result" aria-label="Comparison result">
        <h2>{labels[result.status] || result.status}</h2>
        <p>{reasons[result.reason]}</p>
        {Number.isFinite(result.confidence) && <p>Cosine similarity <strong>{result.confidence.toFixed(4)}</strong></p>}
        {result.person && <p><strong>{result.person.full_name}</strong> · {result.person.national_id}</p>}
        {result.candidates?.length > 0 && <ul>{result.candidates.map(c =>
            <li key={c.id}>{c.full_name} · {c.national_id} · {c.score.toFixed(4)}</li>)}</ul>}
        <small>Decision reference {result.request_id}</small>
        {uncertain && (review.data ? <p role="status">Review recorded.</p> : <form onSubmit={e => {
            e.preventDefault();
            const disposition = new FormData(e.currentTarget).get('disposition');
            review.run(signal => api.post('/decisions/' + result.request_id + '/review', { disposition }, { signal }));
        }}><label>Review outcome<select name="disposition" required defaultValue="">
            <option value="" disabled>Select outcome</option><option value="insufficient_evidence">Insufficient evidence</option>
            <option value="referred_for_reenrollment">Referred for re-enrollment</option>
            <option value="independently_resolved">Resolved using independent evidence</option></select></label>
            <button disabled={review.busy}>Save review</button>{review.error && <p role="alert">{review.error}</p>}</form>)}
    </section>;
}
