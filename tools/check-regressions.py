import difflib
import os
import subprocess
import sys


published_path = 'wage-determinations'


def version_key(version):
    return tuple(int(part) for part in version.split('.'))


def get_baseline_path():
    if len(sys.argv) > 1:
        return sys.argv[1]
    versions = sorted(os.listdir(published_path), key=version_key)
    return os.path.join(published_path, versions[-1])


def get_generated_filename(record_filename):
    state = record_filename[:2]
    return os.path.join('data', 'wage-determinations', state, record_filename)


baseline_path = get_baseline_path()
record_filenames = sorted(f for f in os.listdir(baseline_path) if f.endswith('.json'))
decision_numbers = sorted({f.split('.')[0] for f in record_filenames})

print(f'Regenerating {len(decision_numbers)} decisions to compare against {len(record_filenames)} records in '
      f'{baseline_path}')

# Remove earlier output so a record that fails to parse shows up as missing rather than stale
for record_filename in record_filenames:
    generated_filename = get_generated_filename(record_filename)
    if os.path.exists(generated_filename):
        os.remove(generated_filename)

command = [sys.executable, 'tools/create-wage-determinations.py', ','.join(decision_numbers)]
result = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603 - fixed args, no shell
for line in result.stdout.splitlines():
    if line.startswith('Unable'):
        print(line)
if result.returncode != 0:
    print(result.stderr)

failures = 0
for record_filename in record_filenames:
    generated_filename = get_generated_filename(record_filename)
    if not os.path.exists(generated_filename):
        print(f'MISSING {record_filename}')
        failures += 1
        continue
    with open(os.path.join(baseline_path, record_filename)) as baseline_file:
        baseline = baseline_file.readlines()
    with open(generated_filename) as generated_file:
        generated = generated_file.readlines()
    if generated != baseline:
        print(f'CHANGED {record_filename}')
        diff = difflib.unified_diff(baseline, generated, f'{baseline_path}/{record_filename}', generated_filename)
        sys.stdout.writelines(list(diff)[:40])
        failures += 1

print(f'{len(record_filenames) - failures} of {len(record_filenames)} records match {baseline_path}')
sys.exit(1 if failures or result.returncode != 0 else 0)
