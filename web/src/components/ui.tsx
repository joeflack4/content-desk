import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { AUDIENCE_NAMES, AUDIENCES, LEVEL_NAMES, LEVELS, type Option } from '../logic/fields';
import { fileName, linkable } from '../scope';
import type { Audience, Label, Level } from '../types';

const PATHS = {
  full: 'M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3',
  side: 'M3 3h10v10H3zM9.5 3v10',
  close: 'M4 4l8 8M12 4l-8 8',
  check: 'M3.5 8.5l3 3 6-7',
  down: 'M4 6l4 4 4-4',
  right: 'M6 4l4 4-4 4',
  up: 'M4 10l4-4 4 4',
  plus: 'M8 3v10M3 8h10',
  drag: 'M6 4h.01M10 4h.01M6 8h.01M10 8h.01M6 12h.01M10 12h.01',
  chat: 'M3 3h10v7.5H7.5L4.5 13v-2.5H3z',
  user: 'M8 8a2.75 2.75 0 100-5.5A2.75 2.75 0 008 8zM3 13.5C3 11 5.2 9.8 8 9.8s5 1.2 5 3.7',
  send: 'M8 13V3M4 7l4-4 4 4',
  stop: 'M5 5h6v6H5z',
  sync: 'M13 8a5 5 0 01-8.7 3.4M3 8a5 5 0 018.7-3.4M11.5 2v3h-3M4.5 14v-3h3',
};
export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg className="icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <path d={PATHS[name]} fill="none" stroke="currentColor" strokeWidth={name === 'drag' ? 2 : 1.4} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export const priorityText = (level: Level | null) => (level ? `${level} ${LEVEL_NAMES[level]}` : 'No priority');

/** 2.3 stays 2.3. The bars and the name go by the nearest level. */
export const nearest = (value: number | null) => (value === null ? null : (Math.round(value) as Level));
const exact = (value: number) => String(Math.round(value * 10) / 10);

/** Bars and a number, so it reads without colour. An average can fall between two levels. */
export function PriorityMark({ level: value, tip }: { level: number | null; tip?: string }) {
  const level = nearest(value);
  const text = level === null ? priorityText(null) : `${exact(value!)} ${LEVEL_NAMES[level]}`;
  return (
    <span className={`prio p${level ?? 0}`} data-tip={tip ?? text}>
      <svg viewBox="0 0 17 12" width="17" height="12" aria-hidden="true">
        {LEVELS.map((n, i) => (
          <rect key={n} x={i * 3} y={10 - i * 2} width="2" height={2 + i * 2} className={level && i < 7 - level ? 'on' : 'off'} />
        ))}
      </svg>
      <b aria-hidden="true">{value === null ? '–' : exact(value)}</b>
      <span className="sr">{text}</span>
    </span>
  );
}

/** `plain`: without its own tooltip, where the cell around it has one for all the labels. */
export function LabelChip({ name, labels, plain }: { name: string; labels: Map<string, Label>; plain?: boolean }) {
  const color = labels.get(name)?.color.replace('#', '') ?? '8b93a7';
  return <span className="chip label" style={{ '--c': `#${color}` } as CSSProperties} data-tip={plain ? undefined : labels.get(name)?.description || name}>{name}</span>;
}

