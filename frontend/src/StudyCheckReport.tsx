import { download } from './api'
import type { StudyCheck } from './studyCheck'

export function StudyCheckReport({ report }: { report: StudyCheck }) {
  const scheduled = report.tables.some((t) => t.expected)
  return (
    <section className="research-files library-reply" aria-label="Study validation">
      <strong>
        {report.passed ? 'Study checks passed' : 'Study checks need attention'} · {report.shared}{' '}
        shared IDs
      </strong>
      {report.protocol && (
        <p>
          Protocol · {report.protocol.name} v{report.protocol.number}
        </p>
      )}
      {!scheduled && (
        <p>
          No visit schedule supplied. Gaps between observations were not counted as missed visits.
        </p>
      )}
      {report.tables.map((t, i) => (
        <article key={t.name}>
          <strong>
            {t.name} v{report.sources[i].number}
          </strong>
          <small>
            {t.rows} rows · {t.participants} participants · {t.roster ? 'Roster · ' : ''}
            {t.key}
            {t.visit ? ' + ' + t.visit : ''}
            {t.expected ? ' · ' + t.expected + ' scheduled visits per participant' : ''}
          </small>
          {!!t.schedule.length && (
            <details open={t.schedule.some((s) => s.missing)}>
              <summary>Scheduled visit coverage</summary>
              {t.schedule.map((s) => (
                <p key={s.time}>
                  {t.visit} {s.time} · {s.missing} missing of {s.expected}
                  {!!s.records.length && (
                    <small>
                      Check {s.reference} records {s.records.join(', ')}
                      {s.missing > s.records.length ? ' …' : ''}
                    </small>
                  )}
                </p>
              ))}
            </details>
          )}
          {t.issues.map((v) => (
            <p key={v.message}>
              {v.message} · {v.count}
              {!!v.records.length && (
                <small>
                  Source records {v.records.join(', ')}
                  {v.count > v.records.length ? ' …' : ''}
                </small>
              )}
            </p>
          ))}
        </article>
      ))}
      {!!report.comparisons.length && (
        <details>
          <summary>Cross-field checks · {report.comparisons.length}</summary>
          {report.comparisons.map((c, i) => (
            <p key={i}>
              {c.table} · {c.rule} · {c.declared ? 'Protocol' : 'Automatic'}
              <small>
                {c.tested} tested · {c.failures} failed · {c.unavailable} unavailable
              </small>
            </p>
          ))}
        </details>
      )}
      {!report.passed && (
        <p>
          Check the flagged records against the source. Corrected versions can be uploaded without
          overwriting the originals.
        </p>
      )}
      <button
        type="button"
        className="subtle"
        onClick={() =>
          download('study-checks.json', JSON.stringify(report, null, 2), 'application/json')
        }
      >
        Download study checks
      </button>
    </section>
  )
}
