"""식물 조사 초안의 비파괴 정규화와 재개 가능한 사진 감사. Python 3.11+, Pillow."""
import argparse
import hashlib
import io
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'research/plant-atlas'
STATE = DATA / 'photo-audit.json'
MAX_BYTES = 20 * 1024 * 1024
UA = 'VivaPlantAtlas/1.0 (botanical reference audit; no authentication)'
ALLOWED = {'CC0', 'PUBLIC DOMAIN', 'CC BY 4.0', 'CC BY-SA 4.0',
           'CC BY 3.0', 'CC BY-SA 3.0', 'CC BY 2.0', 'CC BY-SA 2.0'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def key(text):
    return ' '.join(unicodedata.normalize('NFKC', text).replace('’', "'").split()).casefold()


def normalized(label, genus):
    label = ' '.join(unicodedata.normalize('NFKC', label).split())
    if genus and label.startswith(genus[0] + '. '):
        return genus + label[2:]
    if genus and label and label[0].islower() and not label.startswith(genus + ' '):
        return genus + ' ' + label
    if genus and label and label != genus and not label.startswith((genus + ' ', '×')) and not re.fullmatch(r'[A-Z][a-z]+ [a-z][a-z-]+', label):
        return genus + ' ' + label
    return label


def inventory():
    records, photos, contexts = [], {}, []
    previous_path = DATA / 'normalized-index.json'
    previous = read(previous_path).get('records', []) if previous_path.exists() else []
    prior_ids = {(r['source_file'], key(r['original_name'])): r['id'] for r in previous}
    for path in sorted(DATA.glob('*.json')):
        doc = read(path)
        if not isinstance(doc, dict) or 'schema_version' not in doc:
            continue
        genus = doc.get('genus')
        field = 'records' if 'records' in doc else 'groups'
        for i, record in enumerate(doc.get(field, [])):
            if not isinstance(record, dict) or not isinstance(record.get('name'), str):
                raise ValueError(f'{path.name}/{field}/{i}: 이름 구조 오류')
            name = normalized(record['name'], record.get('genus', genus))
            rid = 'atlas-' + hashlib.sha256((path.name + ':' + key(name)).encode()).hexdigest()[:16]
            rid = prior_ids.get((path.name, key(record['name'])), rid)
            photo_ids = []
            for photo in record.get('photos', []):
                photo_ids.append(add_photo(photos, photo, rid))
            records.append({'id': rid, 'source_file': path.name, 'pointer': f'/{field}/{i}',
                            'original_name': record['name'], 'normalized_name': name,
                            'name_ko': record.get('name_ko'), 'name_type': record.get('name_type', 'unclassified'),
                            'verification_status': record.get('verification', 'pending'),
                            'accepted_name': record.get('accepted_name'),
                            'aliases': list(dict.fromkeys([a for a in record.get('aliases', []) if isinstance(a, str)] +
                                  [s['name'] for s in record.get('synonyms', []) if isinstance(s, dict) and isinstance(s.get('name'), str)])),
                            'photo_ids': photo_ids})
        # 속 개요·관련 종·혼합 상품 사진은 종별 사진으로 합산하지 않는다.
        for field in ('photo_references', 'related_taxa', 'genera'):
            for i, item in enumerate(doc.get(field, [])):
                if not isinstance(item, dict):
                    continue
                candidates = [item] if 'image_url' in item else item.get('photos', [])
                for photo in candidates:
                    pid = add_photo(photos, photo, None)
                    contexts.append({'source_file': path.name, 'pointer': f'/{field}/{i}', 'photo_id': pid})
    for filename in ('commons-candidates.json', 'gbif-candidates.json'):
        candidate_path = DATA / filename
        if candidate_path.exists():
            for source_id, candidate in read(candidate_path).get('photos', {}).items():
                was_known = 'photo-' + hashlib.sha256(candidate['image_url'].encode()).hexdigest()[:20] in photos
                pid = add_photo(photos, candidate, None)
                if not was_known:
                    photos[pid]['candidate_only'] = True
                contexts.append({'source_file': candidate_path.name, 'pointer': '/photos/' + source_id,
                                 'photo_id': pid, 'matched_record_ids': candidate.get('matched_record_ids', [])})
    return records, photos, contexts


def add_photo(photos, photo, rid):
    url = photo.get('image_url')
    if not isinstance(url, str) or urllib.parse.urlsplit(url).scheme not in ('https', 'http'):
        raise ValueError('실제 HTTP 이미지 URL이 아닌 사진 참조')
    pid = 'photo-' + hashlib.sha256(url.encode()).hexdigest()[:20]
    if pid not in photos:
        photos[pid] = {'id': pid, 'image_url': url, 'references': []}
    photos[pid]['references'].append({'record_id': rid, 'source_url': photo.get('source_url'),
                                      'photographer': photo.get('photographer') or photo.get('author'),
                                      'license': photo.get('license', 'unknown'),
                                      'license_url': photo.get('license_url'),
                                      'reuse_allowed': photo.get('reuse_allowed') is True,
                                      'rights_evidence_url': photo.get('rights_evidence_url'),
                                      'verification_status': photo.get('verification_status', photo.get('identity', 'pending'))})
    return pid


def merge_state(photos):
    old = read(STATE).get('photos', {}) if STATE.exists() else {}
    for pid, photo in photos.items():
        # 소스의 권리·이름 변화는 매번 다시 읽고 네트워크 검사 결과만 재사용한다.
        prior = old.get(pid, {})
        photo.update({k: v for k, v in prior.items() if k not in ('references', 'image_url', 'id', 'candidate_only')})
        photo.setdefault('download_status', 'not_tested')
        photo.setdefault('local_path', None)
        photo.setdefault('checksum', None)
        photo['public_reuse_eligible'] = any(eligible(r) for r in photo['references'])
        if photo['download_status'] == 'rights_review_pending' and photo['public_reuse_eligible']:
            photo['download_status'] = 'not_tested'
        if photo.get('candidate_only') and not photo['public_reuse_eligible'] and photo['download_status'] == 'not_tested':
            photo['download_status'] = 'rights_review_pending'
        if photo.get('local_path'):
            saved = (ROOT / photo['local_path']).resolve()
            if not saved.is_relative_to(ROOT) or not saved.is_file() or hashlib.sha256(saved.read_bytes()).hexdigest() != photo.get('checksum'):
                photo.update(download_status='not_tested', local_path=None, checksum=None)
            elif not photo['public_reuse_eligible']:
                raise ValueError(f'{pid}: 저장 후 권리 조건 변경. 파일 위치·허가 검수 필요')
    return photos


def eligible(ref):
    return (ref.get('reuse_allowed') is True and ref.get('license', '').upper() in ALLOWED
            and bool(ref.get('photographer')) and bool(ref.get('rights_evidence_url')))


def validate_bytes(data, content_type):
    from PIL import Image
    if not data or len(data) > MAX_BYTES:
        raise ValueError('빈 파일 또는 용량 제한 초과')
    if not content_type.lower().split(';')[0].startswith('image/'):
        raise ValueError('응답 Content-Type이 이미지가 아님')
    with Image.open(io.BytesIO(data)) as image:
        image.verify()
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        fmt, width, height = image.format, image.width, image.height
        if fmt not in ('JPEG', 'PNG', 'WEBP', 'GIF', 'AVIF') or width < 1 or height < 1:
            raise ValueError('지원하지 않는 이미지 형식 또는 크기')
        return {'format': fmt, 'width': width, 'height': height, 'bytes': len(data),
                'checksum': hashlib.sha256(data).hexdigest(), 'content_type': content_type,
                'quality_review': '해상도 부족' if min(width, height) < 300 else '전신·무문자·동정 시각 검수 대기'}


def download(photo, timeout):
    from PIL import Image
    # 과대 픽셀 이미지의 압축 해제 폭탄은 경고도 실패 처리한다.
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        req = urllib.request.Request(photo['image_url'], headers={'User-Agent': UA, 'Accept': 'image/*'})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if int(response.headers.get('Content-Length', '0')) > MAX_BYTES:
                raise ValueError('용량 제한 초과')
            data = response.read(MAX_BYTES + 1)
            details = validate_bytes(data, response.headers.get('Content-Type', ''))
            details['resolved_url'] = response.url
    photo.update(details)
    photo.update(download_status='decoded', checked_at=now(), error=None, local_path=None)
    # 허가 미확인 원본은 메모리에서만 검사하며 공개 저장·로컬 캐시를 생성하지 않는다.
    if photo['public_reuse_eligible']:
        ext = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'GIF': 'gif', 'AVIF': 'avif'}[photo['format']]
        # 공개 허가가 있어도 사진 내용이 미검수이면 배포 경로에 넣지 않는다.
        reviewed = any(r.get('verification_status') == 'reviewed_whole_plant_identity' and eligible(r)
                       for r in photo['references'])
        folder = 'dist/images/plant-atlas' if reviewed else '.local/plant-atlas/candidates'
        target = ROOT / folder / (photo['checksum'] + '.' + ext)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)
        photo['local_path'] = target.relative_to(ROOT).as_posix()


