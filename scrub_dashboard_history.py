"""Squashes the lake-jesup-dashboard repo's history older than a retention window into a single
commit, then force-pushes - a SEPARATE, deliberately-not-automatic companion to email_social_card.
py's publish_dashboard() (which does a normal commit+push every cycle, keeping recent history
browsable per explicit user request). Run this manually/periodically (not on a schedule tied to
every email send) when the repo's commit count/size has grown enough to matter - force-pushing is
the one operation in this whole pipeline that needs a human to actually be the one running it, by
explicit design (see AGENTS.md's "dashboard auto-publish" entry for the full reasoning: normal
commits for the routine case, this script for the occasional cleanup, rather than routinely
force-pushing on a fully unattended 30-minute cycle).

Usage: python scrub_dashboard_history.py [--keep-days N] [--dry-run]
Keeps every commit from the last N days (default 7) exactly as it is; everything older is replaced
by one synthetic "Squashed history before <date>" commit with the same tree as the oldest commit
being kept would otherwise have inherited from.
"""
import argparse, datetime, subprocess, sys, os

DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')

def run(args, **kw):
    return subprocess.run(args, cwd=DASHBOARD_DIR, capture_output=True, text=True, check=True, **kw)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep-days', type=int, default=60)  # matches ARCHIVE_RETENTION_DAYS in
                                                           # email_social_card.py - "a full storm's
                                                           # worth", per explicit user request
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    run(['git', 'fetch', 'origin'])
    log = run(['git', 'log', 'origin/master', '--format=%H %cI']).stdout.strip().splitlines()
    if not log:
        print('no commits found - nothing to do')
        return
    commits = [(h, datetime.datetime.fromisoformat(d)) for h, d in (l.split(' ', 1) for l in log)]
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=args.keep_days)
    to_keep = [h for h, d in commits if d >= cutoff]
    to_squash = [h for h, d in commits if d < cutoff]

    if len(to_squash) <= 1:
        print(f'only {len(to_squash)} commit(s) older than {args.keep_days} days - nothing worth squashing')
        return

    oldest_kept = to_keep[-1] if to_keep else None  # commits are newest-first
    squash_point = to_squash[0]  # newest of the "too old" commits - its tree becomes the new root
    print(f'{len(commits)} total commits: keeping {len(to_keep)} (last {args.keep_days} days), '
          f'squashing {len(to_squash)} older ones into one commit at {squash_point[:10]}')

    if args.dry_run:
        print('(dry run - stopping here, no changes made)')
        return

    newest_squashed_date = commits[len(to_keep)][1] if to_keep else commits[0][1]
    msg = f'Squashed history before {newest_squashed_date.date().isoformat()} (see lake-jesup-forecast for the full project history)'
    new_root = run(['git', 'commit-tree', f'{squash_point}^{{tree}}', '-m', msg]).stdout.strip()

    if oldest_kept:
        run(['git', 'rebase', '--onto', new_root, squash_point, 'master'])
    else:
        # nothing being kept at all - master just becomes the single squashed commit
        run(['git', 'branch', '-f', 'master', new_root])
        run(['git', 'checkout', 'master'])

    print('rewrote history locally - force-pushing...')
    result = subprocess.run(['git', 'push', '--force', 'origin', 'master'], cwd=DASHBOARD_DIR,
                             capture_output=True, text=True)
    if result.returncode != 0:
        print(f'push failed: {result.stderr}', file=sys.stderr)
        sys.exit(1)
    print('done.')

if __name__ == '__main__':
    main()
