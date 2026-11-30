import './index.css';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { type ApiResult, createApi } from './core/api.ts';
import { App } from './ui/App.tsx';

const root = document.getElementById('root');
if (!root) {
  throw new Error('index.html has no #root element');
}
const api = createApi(window.fetch.bind(window));
const failed = (e: unknown): ApiResult => ({
  kind: 'error',
  error: `request failed: ${e instanceof Error ? e.message : String(e)}`,
});
// The page opens on the file as it is now, or on the reason it could not be read.
void api
  .getRules()
  .catch(failed)
  .then((initial) => {
    createRoot(root).render(
      <StrictMode>
        <App api={api} initial={initial} />
      </StrictMode>,
    );
  });
