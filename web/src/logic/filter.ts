import { asList, isEmpty, type FieldDef, type FieldType } from './fields';

export type Operator = 'any' | 'none' | 'all' | 'contains' | 'empty' | 'not_empty' | 'gt' | 'lt' | 'before' | 'after';
export interface Rule { type: 'rule'; field: string; op: Operator; values: string[] }
export interface Group { type: 'group'; join: 'and' | 'or'; children: Node[] }
export type Node = Rule | Group;
export type LabelMode = 'any' | 'all' | 'none';
export interface Filters { quick: Record<string, string[]>; labelMode: LabelMode; advanced: Group }

export const NONE = '__none';
export const emptyGroup = (join: 'and' | 'or' = 'and'): Group => ({ type: 'group', join, children: [] });
export const emptyFilters = (): Filters => ({ quick: {}, labelMode: 'any', advanced: emptyGroup() });

export const OPERATORS: Record<FieldType, Operator[]> = {
  text: ['contains', 'empty', 'not_empty'],
  enum: ['any', 'none', 'empty', 'not_empty'],
  multi: ['any', 'none', 'all', 'empty', 'not_empty'],
  number: ['gt', 'lt', 'empty', 'not_empty'],
  date: ['before', 'after', 'empty', 'not_empty'],
  priority: ['any', 'none', 'gt', 'lt', 'empty', 'not_empty'],
};
export function operatorName(op: Operator, type: FieldType): string {
  if (type === 'priority' && op === 'gt') return 'is higher than';
  if (type === 'priority' && op === 'lt') return 'is lower than';
  return {
    any: 'is any of', none: 'is none of', all: 'has all of', contains: 'contains',
    empty: 'is empty', not_empty: 'is not empty', gt: '>', lt: '<', before: 'before', after: 'after',
  }[op];
}
export const needsValue = (op: Operator) => op !== 'empty' && op !== 'not_empty';

type Fields<T> = Map<string, FieldDef<T>>;

/** null: the rule is not filled in yet, so it says nothing. */
export function evalRule<T>(rule: Rule, row: T, fields: Fields<T>): boolean | null {
  const field = fields.get(rule.field);
  if (!field) return null;
  const values = rule.values.filter((v) => v !== '');
  if (needsValue(rule.op) && values.length === 0) return null;
  const value = field.get(row);
  if (rule.op === 'empty') return isEmpty(value);
  if (rule.op === 'not_empty') return !isEmpty(value);
  const have = asList(value);
  const has = (v: string) => (v === NONE ? have.length === 0 : have.includes(v));
  switch (rule.op) {
    case 'any': return values.some(has);
    case 'none': return !values.some(has);
    case 'all': return values.every(has);
    case 'contains': return String(value ?? '').toLowerCase().includes(values[0].toLowerCase());
    case 'gt':
    case 'lt': {
      if (isEmpty(value)) return false;
      const a = Number(value);
      const b = Number(values[0]);
      // Priority 1 is the highest, so "higher than" means a smaller number.
      const greater = field.type === 'priority' ? a < b : a > b;
      const less = field.type === 'priority' ? a > b : a < b;
      return rule.op === 'gt' ? greater : less;
    }
    case 'before':
    case 'after': {
      if (isEmpty(value)) return false;
      const day = String(value).slice(0, 10);
      return rule.op === 'before' ? day < values[0] : day > values[0];
    }
  }
}

export function evalNode<T>(node: Node, row: T, fields: Fields<T>): boolean | null {
  if (node.type === 'rule') return evalRule(node, row, fields);
  const results = node.children.map((c) => evalNode(c, row, fields)).filter((r): r is boolean => r !== null);
  if (results.length === 0) return null;
  return node.join === 'and' ? results.every(Boolean) : results.some(Boolean);
}

export function quickRules(filters: Filters): Rule[] {
  return Object.entries(filters.quick)
    .filter(([, v]) => v.length > 0)
    .map(([field, values]) => ({ type: 'rule', field, values, op: field === 'labels' ? filters.labelMode : 'any' }));
}

export function makePredicate<T>(filters: Filters, list: FieldDef<T>[]): (row: T) => boolean {
  const fields: Fields<T> = new Map(list.map((f) => [f.id, f]));
  const quick = quickRules(filters);
  return (row) => quick.every((r) => evalRule(r, row, fields) !== false) && evalNode(filters.advanced, row, fields) !== false;
}

export const countRules = (node: Node): number =>
  node.type === 'rule' ? 1 : node.children.reduce((n, c) => n + countRules(c), 0);

/** Whether a filter that's filled in is about this field. */
export function usesField(filters: Filters, field: string): boolean {
  const inside = (n: Node): boolean => (n.type === 'group' ? n.children.some(inside) : n.field === field && (!needsValue(n.op) || n.values.some((v) => v !== '')));
  return !!filters.quick[field]?.length || inside(filters.advanced);
}
