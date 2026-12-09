"""Check deployment output for local file leaks, broken resources and wrong URLs."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

TARGETS = {
    'github': ('https://gitprwang.github.io', ''),
    'ustc': ('http://home.ustc.edu.cn', '/~wx309'),
}
FORBIDDEN = {'server.md', 'server.example.md', 'terminal_proxy.txt', 'Gemfile',
             'Gemfile.lock', 'README.md', 'AGENTS.md', 'run_server.sh', 'scripts',
             '.git', '.github', '.vscode', '.codex-tmp', '.deploy-backups'}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.canonical = None
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        for key in ('src', 'href'):
            if attrs.get(key):
                self.links.append(attrs[key])
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonical = attrs.get('href')


def validate(directory, target):
    directory = Path(directory).resolve()
    origin, baseurl = TARGETS[target]
    if not (directory / 'index.html').is_file():
        raise ValueError('Missing index.html in {}'.format(directory))
    for file in directory.rglob('*'):
        parts = file.relative_to(directory).parts
        if file.is_symlink() or any(part in FORBIDDEN or part.startswith('.') for part in parts):
            raise ValueError('Private or unsupported output: {}'.format(file))
    data = json.loads((directory / 'assets/data/gs_data.json').read_text(encoding='utf-8'))
    if not isinstance(data.get('publications'), dict) or not data['publications']:
        raise ValueError('Scholar snapshot has no publications')
    page = Links()
    page.feed((directory / 'index.html').read_text(encoding='utf-8'))
    expected = origin + baseurl + '/'
    if page.canonical != expected:
        raise ValueError('Wrong canonical: {!r}; expected {}'.format(page.canonical, expected))
    for link in page.links:
        url = urlsplit(link)
        if url.scheme or url.netloc:
            continue
        path = unquote(url.path)
        if path.startswith('/'):
            if baseurl and not (path == baseurl or path.startswith(baseurl + '/')):
                raise ValueError('Link escapes site baseurl: {}'.format(link))
            path = path[len(baseurl):].lstrip('/')
        resolved = (directory / (path or 'index.html')).resolve()
        if directory != resolved and directory not in resolved.parents:
            raise ValueError('Link escapes output directory: {}'.format(link))
        if not resolved.exists():
            raise ValueError('Missing local resource: {}'.format(link))
        if url.fragment and path in ('', 'index.html') and unquote(url.fragment) not in page.ids:
            raise ValueError('Missing anchor: {}'.format(link))
    manifest = json.loads((directory / 'images/site.webmanifest').read_text(encoding='utf-8'))
    for icon in manifest.get('icons', []):
        if not (directory / 'images' / icon['src']).is_file():
            raise ValueError('Missing manifest icon: {}'.format(icon['src']))
    sitemap = (directory / 'sitemap.xml').read_text(encoding='utf-8')
    if expected not in sitemap:
        raise ValueError('Sitemap does not contain the target URL')
    print('Validated {}: links, canonical, sitemap, icons, Scholar data, private-file exclusions'.format(target))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, required=True)
    parser.add_argument('--target', choices=TARGETS, required=True)
    args = parser.parse_args()
    try:
        validate(args.site, args.target)
    except (ValueError, OSError) as exc:
        print('Validation failed: {}'.format(exc), file=sys.stderr)
        sys.exit(1)
