import { useState } from 'react';

import type { ApiResult, createApi } from '../core/api.ts';
import { emptyForm, formatPath, formFromRule } from '../core/form.ts';
import type { FolderNode, Op, RuleNode, TreeNode } from '../core/types.ts';
import { FolderEditor } from './FolderEditor.tsx';
import { RuleEditor } from './RuleEditor.tsx';
import { type Selection, Tree } from './Tree.tsx';

type Props = Readonly<{ api: ReturnType<typeof createApi>; initial: ApiResult }>;

const CONFLICT = 'the file changed on disk — reloaded';

// The rule with this id, and the path of the folder holding it.
function findRule(nodes: TreeNode[], id: number, path: string[] = []): { rule: RuleNode; path: string[] } | undefined {
  for (const node of nodes) {
    if (node.type === 'rule' && node.id === id) {
      return { rule: node, path };
    }
    const inside = node.type === 'folder' ? findRule(node.children, id, node.path) : undefined;
    if (inside) {
      return inside;
    }
  }
  return undefined;
}

function findFolder(nodes: TreeNode[], path: string[]): FolderNode | undefined {
  for (const node of nodes) {
    if (node.type === 'folder') {
      const found = formatPath(node.path) === formatPath(path) ? node : findFolder(node.children, path);
      if (found) {
        return found;
      }
    }
  }
  return undefined;
}

// The selection a successful op leads to: the selected node if it still exists, else none.
function afterOp(op: Op, selection: Selection): Selection {
  if (op.type === 'rename_folder') {
    return { kind: 'folder', path: [...op.folder_path.slice(0, -1), op.new_name] };
  }
  const gone = op.type === 'add_rule' || op.type === 'delete_rule' || op.type === 'delete_folder';
  return gone ? null : selection;
}

function stillThere(tree: TreeNode[], selection: Selection): Selection {
  if (selection?.kind === 'rule') {
    return findRule(tree, selection.id) ? selection : null;
  }
  return selection?.kind === 'folder' && !findFolder(tree, selection.path) ? null : selection;
}

// The page opens on the loaded file, or on an empty tree and the reason it did not load.
function startState(initial: ApiResult): { version: string; tree: TreeNode[]; error: string | null } {
  return initial.kind === 'error'
    ? { version: '', tree: [], error: initial.error }
    : { version: initial.version, tree: initial.tree, error: null };
}

// The page: the tree on the left, the editor of the selected node on the right.
export function App({ api, initial }: Props): React.JSX.Element {
  const start = startState(initial);
  const [version, setVersion] = useState(start.version);
  const [tree, setTree] = useState(start.tree);
  const [selection, setSelection] = useState<Selection>(null);
  const [error, setError] = useState(start.error);

  const submit = async (op: Op): Promise<void> => {
    try {
      const result = await api.postOp(version, op);
      if (result.kind === 'error') {
        setError(result.error);
        return;
      }
      setVersion(result.version);
      setTree(result.tree);
      setError(result.kind === 'conflict' ? CONFLICT : null);
      setSelection(stillThere(result.tree, result.kind === 'conflict' ? selection : afterOp(op, selection)));
    } catch (e) {
      setError(`request failed: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  const found = selection?.kind === 'rule' ? findRule(tree, selection.id) : undefined;
  const folder = selection?.kind === 'folder' ? findFolder(tree, selection.path) : undefined;
  const newRule = (pathText: string): void => {
    setError(null);
    setSelection({ kind: 'new', pathText });
  };
  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="mb-4 text-2xl font-bold">Email sorter rules</h1>
      <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-6">
        <nav aria-label="Rules tree">
          <button
            type="button"
            className="mb-2 rounded border border-slate-400 px-2 py-1"
            onClick={() => {
              newRule('');
            }}
          >
            New rule
          </button>
          <Tree
            nodes={tree}
            selection={selection}
            onSelect={(next) => {
              setError(null);
              setSelection(next);
            }}
          />
          <p className="mt-4 text-sm text-slate-600">Saved changes apply on the daemon&apos;s next poll.</p>
        </nav>
        <div>
          {error !== null && (
            <p role="alert" className="mb-3 rounded bg-red-100 p-2 text-red-800">
              {error}
            </p>
          )}
          {found && (
            <RuleEditor
              key={`rule-${String(found.rule.id)}`}
              id={found.rule.id}
              initial={formFromRule(found.rule, found.path)}
              onOp={(op) => void submit(op)}
            />
          )}
          {selection?.kind === 'new' && (
            <RuleEditor
              key={`new-${selection.pathText}`}
              id={null}
              initial={emptyForm(selection.pathText)}
              onOp={(op) => void submit(op)}
            />
          )}
          {folder && (
            <FolderEditor
              key={`folder-${formatPath(folder.path)}`}
              folder={folder}
              onOp={(op) => void submit(op)}
              onNewRule={newRule}
            />
          )}
        </div>
      </div>
    </main>
  );
}
