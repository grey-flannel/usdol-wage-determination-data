"""File or update one GitHub issue per failing document signature, from a refresh run's failures.json.

Usage: file_issues.py FAILURES_JSON [--dry-run] [--threshold N]

A signature is a decision number and the error its modifications fail with, so a decision whose modifications all
fail the same way gets one issue. Each issue body carries a hidden signature marker; an open issue with the same
marker is updated rather than duplicated. When more than --threshold documents newly fail in one run, a single
"format changed" issue is filed instead. Flagged documents get no issues; they are listed in failures.json. Uses the
gh CLI, which takes its token from GH_TOKEN. --dry-run prints what would be done and changes nothing.
"""

import argparse
import hashlib
import json
import re
import subprocess  # noqa: S404 - gh is the GitHub client
import sys


LABEL = 'parse-failure'
LABEL_DESCRIPTION = 'A SAM.gov document the refresh pipeline could not parse'
DEFAULT_THRESHOLD = 25
MARKER = re.compile(r'<!-- signature: ([0-9a-f]+) -->')


def get_error_summary(error):
    """The part of an error message that identifies the failure: pydantic's help link and spacing dropped."""
    message = re.sub(r'\s*For further information visit \S+', '', error['message'])
    message = re.sub(r'^[0-9]+ validation errors? for \w+\s*', '', message)
    message = re.sub(r'\s+', ' ', message).strip()
    return f'{error["type"]}: {message}'[:200]


def get_signature_id(signature):
    return hashlib.sha256(signature.encode()).hexdigest()[:16]


def describe_failure(failure):
    return (f'- `{failure["key"]}` (published {failure["publication_date"] or "unknown"}, '
            f'{"active" if failure["active"] else "inactive"}): [source]({failure["source_url"]}), '
            f'`{failure["document"]}` in the documents archive')


def group_failures(failures):
    """Failed documents grouped by signature, as {signature: [failure, ...]} in a stable order."""
    groups = {}
    for failure in failures['documents']:
        if failure['outcome'] != 'failed':
            continue
        signature = f'{failure["decision_number"]}: {get_error_summary(failure["error"])}'
        groups.setdefault(signature, []).append(failure)
    return dict(sorted(groups.items()))


def make_issue(signature, title, lines):
    body = '\n'.join([*lines, '', f'<!-- signature: {get_signature_id(signature)} -->', ''])
    return {'signature': signature, 'title': title[:250], 'body': body}


def get_issues(failures, threshold):
    """The issues this run's failures call for."""
    newly_failed = failures['newly_failed']
    if len(newly_failed) > threshold:
        by_key = {failure['key']: failure for failure in failures['documents']}
        lines = [f'{len(newly_failed)} documents newly fail to parse, more than the threshold of {threshold}, '
                 'which suggests SAM.gov changed the document format rather than one document being unusual. '
                 'Per-document issues are held back until this is resolved.', '']
        lines += [f'{describe_failure(by_key[key])}: {get_error_summary(by_key[key]["error"])}'
                  for key in newly_failed[:100] if key in by_key]
        if len(newly_failed) > 100:
            lines.append(f'- and {len(newly_failed) - 100} more, listed in `failures.json`')
        title = f'Document format changed? {len(newly_failed)} documents newly fail to parse'
        return [make_issue('format-changed', title, lines)]
    issues = []
    for signature, group in group_failures(failures).items():
        error = group[0]['error']
        modifications = f'{len(group)} modification{"s" if len(group) > 1 else ""} of `{group[0]["decision_number"]}`'
        message = ['', '```text', error['message'], '```', '', *map(describe_failure, group)]
        lines = [f'{modifications} fail to parse with:', *message]
        title = f'{group[0]["decision_number"]} fails to parse: {get_error_summary(error)}'
        issues.append(make_issue(signature, title, lines))
    return issues


def normalize_body(body):
    # GitHub may store line endings and trailing space differently from what was sent
    return '\n'.join(line.rstrip() for line in body.replace('\r\n', '\n').strip().split('\n'))


def plan_actions(issues, open_issues):
    """Pair each wanted issue with an open one by signature marker: create, update (body changed) or leave."""
    open_by_id = {}
    for open_issue in open_issues:
        match = MARKER.search(open_issue.get('body') or '')
        if match:
            open_by_id.setdefault(match[1], open_issue)
    actions = []
    for issue in issues:
        existing = open_by_id.get(get_signature_id(issue['signature']))
        if existing is None:
            actions.append(('create', None, issue))
        elif existing['title'] != issue['title'] or normalize_body(existing['body']) != normalize_body(issue['body']):
            actions.append(('update', existing['number'], issue))
    return actions


def gh(*arguments, stdin=None):
    result = subprocess.run(['gh', *arguments], input=stdin, capture_output=True, text=True, check=True)  # noqa: S603, S607
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('failures', help='failures.json from refresh.py')
    parser.add_argument('--dry-run', action='store_true', help='print the actions, change nothing on GitHub')
    parser.add_argument('--threshold', type=int, default=DEFAULT_THRESHOLD,
                        help='newly failing documents above which one format-changed issue is filed instead')
    arguments = parser.parse_args()
    with open(arguments.failures, 'rb') as failures_file:
        failures = json.load(failures_file)
    issues = get_issues(failures, arguments.threshold)
    open_issues = json.loads(gh('issue', 'list', '--label', LABEL, '--state', 'open', '--limit', '1000', '--json',
                                'number,title,body')) if issues else []
    actions = plan_actions(issues, open_issues)
    if actions and not arguments.dry_run:
        gh('label', 'create', LABEL, '--force', '--color', 'd93f0b', '--description', LABEL_DESCRIPTION)
    for action, number, issue in actions:
        print(f'{action} {"#" + str(number) if number else "issue"}: {issue["title"]}')
        if arguments.dry_run:
            continue
        if action == 'create':
            gh('issue', 'create', '--title', issue['title'], '--label', LABEL, '--body-file', '-',
               stdin=issue['body'])
        else:
            gh('issue', 'edit', str(number), '--title', issue['title'], '--body-file', '-', stdin=issue['body'])
    print(f'{len(issues)} failure signatures, {len(actions)} issues to create or update')
    return 0


if __name__ == '__main__':
    sys.exit(main())
