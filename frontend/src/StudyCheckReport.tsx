import { scheduleText } from './visitSchedule'
import { download } from './api'
import type { StudyCheck } from './studyCheck'

export function StudyCheckReport({
  report,
  conversational = false,
}: {
  report: StudyCheck
  conversational?: boolean
}) {
  const scheduled = report.tables.some((t) => t.expected)
  return (
    <section className="research-files library-reply" aria-label="Study validation">
      <strong>
        {!report.passed
          ? 'Study checks need attention'
          : scheduled
            ? 'Study checks passed'
            : 'Basic checks passed'}{' '}
        · {report.shared} shared IDs
      </strong>
      {report.protocol && (
        <p>
          Protocol · {report.protocol.name} v{report.protocol.number}
        </p>
      )}
      {report.schedule && <p>Schedule from chat · {scheduleText(report.schedule)}</p>}
      {!scheduled && (
        <p>
          No visit schedule supplied. Gaps between observations were not counted as missed visits.
          {conversational &&
            !report.protocol &&
            report.tables.length === 2 &&
            report.tables.filter((t) => t.visit).length === 1 &&
            ' Reply with the expected visit times and units to check these file versions.'}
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
            {t.expected ? ' · ' + t.expected + ' scheduled time points' : ''}
          </small>
          {t.coverage && (
            <p>
              {t.schedule.reduce((n, s) => n + s.missing, 0)} missing of{' '}
              {t.schedule.reduce((n, s) => n + s.expected, 0)} visits due
              {t.coverage.eligible_from && ' · From ' + t.coverage.eligible_from}
              {t.coverage.eligible_through && ' · Through ' + t.coverage.eligible_through}
              {t.coverage.window &&
                ' · ±' +
                  t.coverage.window +
                  (t.coverage.calendar ? ' days' : ' on the ' + t.visit + ' scale')}
              {!!t.coverage.unknown && (
                <small>
                  Eligibility unknown for {t.coverage.unknown} participants. Check the roster before
                  interpreting coverage.
                </small>
              )}
              <small>
                These rules check attendance. They leave recorded times and analysis inputs
                unchanged.
              </small>
            </p>
          )}
          {!!t.schedule.length && (
            <details open={!!t.coverage || t.schedule.some((s) => s.missing)}>
              <summary>Scheduled visit coverage</summary>
              {t.schedule.map((s) => (
                <p key={s.time}>
                  {t.visit} {s.time} ·{' '}
                  {s.expected ? s.missing + ' missing of ' + s.expected : 'None known to be due'}
                  {!!s.outside && ' · ' + s.outside + ' outside follow-up'}
                  {!!s.shifted && ' · ' + s.shifted + ' off target within window'}
                  {!!s.ambiguous && ' · ' + s.ambiguous + ' with multiple observations'}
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
