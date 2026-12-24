import { useState, type ReactNode } from 'react'
import { zipSync, strToU8 } from 'fflate'
import { readSources } from './DictionaryCard'
import { jsonFingerprint } from './chatReplay'
import { download } from './api'
import { brief } from './replication'
import { evaluateExplanations, names, prediction, verdict, interpretation } from './explanationTest'
import { explanationScript } from './explanationScript'
import { factorScript } from './factorScript'
import type { Snapshot } from './resultSummary'

function bundle(rebuilt: Awaited<ReturnType<typeof evaluateExplanations>>) {
  const { snapshot, result, groups, earlier } = rebuilt
  const test = snapshot.mappingTest!
  const fields = test.evaluation!.exploration!.fields
  const unmatched = test.followup!.result!.checks.some((c) => 'reason' in c && c.reason === 'sites')
  const files: Record<string, string> = {
    'manifest.json': JSON.stringify(test, null, 2),
    'report.txt': snapshot.text,
    'training.csv': result.training,
    'validation.csv': result.validation,
    'diagnostic.csv': result.rawCsv!,
    'earlier.csv': earlier,
    'tests.csv':
      [
        'kind,index,sign,split,sitesMatched',
        ...test.followup!.tests.map((h) =>
          [
            h.kind,
            h.index,
            h.sign,
            h.kind === 'mix' ? fields[h.index].split : '',
            Number(!unmatched),
          ].join(','),
        ),
      ].join('\n') + '\n',
    'study.R': factorScript(result.plan, true),
    'check.R': explanationScript,
    'README.txt':
      'Run Rscript --vanilla check.R training.csv validation.csv diagnostic.csv in a fresh extracted directory. Compare checks.csv against followup.result.checks in manifest.json. Inputs are A, D and unconverted D. earlier.csv supplies the fixed B reference. Site numbers follow C, assigned locally to rows of D when site checks are eligible. The manifest contains the C discovery record. Keep the six original versions for full browser replay. Protect participant data.',
  }
  if (groups) files['site-groups.csv'] = 'group\n' + groups.join('\n') + '\n'
  const bytes = zipSync(
    Object.fromEntries(Object.entries(files).map(([name, data]) => [name, strToU8(data)])),
    { mtime: new Date(2020, 0, 1) },
  )
  return new Blob([new Uint8Array(bytes)], { type: 'application/zip' })
}

export function ExplanationCard({
  result,
  ask,
  replay,
  children,
}: {
  result: Snapshot
  ask?: () => void
  replay: boolean
  children?: ReactNode
}) {
  const test = result.mappingTest!
  const { fresh, tests, result: e } = test.followup!
  const [message, setMessage] = useState('')
  async function reproduce(save: boolean) {
    if (!e) return
    setMessage('Checking…')
    try {
      const rebuilt = await evaluateExplanations(test, e.planId, readSources)
      const digest = (s: Snapshot) => jsonFingerprint([s.mappingTest, s.chart, s.text])
      if ((await digest(result)) !== (await digest(rebuilt.snapshot)))
        throw Error('The pinned analysis could not be reproduced. No data exported.')
      if (save) download('explanation-checks.zip', bundle(rebuilt))
      setMessage('The registered checks reproduced.')
    } catch (err) {
      setMessage((err as Error).message)
    }
  }
  const lines = result.text.split('\n')
  return (
    <section
      className="result-card dictionary-card"
      aria-label={e ? 'Explanation results' : 'Registered explanations'}
    >
      <small>
        {fresh.name} v{fresh.number} · {e ? 'Fresh cohort D' : 'Cohort D reserved'}
      </small>
      <h3>{result.chart.title}</h3>
      <p>{lines[1]}</p>
      <div className="replication">
        {tests.map((h, i) => {
          const check = e?.checks[i]
          const units =
            h.kind === 'mix' || h.kind === 'site'
              ? test.metric
              : test.metric === 'Brier score'
                ? 'proportion'
                : 'outcome units'
          return (
            <div key={h.kind}>
              <h4>
                {names[h.kind]}
                {check ? ' · ' + verdict(h, check) : ''}
              </h4>
              <p>{prediction(test, h)}</p>
              {check && <p>{interpretation(h, check)}</p>}
              {check && 'interval' in check && (
                <p>
                  Difference <strong>{brief(check.interval[0])}</strong> ({brief(check.interval[1])}{' '}
                  to {brief(check.interval[2])}, adjusted interval) · {units}
                </p>
              )}
            </div>
          )
        })}
      </div>
      <p>{lines.at(-1)}</p>
      <p>{lines.at(-2)}</p>
      <details>
        <summary>Registered rules and file versions</summary>
        <p>{lines.at(-3)}</p>
        <p>
          Each difference follows the order in the prediction. The population check compares
          reweighted with observed score reduction, requiring ten complete observations on each side
          of the split. Missingness needs ten excluded participants with known outcomes. Site
          comparisons require the same site labels, with 30 complete participants per site and five
          in each class for binary outcomes. Confirm site identity across files. Intervals assume
          independent participants and fixed earlier cohorts.
        </p>
        {[...test.sources, fresh].map((s) => (
          <p key={s.id}>
            {s.name} v{s.number} · <code>{s.sha256}</code>
          </p>
        ))}
      </details>
      {replay && (
        <>
          {!e && (
            <p>
              When ready, ask <strong>“Test these explanations.”</strong>
            </p>
          )}
          <div className="mapping-options">
            {e && (
              <>
                <button
                  type="button"
                  className="subtle"
                  disabled={message === 'Checking…'}
                  onClick={() => reproduce(false)}
                >
                  Reproduce checks
                </button>
                <button
                  type="button"
                  className="subtle"
                  disabled={message === 'Checking…'}
                  onClick={() => reproduce(true)}
                >
                  Download checks and R code
                </button>
              </>
            )}
            {ask && (
              <button type="button" className="subtle" onClick={() => ask()}>
                {e ? 'Ask about these checks' : 'Use this plan in chat'}
              </button>
            )}
          </div>
          {e && (
            <small>
              The download includes participant IDs and selected values from A, B and D.
            </small>
          )}
          {message && <p role="status">{message}</p>}
        </>
      )}
      {e && <p>Ask “Compare these findings with published evidence” for a research report in this chat.</p>}
      {children}
    </section>
  )
}
