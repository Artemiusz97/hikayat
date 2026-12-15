import React from 'react'
import ReactDOM from 'react-dom/client'
import { MotionConfig } from 'motion/react'
import './i18n.js'
import App from './App.jsx'
import { StreamingProvider } from './context/StreamingContext.jsx'
import { ThemeProvider } from './theme/ThemeProvider.jsx'
import { UiPreferencesProvider } from './theme/UiPreferencesProvider.jsx'
import './index.css'

// Dynamically sync visible viewport height (excluding Edge/Chrome mobile bottom address bar and toolbars)
let lastAppHeight = 0;
let heightSyncRaf = null;

const syncAppHeight = () => {
  const rawHeight = window.visualViewport ? window.visualViewport.height : window.innerHeight;
  const nextHeight = Math.round(rawHeight || 0);
  if (nextHeight <= 0 || nextHeight === lastAppHeight) return;
  lastAppHeight = nextHeight;
  document.documentElement.style.setProperty('--app-height', `${nextHeight}px`);
};

const scheduleSyncAppHeight = () => {
  if (typeof window.requestAnimationFrame !== 'function') {
    syncAppHeight();
    return;
  }
  if (heightSyncRaf !== null) return;
  heightSyncRaf = window.requestAnimationFrame(() => {
    heightSyncRaf = null;
    syncAppHeight();
  });
};

syncAppHeight();
window.addEventListener('resize', scheduleSyncAppHeight);
window.addEventListener('orientationchange', () => {
  setTimeout(syncAppHeight, 100);
});
if (window.visualViewport) {
  window.visualViewport.addEventListener('resize', scheduleSyncAppHeight);
}

if (
  import.meta.env.PROD &&
  import.meta.env.MODE !== 'test' &&
  typeof window !== 'undefined' &&
  typeof navigator !== 'undefined' &&
  'serviceWorker' in navigator
) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
  });
}

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }
  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }
  componentDidCatch(error, errorInfo) {
    console.error("Uncaught error in UI:", error, errorInfo);
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', background: '#0a0a0f', color: '#e5e7eb', fontFamily: 'monospace', padding: '2rem', textAlign: 'center' }}>
          <h2 style={{ fontSize: '1.25rem', fontWeight: 'bold', color: '#f59e0b', marginBottom: '1rem' }}>An Unexpected Chrono-Anomaly Occurred</h2>
          <p style={{ fontSize: '0.875rem', color: '#9ca3af', maxWidth: '600px', marginBottom: '1.5rem', wordBreak: 'break-word' }}>
            {this.state.error?.message || 'Something went wrong rendering the console interface.'}
          </p>
          <button
            onClick={() => window.location.reload()}
            style={{ padding: '0.5rem 1.25rem', background: '#f59e0b', color: '#000', fontWeight: 'bold', borderRadius: '4px', border: 'none', cursor: 'pointer' }}
          >
            Reload Console
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <ThemeProvider>
        <UiPreferencesProvider>
          <MotionConfig reducedMotion="user">
            <StreamingProvider>
              <App />
            </StreamingProvider>
          </MotionConfig>
        </UiPreferencesProvider>
      </ThemeProvider>
    </ErrorBoundary>
  </React.StrictMode>,
)
