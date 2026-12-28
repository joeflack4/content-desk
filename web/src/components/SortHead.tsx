import type { FieldDef } from '../logic/fields';
import { toggleSort, type Sort } from '../logic/sort';
import { Icon } from './ui';

const HOW = 'Sort. Shift-click adds a second sort.';

/** What the columns with less obvious names mean. */
export const ABOUT = {
  manual: 'Your own order: 1 goes out first. A new blast starts after the others with the same post priority. Click a number to type another, or drag a row.',
  id: 'A number that stays the same, to say which one you mean.',
  audience: 'Who it’s for: Users are people who use the app. Devs / Employers are developers, and people who might hire you.',
  project: 'The project of its posts. Multiple: they’re about several. None: about none.',
  gaps: 'Parts of the text you still have to fill in before you post: notes to you, such as [TODO: what you thought of it], and missing links, such as [article link].',
  blasts: 'The blasts this post is in. A blast is a set of posts that go out together, in order.',
};

export function SortHead<T>({ id, label, about, field, sorts, setSorts }: {
  id: string; label: string; about?: string; field?: FieldDef<T>; sorts: Sort[]; setSorts: (s: Sort[]) => void;
}) {
  const at = field ? sorts.findIndex((s) => s.field === field.id) : -1;
  const sort = sorts[at];
  // For priority, the first direction puts the highest level on top.
  const up = sort && (field?.type === 'priority' ? sort.dir === 'desc' : sort.dir === 'asc');
  return (
    <th className={`c-${id}`} aria-sort={at === 0 ? (up ? 'ascending' : 'descending') : undefined}>
      {field ? (
        <button type="button" data-tip={about ? `${about}\n\n${HOW}` : HOW} onClick={(e) => setSorts(toggleSort(sorts, field, e.shiftKey))}>
          {label}
          {sort && <span className="sortmark"><Icon name={up ? 'up' : 'down'} />{sorts.length > 1 && at + 1}</span>}
        </button>
      ) : <span data-tip={about}>{label}</span>}
    </th>
  );
}