def save_report(records, photos, contexts):
    counts = Counter(r['name_type'] for r in records)
    names = defaultdict(list)
    for r in records:
        names[key(r['normalized_name'])].append(r['id'])
    covered = [r for r in records if r['photo_ids']]
    decoded = [p for p in photos.values() if p['download_status'] == 'decoded']
    summary = {'record_count': len(records), 'name_types': dict(counts),
               'photo_references': sum(len(r['photo_ids']) for r in records),
               'unique_image_urls': len(photos), 'records_with_photo_url': len(covered),
               'records_without_photo_url': len(records) - len(covered),
               'context_photo_references': len(contexts),
               'decoded_images': len(decoded),
               'public_reuse_eligible_images': sum(p['public_reuse_eligible'] for p in photos.values()),
               'stored_public_files': len({p['local_path'] for p in photos.values() if (p.get('local_path') or '').startswith('dist/')}),
               'stored_local_only_files': len({p['local_path'] for p in photos.values() if (p.get('local_path') or '').startswith('.local/')}),
               'records_with_decoded_image': sum(any(photos[p]['download_status'] == 'decoded' for p in r['photo_ids']) for r in records),
               'identity_review_pending': sum(not any(any(ref['verification_status'] == 'reviewed_whole_plant_identity'
                     and ref['record_id'] == r['id'] for ref in photos[p]['references']) for p in r['photo_ids']) for r in records),
               'download_statuses': dict(Counter(p['download_status'] for p in photos.values())),
               'failures': dict(Counter(p.get('error', 'unknown') for p in photos.values() if p['download_status'] == 'failed'))}
    write(DATA / 'normalized-index.json', {'generated_at': now(), 'records': records,
          'duplicate_name_candidates': {k: v for k, v in names.items() if len(v) > 1},
          'duplicate_file_candidates': duplicate_files(photos),
          'context_photos': contexts, 'summary': summary})
    write(STATE, {'generated_at': now(), 'photos': photos})
    build_site_queue(records, photos)
    lines = ['# 식물 사진 감사 현황', '', '원본 JSON은 변경하지 않는다. 이름 유형은 초안의 표기를 집계한 것이며 공식 등록·동정 완료 수가 아니다.', '',
             '| 항목 | 수 |', '|---|---:|']
    labels = {'record_count':'식물 초안 항목', 'photo_references':'종별 이미지 URL 참조', 'unique_image_urls':'고유 이미지 URL(관련 사진 포함)',
              'records_with_photo_url':'사진 링크가 있는 항목', 'records_without_photo_url':'사진 링크 없는 항목',
              'context_photo_references':'종별 집계 제외 참고 사진', 'decoded_images':'실제 바이트 디코딩 성공',
              'stored_public_files':'공개 저장 파일', 'stored_local_only_files':'로컬 전용 저장 파일',
              'public_reuse_eligible_images':'기록상 공개 재배포 조건 충족', 'identity_review_pending':'동정 검수 대기'}
    lines.extend(f'| {label} | {summary[k]} |' for k, label in labels.items())
    lines += ['', '## 원본 이름 유형', '', *[f'- `{k}`: {v}' for k,v in sorted(counts.items())], '',
              '## 사진 링크가 없는 항목', '', *[f'- {r["normalized_name"]} — `{r["id"]}`' for r in records if not r['photo_ids']], '',
              '## 실패 원인', '', *[f'- {k}: {v}' for k,v in summary['failures'].items()], '',
              '다운로드 성공은 저장 허가·식물 동정·전신 사진 검수를 뜻하지 않는다. 미허가 사진은 파일로 저장하지 않는다.', '']
    (DATA / 'AUDIT_REPORT.md').write_text('\n'.join(lines), encoding='utf-8')
    return summary


