"""Decisions for the fix-parse-failures workflow: which issue to attempt, whether a patch may land, what to say.

Usage:
  autofix.py select                              print the oldest open parse-failure issue the bot filed and nobody
                                                 has attempted, or nothing
  autofix.py guard ISSUE [--sender LOGIN] [--retry]
                                                 print eligible=true|false, keys and reasons as GITHUB_OUTPUT lines
  autofix.py gate BASE_SHA                       check the staged change against BASE_SHA, print JSON
  autofix.py verdict --gate G --lint-status N --test-status N --junit X --base-collect T --changes C --manifest M
                     --keys K                    combine the checks into land, review or reject, print JSON
  autofix.py recheck --verdict V --gate G         hold the verify job's verdict to a fresh gate, print JSON
  autofix.py comment KIND [--verdict V] [--agent A] [--link URL] [--run-url URL]
                                                 print the issue comment for an outcome, or a pull request body

Everything here treats the patch, the agent's report and anything produced by running the patched code as
untrusted. The workflow runs `gate` from a copy of this file taken before the patch is applied, with `python -I`,
so the patch cannot change the checks. Uses only the standard library and the gh and git CLIs.
"""

import argparse
import ast
import json
import re
import subprocess  # noqa: S404 - gh and git are the clients
import sys
import xml.etree.ElementTree as ElementTree  # noqa: S405 - pytest's own JUnit output; expat limits entity expansion


LABEL = 'parse-failure'
ATTEMPTED_LABEL = 'autofix-attempted'
BOT_LOGIN = 'github-actions[bot]'
TRUSTED_PERMISSIONS = {'admin', 'maintain', 'write'}
DOCUMENT_KEY = re.compile(r'^- `([A-Z]{2}[0-9]{8}\.[0-9]{1,3})` \(published ', re.MULTILINE)
MAX_KEYS = 100

# What a fix may touch. Everything else, including wage-determinations/, tests/documents/, .github/, pyproject.toml,
# uv.lock and this file, is refused.
ALLOWED_FILES = {'tools/parse_document.py', 'tools/build_records.py', 'README.md', 'CLAUDE.md'}
ALLOWED_TEST_SUFFIXES = ('.py', '.txt')
# CLAUDE.md is read as instructions by every later agent session, so a change to it always gets a human look
REVIEW_FILES = {'CLAUDE.md'}
REGULAR_FILE_MODE = '100644'
# The published-record comparison decides whether a fix may land, so a fix can't edit it; nor add a conftest.py,
# which could reach into how every test runs
PROTECTED_TESTS = {'tests/test_published_records.py'}

# Builtins that reach outside plain data handling; a parser fix has no use for any it didn't already use
RISKY_BUILTINS = {'__import__', 'breakpoint', 'compile', 'delattr', 'dir', 'eval', 'exec', 'exit', 'getattr',
                  'globals', 'help', 'input', 'locals', 'open', 'quit', 'setattr', 'type', 'vars'}
# Modules a new test file may import: what the existing tests use, less the HTTP client and the pipeline's I/O
NEW_TEST_IMPORTS = {'build_records', 'copy', 'dataset', 'datetime', 'decimal', 'itertools', 'orjson',
                    'parse_document', 'pathlib', 'pytest', 're', 'usdol_wage_determination_model'}
GOLDEN_TEST_MODULE = 'test_published_records'
AGENT_TEXT_LIMIT = 5000
LIST_LIMIT = 50


# Choosing and guarding the issue

def is_trusted(login, permission):
    return login == BOT_LOGIN or permission in TRUSTED_PERMISSIONS


def get_label_names(issue):
    return {label['name'] for label in issue.get('labels', [])}


def get_document_keys(body):
    """The document keys an issue from file_issues.py lists, in order, without repeats."""
    return list(dict.fromkeys(DOCUMENT_KEY.findall(body or '')))[:MAX_KEYS]


def select_issue(issues):
    """The oldest open issue the refresh workflow filed and no run has attempted, as a number, or None."""
    for issue in sorted(issues, key=lambda issue: issue['number']):
        if 'pull_request' in issue or issue['state'] != 'open' or issue['user']['login'] != BOT_LOGIN:
            continue
        labels = get_label_names(issue)
        if LABEL in labels and ATTEMPTED_LABEL not in labels:
            return issue['number']
    return None


