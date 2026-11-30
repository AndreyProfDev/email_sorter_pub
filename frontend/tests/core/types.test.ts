import { describe, expect, it } from 'vitest';

import { FIELDS, OPERATORS } from '../../src/core/types.ts';

// The server's edit_ops.py accepts exactly these names; a typo here would be rejected with a 400.
describe('rule vocabulary', () => {
  it('lists the five fields and seven operators the server accepts', () => {
    expect(FIELDS).toEqual(['from', 'to', 'cc', 'subject', 'body']);
    expect(OPERATORS).toEqual(['in', 'not_in', 'contains', 'not_contains', 'starts_with', 'ends_with', 'regex']);
  });
});
