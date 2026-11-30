import { useState } from 'react';

import { countRules } from '../core/summary.ts';
import type { FolderNode, Op } from '../core/types.ts';

type Props = Readonly<{ folder: FolderNode; onOp: (op: Op) => void; onNewRule: (pathText: string) => void }>;

const BUTTON = 'rounded border border-slate-400 px-2 py-1 disabled:opacity-40';

// Rename, delete, and start a rule in this folder or in a subfolder of it.
export function FolderEditor({ folder, onOp, onNewRule }: Props): React.JSX.Element {
  const [name, setName] = useState(folder.name);
  const hasFolders = folder.children.some((child) => child.type === 'folder');
  const hasRules = folder.children.some((child) => child.type === 'rule');
  const count = countRules(folder);
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">Folder {folder.path.join('/')}</h2>
      <label className="block">
        <span className="mr-2">Name</span>
        <input
          className="rounded border border-slate-400 px-1"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
          }}
        />
      </label>
      <div className="flex gap-2">
        <button
          type="button"
          className={BUTTON}
          onClick={() => {
            onOp({ type: 'rename_folder', folder_path: folder.path, new_name: name });
          }}
        >
          Rename
        </button>
        <button
          type="button"
          className={BUTTON}
          onClick={() => {
            if (window.confirm(`Delete folder ${folder.name} and its ${String(count)} rules?`)) {
              onOp({ type: 'delete_folder', folder_path: folder.path });
            }
          }}
        >
          Delete
        </button>
        <button
          type="button"
          className={BUTTON}
          disabled={hasFolders}
          onClick={() => {
            onNewRule(folder.path.join('/'));
          }}
        >
          Add rule here
        </button>
        <button
          type="button"
          className={BUTTON}
          disabled={hasRules}
          onClick={() => {
            onNewRule(`${folder.path.join('/')}/`);
          }}
        >
          Add subfolder
        </button>
      </div>
    </section>
  );
}
