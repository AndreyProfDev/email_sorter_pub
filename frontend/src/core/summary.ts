import type { FolderNode, RuleNode } from './types.ts';

// One line describing a rule: its id, then each `field operator values` clause.
export function summary(rule: RuleNode): string {
  const clauses = Object.entries(rule.predicates).flatMap(([field, operators]) =>
    Object.entries(operators).map(([operator, values]) => `${field} ${operator} ${values.join(', ')}`),
  );
  return `#${String(rule.id)} ${clauses.join(' · ')}`;
}

// The number of rules in a folder and all its subfolders.
export function countRules(folder: FolderNode): number {
  return folder.children.reduce((total, child) => total + (child.type === 'rule' ? 1 : countRules(child)), 0);
}
