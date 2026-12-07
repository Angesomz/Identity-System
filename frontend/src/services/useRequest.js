import { useCallback, useEffect, useRef, useState } from 'react';

export function errorMessage(error) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map(item => item.msg).join('. ');
    return error.message || 'Request failed. Please retry.';
}

export default function useRequest() {
    const current = useRef(null);
    const [state, setState] = useState({});

    const clear = useCallback(() => {
        current.current?.abort();
        current.current = null;
        setState({});
    }, []);

    useEffect(() => () => { current.current?.abort(); }, []);

    const run = useCallback(async operation => {
        current.current?.abort();
        const controller = new AbortController();
        current.current = controller;
        setState({ busy: true });
        try {
            const response = await operation(controller.signal);
            if (controller.signal.aborted) return;
            setState({ data: response.data });
            return response.data;
        } catch (error) {
            if (!controller.signal.aborted) setState({ error: errorMessage(error) });
        }
    }, []);
    return { ...state, run, clear };
}