interface PopoverProps {
  label: ReactNode;
  children: (close: () => void) => ReactNode;
  className?: string;
  title?: string;
  ariaLabel?: string;
  disabled?: boolean;
  current?: boolean;
  /** Opens on a double click, and leaves a single click to what's around it. */
  double?: boolean;
}
export function Popover({ label, children, className = 'btn', title, ariaLabel, disabled, current, double }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const close = () => { setOpen(false); button.current?.focus({ preventScroll: true }); };

  useLayoutEffect(() => {
    if (!open || !panel.current || !button.current) return;
    const b = button.current.getBoundingClientRect();
    const p = panel.current;
    const w = p.offsetWidth;
    const h = p.offsetHeight;
    p.style.left = `${Math.max(8, Math.min(b.left, innerWidth - w - 8))}px`;
    p.style.top = `${b.bottom + h + 8 > innerHeight && b.top - h - 4 > 0 ? b.top - h - 4 : Math.max(8, Math.min(b.bottom + 4, innerHeight - h - 8))}px`;
    p.style.visibility = 'visible';
  });
  useEffect(() => {
    if (!open) return;
    (panel.current?.querySelector<HTMLElement>('input, [aria-checked="true"], button') ?? panel.current)?.focus({ preventScroll: true });
    const outside = (e: PointerEvent) => {
      if (!panel.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    const gone = () => setOpen(false);
    document.addEventListener('pointerdown', outside, true);
    window.addEventListener('resize', gone);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      window.removeEventListener('resize', gone);
    };
  }, [open]);

  return (
    <>
      <button ref={button} type="button" className={className} data-tip={title} aria-label={ariaLabel} aria-current={current} aria-haspopup="true" aria-expanded={open} disabled={disabled}
        onDoubleClick={double ? () => setOpen(true) : undefined}
        onClick={(e) => { if (double && e.detail) return; e.stopPropagation(); setOpen(!open); }}>{label}</button>
      {open && createPortal(
        <div ref={panel} className="popover" data-popover tabIndex={-1} style={{ visibility: 'hidden' }}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => {
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault();
              const all = [...panel.current!.querySelectorAll<HTMLElement>('button, input')];
              all[(all.indexOf(document.activeElement as HTMLElement) + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus();
            }
          }}>
          {children(close)}
        </div>, button.current?.closest('dialog') ?? document.body)}
    </>
  );
}

export function PriorityOptions({ value, pick }: { value: Level | null; pick: (l: Level | null) => void }) {
  return (
    <div className="menu" role="menu">
      {[...LEVELS, null].map((l) => (
        <button key={l ?? 0} type="button" role="menuitemradio" aria-checked={value === l} onClick={() => pick(l)}>
          <PriorityMark level={l} /> {l ? LEVEL_NAMES[l] : 'None'}
        </button>
      ))}
    </div>
  );
}

export function PriorityPicker({ value: given, onPick, label, wide, tip }: { value: number | null; onPick: (l: Level | null) => void; label: string; wide?: boolean; tip?: string }) {
  const value = nearest(given);
  return (
    <Popover className={wide ? 'btn prio-btn' : 'cell-btn'} ariaLabel={`${label}: ${priorityText(value)}. Change`}
      label={wide ? <><PriorityMark level={given} tip={tip} /> <span>{value ? LEVEL_NAMES[value] : 'None'}</span></> : <PriorityMark level={given} tip={tip} />}>
      {(close) => <PriorityOptions value={given === value ? value : null} pick={(l) => { onPick(l); close(); }} />}
    </Popover>
  );
}

export function AudienceOptions({ value, pick }: { value: Audience | null; pick: (a: Audience) => void }) {
  return (
    <div className="menu">
      <p className="menu-title">This is for</p>
      {AUDIENCES.map((a) => <button key={a} type="button" role="menuitemradio" aria-checked={a === value} onClick={() => pick(a)}>{AUDIENCE_NAMES[a]}</button>)}
    </div>
  );
}

/** Double-click to change. The full name shows on hover, because the column is narrow. */
export function AudienceCell({ value, name, onPick }: { value: Audience | null; name: string; onPick: (a: Audience) => void }) {
  const text = value ? AUDIENCE_NAMES[value] : 'Not set';
  return (
    <span data-double>
      <Popover double className="cell-btn text" title={`${text}\nDouble-click to change`} ariaLabel={`Audience of ${name}: ${text}. Change`} label={value ? text : '–'}>
        {(close) => <AudienceOptions value={value} pick={(a) => { close(); if (a !== value) onPick(a); }} />}
      </Popover>
    </span>
  );
}

export function CheckList({ options, selected, toggle, search = options.length > 8 }: {
  options: Option[]; selected: string[]; toggle: (v: string) => void; search?: boolean;
}) {
  const [q, setQ] = useState('');
  const shown = options.filter((o) => o.label.toLowerCase().includes(q.toLowerCase())).slice(0, 100);
  return (
    <div className="menu">
      {search && <input type="search" aria-label="Find an option" placeholder="Find…" value={q} onChange={(e) => setQ(e.target.value)} />}
      <div className="menu-scroll">
        {shown.map((o) => (
          <label key={o.value}>
            <input type="checkbox" checked={selected.includes(o.value)} onChange={() => toggle(o.value)} />
            <span>{o.label}</span>
          </label>
        ))}
        {!shown.length && <p className="muted">Nothing matches.</p>}
      </div>
    </div>
  );
}

/** A searchable list to pick one thing from. */
export function SearchList({ options, pick, placeholder, create }: {
  options: Option[]; pick: (v: string) => void; placeholder: string; create?: (name: string) => void;
}) {
  const [q, setQ] = useState('');
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = options.filter((o) => words.every((w) => o.label.toLowerCase().includes(w))).slice(0, 40);
  return (
    <div className="menu wide">
      <input type="search" aria-label={placeholder} placeholder={placeholder} value={q} onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Enter') return;
          e.preventDefault();
          if (shown[0]) pick(shown[0].value);
          else if (create && q.trim()) create(q.trim());
        }} />
      <div className="menu-scroll">
        {shown.map((o) => <button key={o.value} type="button" onClick={() => pick(o.value)}>{o.label}</button>)}
        {!shown.length && <p className="muted">Nothing matches.</p>}
      </div>
      {create && q.trim() && <button type="button" className="create" onClick={() => create(q.trim())}><Icon name="plus" /> New blast “{q.trim()}”</button>}
    </div>
  );
}

export function Dialog({ title, onClose, className, children }: { title: string; onClose: () => void; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const before = document.activeElement as HTMLElement | null;
    if (!el.open) el.showModal();
    return () => { el.close(); before?.focus?.(); };
  }, []);
  return (
    <dialog ref={ref} className={className} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}

/** A file on the web, where nothing is loaded. */
export function FileLink({ address }: { address: string }) {
  return linkable(address) ? <a href={address} target="_blank" rel="noreferrer">{fileName(address)}</a> : <span className="muted">{fileName(address)} (not shown on the web)</span>;
}

export const fmtDate = (iso: string) => {
  const d = new Date(iso);
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(d.getFullYear() === new Date().getFullYear() ? {} : { year: '2-digit' }) });
};
export const fmtTime = (iso: string) => new Date(iso).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' });
export const fmtSeconds = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
export const fmtSize = (n: number) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
