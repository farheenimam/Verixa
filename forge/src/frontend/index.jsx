import React, { useCallback, useEffect, useState } from 'react';
import ForgeReconciler, {
  Button, ButtonGroup, DynamicTable, Heading, Inline, Label, Link, List, ListItem, Lozenge, SectionMessage, Spinner, Stack, Strong, Text,
  TextArea, useProductContext,
} from '@forge/react';
import { invoke } from '@forge/bridge';

const LOOK = { SHIP: 'success', REVIEW: 'moved', HOLD: 'removed' };
const RISK = { Low: 'success', Medium: 'moved', High: 'removed' };
const SAYS = { SHIP: 'Nothing stands in the way.', REVIEW: 'Somebody should look before this ships.', HOLD: 'Do not ship this yet.' };
const when = iso => new Date(iso).toLocaleString();
const head = names => ({ cells: names.map(c => ({ key: c, content: c })) });
const testsOf = t => (t ? `${t.passed} passed, ${t.failed} failed${t.not_run ? `, ${t.not_run} not run` : ''}` : 'Not tested');

function useCheck(name) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    setError(null);
    setData(null);
    try {
      const got = await invoke(name);
      if (got?.error) setError(got.error);
      else setData(got);
    } catch {
      setError('The check could not run. Try again.');
    }
  }, [name]);
  useEffect(() => { load(); }, [load]);
  return { data, setData, error, load };
}

const Waiting = ({ error, load }) => (error ? (
  <Stack space="space.100">
    <SectionMessage appearance="error" title="The check could not run"><Text>{error}</Text></SectionMessage>
    <Inline><Button onClick={load}>Try again</Button></Inline>
  </Stack>
) : (
  <Inline space="space.100" alignBlock="center"><Spinner size="small" label="Checking" /><Text>Checking blockers, pull requests, risk and tests</Text></Inline>
));

function IssueCheck() {
  const { data, setData, error, load } = useCheck('issue');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(null);
  const [saved, setSaved] = useState(null);
  if (!data) return <Waiting error={error} load={load} />;

  async function record(choice) {
    setBusy(choice);
    setSaved(null);
    try {
      const got = await invoke('decide', { choice, note });
      if (got?.error) setSaved({ bad: true, text: got.error });
      else {
        setData(got);
        setNote('');
        setSaved({ text: 'Your decision is now a comment on this work item.' });
      }
    } catch {
      setSaved({ bad: true, text: 'The decision may not have been saved. Look at the comments before you try again.' });
    }
    setBusy(null);
  }

  return (
    <Stack space="space.200">
      <Inline space="space.100" alignBlock="center">
        <Lozenge appearance={LOOK[data.decision]} isBold>{data.decision}</Lozenge>
        <Text>{SAYS[data.decision]}</Text>
      </Inline>
      {data.reasons.length > 0 && (
        <List type="unordered">
          {data.reasons.map((r, i) => (
            <ListItem key={i}><Strong>{r.text}</Strong> {r.next} {r.url ? <Link href={r.url} openNewTab>Open</Link> : null}</ListItem>
          ))}
        </List>
      )}
      {data.goals?.length > 0 && <Text>Supports: {data.goals.map(g => g.name).join(', ')}</Text>}
      {data.goals === null && <Text>The goals of this work item could not be read.</Text>}
      {data.pulls.length > 0 && (
        <DynamicTable
          caption="Pull requests"
          head={head(['Pull request', 'State', 'Risk', 'Tests'])}
          rows={data.pulls.map((p, i) => ({
            key: `pr-${i}`,
            cells: [
              { key: 'name', content: p.url ? <Link href={p.url} openNewTab>{p.name}</Link> : p.name },
              { key: 'state', content: <Lozenge>{p.state}</Lozenge> },
              { key: 'risk', content: p.verixa?.risk ? <Lozenge appearance={RISK[p.verixa.risk]}>{p.verixa.risk}</Lozenge> : 'Unknown' },
              { key: 'tests', content: p.verixa ? testsOf(p.verixa.tests) : 'Unknown' },
            ],
          }))}
        />
      )}
      <Stack space="space.100">
        <Label labelFor="verixa-note">Your decision</Label>
        <TextArea id="verixa-note" value={note} onChange={e => setNote(e.target.value)} placeholder="Why? Needed to ship against the check" />
        <ButtonGroup label="Record a decision">
          <Button appearance="primary" isDisabled={busy !== null} onClick={() => record('ship')}>{busy === 'ship' ? 'Saving' : 'Ship it'}</Button>
          <Button isDisabled={busy !== null} onClick={() => record('hold')}>{busy === 'hold' ? 'Saving' : 'Hold it'}</Button>
          <Button appearance="subtle" isDisabled={busy !== null} onClick={load}>Check again</Button>
        </ButtonGroup>
      </Stack>
      {saved && <SectionMessage appearance={saved.bad ? 'error' : 'success'}><Text>{saved.text}</Text></SectionMessage>}
      {data.verixaSentAt && <Text>Verixa results from {when(data.verixaSentAt)}</Text>}
    </Stack>
  );
}

function ProjectCheck() {
  const { data, error, load } = useCheck('project');
  if (!data) return <Waiting error={error} load={load} />;
  return (
    <Stack space="space.300">
      <Inline space="space.200" alignBlock="center" shouldWrap>
        {['HOLD', 'REVIEW', 'SHIP'].map(d => (
          <Inline key={d} space="space.050" alignBlock="center">
            <Lozenge appearance={LOOK[d]} isBold>{d}</Lozenge><Text>{String(data.checks.filter(c => c.decision === d).length)}</Text>
          </Inline>
        ))}
        <Button onClick={load}>Check again</Button>
      </Inline>
      <Text>
        {data.sentAt ? `Verixa results for ${data.repo} from ${when(data.sentAt)}`
          : 'Verixa has not sent results to this project yet. In Verixa, open Team and press Send ship check to Jira.'}
      </Text>
      <DynamicTable
        caption="Work in progress"
        emptyView={<Text>No work item is in progress.</Text>}
        head={head(['Work item', 'Decision', 'Why', 'Next step', 'Assignee'])}
        rows={data.checks.map(c => ({
          key: c.issue.key,
          cells: [
            { key: 'issue', content: <Link href={`/browse/${c.issue.key}`}>{`${c.issue.key} ${c.issue.summary}`}</Link> },
            { key: 'decision', content: <Lozenge appearance={LOOK[c.decision]} isBold>{c.decision}</Lozenge> },
            { key: 'why', content: c.reasons[0]?.text || SAYS.SHIP },
            { key: 'next', content: c.reasons[0]?.next || 'Ship it' },
            { key: 'who', content: c.issue.assignee || 'Nobody' },
          ],
        }))}
      />
      {data.more && <Text>Only the first {data.checks.length} work items in progress are shown.</Text>}
      {data.team.length > 0 && (
        <Stack space="space.100">
          <Heading as="h3">Team</Heading>
          <DynamicTable
            head={head(['Member', 'GitHub', 'Jira'])}
            rows={data.team.map((m, i) => ({
              key: `m-${i}`,
              cells: [{ key: 'name', content: m.name }, { key: 'github', content: m.github || 'Not on the repository' },
                { key: 'jira', content: m.jira || 'Not listed in Jira' }],
            }))}
          />
        </Stack>
      )}
    </Stack>
  );
}

function App() {
  const context = useProductContext();
  if (!context) return <Spinner label="Loading" />;
  return context.moduleKey === 'verixa-project-check' ? <ProjectCheck /> : <IssueCheck />;
}

ForgeReconciler.render(<React.StrictMode><App /></React.StrictMode>);
