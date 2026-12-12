"""Shared utilities for the pinned twelve-pair roster in manifest.json."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
FILE_URL = 'https://drive.usercontent.google.com/download?id={}&export=download&confirm=t'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + '\n')


def get(url):
    with urlopen(url, timeout=60) as stream:
        return stream.read()
