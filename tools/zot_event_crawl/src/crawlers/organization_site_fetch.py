"""Concurrent public fetches, serialized per host and cached per crawl."""
from collections import defaultdict
import json
from os import getpid
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlsplit

from club_sources import PublicClient, USER_AGENT, digest, host_matches, now, platform
from crawl_cache import SnapshotClient


ZOTSPOT = 'zotspot.uci.edu'


def hostname(url):
    return urlsplit(url).hostname or ''


def social_platform(url):
    return platform(url) or any(host_matches(hostname(url), host)
                                for host in ('x.com', 'twitter.com', 'threads.net', 'reddit.com'))


class CrawlClient(PublicClient):
    def __init__(self, cache, delay=1.0, timeout=10, max_bytes=5_000_000, replay=False):
        super().__init__(delay=delay, timeout=timeout, max_bytes=max_bytes)
        self.replay = replay
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.request_locks = defaultdict(Lock)
        self.robots_locks = defaultdict(Lock)
        self.cache_locks = defaultdict(Lock)
        self.rate_limited = set()

    def allowed(self, url):
        parts = urlsplit(url)
        with self.robots_locks[(parts.scheme, parts.netloc)]:
            return super().allowed(url)

    def _request(self, url):
        with self.request_locks[hostname(url)]:
            if hostname(url) in self.rate_limited:
                raise HTTPError(url, 429, 'Paused after rate limiting', {}, None)
            try:
                return super()._request(url)
            except OSError as error:
                if getattr(error, 'code', None) == 429:
                    self.rate_limited.add(hostname(url))
                raise

    def fetch(self, url):
        key = digest(url)
        path = self.cache / (key + '.json')
        with self.cache_locks[key]:
            if path.exists():
                return json.loads(path.read_text(encoding='utf-8'))
            if self.replay:
                return {'requested_url': url, 'url': url, 'status': 'cache_miss', 'fetched_at': now(),
                        'text': '', 'content_type': ''}
            if social_platform(url):
                result = {'requested_url': url, 'url': url, 'status': 'social_profile', 'fetched_at': now(),
                          'text': '', 'content_type': ''}
            else:
                result = SnapshotClient.text_only(super().fetch(url))
            temporary = path.with_suffix(f'.{getpid()}.tmp')
            temporary.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            temporary.replace(path)
            return result


def ordered_work(items):
    """Interleave hosts so many pages on one campus domain do not occupy all workers."""
    groups = defaultdict(list)
    for item in items:
        groups[hostname(item['website'])].append(item)
    for index in range(max(map(len, groups.values()), default=0)):
        for group in groups.values():
            if index < len(group):
                yield group[index]
