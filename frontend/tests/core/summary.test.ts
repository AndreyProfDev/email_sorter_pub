import { describe, expect, it } from 'vitest';

import { countRules, summary } from '../../src/core/summary.ts';
import type { FolderNode, RuleNode } from '../../src/core/types.ts';

const rule = (id: number, predicates: RuleNode['predicates']): RuleNode => ({ type: 'rule', id, predicates });

describe('summary', () => {
  it("renders the issue's example rule", () => {
    const r = rule(7, { from: { ends_with: ['@substack.com'] }, subject: { not_contains: ['invoice'] } });
    expect(summary(r)).toBe('#7 from ends_with @substack.com · subject not_contains invoice');
  });

  it('joins several values with a comma and several operators of one field as separate clauses', () => {
    const r = rule(3, { from: { in: ['a@x.com', 'b@x.com'], not_in: ['c@x.com'] } });
    expect(summary(r)).toBe('#3 from in a@x.com, b@x.com · from not_in c@x.com');
  });
});

describe('countRules', () => {
  it('counts rules in nested folders', () => {
    const inner: FolderNode = {
      type: 'folder',
      name: 'Tech',
      path: ['News', 'Tech'],
      children: [rule(2, {}), rule(4, {})],
    };
    const outer: FolderNode = {
      type: 'folder',
      name: 'News',
      path: ['News'],
      children: [rule(1, {}), inner, rule(3, {})],
    };
    expect(countRules(outer)).toBe(4);
  });

  it('counts an empty folder as zero', () => {
    expect(countRules({ type: 'folder', name: 'x', path: ['x'], children: [] })).toBe(0);
  });
});
