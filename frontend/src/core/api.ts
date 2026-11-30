import type { Op, TreeNode } from './types.ts';

export type FetchFn = (url: string, init?: RequestInit) => Promise<Response>;
export type ApiResult =
  | { kind: 'ok'; version: string; tree: TreeNode[] }
  | { kind: 'error'; error: string }
  | { kind: 'conflict'; error: string; version: string; tree: TreeNode[] };

type Body = { error?: string; version: string; tree: TreeNode[] };

// The JSON body of a response, or undefined when it has none (the server's 404 is HTML).
async function readBody(response: Response): Promise<Body | undefined> {
  try {
    return (await response.json()) as Body;
  } catch {
    // No JSON body: fall through. (Written so no equivalent catch-block mutant exists.)
  }
  return undefined;
}

// Whether the body carries the file: a version and a tree (a 2xx or 409 without them is malformed).
function hasFile(body: Body | undefined): body is Body {
  return typeof body?.version === 'string' && Array.isArray(body.tree);
}

// Every non-2xx is an error, except a 409, which also carries the file as it is now.
async function toResult(response: Response): Promise<ApiResult> {
  const body = await readBody(response);
  const status = `HTTP ${String(response.status)}`;
  if (response.ok) {
    return hasFile(body)
      ? { kind: 'ok', version: body.version, tree: body.tree }
      : { kind: 'error', error: `${status}: the response has no rules file` };
  }
  const error = body?.error ?? status;
  if (response.status === 409 && hasFile(body)) {
    return { kind: 'conflict', error, version: body.version, tree: body.tree };
  }
  return { kind: 'error', error };
}

// The rules API over an injected `fetch`; a rejected `fetch` propagates to the caller.
export function createApi(fetchFn: FetchFn): {
  getRules: () => Promise<ApiResult>;
  postOp: (version: string, op: Op) => Promise<ApiResult>;
} {
  return {
    getRules: async () => toResult(await fetchFn('/api/rules')),
    postOp: async (version, op) =>
      toResult(
        await fetchFn('/api/ops', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ version, op }),
        }),
      ),
  };
}
