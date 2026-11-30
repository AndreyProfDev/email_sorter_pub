export const FIELDS = ['from', 'to', 'cc', 'subject', 'body'] as const;
export const OPERATORS = ['in', 'not_in', 'contains', 'not_contains', 'starts_with', 'ends_with', 'regex'] as const;

export type Field = (typeof FIELDS)[number];
export type Operator = (typeof OPERATORS)[number];
export type Predicates = Partial<Record<Field, Partial<Record<Operator, string[]>>>>;

export type RuleNode = { type: 'rule'; id: number; predicates: Predicates };
export type FolderNode = { type: 'folder'; name: string; path: string[]; children: TreeNode[] };
export type TreeNode = RuleNode | FolderNode;

// The six edit operations the server accepts (edit_ops.py); a folder is created only by `add_rule`.
export type Op =
  | { type: 'add_rule'; folder_path: string[]; predicates: Predicates }
  | { type: 'update_rule'; id: number; predicates: Predicates; folder_path: string[] }
  | { type: 'delete_rule'; id: number }
  | { type: 'move_rule'; id: number; direction: 'up' | 'down' }
  | { type: 'rename_folder'; folder_path: string[]; new_name: string }
  | { type: 'delete_folder'; folder_path: string[] };
