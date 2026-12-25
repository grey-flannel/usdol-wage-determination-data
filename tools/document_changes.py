"""What a modification changed: the jobs it added, removed or repriced against the modification before it.

The website shows this. It is worked out from the published records and the source documents when the site is built,
and is not part of the data set. The records of two modifications can come from different versions of the parser, so
a rate block whose text is the same in both documents has no changes, however its records read.
"""

import collections
import re

from january_rows import get_job_words, is_same_job


DATE = re.compile(r'\d\d/\d\d/\d{4}')
GROUP = re.compile(r'\bGROUP\s+([0-9A-Z]+)')


def get_block_text(row, lines):
    """The text of a row's rate block without its date and spacing, or None when the row doesn't say where it is."""
    if 'source_lines' not in row:
        return None
    first, last = row['source_lines']
    heading, *rest = lines[first - 1:last]
    return ' '.join(' '.join([DATE.sub('', heading, count=1), *rest]).split())


def get_jobs(document, lines, get_job, get_amount):
    """Each priced job of a document, as (rate identifier, job) -> its amounts, and the text of the blocks."""
    jobs = collections.defaultdict(dict)
    blocks = collections.defaultdict(set)
    for row in document['rows']:
        if row.get('wage'):
            identifier = row['rate_identifier']
            jobs[identifier, get_job(row)][get_amount(row['wage'])] = True
            blocks[identifier].add(get_block_text(row, lines))
    return {key: list(amounts) for key, amounts in jobs.items()}, blocks


def get_distance(old, new):
    """How many words apart two jobs of one rate block are, or None when they are different jobs."""
    groups = [GROUP.findall(job.upper())[:1] for job in (old, new)]
    if all(groups) and groups[0] != groups[1] or not is_same_job(old, new):
        return None
    return len(get_job_words(old) ^ get_job_words(new))


def get_closest(job, others):
    """The one job closest to this one, if there is one and no other is as close."""
    distances = sorted((distance, other) for other in others if (distance := get_distance(job, other)) is not None)
    return distances[0][1] if distances and (len(distances) == 1 or distances[0][0] < distances[1][0]) else None


def pair_jobs(before, after):
    """Pair the jobs of two modifications by identifier and text, then by text alone where a block was renumbered,
    then with the closest in the block where a job was reworded. What is left was removed or added."""
    pairs = [(key, key) for key in before if key in after]

    def get_left():
        olds, news = {old for old, _ in pairs}, {new for _, new in pairs}
        return [key for key in before if key not in olds], [key for key in after if key not in news]

    olds, news = get_left()
    counts = [collections.Counter(job for _, job in side) for side in (olds, news)]
    by_job = {key[1]: key for key in news}
    pairs += [(old, by_job[old[1]]) for old in olds if counts[0][old[1]] == counts[1][old[1]] == 1]
    jobs = [collections.defaultdict(list), collections.defaultdict(list)]
    for side, by_block in zip(get_left(), jobs, strict=True):
        for identifier, job in side:
            by_block[identifier].append(job)
    for identifier, olds in jobs[0].items():
        news = jobs[1].get(identifier, [])
        for old in olds:
            new = get_closest(old, news)
            if new is not None and get_closest(new, olds) == old:
                pairs.append(((identifier, old), (identifier, new)))
    return pairs, *get_left()


def get_changes(previous, document, previous_lines, lines, get_job, get_amount):
    """The jobs repriced, added and removed since the previous document. get_job and get_amount give a row's job and
    a wage's amount as the pages show them."""
    before, before_blocks = get_jobs(previous, previous_lines, get_job, get_amount)
    after, after_blocks = get_jobs(document, lines, get_job, get_amount)
    same = {identifier for identifier, texts in after_blocks.items()
            if None not in texts and texts == before_blocks.get(identifier)}
    before = {key: amounts for key, amounts in before.items() if key[0] not in same}
    after = {key: amounts for key, amounts in after.items() if key[0] not in same}
    pairs, removed, added = pair_jobs(before, after)
    order = {key: position for position, key in enumerate(after)}
    repriced = [{'job': new[1], 'rate_identifier': new[0], 'before': before[old], 'after': after[new]}
                for old, new in sorted(pairs, key=lambda pair: order[pair[1]]) if set(before[old]) != set(after[new])]
    return {'previous': previous['key'], 'repriced': repriced,
            'added': [{'job': key[1], 'rate_identifier': key[0], 'after': after[key]} for key in added],
            'removed': [{'job': key[1], 'rate_identifier': key[0], 'before': before[key]} for key in removed]}
