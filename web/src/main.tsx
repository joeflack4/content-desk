import { createRoot } from 'react-dom/client';
import { realApi } from './api';
import { App } from './App';
import { Loading } from './components/Loading';
import type { Me } from './web/client';
import { fromGithub } from './web/github';
import './styles.css';

/** The web server says who you are. The local app doesn't have that address, or says so. */
async function whoAmI(): Promise<Me | null> {
  const res = await fetch('/api/me');
  if (res.status >= 500) throw new Error();
  const me = res.ok ? await res.json().catch(() => null) as Me | null : null;
  return me?.mode === 'web' ? me : null;
}

async function start() {
  const root = createRoot(document.getElementById('root')!);
  if (new URLSearchParams(location.search).has('mock')) return root.render(<App api={(await import('./mock')).createMockApi()} />);
  const github = fromGithub();               // before anything else, so that the code doesn't stay in the address
  root.render(<div className="splash"><Loading web /></div>);       // a sleeping server takes a while to answer
  let me: Me | null;
  try {
    me = await whoAmI();
  } catch {
    return root.render(<div className="splash"><p role="alert">Cannot reach Content Desk.</p><button type="button" className="btn" onClick={() => location.reload()}>Try again</button></div>);
  }
  if (!me) return root.render(<App api={realApi} />);
  const { Web } = await import('./web/Web');
  root.render(<Web first={me} github={github} />);
}
void start();
