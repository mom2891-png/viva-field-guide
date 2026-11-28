"""공식 자료의 최소 필드만 보관하는 읽기 전용 수집기. 사진 후보는 공개 연결 전 검수한다."""
import argparse
import html
import json
import re
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
import importlib.util

spec = importlib.util.spec_from_file_location('atlas', Path(__file__).with_name('plant-atlas.py'))
atlas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(atlas)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': atlas.UA}), timeout=25) as response:
        data = response.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise ValueError('응답 크기 제한 초과')
        return data.decode('utf-8')


class Taxa(HTMLParser):
    def __init__(self, genus):
        super().__init__()
        self.genus, self.active, self.href, self.text, self.items = genus, False, None, [], {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id') == 'accepted-species':
            self.active = True
        if self.active and tag == 'a':
            self.href, self.text = attrs.get('href'), []

    def handle_data(self, data):
        if self.href:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.href:
            label = ' '.join(''.join(self.text).split())
            match = re.match(r'^(' + re.escape(self.genus) + r' [a-z][a-z-]+)(?:\s|$)', label)
            if match and '/taxon/' in self.href:
                self.items[match[1]] = (label, urllib.parse.urljoin('https://powo.science.kew.org', self.href))
            self.href = None


def powo():
    genus, url = 'Cryptanthus', 'https://powo.science.kew.org/taxon/4910-1'
    path = atlas.DATA / 'cryptanthus.json'
    if path.exists():
        raise ValueError('기존 파일은 덮어쓰지 않음. 갱신 차이를 먼저 검수할 것')
    page = get(url)
    parser = Taxa(genus)
    parser.feed(page)
    count = re.search(r'Includes\s*(?:<[^>]+>\s*)*(\d+)\s*(?:<[^>]+>\s*)*Accepted Species', page)
    if not count or len(parser.items) != int(count[1]):
        raise ValueError(f'POWO 목록 수 대조 실패: {len(parser.items)}. HTML 구조 변경 검수 필요')
    records = [{'name': name, 'name_with_author': label, 'name_type': 'species',
                'accepted_name': name, 'name_ko': None, 'verification': 'accepted_name_checked; morphology_and_vivarium_suitability_pending',
                'taxonomy_source_url': source, 'checked_at': atlas.now(),
                'source_scope': 'POWO 속 페이지의 인정종 목록 확인; 종별 관리·형태 미조사',
                'description': None, 'care': None, 'mature_size': None, 'photos': []}
               for name, (label, source) in parser.items.items()]
    atlas.write(path, {'schema_version': 1, 'genus': genus, 'name_ko': '크립탄투스',
                      'family': 'Bromeliaceae', 'status': 'taxonomy_inventory_not_public_catalog',
                      'records': records, 'sources': [url],
                      'source_attribution': 'IPNI and WCVP, Royal Botanic Gardens, Kew',
                      'taxonomy_data_license': 'CC BY 3.0',
                      'taxonomy_license_url': 'https://creativecommons.org/licenses/by/3.0/',
                      'warning': '종 목록 조사 단계. 비바리움 적합성·국내 유통·품종 등록·사진 동정을 확인하지 않았음.'})
    print(f'인정종 목록 {len(records)}개 저장')


def strip(value):
    return html.unescape(re.sub('<[^>]+>', '', value or '')).strip()


def commons(limit):
    path = atlas.DATA / 'commons-candidates.json'
    state = atlas.read(path) if path.exists() else {'schema_version': 1, 'queries': {}, 'photos': {}}
    records, _, _ = atlas.inventory()
    attempted = 0
    for record in sorted(records, key=lambda r: bool(r['photo_ids'])):
        name = record['normalized_name']
        if name in state['queries']:
            continue
        if attempted >= limit:
            break
        # 품종명도 정확한 전체 이름으로 검색. 상위 종 사진을 품종에 배정하지 않는다.
        params = {'action': 'query', 'format': 'json', 'generator': 'search',
                  'gsrsearch': '"' + name.replace('"', '') + '" filetype:bitmap',
                  'gsrnamespace': '6', 'gsrlimit': '2', 'prop': 'imageinfo',
                  'iiprop': 'url|extmetadata|size|mime',
                  'iiextmetadatafilter': 'Artist|LicenseShortName|LicenseUrl|ImageDescription|AttributionRequired',
                  'maxlag': '5'}
        query_url = 'https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode(params)
        try:
            doc = json.loads(get(query_url))
            if 'error' in doc:
                raise ValueError(doc['error'].get('code', 'API 오류'))
            ids = []
            for page in doc.get('query', {}).get('pages', {}).values():
                if not page.get('imageinfo'):
                    continue
                info = page['imageinfo'][0]
                meta = info.get('extmetadata', {})
                value = lambda k: strip(meta.get(k, {}).get('value'))
                pid = str(page['pageid'])
                entry = state['photos'].setdefault(pid, {'image_url': info['url'],
                         'source_url': info['descriptionurl'], 'photographer': value('Artist'),
                         'license': value('LicenseShortName'), 'license_url': value('LicenseUrl'),
                         'rights_evidence_url': info['descriptionurl'],
                         'reuse_allowed': value('LicenseShortName').upper() in atlas.ALLOWED,
                         'verification_status': '검색 후보; 종·품종 일치·전신·무문자 시각 검수 대기',
                         'description': value('ImageDescription'), 'matched_record_ids': []})
                if record['id'] not in entry['matched_record_ids']:
                    entry['matched_record_ids'].append(record['id'])
                ids.append(pid)
            state['queries'][name] = {'checked_at': atlas.now(), 'status': 'candidates' if ids else 'no_results', 'photo_ids': ids}
        except Exception as error:
            state['queries'][name] = {'checked_at': atlas.now(), 'status': 'failed', 'error': str(error)}
            # 접근 제한은 반복하지 않고 다음 실행에도 자동 재요청하지 않는다.
            if getattr(error, 'code', None) in (403, 429):
                atlas.write(path, state)
                print('접근 제한으로 Commons 요청 중단. 다른 자료 작업은 계속할 수 있음.')
                break
        atlas.write(path, state)
        attempted += 1
        print(f'사진 후보 검색 {attempted}: {name}', flush=True)
        time.sleep(1.5)


def gbif(limit):
    path = atlas.DATA / 'gbif-candidates.json'
    state = atlas.read(path) if path.exists() else {'schema_version': 1, 'queries': {}, 'photos': {}}
    records, _, _ = atlas.inventory()
    attempted = 0
    for record in sorted(records, key=lambda r: bool(r['photo_ids'])):
        name = record['normalized_name']
        if name in state['queries']:
            continue
        if not re.fullmatch(r'[A-Z][a-z]+ [a-z][a-z-]+', name):
            state['queries'][name] = {'status': 'needs_cultivar_or_trade_source', 'checked_at': atlas.now()}
            continue
        if attempted >= limit:
            break
        url = 'https://api.gbif.org/v1/occurrence/search?' + urllib.parse.urlencode({
               'scientificName': name, 'mediaType': 'StillImage', 'limit': '5'})
        try:
            doc = json.loads(get(url))
            ids = []
            for occurrence in doc.get('results', []):
                # 이름 근사 일치·상위 분류 일치와 사진 동정은 분리한다.
                if occurrence.get('species') != name or occurrence.get('kingdom') != 'Plantae':
                    continue
                for media in occurrence.get('media', []):
                    image_url = media.get('identifier', '')
                    if not image_url.startswith('https://') or media.get('type') != 'StillImage':
                        continue
                    license_url = media.get('license', '')
                    match = re.search(r'creativecommons.org/(?:licenses/(by(?:-sa)?)/(\d\.\d)|publicdomain/(zero|mark)/1.0)', license_url)
                    license_name = ('CC ' + match[1].upper().replace('-', '-') + ' ' + match[2]) if match and match[1] else ('CC0' if match and match[3] == 'zero' else 'Public domain' if match else 'unknown')
                    pid = atlas.hashlib.sha256(image_url.encode()).hexdigest()[:20]
                    item = state['photos'].setdefault(pid, {'image_url': image_url,
                        'source_url': occurrence.get('references') or f'https://www.gbif.org/occurrence/{occurrence["key"]}',
                        'photographer': media.get('creator') or media.get('rightsHolder'),
                        'license': license_name, 'license_url': license_url,
                        'rights_evidence_url': f'https://api.gbif.org/v1/occurrence/{occurrence["key"]}',
                        'reuse_allowed': license_name.upper() in atlas.ALLOWED,
                        'verification_status': '출현 기록 종명 일치; 사진 내용·동정 시각 검수 대기',
                        'basis_of_record': occurrence.get('basisOfRecord'),
                        'matched_record_ids': []})
                    if record['id'] not in item['matched_record_ids']:
                        item['matched_record_ids'].append(record['id'])
                    ids.append(pid)
            state['queries'][name] = {'checked_at': atlas.now(), 'status': 'candidates' if ids else 'no_results', 'photo_ids': list(dict.fromkeys(ids)), 'source_url': url}
        except Exception as error:
            state['queries'][name] = {'checked_at': atlas.now(), 'status': 'failed', 'error': str(error)}
            if getattr(error, 'code', None) in (403, 429):
                atlas.write(path, state)
                print('GBIF 접근 제한. 반복 요청 없이 장부 저장.')
                break
        attempted += 1
        atlas.write(path, state)
        print(f'GBIF 후보 검색 {attempted}: {name}', flush=True)
        time.sleep(1.5)
    atlas.write(path, state)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='식물 도감 외부 자료 읽기')
    parser.add_argument('source', choices=['powo', 'commons', 'gbif'])
    parser.add_argument('--limit', type=int, default=25)
    args = parser.parse_args()
    {'powo': powo, 'commons': lambda: commons(args.limit), 'gbif': lambda: gbif(args.limit)}[args.source]()
