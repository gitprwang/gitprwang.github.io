"""Refresh the public Scholar snapshot from the dedicated Git branch."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
subprocess.run(['git', 'fetch', 'origin', 'google-scholar-stats'], cwd=ROOT, check=True)
raw = subprocess.check_output(['git', 'show', 'FETCH_HEAD:gs_data.json'], cwd=ROOT)
data = json.loads(raw)
if not isinstance(data.get('publications'), dict) or not data['publications']:
    raise ValueError('Remote snapshot is empty or invalid; existing file retained')
destination = ROOT / 'assets/data/gs_data.json'
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_bytes(raw)
print('Saved {} papers; snapshot updated: {}'.format(len(data['publications']), data.get('updated', 'unknown')))
