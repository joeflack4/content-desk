import { Fragment } from 'react';
import type { FieldDef, Option } from '../logic/fields';
import { countRules, emptyFilters, emptyGroup, needsValue, NONE, OPERATORS, operatorName, type Filters, type Group, type LabelMode, type Operator, type Rule } from '../logic/filter';
import { CheckList, Icon, Popover } from './ui';

const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const MODES: Record<LabelMode, string> = { any: 'Any of', all: 'All of', none: 'None of' };
const optionsFor = <T,>(f: FieldDef<T>): Option[] =>
  (['post_priority', 'creation_priority', 'project', 'blast'].includes(f.id)
    ? [...(f.options ?? []), { value: NONE, label: `No ${f.label.toLowerCase()}` }] : f.options ?? []);

interface Props<T> { fields: FieldDef<T>[]; quick: string[]; filters: Filters; set: (f: Filters) => void }

export function QuickFilters<T>({ fields, quick, filters, set }: Props<T>) {
  return (
    <>
      {quick.map((id) => {
        const field = fields.find((f) => f.id === id)!;
        const chosen = filters.quick[id] ?? [];
        return (
          <Popover key={id} className={`btn ghost${chosen.length ? ' active' : ''}`}
            label={<>{field.label}{chosen.length > 0 && <span className="count">{chosen.length}</span>}<Icon name="down" /></>}>
            {() => (
              <>
                {id === 'labels' && (
                  <div className="segmented" role="radiogroup" aria-label="Match labels">
                    {(Object.keys(MODES) as LabelMode[]).map((m) => (
                      <button key={m} type="button" role="radio" aria-checked={filters.labelMode === m} onClick={() => set({ ...filters, labelMode: m })}>{MODES[m]}</button>
                    ))}
                  </div>
                )}
                <CheckList options={optionsFor(field)} selected={chosen}
                  toggle={(v) => set({ ...filters, quick: { ...filters.quick, [id]: toggle(chosen, v) } })} />
              </>
            )}
          </Popover>
        );
      })}
    </>
  );
}

function ValueInput<T>({ field, rule, set }: { field: FieldDef<T>; rule: Rule; set: (values: string[]) => void }) {
  if (!needsValue(rule.op)) return null;
  const value = rule.values[0] ?? '';
  if (field.type === 'text') return <input type="text" aria-label="Value" value={value} onChange={(e) => set([e.target.value])} />;
  if (field.type === 'number') return <input type="number" aria-label="Value" value={value} onChange={(e) => set([e.target.value])} />;
  if (field.type === 'date') return <input type="date" aria-label="Value" value={value} onChange={(e) => set([e.target.value])} />;
  if (rule.op === 'gt' || rule.op === 'lt') {
    return (
      <select aria-label="Value" value={value} onChange={(e) => set([e.target.value])}>
        <option value="">Choose…</option>
        {field.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    );
  }
  const names = rule.values.map((v) => field.name?.(v) ?? v);
  return (
    <Popover className="btn" label={<>{names.length ? (names.length > 2 ? `${names.length} chosen` : names.join(', ')) : 'Choose…'}<Icon name="down" /></>}>
      {() => <CheckList options={field.options ?? []} selected={rule.values} toggle={(v) => set(toggle(rule.values, v))} />}
    </Popover>
  );
}

function GroupEditor<T>({ group, fields, set, remove, depth }: {
  group: Group; fields: FieldDef<T>[]; set: (g: Group) => void; remove?: () => void; depth: number;
}) {
  const update = (i: number, node: Rule | Group | null) =>
    set({ ...group, children: node ? group.children.map((c, j) => (j === i ? node : c)) : group.children.filter((_, j) => j !== i) });
  const blank = (id: string): Rule => ({ type: 'rule', field: id, op: OPERATORS[fields.find((f) => f.id === id)!.type][0], values: [] });
  return (
    <div className="rule-group">
      <div className="rule-head">
        <span>Match</span>
        <select aria-label="Join rules with" value={group.join} onChange={(e) => set({ ...group, join: e.target.value as Group['join'] })}>
          <option value="and">all of these (AND)</option>
          <option value="or">any of these (OR)</option>
        </select>
        {remove && <button type="button" className="icon-btn" aria-label="Remove group" onClick={remove}><Icon name="close" /></button>}
      </div>
      {group.children.map((child, i) => {
        if (child.type === 'group') return <GroupEditor key={i} group={child} fields={fields} depth={depth + 1} set={(g) => update(i, g)} remove={() => update(i, null)} />;
        const field = fields.find((f) => f.id === child.field) ?? fields[0];
        return (
          <div className="rule" key={i}>
            <select aria-label="Field" value={field.id} onChange={(e) => update(i, blank(e.target.value))}>
              {fields.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
            </select>
            <select aria-label="Operator" value={child.op} onChange={(e) => update(i, { ...child, op: e.target.value as Operator })}>
              {OPERATORS[field.type].map((op) => <option key={op} value={op}>{operatorName(op, field.type)}</option>)}
            </select>
            <ValueInput field={field} rule={child} set={(values) => update(i, { ...child, values })} />
            <button type="button" className="icon-btn" aria-label="Remove rule" onClick={() => update(i, null)}><Icon name="close" /></button>
          </div>
        );
      })}
      <div className="rule-actions">
        <button type="button" className="btn ghost" onClick={() => set({ ...group, children: [...group.children, blank(fields[0].id)] })}><Icon name="plus" /> Rule</button>
        {depth < 3 && (
          <button type="button" className="btn ghost" onClick={() => set({ ...group, children: [...group.children, { ...emptyGroup(group.join === 'and' ? 'or' : 'and'), children: [blank(fields[0].id)] }] })}>
            <Icon name="plus" /> Group
          </button>
        )}
      </div>
    </div>
  );
}

export function Advanced<T>({ fields, filters, set }: Omit<Props<T>, 'quick'>) {
  return (
    <section className="advanced" aria-label="Advanced filter">
      <GroupEditor group={filters.advanced} fields={fields} depth={0} set={(advanced) => set({ ...filters, advanced })} />
    </section>
  );
}

export function ActiveChips<T>({ fields, filters, set }: Omit<Props<T>, 'quick'>) {
  const rules = countRules(filters.advanced);
  const quick = Object.entries(filters.quick).filter(([, v]) => v.length);
  if (!rules && !quick.length) return null;
  return (
    <div className="chips">
      {quick.map(([id, values]) => {
        const field = fields.find((f) => f.id === id);
        if (!field) return null;
        return (
          <Fragment key={id}>
            {values.map((v) => (
              <button key={v} type="button" className="chip removable" aria-label={`Remove filter ${field.label} ${v === NONE ? 'none' : field.name?.(v) ?? v}`}
                onClick={() => set({ ...filters, quick: { ...filters.quick, [id]: values.filter((x) => x !== v) } })}>
                <span className="muted">{field.label}{id === 'labels' && filters.labelMode !== 'any' ? ` (${filters.labelMode})` : ''}</span>
                {v === NONE ? 'None' : field.name?.(v) ?? v}
                <Icon name="close" />
              </button>
            ))}
          </Fragment>
        );
      })}
      {rules > 0 && (
        <button type="button" className="chip removable" aria-label="Remove advanced filter" onClick={() => set({ ...filters, advanced: emptyGroup() })}>
          Advanced: {rules} {rules === 1 ? 'rule' : 'rules'}<Icon name="close" />
        </button>
      )}
      <button type="button" className="link" onClick={() => set(emptyFilters())}>Clear all</button>
    </div>
  );
}
