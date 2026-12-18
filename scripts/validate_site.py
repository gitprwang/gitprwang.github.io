"""Check deployment output for local file leaks, broken resources and wrong URLs."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

TARGETS = {
    'github': ('https://gitprwang.github.io', ''),
    'ustc': ('http://home.ustc.edu.cn', '/~wx309'),
}
FORBIDDEN = {'server.md', 'server.example.md', 'terminal_proxy.txt', 'Gemfile',
             'Gemfile.lock', 'README.md', 'AGENTS.md', 'run_server.sh', 'scripts',
             '.git', '.github', '.vscode', '.codex-tmp', '.deploy-backups', '记录.md'}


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


class Publications(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.item = None
        self.strong = None
        self.link_href = None
        self.citations = []
        self.emphasis = []

    def handle_starttag(self, tag, attrs):
        if tag == 'div' and dict(attrs).get('id') == 'publications-list':
            self.inside = True
        if self.inside and tag == 'li':
            self.item = []
        if self.item is not None and tag == 'strong':
            self.strong = []
        if self.item is not None and tag == 'a':
            # Compare the linked title and its destination with the Markdown citation.
            self.item.append('[')
            self.link_href = dict(attrs).get('href', '')

    def handle_data(self, data):
        if self.item is not None:
            self.item.append(data)
        if self.strong is not None:
            self.strong.append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.link_href is not None:
            self.item.append(f']({self.link_href})')
            self.link_href = None
        if tag == 'strong' and self.strong is not None:
            self.emphasis.append(''.join(self.strong))
            self.strong = None
        if tag == 'li' and self.item is not None:
            self.citations.append(' '.join(''.join(self.item).split()))
            self.item = None
        if tag == 'div':
            self.inside = False


def validate_publications(html):
    source = Path(__file__).resolve().parents[1] / '_data/publications.json'
    citations = [entry['citation'] for entry in json.loads(source.read_text(encoding='utf-8'))]
    expected = [' '.join(text.replace('**', '').replace('\\*', '*').split()) for text in citations]
    bold = [text.replace('\\*', '*') for citation in citations for text in re.findall(r'\*\*(.+?)(?<!\\)\*\*', citation)]
    actual = Publications()
    actual.feed(html)
    if not expected or actual.citations != expected:
        raise ValueError('Published citations differ from the curated list in content, count or order')
    if actual.emphasis != bold:
        raise ValueError('Publication author emphasis or corresponding-author marks changed')
    if 'renderScholarData' in html or 'Loading publications from Google Scholar' in html:
        raise ValueError('Scholar rendering must not overwrite the curated publications')
    return len(citations)


def validate(directory, target):
    directory = Path(directory).resolve()
    origin, baseurl = TARGETS[target]
    if not (directory / 'index.html').is_file():
        raise ValueError('Missing index.html in {}'.format(directory))
    for file in directory.rglob('*'):
        parts = file.relative_to(directory).parts
        if file.is_symlink() or any(part in FORBIDDEN or part.startswith('.') for part in parts):
            raise ValueError('Private or unsupported output: {}'.format(file))
    html = (directory / 'index.html').read_text(encoding='utf-8')
    publication_count = validate_publications(html)
    page = Links()
    page.feed(html)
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
        url = urlsplit(icon['src'])
        icon_file = (directory / 'images' / unquote(url.path)).resolve()
        if url.scheme or url.netloc or directory not in icon_file.parents or not icon_file.is_file():
            raise ValueError('Missing manifest icon: {}'.format(icon['src']))
    sitemap = (directory / 'sitemap.xml').read_text(encoding='utf-8')
    if expected not in sitemap:
        raise ValueError('Sitemap does not contain the target URL')
    print('Validated {}: {} curated publications, links, canonical, sitemap, icons, private-file exclusions'.format(target, publication_count))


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
