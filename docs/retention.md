# Lab chat retention

Daily cleanup and chat holds start off. Only the lab owner can change the policy in **Workspaces → Limits → Chat retention**. Members can check the setting under **Workspaces**. Saving a period does not delete data. The minimum age applies to bulk cleanup. Authors can still delete individual chats unless a hold is active.

## Place or release a hold

Choose **Place hold** to prevent deletion of lab chats, including individual deletes by the author. The hold also blocks manual cleanup and switches off the daily schedule. It works without an age policy. Existing chats stay available to their authors under the usual permissions. Personal workspaces, project libraries and notes are outside the hold. The owner can release it by typing `RELEASE`. Daily cleanup stays off until explicitly authorized again.

A hold affects subsequent operations. A batch already committed cannot be restored here. This is an application control for lab chat deletion. Separate institutional controls are needed for preservation of original content, administrator access, backups and legal holds.

## Review a batch

1. Open **Workspaces → Limits → Chat retention** in the intended lab. Enter 1 to 36,500 whole days and save. Clear the field and save to disable cleanup.
2. Choose **Preview cleanup**. Solvio counts the oldest 100 eligible chats, their turns and attachments. The preview reveals no titles, author list, questions, answers or attachment names. It includes private lab chats of current and former members, even when project access has changed. Deleting a chat also removes its [shared version](search.md#shared-project-chats), which isn’t counted as a separate chat. Private follow-ups have their own retention clocks. Independent project screening copies and resolutions remain until removed separately.
3. Review the lab name, UTC cutoff and counts. **Cancel** discards the preview. To proceed, type `DELETE` and select the button showing the number of chats. Solvio has no undo. Preview each subsequent batch separately.
4. Review the aggregate event in **Activity**. If the connection drops during confirmation, check Activity and preview again before taking further action.

The cutoff is midnight UTC on the current date minus the saved number of days. For a 30-day policy on July 31, the cutoff is July 1 at 00:00 UTC. A chat must have been updated strictly before that instant. Renaming, moving or asking a question updates the chat. Opening it does not. A single queued or running turn, or any turn created or started at or after the cutoff, protects the whole chat.

The server signs the preview for ten minutes and binds it to the owner, lab, policy revision, UTC cutoff and batch. It locks and rechecks the batch on confirmation. If the batch changes, the policy changes, or midnight passes, request a fresh preview. Deletion and the activity event commit together.

## Authorize daily cleanup

1. Save an inactivity period. Choose **Set up daily cleanup** and review the preview. It can be empty. The current preview describes the first eligible batch. Future batches are selected when the job runs.
2. Type `SCHEDULE` and choose **Enable daily cleanup**. This authorizes permanent deletion of up to 100 eligible chats per UTC day without further confirmation. A server administrator must also configure [the daily command](#deployment). The web server and inference worker never start it.
3. Review the last scheduled run date in **Limits** and aggregate counts in **Activity**. An empty run counts for that UTC day. The event identifies the scheduler and the authorizing owner. **Turn off daily cleanup**, change the period, or place a hold to revoke authorization. Manual cleanup has its own confirmation and does not consume the daily batch.

A signed preview for scheduling cannot confirm a manual deletion. Both expire after ten minutes. Authorization to run daily persists until disabled. The command skips inactive owners, labs without authorization, holds and labs already processed today. Disabling and re-enabling on the same day does not grant a second scheduled batch. Missed days do not accumulate.

## What remains

| Data | Result of lab chat cleanup |
| --- | --- |
| Selected conversations and turns | Removed from the active database, including attachments, captured project context, answers, retrieved excerpts, review and per-turn usage |
| Generated programs and their results | Removed by the worker soon after the chat. A program that is still running is stopped first. Uploaded files are removed after 24 hours |
| Other labs and personal workspaces | Unchanged |
| Shared projects, notes, library documents and bookmarks | Independent copies remain, including any answer copied into shared notes |
| Lab activity, usage ledger, request counts and budget | Retained. Deleting a chat does not refund charges or reset a limit |
| Already open tabs, downloads, provider records, database logs and backups | Outside this operation. Reload open tabs to update them. Apply separate storage policies and review restored data before reopening access |

This feature does not erase accounts, shared artifacts or guest data or guarantee physical erasure. Keep Solvio limited to public research. Before rollout, review your organization's rules for holds, preservation, backup restoration and record disposal.

## Deployment

Run all Django migrations. Deployments using the optional restricted PostgreSQL roles also need [every profile script](postgres.md#install-or-upgrade-a-dedicated-staging-database). Run the management command from the release directory with the web service's database settings and credentials. Use the same configuration as the web service. Keep the inference worker and migration owner credentials out of scheduled tasks.

Preview currently due labs without making changes.

```sh
uv run manage.py run_retention
```

Add `--lab <lab-uuid>` to limit the command to one lab. Output contains lab IDs and counts. No research text is printed. A dry run does not reserve the results. When enabling a server scheduler, point it at the following command once a day after UTC midnight.

```sh
uv run manage.py run_retention --apply
```

Each lab runs in its own transaction. The service locks the lab, checks authorization, selects and verifies the batch, and saves deletion, the UTC run date and the activity entry together. Overlapping invocations serialize for each lab. Database failures roll back the affected lab and cause a nonzero exit. Check Activity before retrying. Pause the scheduler before upgrades and backup restores, then check for outstanding holds and review restored policies before resuming.
