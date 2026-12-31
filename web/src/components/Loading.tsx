import { useEffect, useState } from 'react';
import { Spinner } from './ui';

/** True once `on` has lasted that long. What's quicker shows nothing, so the page doesn't flicker. */
export function useSlow(on: boolean, ms = 300) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!on) return;
    const timer = setTimeout(() => setSlow(true), ms);
    return () => { clearTimeout(timer); setSlow(false); };
  }, [on, ms]);
  return on && slow;
}

/** The first wait. The web server sleeps when nobody uses it, and takes a while to start. */
export function Loading({ web }: { web: boolean }) {
  const long = useSlow(true, 3000);
  return <Spinner label={long && web ? 'Waking up the server…' : 'Loading…'} />;
}
