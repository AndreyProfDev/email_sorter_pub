import { useState } from 'react';

import { summary } from '../core/summary.ts';
import type { FolderNode, TreeNode } from '../core/types.ts';

export type Selection =
  { kind: 'rule'; id: number } | { kind: 'folder'; path: string[] } | { kind: 'new'; pathText: string } | null;

type TreeProps = Readonly<{ nodes: TreeNode[]; selection: Selection; onSelect: (selection: Selection) => void }>;

const BUTTON = 'rounded px-1 text-left hover:bg-slate-100';
const SELECTED = 'bg-sky-100 font-semibold';

function FolderItem({
  folder,
  selection,
  onSelect,
}: Readonly<Omit<TreeProps, 'nodes'> & { folder: FolderNode }>): React.JSX.Element {
  const [open, setOpen] = useState(true);
  const selected = selection?.kind === 'folder' && selection.path.join('/') === folder.path.join('/');
  return (
    <li>
      <button
        type="button"
        className={BUTTON}
        aria-expanded={open}
        aria-label={`${open ? 'Collapse' : 'Expand'} ${folder.name}`}
        onClick={() => {
          setOpen(!open);
        }}
      >
        {open ? '▾' : '▸'}
      </button>
      <button
        type="button"
        className={`${BUTTON} ${selected ? SELECTED : ''}`}
        onClick={() => {
          onSelect({ kind: 'folder', path: folder.path });
        }}
      >
        {folder.name}
      </button>
      {open && <Tree nodes={folder.children} selection={selection} onSelect={onSelect} />}
    </li>
  );
}

// The folder/rule tree as nested lists; a click selects a folder or a rule.
export function Tree({ nodes, selection, onSelect }: TreeProps): React.JSX.Element {
  return (
    <ul className="ml-4">
      {nodes.map((node) =>
        node.type === 'folder' ? (
          <FolderItem key={node.path.join('/')} folder={node} selection={selection} onSelect={onSelect} />
        ) : (
          <li key={node.id}>
            <button
              type="button"
              className={`${BUTTON} ${selection?.kind === 'rule' && selection.id === node.id ? SELECTED : ''}`}
              onClick={() => {
                onSelect({ kind: 'rule', id: node.id });
              }}
            >
              {summary(node)}
            </button>
          </li>
        ),
      )}
    </ul>
  );
}
