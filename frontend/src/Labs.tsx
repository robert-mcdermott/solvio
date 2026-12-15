import type { PublicTable } from './publicTables'
import { DatasetPolicy } from './DatasetImport'
import { useEffect, useState } from 'react'
import {
  Building2,
  Check,
  ChevronsUpDown,
  Plus,
  UserRound,
  UsersRound,
  ShieldCheck,
  UserMinus,
} from 'lucide-react'
import { api, searchPolicyLabel } from './api'
import type { Workspace, Lab, ResearchModel, Tool } from './api'
import { effortName, providerNames } from './ResearchOptions'
import { estimatedCost, tokenCounts, usd, type ModelUsage } from './usage'
import { LabPipelines, type PipelineReview } from './LabPipelines'
import { Activity } from './Activity'
import { Retention } from './Retention'
import './labs.css'

type Policy = Record<string, string[]>
type Member = { username: string; role: 'reader' | 'editor' }
type Admin = Lab & {
  pipelineReview: PipelineReview
  restrictions: Record<string, string[]>
  datasetCatalog: PublicTable[]
  datasets: PublicTable[]
  searchVersion: string
  searchCatalog: Tool[]
  searchAccess: 'inherit' | 'selected'
  sources: string[]
  reviewTools: string[]
  unavailableSources: string[]
  dailyLimit: number | null
  usedToday: number
  modelUsage: ModelUsage[]
  unpricedRoutes: string[]
  budget: {
    dailyUsd: string
    reserveUsd: string
    heldUsd: string
    spentUsd: string
    availableUsd: string
  } | null
  catalogVersion: string
  members: Member[]
  policy: Policy
  catalog: ResearchModel[]
}

export function WorkspaceButton({ ws, open }: { ws: Workspace; open: () => void }) {
  return (
    <button className="workspace-button" title="Switch or manage workspaces" onClick={open}>
      {ws.lab ? <Building2 size={17} /> : <UserRound size={17} />}
      <span>{ws.lab?.name || 'Personal workspace'}</span>
      <ChevronsUpDown size={15} />
    </button>
  )
}

function PolicyEditor({
  admin,
  working,
  save,
}: {
  admin: Admin
  working: boolean
  save: (data: unknown) => Promise<boolean>
}) {
  const [policy, setPolicy] = useState(admin.policy)
  return (
    <div className="stack">
      <p>
        Enable models for chat and related terms. Each enabled model allows its provider default.
        Choose additional reasoning levels below.
      </p>
      {admin.catalog.map((model) => {
        const id = model.id
        const enabled = Object.hasOwn(policy, id)
        return (
          <section className="lab-model" key={id}>
            <label>
              <input
                type="checkbox"
                checked={enabled}
                onChange={() => {
                  const next = { ...policy }
                  if (enabled) delete next[id]
                  else next[id] = []
                  setPolicy(next)
                }}
              />
              <span>
                {model.model}
                <small>
                  {providerNames[model.provider]} · {id} · {model.cloud ? 'Remote' : 'Local'}
                </small>
              </span>
            </label>
            {enabled && model.levels.length > 0 && (
              <div className="level-options">
                {model.levels.map((level) => {
                  const checked = policy[id].includes(level)
                  return (
                    <button
                      key={level}
                      aria-pressed={checked}
                      onClick={() =>
                        setPolicy({
                          ...policy,
                          [id]: checked
                            ? policy[id].filter((x) => x !== level)
                            : [...policy[id], level],
                        })
                      }
                    >
                      {checked && <Check size={13} />}
                      {effortName(level)}
                    </button>
                  )
                })}
              </div>
            )}
          </section>
        )
      })}
      {!Object.keys(policy).length && (
        <small>No models selected. Chat and related terms will pause.</small>
      )}
      <small>
        Removing access stops affected runs. Requests already sent may finish at the provider.
      </small>
      <button
        className="primary lab-save"
        disabled={working}
        onClick={() =>
          save({ action: 'policy', models: policy, catalogVersion: admin.catalogVersion })
        }
      >
        Save model policy
      </button>
    </div>
  )
}

