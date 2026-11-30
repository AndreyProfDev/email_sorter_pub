import { type Field, FIELDS, type Op, type Operator, OPERATORS, type Predicates, type RuleNode } from './types.ts';

export type FormRow = { operator: Operator; text: string };
export type RuleForm = { pathText: string; rows: Record<Field, FormRow[]> };

// A form with no rows, for a new rule; `pathText` pre-fills the folder path.
export function emptyForm(pathText = ''): RuleForm {
  return { pathText, rows: { from: [], to: [], cc: [], subject: [], body: [] } };
}

// The form showing a rule: one row per operator of each field, one value per line.
export function formFromRule(rule: RuleNode, path: string[]): RuleForm {
  const form = emptyForm(formatPath(path));
  for (const field of FIELDS) {
    const operators = rule.predicates[field] ?? {};
    form.rows[field] = OPERATORS.flatMap((operator) => {
      const values = operators[operator];
      return values ? [{ operator, text: values.join('\n') }] : [];
    });
  }
  return form;
}

// The predicates a form describes. Blank lines are dropped, rows with the same operator are
// concatenated, and a field with no values is left out; the server judges the rest.
export function toPredicates(form: RuleForm): Predicates {
  const predicates: Predicates = {};
  for (const field of FIELDS) {
    const operators: Partial<Record<Operator, string[]>> = {};
    for (const { operator, text } of form.rows[field]) {
      const values = text.split('\n').filter((line) => line.trim() !== '');
      if (values.length > 0) {
        operators[operator] = [...(operators[operator] ?? []), ...values];
      }
    }
    if (Object.keys(operators).length > 0) {
      predicates[field] = operators;
    }
  }
  return predicates;
}

// `News / Tech/` becomes `['News', 'Tech']`.
export function parsePath(text: string): string[] {
  return text
    .split('/')
    .map((name) => name.trim())
    .filter((name) => name !== '');
}

export function formatPath(path: string[]): string {
  return path.join('/');
}

// The operation Save sends: `add_rule` for a new rule (null id), else `update_rule`, which always
// carries the path (the server moves the rule only when it differs).
export function saveOp(form: RuleForm, id: number | null): Op {
  const predicates = toPredicates(form);
  const folder_path = parsePath(form.pathText);
  return id === null
    ? { type: 'add_rule', folder_path, predicates }
    : { type: 'update_rule', id, predicates, folder_path };
}