def duplicate_files(photos):
    checksums = defaultdict(list)
    for pid, photo in photos.items():
        if photo.get('checksum'):
            checksums[photo['checksum']].append(pid)
    return {k: v for k,v in checksums.items() if len(v) > 1}


def build_site_queue(records, photos):
    site_path = ROOT / 'dist/plants.json'
    if not site_path.exists():
        return
    existing = read(site_path)
    queue = []
    for record in records:
        names = {key(record['normalized_name']), *map(key, record.get('aliases', []))}
        matches = [p['id'] for p in existing if key(p.get('latin', '')) in names]
        queue.append({'research_id': record['id'], 'name': record['normalized_name'],
                      'existing_id_candidates': matches,
                      'status': 'existing_mapping_review' if matches else 'new_entry_review',
                      'review_requirements': ['학명·품종·동의어', '전신 사진·사진별 권리', '비바리움 적합성과 종별 관리'],
                      'linked_photo_ids': record['photo_ids']})
    write(DATA / 'site-import-queue.json', {'generated_at': now(),
          'source_catalog_sha256': hashlib.sha256(site_path.read_bytes()).hexdigest(),
          'warning': '기존 ID 후보만 계산. dist/plants.json 자동 덮어쓰기·신규 ID 생성 없음.', 'records': queue})


