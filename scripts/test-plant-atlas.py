"""사진·권리·재개 동작의 오집계를 막는 국소 회귀 검사."""
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

spec = importlib.util.spec_from_file_location('atlas', Path(__file__).with_name('plant-atlas.py'))
atlas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(atlas)


class PhotoTests(unittest.TestCase):
    def image(self):
        out = io.BytesIO()
        Image.new('RGB', (400, 300), 'green').save(out, format='PNG')
        return out.getvalue()

    def test_html_is_not_image(self):
        with self.assertRaises(ValueError):
            atlas.validate_bytes(b'<html>captcha</html>', 'text/html')
        with self.assertRaises(Exception):
            atlas.validate_bytes(b'<html>captcha</html>', 'image/jpeg')

    def test_truncated_image_rejected(self):
        with self.assertRaises(Exception):
            atlas.validate_bytes(self.image()[:40], 'image/png')

    def test_decode_and_checksum(self):
        result = atlas.validate_bytes(self.image(), 'image/png')
        self.assertEqual((result['width'], result['height']), (400, 300))
        self.assertEqual(len(result['checksum']), 64)

    def test_rights_need_evidence(self):
        ref = {'reuse_allowed': True, 'license': 'CC BY-SA 4.0', 'photographer': '검수 저자'}
        self.assertFalse(atlas.eligible(ref))
        ref['rights_evidence_url'] = 'https://commons.wikimedia.org/wiki/File:example.png'
        self.assertTrue(atlas.eligible(ref))
        ref['license'] = 'unknown'
        self.assertFalse(atlas.eligible(ref))

    def test_same_url_deduplicates_without_losing_references(self):
        photos = {}
        photo = {'image_url': 'https://example.org/photo.png'}
        first = atlas.add_photo(photos, photo, 'record-1')
        second = atlas.add_photo(photos, photo, 'record-2')
        self.assertEqual(first, second)
        self.assertEqual(len(photos[first]['references']), 2)

    def test_resume_rechecks_missing_saved_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            atlas.write(path, {'photos': {'x': {'download_status': 'decoded', 'local_path': '.local/missing.png', 'checksum': 'bad'}}})
            with patch.object(atlas, 'STATE', path):
                photos = atlas.merge_state({'x': {'id': 'x', 'references': []}})
            self.assertEqual(photos['x']['download_status'], 'not_tested')

    def test_normalization_does_not_invent_species_or_cultivar(self):
        self.assertEqual(atlas.normalized('H. humilis green', 'Homalomena'), 'Homalomena humilis green')
        self.assertEqual(atlas.normalized('sp. unknown', 'Homalomena'), 'Homalomena sp. unknown')
        self.assertEqual(atlas.normalized("Neoregelia 'Fireball'", 'Neoregelia'), "Neoregelia 'Fireball'")
        self.assertEqual(atlas.normalized('Ace of Spades', 'Anthurium'), 'Anthurium Ace of Spades')

    def test_identity_review_is_not_inferred_from_license(self):
        records = [{'id': 'x', 'name_type': 'species', 'normalized_name': 'Test alba', 'photo_ids': ['p']}]
        photos = {'p': {'id': 'p', 'download_status': 'decoded', 'public_reuse_eligible': True,
                         'local_path': None, 'checksum': 'hash', 'references': [{'record_id': 'x', 'verification_status': 'pending'}]}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(atlas, 'DATA', Path(tmp)), patch.object(atlas, 'STATE', Path(tmp) / 'state.json'):
            summary = atlas.save_report(records, photos, [])
        self.assertEqual(summary['identity_review_pending'], 1)
        self.assertEqual(summary['stored_public_files'], 0)

    def check_save_target(self, licensed, reviewed):
        class Response(io.BytesIO):
            headers = {'Content-Type': 'image/png'}
            url = 'https://example.org/plant.png'
        ref = {'record_id': 'x', 'photographer': '저자', 'license': 'CC0',
               'reuse_allowed': licensed, 'rights_evidence_url': 'https://example.org/rights',
               'verification_status': 'reviewed_whole_plant_identity' if reviewed else 'pending'}
        photo = {'image_url': 'https://example.org/plant.png', 'references': [ref], 'public_reuse_eligible': licensed}
        with tempfile.TemporaryDirectory() as tmp, patch.object(atlas, 'ROOT', Path(tmp)), patch.object(atlas.urllib.request, 'urlopen', return_value=Response(self.image())):
            atlas.download(photo, 1)
            files = [f.relative_to(tmp).as_posix() for f in Path(tmp).rglob('*') if f.is_file()]
        return photo, files

    def test_unknown_rights_bytes_are_never_saved(self):
        photo, files = self.check_save_target(False, False)
        self.assertEqual(photo['download_status'], 'decoded')
        self.assertEqual(files, [])

    def test_licensed_unreviewed_photo_stays_local(self):
        photo, files = self.check_save_target(True, False)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].startswith('.local/'))

    def test_only_reviewed_licensed_photo_enters_dist(self):
        photo, files = self.check_save_target(True, True)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].startswith('dist/images/plant-atlas/'))


if __name__ == '__main__':
    unittest.main()
