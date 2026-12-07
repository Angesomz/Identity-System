import React from 'react';

export default class ErrorBoundary extends React.Component {
    state = { failed: false };
    static getDerivedStateFromError() { return { failed: true }; }
    render() {
        return this.state.failed ? <main className="operator-page" role="alert">
            <h1>Workspace unavailable</h1><p>Reload to start a new request.</p>
            <button onClick={() => window.location.assign('/')}>Return to overview</button>
        </main> : this.props.children;
    }
}
