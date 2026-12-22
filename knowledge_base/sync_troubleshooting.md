# Troubleshooting: Sync and Upload Problems

## Files are not syncing

1. Check the status page at status.nimbus.example for ongoing incidents.
2. Make sure the desktop app is running and signed in (cloud icon in the menu bar or system tray).
3. Pause and resume sync from the app menu.
4. Check free storage: when the plan limit is reached, uploads stop.
5. Update the desktop app to the latest version.

## Error code NC-403

NC-403 means the file is inside a folder shared by someone else and the customer only has view permission. The folder owner must grant edit permission.

## Error code NC-507

NC-507 means the storage quota is full. The customer can delete files, empty the trash (deleted files count against the quota for 30 days) or upgrade the plan.

## Error code NC-500

NC-500 is a temporary server error. The app retries automatically. If it persists for more than one hour, collect the app logs (Help > Export logs) and escalate to the technical team.

## Large files

The maximum file size is 50 GB on Pro and Business and 2 GB on Free. Uploads larger than the limit fail with error NC-413.

## Data loss

If a customer reports missing files, first check the trash and version history (right-click > Version history). Files are recoverable for 30 days. If files are missing and not in the trash, escalate to the technical team with critical priority.
