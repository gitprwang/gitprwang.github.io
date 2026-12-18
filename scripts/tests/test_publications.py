"""Keep the escaped corresponding-author star when checking rendered citations."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate_site import validate_publications


class PublicationTests(unittest.TestCase):
    def test_linked_title_and_both_corresponding_authors(self):
        source = json.dumps([{'citation': r'**Wang X\***, Zhou Z\*. [Title](https://openreview.net/forum?id=abc)[C]'}])
        html = ('<div id="publications-list"><ol><li><strong>Wang X*</strong>, Zhou Z*. '
                '<a href="https://openreview.net/forum?id=abc">Title</a>[C]</li></ol></div>')
        with patch.object(Path, 'read_text', return_value=source):
            self.assertEqual(validate_publications(html), 1)
            for changed in (html.replace('id=abc', 'id=xyz'), html.replace('Zhou Z*', 'Zhou Z')):
                with self.assertRaisesRegex(ValueError, 'Published citations'):
                    validate_publications(changed)

    def test_escaped_star_belongs_to_bold_author(self):
        source = json.dumps([{'citation': r'Zou Y, **Wang X\***. PACE.'}])
        html = '<div id="publications-list"><ol><li>Zou Y, <strong>Wang X*</strong>. PACE.</li></ol></div>'
        with patch.object(Path, 'read_text', return_value=source):
            self.assertEqual(validate_publications(html), 1)

    def test_author_highlight_cannot_be_lost(self):
        source = json.dumps([{'citation': r'Zou Y, **Wang X\***. PACE.'}])
        html = '<div id="publications-list"><ol><li>Zou Y, Wang X*. PACE.</li></ol></div>'
        with patch.object(Path, 'read_text', return_value=source):
            with self.assertRaisesRegex(ValueError, 'author emphasis'):
                validate_publications(html)


if __name__ == '__main__':
    unittest.main()
