import { createRoot } from 'react-dom/client';
import { realApi, type Api } from './api';
import { App } from './App';
import './styles.css';

async function start() {
  let api: Api = realApi;
  if (new URLSearchParams(location.search).has('mock')) api = (await import('./mock')).createMockApi();
  createRoot(document.getElementById('root')!).render(<App api={api} />);
}
void start();
