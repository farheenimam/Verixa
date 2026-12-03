/* Overview analytics (T-084): one answer from /api/analysis/overview, saved analyses only. Same conventions as
 * RiskCharts: risk shapes plus words, never colour alone; every bar is a button that says what it shows. */
import { useEffect, useState, type CSSProperties } from 'react';
import { api, ApiError, type Assessment, type Overview, type OverviewGroup, type RiskLabel } from './api';
import { Glyph, RISKS } from './RiskCharts';
// FILL was inlined into RiskCharts in T-089; keep a local copy for this legacy component
const FILL: Record<string, string> = { High: '#d03b3b', Medium: '#fab219', Low: '#31c47f' };

type Sort = 'high' | 'total' | 'name';
const SORTS: [Sort, string][] = [['high', 'Most High first'], ['total', 'Most pull requests'], ['name', 'Name']];

function Bar({ g, max }: { g: OverviewGroup; max: number }) {
  return (
    <span className="an-bar" aria-hidden="true">
      {RISKS.map(k => g[k] > 0 && <span key={k} style={{ width: `${(g[k] / max) * 100}%`, '--c': FILL[k] } as CSSProperties}></span>)}
    </span>
  );
}

/** A stacked bar per developer, module or file; clicking one lists its pull requests. */
function Groups({ title, sub, groups, sortable, items, onOpen }: {
  title: string; sub: string; groups: OverviewGroup[]; sortable?: boolean; items: Assessment[]; onOpen: (id: number) => void;
}) {
  const [sort, setSort] = useState<Sort>('high');
  const [only, setOnly] = useState<RiskLabel | 'all'>('all');
  const [picked, setPicked] = useState<string | null>(null);
  const shown = groups.filter(g => only === 'all' || g[only] > 0).sort((a, b) =>
    sort === 'name' ? a.name.localeCompare(b.name) : sort === 'total' ? b.total - a.total || b.High - a.High : 0).slice(0, 12);
  const max = Math.max(1, ...shown.map(g => g.total));
  const prs = groups.find(g => g.name === picked)?.prs ?? [];
  return (
    <section className="rchart an-groups" aria-label={title}>
      <header>
        <div><h2>{title}</h2><span>{sub}</span></div>
        {sortable && (
          <div className="an-tools">
            <select aria-label={`Sort ${title}`} value={sort} onChange={e => setSort(e.target.value as Sort)}>
              {SORTS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
            </select>
            <select aria-label={`Filter ${title}`} value={only} onChange={e => setOnly(e.target.value as RiskLabel | 'all')}>
              <option value="all">All risks</option>
              {RISKS.map(k => <option key={k} value={k}>With {k}</option>)}
            </select>
          </div>
        )}
      </header>
      {!shown.length ? <p className="muted">Nothing in this period.</p> : (
        <ul className="an-list">
          {shown.map(g => (
            <li key={g.name}>
              <button className={'an-row' + (picked === g.name ? ' on' : '')} aria-expanded={picked === g.name}
                      onClick={() => setPicked(picked === g.name ? null : g.name)}
                      aria-label={`${g.name}: ${g.High} High, ${g.Medium} Medium, ${g.Low} Low`}>
                <span className="an-name mono">{g.name}</span>
                <Bar g={g} max={max} />
                <span className="an-num" aria-hidden="true">{RISKS.map(k => g[k] > 0 && <span key={k}><Glyph label={k} />{g[k]}</span>)}</span>
              </button>
              {picked === g.name && (
                <div className="an-prs">
                  {prs.map(id => {
                    const r = items.find(x => x.id === id);
                    return <button key={id} className="btn ghost sm" onClick={() => onOpen(id)} disabled={!r}
                                   title={r ? undefined : 'Older than the 200 newest analyses in the table'}>
                      {r ? <>{r.risk_label && <Glyph label={r.risk_label} />}#{r.pr_number} {r.title}</> : `analysis ${id}`}
                    </button>;
                  })}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function Analytics({ active, items, onOpen }: { active: boolean; items: Assessment[]; onOpen: (id: number) => void }) {
  const [days, setDays] = useState<7 | 30 | 90>(30);
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);
  const seen = items.length ? items[0].updated_at : '';  // a new or finished analysis reads it again

  useEffect(() => {
    if (!active) return;
    let gone = false;
    api.overview(days).then(next => { if (!gone) { setData(next); setFailed(false); } })
      .catch(err => { if (!gone && !(err instanceof ApiError && err.status === 401)) setFailed(true); });
    return () => { gone = true; };
  }, [active, days, seen]);

  const s = data?.status;
  const maxDay = Math.max(1, ...(data?.trend ?? []).map(d => d.High + d.Medium + d.Low));
  const maxScore = Math.max(1, ...(data?.scores ?? []).map(x => x.count));
  return (
    <section className="an" aria-label="Analytics">
      <header className="an-head">
        <h2 className="rcard-title">Analytics</h2>
        <div className="clegend row">{RISKS.map(k => <span key={k}><Glyph label={k} />{k}</span>)}</div>
        <select aria-label="Period" value={days} onChange={e => setDays(Number(e.target.value) as 7 | 30 | 90)}>
          <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
        </select>
      </header>
      {failed && <div className="warnbox">Could not read the analytics. What is shown may be out of date.</div>}
      {!data ? <div className="empty"><b>Loading</b>Reading saved analyses.</div> : (
        <>
          <section className="rchart" aria-label="Analysis status">
            <header><div><h2>Analysis status</h2><span>every analysis of the period, pushes included</span></div></header>
            <div className="kv an-kv">
              {[['Analyses', String(s?.total ?? 0), 'in this period'],
                ['Success rate', s?.success_rate == null ? '—' : `${Math.round(s.success_rate * 100)}%`, 'scored of finished'],
                ['Median duration', s?.median_seconds == null ? '—' : `${Math.round(s.median_seconds)} s`, 'delivery to result'],
                ['Need attention', String((s?.needs_human_review ?? 0) + (s?.failed ?? 0)), `${s?.needs_human_review ?? 0} review, ${s?.failed ?? 0} failed`],
              ].map(([label, value, sub]) => <div key={label}><span>{label}</span><b>{value}</b><small className="muted">{sub}</small></div>)}
            </div>
          </section>

          <section className="rchart" aria-label="Risk trend">
            <header><div><h2>Risk trend</h2><span>analyses per day by label, last {days} days</span></div></header>
            <div className="an-trend">
              {data.trend.map(d => (
                <span key={d.day} className="an-col" title={`${d.day}: ${d.High} High, ${d.Medium} Medium, ${d.Low} Low`}
                      role="img" aria-label={`${d.day}: ${d.High} High, ${d.Medium} Medium, ${d.Low} Low`}>
                  {RISKS.map(k => d[k] > 0 && <i key={k} style={{ height: `${(d[k] / maxDay) * 100}%`, '--c': FILL[k] } as CSSProperties}></i>)}
                </span>
              ))}
            </div>
          </section>

          <Groups title="Risk by developer" sub="latest analysis of each pull request" groups={data.developers} sortable items={items} onOpen={onOpen} />
          <Groups title="Module risk" sub="pull requests touching each module" groups={data.modules} items={items} onOpen={onOpen} />
          <Groups title="File risk" sub="from the files read for the Dependency graph" groups={data.files} items={items} onOpen={onOpen} />

          <section className="rchart" aria-label="Risk score distribution">
            <header><div><h2>Risk score distribution</h2><span>rule score of each pull request (Low ≤ 3, Medium 4-6, High ≥ 7)</span></div></header>
            {!data.scores.length ? <p className="muted">Nothing in this period.</p> : (
              <div className="an-trend an-scores">
                {data.scores.map(x => (
                  <span key={x.score} className="an-col" role="img" aria-label={`score ${x.score}: ${x.count} pull requests`}>
                    {/* the rule bands of agents/risk_rules.py assess (Low <= 3, Medium 4-6, High >= 7), before minimum labels */}
                    <i style={{ height: `${(x.count / maxScore) * 100}%`, '--c': FILL[x.score >= 7 ? 'High' : x.score >= 4 ? 'Medium' : 'Low'] } as CSSProperties}></i>
                    <b>{x.score}</b>
                  </span>
                ))}
              </div>
            )}
          </section>

          <section className="rchart" aria-label="High-risk leaderboard">
            <header><div><h2>High-risk leaderboard</h2><span>highest scores first</span></div></header>
            {!data.leaderboard.length ? <p className="muted">No High risk pull request in this period.</p> : (
              <ol className="an-lead">
                {data.leaderboard.map(x => (
                  <li key={x.id}><button className="an-row" onClick={() => onOpen(x.id)}>
                    <span className="an-name"><Glyph label="High" />#{x.pr_number} {x.title}</span>
                    <span className="muted">{x.author ?? 'unknown'} · {x.module ?? '(root)'}</span>
                    <span className="an-num">{x.score}</span>
                  </button></li>
                ))}
              </ol>
            )}
          </section>
        </>
      )}
    </section>
  );
}
