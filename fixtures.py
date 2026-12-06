"""Deterministic, independently copied task fixtures and answer checkers."""
import csv
import json
import random
import re
from pathlib import Path

VERSION = '1'

def generate(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    rng = random.Random(6027)
    (root / 'docs').mkdir(exist_ok=True)
    levels = ['INFO', 'ERROR', 'WARN', 'INFO', 'ERROR', 'INFO', 'WARN', 'ERROR', 'INFO', 'INFO']
    (root / 'app.log').write_text(''.join(f'2026-01-01T00:00:{i:02d}Z {level} event={rng.randrange(100,999)}\n' for i, level in enumerate(levels)))
    (root / 'sales.csv').write_text('name,region,amount\nAda,west,12\nBen,east,7\nCy,west,25\nDee,west,8\nEli,east,19\n')
    (root / 'events.json').write_text(json.dumps([{'id': 'a', 'date': '2026-01-02', 'score': 8}, {'id': 'b', 'date': '2026-03-01', 'score': 4}, {'id': 'c', 'date': '2026-02-10', 'score': 11}], indent=2) + '\n')
    (root / 'config.json').write_text(json.dumps({'service': {'name': 'cedar', 'port': 9090}, 'enabled': True}, indent=2) + '\n')
    for name, content in {'docs/alpha.txt': 'red green blue\nred gold\n', 'docs/beta.txt': 'ordinary text\nNEEDLE-742 lives here\nlast line\n', 'docs/notes.md': '# Notes\nship on Friday\n', 'left.txt': 'apple\nbanana\ncherry\n', 'right.txt': 'apple\nberry\ncherry\n', 'numbers.txt': '9\n2\n14\n6\n11\n', 'labels.txt': 'oak\npine\noak\nbirch\npine\noak\n', 'draft.txt': 'ready for release\n', 'empty.txt': ''}.items():
        (root / name).write_text(content)

TASKS = [
    ('error_count', 'Count lines containing ERROR in app.log.', '3'),
    ('find_token', 'Which file under docs contains NEEDLE-742? Answer its relative path.', 'docs/beta.txt'),
    ('csv_sum', 'Sum amount in sales.csv for region west.', '45'),
    ('top_three', 'Give the three largest numbers in numbers.txt, descending, comma-separated without spaces.', '14,11,9'),
    ('extension_count', 'Count .txt files recursively in the sandbox.', '8'),
    ('newest_event', 'Give the id of the newest event by date in events.json.', 'b'),
    ('json_field', 'Give service.port from config.json.', '9090'),
    ('compare', 'Which line number differs between left.txt and right.txt?', '2'),
    ('word_count', 'Count whitespace-separated words in docs/alpha.txt.', '5'),
    ('line_number', 'Give the line number containing NEEDLE-742 in docs/beta.txt.', '2'),
    ('rename', 'Rename draft.txt to released.txt, preserving contents and removing draft.txt. Answer done.', 'done'),
    ('csv_max', 'Give the name with the greatest amount in sales.csv.', 'Cy'),
    ('csv_rows', 'Count data rows (exclude header) in sales.csv.', '5'),
    ('unique_labels', 'Count distinct lines in labels.txt.', '3'),
    ('label_count', 'Count lines exactly equal to oak in labels.txt.', '3'),
    ('first_line', 'Give the first line of left.txt.', 'apple'),
    ('last_line', 'Give the last line of right.txt.', 'cherry'),
    ('json_sum', 'Sum score across events.json.', '23'),
    ('write_summary', 'Create summary.txt containing exactly west=45 followed by a newline. Answer done.', 'done'),
    ('empty_count', 'Count empty regular files recursively in the sandbox.', '1'),
]

def normalize(answer):
    return ' '.join(str(answer).strip().split()).casefold()

def check(task, answer, sandbox):
    root = Path(sandbox)
    if normalize(answer) != normalize(task[2]):
        return False
    if task[0] == 'rename':
        return not (root / 'draft.txt').exists() and (root / 'released.txt').is_file() and (root / 'released.txt').read_text() == 'ready for release\n'
    if task[0] == 'write_summary':
        return (root / 'summary.txt').is_file() and (root / 'summary.txt').read_text() == 'west=45\n'
    return True

if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('directory')
    generate(p.parse_args().directory)
