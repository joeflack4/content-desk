import type { ReactNode } from 'react';
import { Icon } from './ui';

/** The open row: a side panel, or the whole page. */
export function Panel({ full, width, setWidth, toggleFull, close, title, label, tabs, className = '', children }: {
  full: boolean; width: number; setWidth: (w: number) => void; toggleFull: () => void; close: () => void;
  title: ReactNode; label: string; tabs?: ReactNode; className?: string; children: ReactNode;
}) {
  const clamp = (w: number) => Math.round(Math.min(Math.max(w, 340), innerWidth - 320));
  return (
    <aside className={`panel${full ? ' full' : ''} ${className}`} style={full ? undefined : { width }} aria-label={label}>
      {!full && (
        <div className="resizer" role="separator" aria-orientation="vertical" aria-label="Resize panel" aria-valuenow={width} tabIndex={0}
          onPointerDown={(e) => {
            e.preventDefault();
            const el = e.currentTarget;
            el.setPointerCapture(e.pointerId);
            const move = (m: PointerEvent) => setWidth(clamp(innerWidth - m.clientX));
            el.addEventListener('pointermove', move);
            el.addEventListener('pointerup', () => el.removeEventListener('pointermove', move), { once: true });
          }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft') setWidth(clamp(width + 32));
            if (e.key === 'ArrowRight') setWidth(clamp(width - 32));
          }} />
      )}
      <header className="panel-head">
        <button type="button" className="icon-btn" aria-label={full ? 'Back to side panel' : 'Open as full page'} data-tip={full ? 'Back to side panel' : 'Open as full page'} onClick={toggleFull}>
          <Icon name={full ? 'side' : 'full'} />
        </button>
        <div className="panel-title" data-cut>{title}</div>
        {tabs}
        <button type="button" className="icon-btn" aria-label="Close" data-tip="Close (Esc)" onClick={close}><Icon name="close" /></button>
      </header>
      <div className="panel-body">{children}</div>
    </aside>
  );
}