def check_eligibility(issue, author_permission, sender=None, sender_permission=None, retry=False):
    """Why the workflow must not attempt this issue (empty when it may), and the document keys it names."""
    reasons = []
    labels = get_label_names(issue)
    if 'pull_request' in issue:
        reasons.append('it is a pull request')
    if issue['state'] != 'open':
        reasons.append('it is closed')
    if LABEL not in labels:
        reasons.append(f'it is not labelled {LABEL}')
    if not is_trusted(issue['user']['login'], author_permission):
        reasons.append(f'its author {issue["user"]["login"]} has no write access')
    if sender is not None and not is_trusted(sender, sender_permission):
        reasons.append(f'{sender}, who triggered the run, has no write access')
    if ATTEMPTED_LABEL in labels and not retry:
        reasons.append(f'it is labelled {ATTEMPTED_LABEL}; dispatch with retry to try again')
    keys = get_document_keys(issue.get('body'))
    if not keys:
        reasons.append('it lists no document keys')
    return reasons, keys


# Checking the patch

def parse_raw_diff(output):
    """`git diff --raw -z --no-renames` output as [(old mode, new mode, status, path)]."""
    fields = output.split('\0')
    changes = []
    for header, path in zip(fields[0::2], fields[1::2]):
        if not header:
            break
        old_mode, new_mode, _, _, status = header.lstrip(':').split(' ')
        changes.append((old_mode, new_mode, status, path))
    return changes


def is_allowed_path(path):
    if path in ALLOWED_FILES:
        return True
    return path.startswith('tests/') and not path.startswith('tests/documents/') and path not in PROTECTED_TESTS \
        and path.endswith(ALLOWED_TEST_SUFFIXES) and '/.' not in path and path.split('/')[-1] != 'conftest.py'


def check_paths(changes):
    """Problems that refuse a patch outright: a path outside the allowlist, a deletion, or an unusual file mode."""
    problems = []
    for old_mode, new_mode, status, path in changes:
        if not is_allowed_path(path):
            problems.append(f'`{path}` is outside the paths a fix may change')
        elif status not in ('A', 'M'):
            problems.append(f'`{path}` is deleted, renamed or otherwise not simply added or modified ({status})')
        elif new_mode != REGULAR_FILE_MODE or old_mode not in (REGULAR_FILE_MODE, '000000'):
            problems.append(f'`{path}` has file mode {new_mode}, not a regular non-executable file')
    return problems


def is_dunder(name):
    return name.startswith('__') and name.endswith('__')


