import axios from 'axios';

const api = axios.create({
    baseURL: import.meta.env.VITE_API_URL ?? 'http://localhost:8000',
    withCredentials: true,
    timeout: 60000
});
let token = null;
let refreshPending = null;
let epoch = 0;

export function setSession(access) {
    epoch++;
    token = access;
}
export function refreshSession() {
    if (!refreshPending) {
        const started = epoch;
        refreshPending = api.post('/auth/refresh').then(({ data }) => {
            if (started === epoch) token = data.access_token;
            return data;
        }).finally(() => { refreshPending = null; });
    }
    return refreshPending;
}
api.interceptors.request.use(config => {
    config._sessionEpoch ??= epoch;
    if (token) config.headers.Authorization = 'Bearer ' + token;
    return config;
});
api.interceptors.response.use(response => response, async error => {
    const cfg = error.config;
    if (error.response?.status === 401 && cfg && cfg._sessionEpoch === epoch && !cfg._retried &&
        !['/auth/refresh', '/auth/login'].includes(cfg.url)) {
        cfg._retried = true;
        try { await refreshSession(); }
        catch (refreshError) {
            if (cfg._sessionEpoch === epoch && refreshError.response?.status === 401) {
                setSession(null);
                window.dispatchEvent(new Event('insa-session-ended'));
            }
            throw refreshError;
        }
        if (cfg._sessionEpoch !== epoch) throw error;
        return api(cfg);
    }
    throw error;
});

export const loginOperator = data => api.post('/auth/login', data);
export const getHealth = () => api.get('/health');
export const enrollIdentity = data => api.post('/enroll', data);
export const identifyFace = data => api.post('/search/identify', data);
export const verifyIdentity = data => api.post('/verify', data);
export const listIdentities = (skip = 0, limit = 10, search = '') => api.get('/identities', { params: { skip, limit, search } });
export const getMeUser = () => api.get('/auth/me');
export const lookupNationalId = id => api.get('/national-id/' + encodeURIComponent(id));
export const deactivateIdentity = id => api.delete('/identities/' + encodeURIComponent(id));
export const scanIDDocument = data => api.post('/ocr/scan-id', data);
export default api;
