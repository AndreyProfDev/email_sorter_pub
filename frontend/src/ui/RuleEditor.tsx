import { useState } from 'react';

import { type FormRow, type RuleForm, saveOp } from '../core/form.ts';
import { type Field, FIELDS, type Op, OPERATORS } from '../core/types.ts';

type Props = Readonly<{ id: number | null; initial: RuleForm; onOp: (op: Op) => void }>;
type BlockProps = Readonly<{ field: Field; rows: FormRow[]; onChange: (rows: FormRow[]) => void }>;

const BUTTON = 'rounded border border-slate-400 px-2 py-1 disabled:opacity-40';
const INPUT = 'rounded border border-slate-400 px-1';

// The rows (operator select and values textarea) of one field, with add and remove.
function FieldBlock({ field, rows, onChange }: BlockProps): React.JSX.Element {
  const change = (index: number, row: Partial<FormRow>): void => {
    onChange(rows.map((r, i) => (i === index ? { ...r, ...row } : r)));
  };
  return (
    <fieldset className="space-y-1 border-t border-slate-300 pt-2">
      <legend className="font-semibold">{field}</legend>
      {rows.map((row, index) => (
        // Rows have no identity apart from their position.
        <div key={index} className="flex items-start gap-2">
          <label>
            <span className="mr-1">{field} operator</span>
            <select
              className={INPUT}
              value={row.operator}
              onChange={(e) => {
                change(index, { operator: OPERATORS.find((o) => o === e.target.value) ?? row.operator });
              }}
            >
              {OPERATORS.map((operator) => (
                <option key={operator}>{operator}</option>
              ))}
            </select>
          </label>
          <label>
            <span className="mr-1">{field} values, one per line</span>
            <textarea
              className={INPUT}
              rows={2}
              value={row.text}
              onChange={(e) => {
                change(index, { text: e.target.value });
              }}
            />
          </label>
          <button
            type="button"
            className={BUTTON}
            onClick={() => {
              onChange(rows.filter((_, i) => i !== index));
            }}
          >
            Remove {field} row
          </button>
        </div>
      ))}
      <button
        type="button"
        className={BUTTON}
        onClick={() => {
          onChange([...rows, { operator: 'in', text: '' }]);
        }}
      >
        Add {field} row
      </button>
    </fieldset>
  );
}

// The form of one rule (id null: a new one): folder path, rows of operator and values per field.
export function RuleEditor({ id, initial, onOp }: Props): React.JSX.Element {
  const [form, setForm] = useState(initial);
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">{id === null ? 'New rule' : `Rule #${String(id)}`}</h2>
      <label className="block">
        <span className="mr-2">Folder path</span>
        <input
          className={INPUT}
          value={form.pathText}
          onChange={(e) => {
            setForm({ ...form, pathText: e.target.value });
          }}
        />
      </label>
      {FIELDS.map((field) => (
        <FieldBlock
          key={field}
          field={field}
          rows={form.rows[field]}
          onChange={(rows) => {
            setForm({ ...form, rows: { ...form.rows, [field]: rows } });
          }}
        />
      ))}
      <div className="flex gap-2">
        <button
          type="button"
          className={BUTTON}
          onClick={() => {
            onOp(saveOp(form, id));
          }}
        >
          Save
        </button>
        {(['delete', 'up', 'down'] as const).map((action) => (
          <button
            key={action}
            type="button"
            className={BUTTON}
            disabled={id === null}
            onClick={() => {
              if (id !== null) {
                onOp(action === 'delete' ? { type: 'delete_rule', id } : { type: 'move_rule', id, direction: action });
              }
            }}
          >
            {action === 'delete' ? 'Delete' : `Move ${action}`}
          </button>
        ))}
      </div>
    </section>
  );
}
