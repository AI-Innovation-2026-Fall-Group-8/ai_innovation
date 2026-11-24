"""Save HTTP snapshots for reproducible, network-free extraction reruns."""
import json
from pathlib import Path
from club_sources import digest, now, write_json


class SnapshotClient:
    def __init__(self, client, directory, replay=False):
        self.client, self.directory, self.replay = client, Path(directory), replay
        self.directory.mkdir(parents=True, exist_ok=True)
        self.requests, self.hits = 0, 0

    def fetch(self, url):
        path = self.directory / (digest(url) + '.json')
        if self.replay:
            if path.exists():
                self.hits += 1
                page = json.loads(path.read_text(encoding='utf-8'))
                if page.get('requested_url') != url:
                    raise ValueError('cache_url_mismatch')
                return {**page, 'from_cache': True}
            return {'url': url, 'requested_url': url, 'status': 'cache_miss', 'text': '',
                    'content_type': '', 'fetched_at': now(), 'from_cache': True}
        self.requests += 1
        page = self.client.fetch(url)
        write_json(path, page)
        return {**page, 'from_cache': False}