def get_vocabulary(source):
    """The words in Python source that reach for capabilities: imports, attribute names, dunders, risky builtins.

    A parser fix should be composed of words its file already uses. One that brings in a new import, attribute or
    builtin isn't necessarily wrong, but it's the kind of change a person should read before it lands.
    """
    words = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            words.update(f'import {alias.name}' for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = '.' * node.level + (node.module or '')
            words.update(f'from {module} import {alias.name}' for alias in node.names)
        elif isinstance(node, ast.Attribute):
            words.add(f'.{node.attr}')
        elif isinstance(node, ast.MatchClass):
            words.update(f'.{name}' for name in node.kwd_attrs)
        elif isinstance(node, ast.Name) and (node.id in RISKY_BUILTINS or is_dunder(node.id)):
            words.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and is_dunder(node.name):
            words.add(node.name)
    return words


def get_imported_module(word):
    """The top-level module an import word names, or '' for a relative import."""
    module = word.split(' ')[1]
    return '' if module.startswith('.') else module.split('.')[0]


def get_new_test_vocabulary(test_sources):
    """What a new test file may use: the existing tests' words, with imports limited to NEW_TEST_IMPORTS."""
    words = set().union(*(get_vocabulary(source) for source in test_sources)) if test_sources else set()
    return {word for word in words
            if not word.startswith(('import ', 'from ')) or get_imported_module(word) in NEW_TEST_IMPORTS}


def get_new_words(old_vocabulary, new_source):
    """Words the new source uses that the old vocabulary doesn't have, or None if the source doesn't parse."""
    try:
        return sorted(get_vocabulary(new_source) - old_vocabulary)
    except SyntaxError:
        return None


def check_python(path, old_source, new_source, new_test_vocabulary):
    """A reason the change to one Python file needs review, or None."""
    # A test file may use whatever words a new test file could, besides its own
    old_vocabulary = set(new_test_vocabulary) if path.startswith('tests/') else set()
    if old_source is not None:
        try:
            old_vocabulary |= get_vocabulary(old_source)
        except SyntaxError:
            pass
    words = get_new_words(old_vocabulary, new_source)
    if words is None:
        return f'`{path}` does not parse as Python'
    if words:
        return f'`{path}` uses words its file did not use before: {", ".join(f"`{w}`" for w in words[:20])}'
    return None


def git(*arguments):
    result = subprocess.run(['git', *arguments], capture_output=True, text=True, check=True)  # noqa: S603, S607
    return result.stdout


def git_show(revision, path):
    try:
        return git('show', f'{revision}:{path}')
    except subprocess.CalledProcessError:
        return None


def run_gate(base):
    """Check the staged change against the base commit."""
    changes = parse_raw_diff(git('diff', '--cached', '--raw', '-z', '--no-renames', '--no-abbrev', base))
    problems = check_paths(changes)
    reasons = []
    if not changes:
        problems.append('the patch changes nothing')
    if not problems:
        test_paths = [path for path in git('ls-tree', '-r', '--name-only', base, 'tests/').splitlines()
                      if path.endswith('.py')]
        new_test_vocabulary = get_new_test_vocabulary([git_show(base, path) for path in test_paths])
        for _, _, _, path in changes:
            if path in REVIEW_FILES:
                reasons.append(f'`{path}` changed, and it instructs later agent sessions')
            if path.endswith('.py'):
                reason = check_python(path, git_show(base, path), git_show('', path), new_test_vocabulary)
                if reason:
                    reasons.append(reason)
    return {'changed': [path for _, _, _, path in changes], 'path_problems': problems, 'review_reasons': reasons}


# Judging the result

def read_junit(text):
    """Counts from pytest's JUnit XML, splitting the published-record tests from the rest."""
    summary = {'total': 0, 'failed': [], 'skipped': 0, 'golden_total': 0, 'golden_failed': []}
    for case in ElementTree.fromstring(text).iter('testcase'):  # noqa: S314 - see the import
        name = f'{case.get("classname")}::{case.get("name")}'
        golden = case.get('classname', '').split('.')[-1] == GOLDEN_TEST_MODULE
        failed = case.find('failure') is not None or case.find('error') is not None
        if case.find('skipped') is not None:
            summary['skipped'] += 1
        prefix = 'golden_' if golden else ''
        summary[f'{prefix}total'] += 1
        if failed:
            summary[f'{prefix}failed'].append(name)
    return summary


def read_collected_count(text):
    match = re.search(r'([0-9]+) tests? collected', text)
    return int(match[1]) if match else None


def get_verdict(gate, lint_status, test_status, tests, base_count, golden_count, changes, manifest, keys):
    """land, review or reject, with the reasons, from checks the workflow ran itself.

    reject: the patch is outside the allowlist, or lint, tests or the issue's documents fail.
    review: it works, but a published record changes, another document's records change, newly fail or are newly
    flagged, or the gate wants a person.
    land: none of the above.
    """
    rejections = list(gate['path_problems'])
    if not rejections:
        if lint_status != 0:
            rejections.append('`ruff check tools/ tests/` fails')
        if tests is None:
            rejections.append('the test run left no results')
        else:
            if tests['failed']:
                rejections.append(f'{len(tests["failed"])} tests fail: {", ".join(tests["failed"][:10])}')
            if tests['skipped']:
                rejections.append(f'{tests["skipped"]} tests are skipped')
            total = tests['total'] + tests['golden_total']
            if base_count is None or total < base_count:
                rejections.append(f'{total} tests ran, fewer than the {base_count} before the fix')
            if tests['golden_total'] != golden_count:
                rejections.append(f'{tests["golden_total"]} published-record tests ran, not {golden_count}')
            if test_status != 0 and not tests['failed'] and not tests['golden_failed']:
                rejections.append(f'pytest exited with {test_status} without a failing test')
        documents = (manifest or {}).get('documents', {})
        still_failing = [key for key in keys if documents.get(key, {}).get('outcome') != 'parsed']
        if still_failing:
            rejections.append(f'still not parsed: {", ".join(f"`{key}`" for key in still_failing[:20])}')
    reviews = list(gate['review_reasons'])
    if tests and tests['golden_failed']:
        names = ', '.join(name.split('[')[-1].rstrip(']') for name in tests['golden_failed'][:20])
        reviews.append(f'published records in `wage-determinations/` change: {names}')
    newly_failed = (changes or {}).get('newly_failed', [])
    if newly_failed:
        reviews.append(f'{len(newly_failed)} other documents newly fail to parse')
    # The verify job reran the whole data set before and after the patch, so these are the records the fix moves
    for kind, what in (('records_changed', 'have records that change'), ('newly_flagged', 'are newly flagged')):
        others = [key for key in (changes or {}).get(kind, []) if key not in keys]
        if others:
            reviews.append(f'{len(others)} other documents {what}: {", ".join(f"`{key}`" for key in others[:20])}')
    decision = 'reject' if rejections else 'review' if reviews else 'land'
    return {'decision': decision, 'rejections': rejections, 'reviews': reviews, 'changed': gate['changed'],
            'keys': keys, 'changes': {kind: (changes or {}).get(kind, []) for kind in
                                      ('newly_parsed', 'newly_failed', 'records_changed', 'newly_flagged')}}


def recheck(verdict, gate):
    """The verify job's verdict, held to a gate rerun where no patched code has run.

    The verify job runs the patched code, so its verdict is only as good as the gate that kept capabilities out of
    that code. The landing job reruns the gate and lets the stricter answer win.
    """
    rejections = verdict['rejections'] + [p for p in gate['path_problems'] if p not in verdict['rejections']]
    reviews = verdict['reviews'] + [r for r in gate['review_reasons'] if r not in verdict['reviews']]
    if verdict['decision'] not in ('land', 'review') and not rejections:
        rejections.append(f'the verify job gave no usable decision ({verdict["decision"]})')
    decision = 'reject' if rejections else 'review' if reviews else 'land'
    return {**verdict, 'decision': decision, 'rejections': rejections, 'reviews': reviews,
            'changed': gate['changed']}


# Writing it up

def quote_untrusted(text, limit=AGENT_TEXT_LIMIT):
    """Agent text as an inert block: a fence it can't close, so no links, mentions or markup render."""
    text = (text or '').strip()
    if len(text) > limit:
        text = text[:limit] + '\n[cut]'
    return '```text\n' + text.replace('```', "'''") + '\n```'


def describe_keys(keys):
    shown = ', '.join(f'`{key}`' for key in keys[:LIST_LIMIT])
    return shown + (f' and {len(keys) - LIST_LIMIT} more' if len(keys) > LIST_LIMIT else '')


def make_comment(kind, verdict=None, agent=None, link=None, run_url=None):
    """The issue comment for an outcome (landed, review, rejected, not-fixed, error), or a pull request body."""
    headings = {
        'pull-request': f'Automatic fix for {link}, from the fix-parse-failures workflow. Closes {link}. It passed '
                        'verification but needs review before it merges, for the reasons below.',
        'landed': f'The automatic fix passed every check and landed on the default branch in {link}.',
        'review': f'The automatic fix works but needs review before it merges: {link}.',
        'rejected': 'The automatic fix did not pass verification, so nothing was changed.',
        'not-fixed': 'The automatic fix attempt made no code change.',
        'error': 'The automatic fix workflow did not finish, so nothing was changed.',
    }
    lines = [headings[kind], '']
    if verdict:
        for title, reasons in (('Why it was not landed', verdict['rejections']),
                               ('Why it needs review', verdict['reviews'])):
            if reasons:
                lines += [f'{title}:', '', *[f'- {reason}' for reason in reasons], '']
        if verdict['changed']:
            lines += [f'Files changed: {", ".join(f"`{path}`" for path in verdict["changed"])}', '']
        changes = verdict.get('changes', {})
        for kind_name, title in (('newly_parsed', 'Documents that now parse'),
                                 ('records_changed', 'Documents whose records changed'),
                                 ('newly_failed', 'Documents that newly fail'),
                                 ('newly_flagged', 'Documents newly flagged by the structural checks')):
            if changes.get(kind_name):
                lines += [f'{title} ({len(changes[kind_name])}): {describe_keys(changes[kind_name])}', '']
    if agent:
        lines += [f'The agent reported `{agent.get("outcome", "nothing")}`. Its summary, unverified:', '',
                  quote_untrusted(agent.get('summary')), '']
        if agent.get('moved_documents'):
            lines += ['What it said moved across the data set, unverified:', '',
                      quote_untrusted(agent['moved_documents']), '']
    if kind in ('rejected', 'not-fixed', 'error'):
        lines += ['Labelled `needs-human`. To try again, dispatch the fix-parse-failures workflow with this issue '
                  'number and retry set.', '']
    if run_url:
        lines += [f'Workflow run: {run_url}', '']
    return '\n'.join(lines)


# Command line

def gh(*arguments):
    result = subprocess.run(['gh', *arguments], capture_output=True, text=True, check=True)  # noqa: S603, S607
    return result.stdout


def get_permission(login):
    if login == BOT_LOGIN:
        return None
    try:
        return gh('api', f'repos/{{owner}}/{{repo}}/collaborators/{login}/permission', '--jq', '.permission').strip()
    except subprocess.CalledProcessError:
        return 'none'


def read_json(path):
    try:
        with open(path, 'rb') as json_file:
            return json.load(json_file)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def read_text(path):
    try:
        with open(path) as text_file:
            return text_file.read()
    except FileNotFoundError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('select')
    guard = commands.add_parser('guard')
    guard.add_argument('issue', type=int)
    guard.add_argument('--sender')
    guard.add_argument('--retry', action='store_true')
    gate = commands.add_parser('gate')
    gate.add_argument('base')
    verdict = commands.add_parser('verdict')
    for name in ('--gate', '--junit', '--base-collect', '--changes', '--manifest', '--keys', '--golden-count'):
        verdict.add_argument(name, required=True)
    verdict.add_argument('--lint-status', type=int, required=True)
    verdict.add_argument('--test-status', type=int, required=True)
    recheck_parser = commands.add_parser('recheck')
    recheck_parser.add_argument('--verdict', required=True)
    recheck_parser.add_argument('--gate', required=True)
    comment = commands.add_parser('comment')
    comment.add_argument('kind', choices=['pull-request', 'landed', 'review', 'rejected', 'not-fixed', 'error'])
    comment.add_argument('--verdict')
    comment.add_argument('--agent')
    comment.add_argument('--link')
    comment.add_argument('--run-url')
    arguments = parser.parse_args()

    if arguments.command == 'select':
        issues = json.loads(gh('api', '--paginate', '--slurp',
                               f'repos/{{owner}}/{{repo}}/issues?labels={LABEL}&state=open&per_page=100'))
        number = select_issue([issue for page in issues for issue in page])
        print(number or '')
    elif arguments.command == 'guard':
        issue = json.loads(gh('api', f'repos/{{owner}}/{{repo}}/issues/{arguments.issue}'))
        sender_permission = get_permission(arguments.sender) if arguments.sender else None
        reasons, keys = check_eligibility(issue, get_permission(issue['user']['login']), arguments.sender,
                                          sender_permission, arguments.retry)
        print(f'eligible={"false" if reasons else "true"}')
        print(f'keys={",".join(keys)}')
        print(f'reasons={"; ".join(reasons)}')
    elif arguments.command == 'gate':
        print(json.dumps(run_gate(arguments.base), indent=2))
    elif arguments.command == 'verdict':
        junit = read_text(arguments.junit)
        try:
            tests = read_junit(junit) if junit else None
        except ElementTree.ParseError:
            tests = None
        base_collect = read_text(arguments.base_collect)
        result = get_verdict(read_json(arguments.gate), arguments.lint_status, arguments.test_status, tests,
                             read_collected_count(base_collect) if base_collect else None,
                             int(arguments.golden_count), read_json(arguments.changes), read_json(arguments.manifest),
                             [key for key in arguments.keys.split(',') if key])
        print(json.dumps(result, indent=2))
    elif arguments.command == 'recheck':
        verdict_json = read_json(arguments.verdict) or {'decision': 'missing', 'rejections': [], 'reviews': [],
                                                        'changed': [], 'keys': [], 'changes': {}}
        print(json.dumps(recheck(verdict_json, read_json(arguments.gate)), indent=2))
    else:
        print(make_comment(arguments.kind, read_json(arguments.verdict) if arguments.verdict else None,
                           read_json(arguments.agent) if arguments.agent else None, arguments.link,
                           arguments.run_url))
    return 0


if __name__ == '__main__':
    sys.exit(main())
