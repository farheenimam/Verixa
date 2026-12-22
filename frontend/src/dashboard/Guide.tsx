/* T-077: the guide that teaches a new user the app. It starts by itself the first time an account opens a page, and
 * never again on that page: the server keeps that per account. The character waits in the corner to play it again.
 * The page stays usable while the guide talks: the highlight lets clicks through, so people can do what it says.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from './api';
import GuideAvatar from './GuideAvatar';
import { FLOW, GUIDE, LOCKED, PAGE_NAME } from './guideSteps';
import type { View } from './Rail';
import { useToast } from './Toast';
import './guide.css';

const NEEDS_LINK: View[] = ['library', 'risk', 'tests', 'agents', 'jira'];
const PAGES = Object.keys(PAGE_NAME) as View[];
const GAP = 14, EDGE = 12, PHONE = 760;
const calm = () => matchMedia('(prefers-reduced-motion:reduce)').matches;

// The first match that is really on the screen: hidden views stay in the page
function find(selector?: string): HTMLElement | null {
  if (!selector) return null;
  return [...document.querySelectorAll<HTMLElement>(selector)].find(el => el.getClientRects().length > 0) ?? null;
}

// Where the card goes: beside the part it is about, on the first side with room, never over it
function place(card: HTMLElement, spot: DOMRect | null) {
  const w = card.offsetWidth, h = card.offsetHeight, W = innerWidth, H = innerHeight;
  const clamp = (v: number, max: number) => Math.max(EDGE, Math.min(v, max - EDGE));
  if (!spot) return { left: W - w - 20, top: H - h - 20 };
  if (W <= PHONE) return { left: EDGE, top: spot.height < H * .6 && spot.top + spot.height / 2 > H / 2 ? EDGE : H - h - EDGE };
  const left = clamp(spot.left + spot.width / 2 - w / 2, W - w), top = clamp(spot.top + spot.height / 2 - h / 2, H - h);
  if (H - spot.bottom > h + GAP + EDGE) return { left, top: spot.bottom + GAP };
  if (spot.top > h + GAP + EDGE) return { left, top: spot.top - h - GAP };
  if (W - spot.right > w + GAP + EDGE) return { left: spot.right + GAP, top };
  if (spot.left > w + GAP + EDGE) return { left: spot.left - w - GAP, top };
  return { left: W - w - 20, top: H - h - 20 };
}

// The corner character gives way: it moves up past any control it would sit on, and fades to the edge if none is free
function useDodge(ref: React.RefObject<HTMLButtonElement>, on: boolean, view: View) {
  useEffect(() => {
    const el = ref.current;
    if (!el || !on) return;
    const free = (lift: number) => {
      const r = { left: el.offsetLeft, top: innerHeight - el.offsetHeight - 20 - lift, w: el.offsetWidth, h: el.offsetHeight };
      for (const fx of [0, .5, 1]) for (const fy of [0, .33, .66, 1]) {
        const hit = document.elementsFromPoint(Math.min(r.left + r.w * fx, innerWidth - 1), r.top + r.h * fy)
          .find(e => !el.contains(e));
        if (hit?.closest('button,a,input,select,textarea,summary,label,.bar,[role="menu"]')) return false;
      }
      return true;
    };
    const settle = () => {
      const lift = [0, 64, 128, 192, 256, 320].find(free);
      el.style.setProperty('--lift', `${lift ?? 0}px`);
      el.classList.toggle('tucked', lift === undefined);
    };
    let frame = 0;
    const soon = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(settle); };
    soon();
    const timer = setInterval(soon, 700);  // pages fill in after they open
    addEventListener('scroll', soon, { passive: true });
    addEventListener('resize', soon);
    return () => { cancelAnimationFrame(frame); clearInterval(timer); removeEventListener('scroll', soon); removeEventListener('resize', soon); };
  }, [ref, on, view]);
}

interface Props {
  view: View;
  linked: boolean;              // a repository is connected, so every page is open
  seen: string[] | null;        // pages whose guide this account has seen; null while the session loads
  onSeen: (views: View[]) => void;
  onView: (view: View) => void;
}

export default function Guide({ view, linked, seen, onSeen, onView }: Props) {
  const toast = useToast();
  const [step, setStep] = useState<number | null>(null);  // null: the guide is in its corner
  const corner = useRef<HTMLButtonElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const spotlight = useRef<HTMLDivElement>(null);

  const locked = !linked && NEEDS_LINK.includes(view);
  const steps = locked ? LOCKED : GUIDE[view];
  const open = step !== null && step < steps.length;
  const now = open ? steps[step] : null;
  const last = step === steps.length - 1;
  const following = linked ? FLOW[FLOW.indexOf(view) + 1] : undefined;
  const next = FLOW.includes(view) ? following : undefined;

  // A first visit. A page that is still locked waits: its guide would point at things that are not there yet.
  const started = useRef<View | null>(null);
  const asked = useRef<View | null>(null);  // "Next: that page" was pressed, so it goes on there, seen before or not
  useEffect(() => {
    if (started.current !== view) { started.current = null; setStep(null); }
    const carriesOn = asked.current === view;
    if (!seen || locked || (seen.includes(view) && !carriesOn)) return;
    const timer = setTimeout(() => {
      asked.current = null;
      started.current = view;
      setStep(0);
      if (seen.includes(view)) return;
      onSeen([view]);
      api.guideSeen(view).catch(() => {});  // not saved: it shows once more next time, which is harmless
    }, 500);
    return () => clearTimeout(timer);
  }, [view, seen === null, locked]);  // eslint-disable-line react-hooks/exhaustive-deps

  const close = useCallback(() => { setStep(null); requestAnimationFrame(() => corner.current?.focus({ preventScroll: true })); }, []);

  // Skipping, or finishing the last page, ends the whole tutorial: no page starts its guide by itself after this
  const again = PAGES.every(p => seen?.includes(p));  // everything was seen or skipped, so this is a replay
  function end(said: string) {
    close();
    if (again) return;
    onSeen(PAGES);
    api.guideSeen('all').then(() => toast(`${said}. Click the character in the corner to see it again`),
                              () => toast('Tutorial closed, but this could not be saved. It may start again next time'));
  }

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  }, [open, close]);

  // Bring the part into view once, then keep the highlight and the card on it while the page moves or fills in
  useLayoutEffect(() => {
    if (!now || !card.current) return;
    // T-079: the guide opens by itself, so it never takes the cursor from someone who is typing
    if (!(document.activeElement instanceof HTMLInputElement)) card.current.focus({ preventScroll: true });
    let frame = 0, shown: HTMLElement | null = null;
    const follow = () => {
      const target = find(now.at);
      if (target && target !== shown) {
        shown = target;
        target.scrollIntoView({ block: target.offsetHeight > innerHeight * .6 ? 'start' : 'center', inline: 'nearest', behavior: calm() ? 'auto' : 'smooth' });
      }
      const r = target?.getBoundingClientRect() ?? null;
      const light = spotlight.current, box = card.current;
      if (light) {
        light.classList.toggle('off', !r);
        if (r) Object.assign(light.style, { left: `${r.left - 6}px`, top: `${r.top - 6}px`, width: `${r.width + 12}px`, height: `${r.height + 12}px` });
      }
      if (box) { const p = place(box, r); box.style.left = `${p.left}px`; box.style.top = `${p.top}px`; }
      frame = requestAnimationFrame(follow);
    };
    follow();
    return () => cancelAnimationFrame(frame);
  }, [now]);

  useDodge(corner, !open && seen !== null, view);

  if (seen === null) return null;
  if (!now) {
    return (
      <button ref={corner} type="button" className="guide-corner" onClick={() => setStep(0)}
              aria-label={`Show the guide for ${PAGE_NAME[view]}`} title="Show me how this page works">
        <GuideAvatar />
      </button>
    );
  }
  return (
    <>
      <div ref={spotlight} className="guide-light off" aria-hidden="true"></div>
      <div ref={card} className="guide-card" role="dialog" aria-labelledby="guide-title" aria-describedby="guide-text" tabIndex={-1}>
        <GuideAvatar talking />
        <div className="guide-say" key={`${view}${step}`}>
          <b id="guide-title">{now.title}</b>
          <p id="guide-text">{now.text}</p>
        </div>
        <div className="guide-acts">
          <span className="guide-count" aria-label={`Step ${step! + 1} of ${steps.length}`}>{step! + 1} / {steps.length}</span>
          <button type="button" className="btn ghost sm" disabled={step === 0} onClick={() => setStep(step! - 1)}>Back</button>
          {!last ? <button type="button" className="btn sm" onClick={() => setStep(step! + 1)}>Next</button>
          : next ? <button type="button" className="btn sm" onClick={() => { asked.current = next; setStep(null); onView(next); }}>Next: {PAGE_NAME[next]}</button>
          : <button type="button" className="btn sm" onClick={() => (linked && view === FLOW[FLOW.length - 1] ? end('Tutorial finished') : close())}>Done</button>}
        </div>
        <button type="button" className="btn ghost sm guide-skip" onClick={() => end('Tutorial skipped')}>{again ? 'Close' : 'Skip whole tutorial'}</button>
      </div>
    </>
  );
}