def main():
    parser = argparse.ArgumentParser(description='식물 사진 조사·검증')
    parser.add_argument('--download', action='store_true', help='실제 이미지 바이트 검사')
    parser.add_argument('--retry', action='store_true', help='실패 항목만 다시 시도')
    parser.add_argument('--limit', type=int, default=20, help='한 번에 검사할 수, 0이면 전체')
    parser.add_argument('--delay', type=float, default=1.5)
    parser.add_argument('--timeout', type=float, default=15)
    parser.add_argument('--licensed-only', action='store_true', help='저자·허가 근거가 있는 자유 이용 후보만 검사')
    parser.add_argument('--host', help='명시한 호스트만 검사')
    parser.add_argument('--genus', help='지정 속에 연결된 사진 후보만 검사')
    parser.add_argument('--per-record', type=int, default=3, help='종별 후보 저장 상한, 0이면 제한 없음')
    args = parser.parse_args()
    records, photos, contexts = inventory()
    merge_state(photos)
    selected_ids = None
    if args.genus:
        selected_records = {r['id'] for r in records if r['normalized_name'].startswith(args.genus + ' ')}
        selected_ids = {pid for r in records if r['id'] in selected_records for pid in r['photo_ids']}
        selected_ids.update(c['photo_id'] for c in contexts if selected_records.intersection(c.get('matched_record_ids', [])))
    if args.download:
        import PIL  # 설치 누락은 네트워크 요청 전 즉시 알린다.
        processed = 0
        blocked_hosts = set()
        candidate_parents = defaultdict(set)
        for context in contexts:
            candidate_parents[context['photo_id']].update(context.get('matched_record_ids', []))
        saved_per_record = Counter(rid for pid, p in photos.items() if p.get('local_path')
                                   for rid in candidate_parents[pid])
        for photo in photos.values():
            if selected_ids is not None and photo['id'] not in selected_ids:
                continue
            if photo.get('candidate_only') and not photo['public_reuse_eligible'] and photo['download_status'] == 'not_tested':
                photo['download_status'] = 'rights_review_pending'
                continue
            if args.licensed_only and not photo['public_reuse_eligible']:
                continue
            if args.host and urllib.parse.urlsplit(photo['image_url']).hostname != args.host:
                continue
            parents = candidate_parents[photo['id']]
            if photo.get('candidate_only') and args.per_record and parents and all(saved_per_record[r] >= args.per_record for r in parents):
                continue
            if photo['download_status'] != 'not_tested' and not (args.retry and photo['download_status'] == 'failed'):
                continue
            if args.limit and processed >= args.limit:
                break
            host = urllib.parse.urlsplit(photo['image_url']).hostname
            if host in blocked_hosts:
                photo.update(download_status='deferred_host', error='동일 호스트의 접근 제한으로 요청 보류')
                continue
            try:
                download(photo, args.timeout)
                if photo.get('local_path'):
                    saved_per_record.update(parents)
            except Exception as error:
                message = f'HTTP {error.code}' if isinstance(error, urllib.error.HTTPError) else f'{type(error).__name__}: {error}'
                photo.update(download_status='failed', error=message, checked_at=now(), local_path=None, checksum=None)
                if isinstance(error, urllib.error.HTTPError) and error.code in (403, 429):
                    blocked_hosts.add(host)
            processed += 1
            save_report(records, photos, contexts)
            print(f'{processed}: {photo["id"]} {photo["download_status"]}', flush=True)
            time.sleep(max(0, args.delay))
    print(json.dumps(save_report(records, photos, contexts), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
