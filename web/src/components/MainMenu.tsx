// The one menu at the top right.
import type { ReactNode } from 'react';
import { cut } from '../logic/names';
import { Icon, Popover } from './ui';

const Who = ({ what, name }: { what: string; name: string }) => (
  <p className="menu-title" data-tip={name}>{what}: <span aria-hidden="true">{cut(name)}</span><span className="sr">{name}</span></p>
);

interface Props {
  help: () => void;
  who?: { user: string; team: string };
  /** Entries above and below Keyboard shortcuts. */
  before?: (close: () => void) => ReactNode;
  after?: (close: () => void) => ReactNode;
}
export function MainMenu({ help, who, before, after }: Props) {
  return (
    <Popover className="btn menu-btn" ariaLabel="Menu" label={<Icon name="user" />}>
      {(close) => (
        <div className="menu main">
          {who && <><Who what="User" name={who.user} /><Who what="Team" name={who.team} /></>}
          {before?.(close)}
          <button type="button" onClick={() => { close(); help(); }}>Keyboard shortcuts</button>
          {after?.(close)}
        </div>
      )}
    </Popover>
  );
}
