import { describe, expect, it } from 'vitest';

import { createApi, type FetchFn } from '../../src/core/api.ts';
import type { TreeNode } from '../../src/core/types.ts';

type Call = { url: string; init: RequestInit | undefined };

const tree: TreeNode[] = [{ type: 'rule', id: 1, predicates: { from: { in: ['a@b.c'] } } }];
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

// A fake `fetch` that records its calls and answers every one with `response`.
function fake(response: Response): { fetchFn: FetchFn; calls: Call[] } {
  const calls: Call[] = [];
  const fetchFn: FetchFn = (url, init) => {
    calls.push({ url, init });
    return Promise.resolve(response);
  };
  return { fetchFn, calls };
}

describe('getRules', () => {
  it('reads the version and tree from a 200', async () => {
    const { fetchFn, calls } = fake(json(200, { version: 'v1', tree }));
    expect(await createApi(fetchFn).getRules()).toEqual({ kind: 'ok', version: 'v1', tree });
    expect(calls).toEqual([{ url: '/api/rules', init: undefined }]);
  });

  it("shows a broken file's 400 verbatim", async () => {
    const { fetchFn } = fake(json(400, { error: 'rules.yaml:3: bad' }));
    expect(await createApi(fetchFn).getRules()).toEqual({ kind: 'error', error: 'rules.yaml:3: bad' });
  });
});

describe('postOp', () => {
  const op = { type: 'delete_rule', id: 1 } as const;

  it('posts the version and op as JSON', async () => {
    const { fetchFn, calls } = fake(json(200, { version: 'v2', tree }));
    await createApi(fetchFn).postOp('v1', op);
    expect(calls).toEqual([
      {
        url: '/api/ops',
        init: {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{"version":"v1","op":{"type":"delete_rule","id":1}}',
        },
      },
    ]);
  });

  it('maps a 200 to ok with the new version and tree', async () => {
    const { fetchFn } = fake(json(200, { version: 'v2', tree }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'ok', version: 'v2', tree });
  });

  it('maps a 400 to an error with its message verbatim', async () => {
    const { fetchFn } = fake(json(400, { error: 'no such rule' }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'error', error: 'no such rule' });
  });

  it('maps a 409 to a conflict carrying the new version and tree', async () => {
    const { fetchFn } = fake(json(409, { error: 'the rules file changed; reload', version: 'v3', tree }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({
      kind: 'conflict',
      error: 'the rules file changed; reload',
      version: 'v3',
      tree,
    });
  });

  it('maps a non-409 error carrying a full file to a plain error, not a conflict', async () => {
    const { fetchFn } = fake(json(400, { error: 'bad op', version: 'v3', tree }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'error', error: 'bad op' });
  });

  it('maps a body-less 404 to HTTP 404', async () => {
    const { fetchFn } = fake(new Response('<html>not found</html>', { status: 404 }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'error', error: 'HTTP 404' });
  });

  it('maps a 409 without a JSON body to an error', async () => {
    const { fetchFn } = fake(new Response('busy', { status: 409 }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'error', error: 'HTTP 409' });
  });

  it('maps a 200 without a JSON body to an error', async () => {
    const { fetchFn } = fake(new Response('', { status: 200 }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({
      kind: 'error',
      error: 'HTTP 200: the response has no rules file',
    });
  });

  it('maps a 200 whose JSON lacks the tree to an error, not a broken page', async () => {
    const { fetchFn } = fake(json(200, { version: 'v2' }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({
      kind: 'error',
      error: 'HTTP 200: the response has no rules file',
    });
  });

  it('maps a 409 whose JSON lacks the version to an error carrying its message', async () => {
    const { fetchFn } = fake(json(409, { error: 'changed', tree }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'error', error: 'changed' });
  });

  it('maps a 200 with a null JSON body to an error', async () => {
    const { fetchFn } = fake(new Response('null', { status: 200 }));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({
      kind: 'error',
      error: 'HTTP 200: the response has no rules file',
    });
  });

  it('names the status when a JSON error has no message', async () => {
    const { fetchFn } = fake(json(500, {}));
    expect(await createApi(fetchFn).postOp('v1', op)).toEqual({ kind: 'error', error: 'HTTP 500' });
  });

  it('lets a rejected fetch propagate', async () => {
    const fetchFn: FetchFn = () => Promise.reject(new Error('offline'));
    await expect(createApi(fetchFn).postOp('v1', op)).rejects.toThrow('offline');
  });
});
