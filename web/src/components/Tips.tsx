import { useEffect, useRef, useState } from 'react';

const DELAY = 100;   // the browser's own tooltips take about a second

/** Text to show for an element: its data-tip, or with data-cut its own text when that doesn't fit. */
function find(target: EventTarget | null): { el: HTMLElement; text: string } | null {
  const el = target instanceof Element ? target.closest<HTMLElement>('[data-tip]:not([data-tip=""]), [data-cut]') : null;
  if (!el) return null;
  const text = el.dataset.tip || (el.scrollWidth > el.clientWidth ? el.textContent : '');
  return text ? { el, text } : null;
}

/** Every tooltip in the app. Mount it once, then put data-tip or data-cut on any element. */
export function Tips() {
  const [tip, setTip] = useState<{ el: HTMLElement; text: string } | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let timer = 0;
    let over: HTMLElement | null = null;
    const hide = () => { clearTimeout(timer); setTip(null); };
    const wait = (target: EventTarget | null) => {
      const next = find(target);
      if (next && next.el === over) return;
      hide();
      over = next?.el ?? null;
      if (next) timer = window.setTimeout(() => { if (next.el.isConnected) setTip(find(next.el)); }, DELAY);
    };
    const onOver = (e: PointerEvent) => { if (e.pointerType !== 'touch') wait(e.target); };
    const onFocus = (e: FocusEvent) => { if ((e.target as Element).matches(':focus-visible')) wait(e.target); };
    const onLeave = () => { over = null; hide(); };
    const all: [string, (e: never) => void][] = [['pointerover', onOver], ['focusin', onFocus], ['focusout', onLeave], ['pointerdown', hide], ['keydown', hide], ['scroll', hide]];
    all.forEach(([name, f]) => document.addEventListener(name, f as EventListener, true));
    document.documentElement.addEventListener('pointerleave', onLeave);
    return () => {
      clearTimeout(timer);
      all.forEach(([name, f]) => document.removeEventListener(name, f as EventListener, true));
      document.documentElement.removeEventListener('pointerleave', onLeave);
    };
  }, []);

  useEffect(() => {
    const p = box.current;
    if (!tip || !p) return;
    p.showPopover();                      // above everything, open dialogs too
    const at = tip.el.getBoundingClientRect();
    p.style.left = `${Math.max(8, Math.min(at.left, innerWidth - p.offsetWidth - 8))}px`;
    p.style.top = `${at.bottom + p.offsetHeight + 12 > innerHeight ? Math.max(8, at.top - p.offsetHeight - 4) : at.bottom + 4}px`;
    tip.el.setAttribute('aria-describedby', 'tip');
    return () => { tip.el.removeAttribute('aria-describedby'); p.hidePopover(); };
  }, [tip]);

  return <div ref={box} id="tip" role="tooltip" className="tip" popover="manual">{tip?.text}</div>;
}
