import { describe, expect, it } from 'vitest';

import {
  emptyForm,
  formatPath,
  formFromRule,
  type FormRow,
  parsePath,
  type RuleForm,
  saveOp,
  toPredicates,
} from '../../src/core/form.ts';
import { OPERATORS, type Predicates, type RuleNode } from '../../src/core/types.ts';

const ruleWith = (predicates: Predicates): RuleNode => ({ type: 'rule', id: 7, predicates });

describe('formFromRule and toPredicates', () => {
  it.each(OPERATORS)('round-trips the %s operator', (operator) => {
    const predicates: Predicates = { subject: { [operator]: ['one', 'two'] } };
    const form = formFromRule(ruleWith(predicates), ['News']);
    expect(form.rows.subject).toEqual([{ operator, text: 'one\ntwo' }]);
    expect(toPredicates(form)).toEqual(predicates);
  });

  it('round-trips several fields and operators and fills the path', () => {
    const predicates: Predicates = {
      from: { ends_with: ['@substack.com'], not_in: ['a@b.c'] },
      body: { regex: ['^x$'] },
    };
    const form = formFromRule(ruleWith(predicates), ['News', 'Tech']);
    expect(form.pathText).toBe('News/Tech');
    expect(form.rows.to).toEqual([]);
    expect(toPredicates(form)).toEqual(predicates);
  });
});

describe('toPredicates', () => {
  it('concatenates the values of two rows with the same operator', () => {
    const to: FormRow[] = [
      { operator: 'in', text: 'a' },
      { operator: 'in', text: 'b\nc' },
    ];
    const form: RuleForm = { ...emptyForm(), rows: { ...emptyForm().rows, to } };
    expect(toPredicates(form)).toEqual({ to: { in: ['a', 'b', 'c'] } });
  });

  it('drops blank lines, empty rows and fields with no values', () => {
    const form: RuleForm = {
      ...emptyForm(),
      rows: {
        ...emptyForm().rows,
        cc: [{ operator: 'in', text: ' \n\n' }],
        subject: [
          { operator: 'contains', text: '' },
          { operator: 'regex', text: 'x\n  \ny' },
        ],
      },
    };
    expect(toPredicates(form)).toEqual({ subject: { regex: ['x', 'y'] } });
  });

  it('gives no predicates for an empty form', () => {
    expect(toPredicates(emptyForm())).toEqual({});
  });
});

describe('emptyForm', () => {
  it('has no rows and the given path text', () => {
    expect(emptyForm('News/')).toEqual({
      pathText: 'News/',
      rows: { from: [], to: [], cc: [], subject: [], body: [] },
    });
    expect(emptyForm().pathText).toBe('');
  });
});

describe('paths', () => {
  it('parses a path into its names', () => {
    expect(parsePath('News/Tech')).toEqual(['News', 'Tech']);
    expect(parsePath(' News / Tech/ ')).toEqual(['News', 'Tech']);
    expect(parsePath('')).toEqual([]);
  });

  it('formats names into path text', () => {
    expect(formatPath(['News', 'Tech'])).toBe('News/Tech');
    expect(formatPath([])).toBe('');
  });
});

describe('saveOp', () => {
  const form: RuleForm = {
    pathText: 'News/Tech',
    rows: { ...emptyForm().rows, from: [{ operator: 'ends_with', text: '@substack.com' }] },
  };

  it('adds a rule when there is no id', () => {
    expect(saveOp(form, null)).toEqual({
      type: 'add_rule',
      folder_path: ['News', 'Tech'],
      predicates: { from: { ends_with: ['@substack.com'] } },
    });
  });

  it('updates a rule with its folder path when there is an id', () => {
    expect(saveOp(form, 0)).toEqual({
      type: 'update_rule',
      id: 0,
      folder_path: ['News', 'Tech'],
      predicates: { from: { ends_with: ['@substack.com'] } },
    });
  });
});
