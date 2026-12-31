import { useRef, useState } from 'react';
import { parseDate, parseTime, showDate, whenText } from '../logic/schedule';
import type { Actions } from '../store';
import type { Item } from '../types';
import { Dialog, Icon } from './ui';

/** When you want to post this. Nothing posts it by itself. */
export function Schedule({ item, actions }: { item: Item; actions: Actions }) {
  const [open, setOpen] = useState(false);
  const when = item.scheduled_on ? whenText(item.scheduled_on, item.scheduled_time) : null;
  return (
    <>
      <button type="button" className="btn schedule-btn" aria-label={when ? `Scheduled for ${when}. Change` : undefined} data-tip={when ? 'Change when to post' : 'Note when to post'} onClick={() => setOpen(true)}>
        {when ? <><Icon name="clock" /> {when}</> : 'Schedule'}
      </button>
      {open && <When item={item} actions={actions} close={() => setOpen(false)} />}
    </>
  );
}

function When({ item, actions, close }: { item: Item; actions: Actions; close: () => void }) {
  const [date, setDate] = useState(item.scheduled_on ? showDate(item.scheduled_on) : '');
  const [time, setTime] = useState(item.scheduled_time ?? '');
  const [tried, setTried] = useState(false);
  const dateBox = useRef<HTMLInputElement>(null);
  const timeBox = useRef<HTMLInputElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const on = parseDate(date);
  const at = time.trim() ? parseTime(time) : null;
  const badTime = !!time.trim() && !at;
  const set = (scheduled_on: string | null, scheduled_time: string | null) => { void actions.patchItems({ ids: [item.id], scheduled_on, scheduled_time }); close(); };
  return (
    <Dialog title="Schedule" onClose={close}>
      <form noValidate onSubmit={(e) => {
        e.preventDefault();
        setTried(true);
        if (!on) dateBox.current?.focus();
        else if (badTime) timeBox.current?.focus();
        else set(on, at);
      }}>
        <div className="field">
          <label htmlFor="when-date">Date (MM/DD/YYYY)</label>
          <div className="line">
            <input ref={dateBox} id="when-date" type="text" inputMode="numeric" autoComplete="off" placeholder="MM/DD/YYYY" value={date} aria-invalid={tried && !on} aria-describedby="when-date-why" onChange={(e) => setDate(e.target.value)} />
            <button type="button" className="icon-btn" aria-label="Pick from a calendar" data-tip="Pick from a calendar" onClick={() => picker.current?.showPicker()}><Icon name="calendar" /></button>
            {/* Only there for its calendar: what it shows depends on the computer's language, so the box beside it is what you read. */}
            <input ref={picker} className="picker" type="date" tabIndex={-1} aria-hidden="true" value={on ?? ''} onChange={(e) => setDate(showDate(e.target.value))} />
          </div>
          <span id="when-date-why" className="why" role="alert">{tried && !on ? (date.trim() ? "That isn't a date. Type it as MM/DD/YYYY." : 'Type a date, as MM/DD/YYYY.') : ''}</span>
        </div>
        <div className="field">
          <label htmlFor="when-time">Time (HH:MM, 24 hours, optional)</label>
          <input ref={timeBox} id="when-time" type="text" autoComplete="off" placeholder="HH:MM" value={time} aria-invalid={tried && badTime} aria-describedby="when-time-why" onChange={(e) => setTime(e.target.value)} />
          <span id="when-time-why" className="why" role="alert">{tried && badTime ? 'Type the time as HH:MM, such as 14:30.' : ''}</span>
        </div>
        <p className="muted">Nothing is posted by itself yet. This only notes when you want to post.</p>
        <div className="dialog-actions">
          {item.scheduled_on && <><button type="button" className="btn ghost danger" onClick={() => set(null, null)}>Clear</button><span className="grow" /></>}
          <button type="button" className="btn ghost" onClick={close}>Cancel</button>
          <button type="submit" className="btn primary">Save</button>
        </div>
      </form>
    </Dialog>
  );
}