function ProjectAccess({
  ws,
  admin,
  working,
  save,
}: {
  ws: Workspace
  admin: Admin
  working: boolean
  save: (data: unknown) => Promise<boolean>
}) {
  const [id, setId] = useState(ws.projects[0]?.id)
  const [selection, setSelection] = useState<string[] | null | undefined>()
  if (!ws.projects.length) return <p>Create a lab project to choose who can open it.</p>
  const project = ws.projects.find((p) => p.id === id)
  if (!project || (project.restricted && !Object.hasOwn(admin.restrictions, id)))
    return <p>Project access changed. Reopen the workspace settings to refresh.</p>
  const saved = admin.restrictions[id] ?? null
  const members = selection === undefined ? saved : selection
  const changed =
    JSON.stringify(members && [...members].sort()) !== JSON.stringify(saved && [...saved].sort())
  const selected = members !== null
  return (
    <div className="stack project-access">
      <label>
        Lab project
        <select
          value={id}
          disabled={working}
          onChange={(e) => {
            setId(e.target.value)
            setSelection(undefined)
          }}
        >
          {ws.projects.map((p) => (
            <option value={p.id} key={p.id}>
              {p.title} · {p.id.slice(0, 8)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Who can open this project?
        <select
          value={selected ? 'selected' : 'lab'}
          disabled={working}
          onChange={(e) => setSelection(e.target.value === 'lab' ? null : (saved ?? []))}
        >
          <option value="lab">Everyone in the lab</option>
          <option value="selected">Owner and selected members</option>
        </select>
      </label>
      {members ? (
        <div>
          <small>You always have access as owner. Members keep their lab roles.</small>
          {admin.members.map(({ username, role }) => (
            <label className="lab-member" key={username}>
              <input
                type="checkbox"
                checked={members.includes(username)}
                disabled={working}
                onChange={(e) =>
                  setSelection(
                    e.target.checked
                      ? [...members, username]
                      : members.filter((name) => name !== username),
                  )
                }
              />
              <strong>{username}</strong>
              <small>{role}</small>
            </label>
          ))}
          {!members.length && <small>Only you can open this project.</small>}
        </div>
      ) : (
        <small>Current and future lab members can see the library, notes and instructions.</small>
      )}
      {changed && (
        <small className="notice">
          {selected
            ? 'Removing access stops affected runs and hides chats that used this project. Existing bookmarks and exports remain.'
            : 'Sharing with everyone restores access to previous project chats for their authors.'}
        </small>
      )}
      <button
        className="primary lab-save"
        disabled={working || !changed}
        onClick={async () => {
          if (
            await save({
              action: 'project',
              project: id,
              visibility: selected ? 'selected' : 'lab',
              members: members ?? [],
            })
          )
            setSelection(undefined)
        }}
      >
        Save project access
      </button>
    </div>
  )
}

function ModelTotals({ rows }: { rows: ModelUsage[] }) {
  const calls = rows.reduce((sum, row) => sum + row.calls, 0)
  return (
    <details className="model-totals">
      <summary>
        Model usage today · {calls} {calls === 1 ? 'call' : 'calls'}
      </summary>
      {rows.map((row) => (
        <div key={JSON.stringify([row.route, row.provider, row.model])}>
          <strong>{row.model}</strong>
          <small>
            {providerNames[row.provider]} · {row.route}
          </small>
          <small>{tokenCounts(row)}</small>
          <small>
            {row.measured} of {row.calls} {row.calls === 1 ? 'call' : 'calls'} reported both counts
          </small>
          <b>{estimatedCost(row.estimatedUsd)}</b>
          {row.priced < row.calls && (
            <small>
              {row.calls - row.priced} {row.calls - row.priced === 1 ? 'call' : 'calls'} excluded
              from cost
            </small>
          )}
        </div>
      ))}
      <small>
        Planning, answers, citation checks and related terms are counted separately. Estimates use
        configured USD rates. Interrupted calls may be missing. Totals start at midnight UTC.
      </small>
    </details>
  )
}

function BudgetEditor({
  admin,
  working,
  save,
}: {
  admin: Admin
  working: boolean
  save: (data: unknown) => Promise<boolean>
}) {
  const { budget, unpricedRoutes } = admin
  const [enabled, setEnabled] = useState(!!budget)
  const [daily, setDaily] = useState(budget?.dailyUsd ?? '')
  const [reserve, setReserve] = useState(budget?.reserveUsd ?? '')
  const changed = enabled ? daily !== budget?.dailyUsd || reserve !== budget?.reserveUsd : !!budget
  return (
    <details className="model-totals lab-budget" open={!!budget}>
      <summary>
        Daily model budget · {budget ? usd(budget.availableUsd) + ' available' : 'Off'}
      </summary>
      <form
        className="stack lab-limits"
        onSubmit={(e) => {
          e.preventDefault()
          if (!working && changed)
            save({
              action: 'budget',
              dailyUsd: enabled ? daily : null,
              reserveUsd: enabled ? reserve : null,
            })
        }}
      >
        {budget && (
          <section className="lab-usage">
            <div>
              <small>Estimated spend</small>
              <strong>{usd(budget.spentUsd)}</strong>
            </div>
            <div>
              <small>Held</small>
              <strong>{usd(budget.heldUsd)}</strong>
            </div>
          </section>
        )}
        <label className="budget-toggle">
          <input
            type="checkbox"
            checked={enabled}
            disabled={working}
            onChange={(e) => setEnabled(e.target.checked)}
          />
          Require a reserve before each model call
        </label>
        <small>
          The lab needs enough left for each call, including planning and citation checks. A call
          can cost more than its reserve. Provider charges can exceed this budget.
        </small>
        {enabled && (
          <>
            <div className="budget-fields">
              <label>
                Daily allowance (USD)
                <input
                  required
                  type="number"
                  min="0.000001"
                  step="0.000001"
                  max="9999999.999999"
                  disabled={working}
                  value={daily}
                  onChange={(e) => setDaily(e.target.value)}
                />
              </label>
              <label>
                Reserve per call (USD)
                <input
                  required
                  type="number"
                  min="0.000001"
                  step="0.000001"
                  max={daily || '9999999.999999'}
                  disabled={working}
                  value={reserve}
                  onChange={(e) => setReserve(e.target.value)}
                />
              </label>
            </div>
            <small>
              Today’s estimates count toward the allowance. Calls with missing usage keep their
              reserve until the daily reset at midnight UTC.
            </small>
            {unpricedRoutes.length > 0 && (
              <small className="notice">
                This budget blocks routes without prices ({unpricedRoutes.join(', ')}). Ask the
                server administrator to configure both token rates.
              </small>
            )}
          </>
        )}
        <button className="primary lab-save" disabled={working || !changed}>
          {enabled || !budget ? 'Save budget' : 'Disable budget'}
        </button>
      </form>
    </details>
  )
}

function Limits({
  admin,
  working,
  save,
}: {
  admin: Admin
  working: boolean
  save: (data: unknown) => Promise<boolean>
}) {
  const [access, setAccess] = useState(admin.searchAccess)
  const [rules, setRules] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      admin.sources.map((name) => [name, admin.reviewTools.includes(name) ? 'review' : 'allow']),
    ),
  )
  const names = Object.keys(rules)
  const reviewTools = names.filter((name) => rules[name] === 'review')
  const [limit, setLimit] = useState(String(admin.dailyLimit ?? ''))
  const selected = access === 'selected'
  const dailyLimit = limit === '' ? null : Number(limit)
  const changed =
    access !== admin.searchAccess ||
    (selected &&
      (names.length !== admin.sources.length ||
        names.some((name) => !admin.sources.includes(name)) ||
        reviewTools.length !== admin.reviewTools.length ||
        reviewTools.some((name) => !admin.reviewTools.includes(name)) ||
        admin.unavailableSources.length > 0))
  return (
    <form
      className="stack lab-limits"
      onSubmit={(e) => {
        e.preventDefault()
        if (!working)
          save({
            action: 'sources',
            searchVersion: admin.searchVersion,
            access,
            tools: selected ? names : [],
            reviewTools: selected ? reviewTools : [],
            dailyLimit,
          })
      }}
    >
      <section className="lab-usage">
        <div>
          <h3>Requests today</h3>
          <strong>
            {admin.usedToday.toLocaleString()}
            {admin.dailyLimit !== null && ' / ' + admin.dailyLimit.toLocaleString()}
          </strong>
          <small>Resets at midnight UTC</small>
        </div>
        <label>
          Daily lab limit
          <input
            type="number"
            min="0"
            max="1000000"
            step="1"
            placeholder="Unlimited"
            value={limit}
            disabled={working}
            onChange={(e) => setLimit(e.target.value)}
          />
        </label>
      </section>
      <small>
        Each accepted question, model analysis plan or related terms request counts once, even if it
        fails or stops. Leave blank for unlimited use. Zero pauses new requests.
      </small>
      <ModelTotals rows={admin.modelUsage} />
      <label>
        Public search access
        <select
          value={access}
          disabled={working}
          onChange={(e) => setAccess(e.target.value === 'inherit' ? 'inherit' : 'selected')}
        >
          <option value="inherit">Follow server settings</option>
          <option value="selected">Only selected sources</option>
        </select>
      </label>
      {selected ? (
        <>
          <div className="row">
            <button
              className="link"
              type="button"
              disabled={working}
              onClick={() =>
                setRules(
                  names.length
                    ? {}
                    : Object.fromEntries(
                        admin.searchCatalog.map((t) => [
                          t.name,
                          t.reviewRequired || admin.reviewTools.includes(t.name)
                            ? 'review'
                            : 'allow',
                        ]),
                      ),
                )
              }
            >
              {names.length ? 'Clear all' : 'Select all'}
            </button>
            <button
              className="link"
              type="button"
              disabled={working || !names.length || names.length === reviewTools.length}
              onClick={() => setRules(Object.fromEntries(names.map((name) => [name, 'review'])))}
            >
              Review all enabled
            </button>
            <small>
              {names.length} of {admin.searchCatalog.length} enabled
            </small>
          </div>
          {admin.unavailableSources.length > 0 && (
            <small className="notice">
              Changed or unavailable sources will lose their previous approval when you save. Review{' '}
              {admin.unavailableSources.join(', ')}.
            </small>
          )}
          <small>
            Review first requires the researcher to approve the entire plan before any public
            search. The model receives the question during planning.
          </small>
          <div className="lab-source-list">
            {admin.searchCatalog.map((t) => (
              <label key={t.name}>
                <span>
                  {t.name}
                  <small>{t.description}</small>
                  {t.destination && (
                    <small className="search-destination">
                      {(t.recipientSearch || t.registrySearch || t.publicationSearch) &&
                        'Topics · '}
                      {searchPolicyLabel(t)}
                    </small>
                  )}
                  {t.publicationSearch && (
                    <small className="search-destination">
                      PubMed inventory · {searchPolicyLabel(t.publicationSearch)}
                    </small>
                  )}
                  {t.registrySearch && (
                    <small className="search-destination">
                      Registry inventory · {searchPolicyLabel(t.registrySearch)}
                    </small>
                  )}
                  {t.recipientSearch && (
                    <small className="search-destination">
                      Recipient only · {searchPolicyLabel(t.recipientSearch)}
                    </small>
                  )}
                </span>
                <select
                  aria-label={t.name + ' access'}
                  disabled={working}
                  value={rules[t.name] ?? 'off'}
                  onChange={(e) => {
                    const next = { ...rules }
                    if (e.target.value === 'off') delete next[t.name]
                    else next[t.name] = e.target.value
                    setRules(next)
                  }}
                >
                  <option value="off">Disabled</option>
                  {!t.reviewRequired && <option value="allow">Allowed</option>}
                  <option value="review">Review first</option>
                </select>
              </label>
            ))}
          </div>
          <small>
            {!names.length
              ? 'Public search is off. Fast chat and project context are still available.'
              : !names.includes('PubMed')
                ? 'Without PubMed, researchers must choose sources manually in research modes.'
                : 'New sources and changes to the PubMed provider require your approval.'}
          </small>
        </>
      ) : (
        <small>
          Members can use all {admin.searchCatalog.length} current sources and any the server
          enables later.
        </small>
      )}
      {changed && (
        <small className="notice">
          Saving search changes stops queued, running and pending public searches for everyone in
          the lab.
        </small>
      )}
      <button
        className="primary lab-save"
        disabled={working || (!changed && dailyLimit === admin.dailyLimit)}
      >
        Save limits
      </button>
    </form>
  )
}

export function Labs({ ws, refresh }: { ws: Workspace; refresh: () => Promise<void> }) {
  const [tab, setTab] = useState('Workspaces')
  const [admin, setAdmin] = useState<Admin>()
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [working, setWorking] = useState(false)
  const [creating, setCreating] = useState(false)
  const [remove, setRemove] = useState<string>()
  const owner = ws.lab?.role === 'owner'
  useEffect(() => {
    if (owner)
      api<Admin>('lab')
        .then(setAdmin)
        .catch((e) => setError(e.message))
  }, [owner])
  async function save(data: unknown) {
    setWorking(true)
    setError('')
    setSuccess('')
    try {
      const updated = await api<Admin>('lab', 'PATCH', {
        ...(data as object),
        revision: admin?.revision,
      })
      setAdmin(updated)
      setRemove(undefined)
      await refresh()
      setSuccess('Lab settings saved.')
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setWorking(false)
    }
  }
  function switchTo(id?: string) {
    window.location.assign(id ? '/?lab=' + encodeURIComponent(id) : '/')
  }
  return (
    <div className="lab-panel">
      {ws.lab && (
        <div className="lab-heading">
          <Building2 size={21} />
          <strong>{ws.lab.name}</strong>
          <small>{ws.lab.role}</small>
        </div>
      )}
      {owner && (
        <div className="lab-tabs">
          {['Workspaces', 'Members', 'Projects', 'Models', 'Pipelines', 'Limits', 'Activity'].map(
            (t) => (
              <button
                key={t}
                aria-pressed={tab === t}
                disabled={working}
                onClick={() => {
                  setTab(t)
                  setError('')
                  setSuccess('')
                  setRemove(undefined)
                }}
              >
                {t}
              </button>
            ),
          )}
        </div>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {success && (
        <div className="lab-ok" role="status">
          <Check size={15} />
          {success}
        </div>
      )}
      {tab === 'Workspaces' ? (
        <>
          {ws.lab && (
            <p>
              People with project access share libraries, notes and instructions. Chats and
              bookmarks are private by default. Editors and owners can share read-only chat versions
              with the project. The lab owner can see who loaded shared project data, requested an
              export or started a run.{' '}
              {ws.lab.role === 'reader'
                ? 'Readers can inspect projects and ask questions.'
                : 'You can edit shared projects.'}
              {ws.lab.chatHold
                ? ' A lab hold prevents chat deletion.'
                : ws.lab.retentionDays &&
                  (ws.lab.retentionScheduled
                    ? ' Daily cleanup is authorized for lab chats inactive for '
                    : ' The owner can delete inactive lab chats after ') +
                    ws.lab.retentionDays +
                    (ws.lab.retentionDays === 1 ? ' day.' : ' days.')}
            </p>
          )}
          <div className="lab-list">
            <button disabled={!ws.lab} onClick={() => switchTo()}>
              <UserRound size={18} />
              Personal workspace{!ws.lab && <Check size={16} />}
            </button>
            {ws.labs.map((l) => (
              <button key={l.id} disabled={ws.lab?.id === l.id} onClick={() => switchTo(l.id)}>
                <Building2 size={18} />
                {l.name}
                {ws.lab?.id === l.id && <Check size={16} />}
              </button>
            ))}
          </div>
          {creating ? (
            <form
              className="stack lab-create"
              onSubmit={async (e) => {
                e.preventDefault()
                const name = new FormData(e.currentTarget).get('name')
                setWorking(true)
                try {
                  switchTo((await api<Lab>('labs', 'POST', { name })).id)
                } catch (e) {
                  setError((e as Error).message)
                  setWorking(false)
                }
              }}
            >
              <label>
                Lab name
                <input
                  autoFocus
                  required
                  maxLength={80}
                  name="name"
                  placeholder="e.g. Outcomes research"
                />
              </label>
              <small>
                You’ll be the owner. Only the server’s default model starts enabled. Your personal
                projects stay private.
              </small>
              <button className="primary" disabled={working}>
                Create lab
              </button>
            </form>
          ) : (
            <button className="subtle" onClick={() => setCreating(true)}>
              <Plus size={16} />
              New lab
            </button>
          )}
        </>
      ) : !admin ? (
        <p>Loading lab settings…</p>
      ) : tab === 'Members' ? (
        <>
          <p>
            Readers can view permitted projects and use approved models. Editors can also create
            projects and change shared materials. Only the owner can delete projects or manage
            access.
          </p>
          <form
            className="lab-add"
            onSubmit={async (e) => {
              e.preventDefault()
              const form = e.currentTarget
              if (await save({ action: 'member', ...Object.fromEntries(new FormData(form)) }))
                form.reset()
            }}
          >
            <label>
              Registered username
              <input name="username" maxLength={150} required autoComplete="off" />
            </label>
            <label>
              Role
              <select name="role">
                <option value="reader">Reader</option>
                <option value="editor">Editor</option>
              </select>
            </label>
            <button className="primary" disabled={working}>
              <Plus size={15} />
              Add
            </button>
          </form>
          <div className="lab-member">
            <ShieldCheck size={17} />
            <strong>{ws.name}</strong>
            <small>Owner</small>
          </div>
          {admin.members.map((member) => (
            <div key={member.username}>
              <div className="lab-member">
                <UsersRound size={17} />
                <strong>{member.username}</strong>
                <select
                  aria-label={'Role for ' + member.username}
                  value={member.role}
                  disabled={working}
                  onChange={(e) =>
                    save({ action: 'member', username: member.username, role: e.target.value })
                  }
                >
                  <option value="reader">Reader</option>
                  <option value="editor">Editor</option>
                </select>
                <button
                  className="icon"
                  title={'Remove ' + member.username}
                  disabled={working}
                  onClick={() => setRemove(member.username)}
                >
                  <UserMinus size={16} />
                </button>
              </div>
              {remove === member.username && (
                <div className="notice">
                  Remove access and stop this researcher’s active lab runs?
                  <div className="row">
                    <button
                      className="danger"
                      disabled={working}
                      onClick={() => save({ action: 'remove', username: member.username })}
                    >
                      Remove member
                    </button>
                    <button onClick={() => setRemove(undefined)}>Cancel</button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </>
      ) : tab === 'Projects' ? (
        <ProjectAccess {...{ ws, admin, working, save }} />
      ) : tab === 'Pipelines' ? (
        <LabPipelines key={admin.revision} review={admin.pipelineReview} {...{ working, save }} />
      ) : tab === 'Limits' ? (
        <>
          <details className="model-totals lab-retention">
            <summary>
              Chat retention ·{' '}
              {admin.chatHold
                ? 'On hold'
                : admin.retentionDays
                  ? admin.retentionDays +
                    (admin.retentionDays === 1 ? ' day' : ' days') +
                    (admin.retentionScheduled ? ' · Daily' : '')
                  : 'Off'}
            </summary>
            <Retention
              key={admin.revision}
              lab={admin}
              {...{ working, save, refresh }}
              setBusy={(value) => {
                setWorking(value)
                if (value) {
                  setError('')
                  setSuccess('')
                }
              }}
            />
          </details>
          <DatasetPolicy
            key={admin.revision}
            available={admin.datasetCatalog}
            enabled={admin.datasets}
            working={working}
            save={save}
          />
          <BudgetEditor
            key={JSON.stringify([admin.budget?.dailyUsd, admin.budget?.reserveUsd])}
            {...{ admin, working, save }}
          />
          <Limits
            key={JSON.stringify([
              admin.dailyLimit,
              admin.searchAccess,
              admin.sources,
              admin.reviewTools,
              admin.unavailableSources,
            ])}
            {...{ admin, working, save }}
          />
        </>
      ) : tab === 'Models' ? (
        <PolicyEditor key={admin.revision} {...{ admin, working, save }} />
      ) : (
        <Activity ws={ws} />
      )}
    </div>
  )
}
