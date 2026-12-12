# Lab chat retention

Cleanup is off for new and existing labs. Only the lab owner can set the minimum age for manual cleanup or confirm deletion. Saving a period does not schedule work or delete records. Members can see the current setting in **Workspaces**. Individual chat deletion remains available to the author. The setting cannot enforce a legal hold or guarantee a minimum storage lifetime.

## Review a batch

1. Open **Workspaces → Limits → Chat retention** in the intended lab. Enter 1 to 36,500 whole days and save. Clear the field and save to disable cleanup.
2. Choose **Preview cleanup**. Solvio counts the oldest 100 eligible chats, their turns and attachments. The preview reveals no titles, author list, questions, answers or attachment names. It includes private lab chats of current and former members, even when project access has changed.
3. Review the lab name, UTC cutoff and counts. **Cancel** discards the preview. To proceed, type `DELETE` and select the button showing the number of chats. Solvio has no undo. Preview each subsequent batch separately.
4. Review the aggregate event in **Activity**. If the connection drops during confirmation, check Activity and preview again before taking further action.

The cutoff is midnight UTC on the current date minus the saved number of days. For a 30-day policy on July 31, the cutoff is July 1 at 00:00 UTC. A chat must have been updated strictly before that instant. Renaming, moving or asking a question updates the chat. Opening it does not. A single queued or running turn, or any turn created or started at or after the cutoff, protects the whole chat.

The server signs the preview for ten minutes and binds it to the owner, lab, policy revision, UTC cutoff and batch. It locks and rechecks the batch on confirmation. If the batch changes, the policy changes, or midnight passes, request a fresh preview. Deletion and the activity event commit together.

## What remains

| Data | Result of lab chat cleanup |
| --- | --- |
| Selected conversations and turns | Removed from the active database, including attachments, captured project context, answers, retrieved excerpts, review and per-turn usage |
| Other labs and personal workspaces | Unchanged |
| Shared projects, notes, library documents and bookmarks | Independent copies remain, including any answer copied into shared notes |
| Lab activity, usage ledger, request counts and budget | Retained. Deleting a chat does not refund charges or reset a limit |
| Already open tabs, downloads, provider records, database logs and backups | Outside this operation. Reload open tabs to update them. Apply separate storage policies and review restored data before reopening access |

This feature does not erase accounts, shared artifacts or guest data, run unattended, or guarantee physical erasure. Keep the preview limited to public research. Before rollout, review your organization's rules for holds, preservation, backup restoration and record disposal.

## Deployment

Run Django migrations through 0012. Deployments using the optional restricted PostgreSQL roles also need the [retention profile upgrade](postgres.md#upgrade-existing-profiles-for-retention). No new background service is required.
