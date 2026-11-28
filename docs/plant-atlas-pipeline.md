# 식물 시각 도감 수집·검수 도구

이 도구는 `research/plant-atlas/` 초안을 읽는다. 기존 660항목 도감의 ID·인기·사진·가격·화면은 수정하지 않는다. 원본 JSON을 덮어쓰지 않고 정규화 인덱스와 사진 감사 장부를 만든다.

## 실행

Python 3.11 이상과 Pillow가 필요하다. 사이트 실행에는 Python이 필요하지 않다.

```powershell
python -m pip install -r scripts/requirements-plant-atlas.txt
python scripts/plant-atlas.py
python scripts/plant-atlas.py --download
python scripts/test-plant-atlas.py
```

네트워크 검사는 항목별 장부를 매번 원자적으로 저장한다. 기본 20개씩 처리하고 재실행은 `not_tested` 항목만 처리한다. 전체가 필요하면 `--limit 0`을 명시한다. `--genus Cryptanthus`로 속별 묶음을 고를 수 있다. 새 검색 후보 중 권리 미확인 사진은 추가 다운로드를 보류한다. 실패 재검사는 `--retry`로 명시한다. 원인 해결 없이 차단을 반복하지 않는다. HTTP 403·429 발생 호스트는 같은 실행에서 후속 요청을 보류한다. 인증서를 무시하거나 프록시·로그인으로 접근 제한을 우회하지 않는다.

```powershell
python scripts/plant-atlas-sources.py commons --limit 25
python scripts/plant-atlas-sources.py gbif --limit 25
python scripts/plant-atlas.py --download
```

네트워크 비용을 줄이려면 `--licensed-only`로 저장 허가 근거가 있는 후보만 검사하고, `--host inaturalist-open-data.s3.amazonaws.com --limit 16`처럼 실제 저장·시각 검수 묶음을 제한한다. 새 후보는 이미 저장한 수를 포함해 종별 기본 3장까지만 저장한다(`--per-record`). 최초 시험에서 같은 종의 세부 사진이 여러 장 연속 수집된 점을 확인해 이 제한을 추가했다. 기존 시험 원본은 삭제하지 않는다. 제한으로 미처리인 항목은 성공으로 집계하지 않는다.

Commons는 공식 MediaWiki API에서 최대 두 후보와 파일별 저자·라이선스를 읽는다. GBIF는 공식 출현 API에서 정확한 종 문자열·식물계가 일치하는 기록만 후보로 둔다. 품종·유통명은 상위 종 사진으로 대체하지 않는다. GBIF 출현 레코드의 라이선스를 사진 허가로 상속하지 않고 **media별 license**를 확인한다. 표본·부분 사진도 검색될 수 있으므로 후보 수를 전신 사진 확보 수로 보고하지 않는다.

Kew의 `powo` 명령은 속 페이지 인정종 목록 수와 추출 수가 일치해야만 새 JSON을 만든다. 이미 있는 파일은 덮어쓰지 않는다. 이번 환경에서는 직접 접속이 403이어서 자동 수집 성공으로 기록하지 않았다. `cryptanthus.json`은 열람 가능한 공식 속 페이지에서 64개 이름을 대조한 목록이다. 종별 상세·재배 조건·사진 동정까지 완료한 자료가 아니다.

## 파일과 스키마

- 기존 `records`와 `groups` 배열의 이름·사진을 읽고 `genera`, `related_taxa`, `photo_references` 사진은 별도로 집계한다.
- `normalized-index.json`: 원본 파일·JSON 포인터, 원래 이름, 기계 정규화 이름, 원래 이름 유형, 안정된 조사 ID, 사진 ID, 동명·파일 중복 후보와 실제 집계.
- `photo-audit.json`: URL SHA256 기반 사진 ID, 모든 원본 출처, 저자, 라이선스, 허가 근거, 다운로드 상태·오류·시각, 디코딩 형식·해상도·크기·SHA256, 저장 경로. 한 URL에 여러 출처가 있어도 소실시키지 않는다.
- `commons-candidates.json`, `gbif-candidates.json`: 정확한 이름별 조회 상태·실패·보류, 사진 후보, 연결 후보 조사 ID. 기존 종의 사진으로 자동 확정하지 않는다.
- `AUDIT_REPORT.md`: 장부에서 생성한 누락 목록과 수치. 검색 결과 0개와 요청 실패를 구별한다.
- `site-import-queue.json`: 기존 공개 식물의 학명과 정확히 일치하는 ID 후보, 새 항목 후보, 기존 공개 JSON의 SHA256. 매핑 검수 전에는 기존 데이터·사진을 변경하지 않는다.
- `visual-review.json`: 다운로드 후 실제 사진을 본 결과. 꽃·열매 확대, 전신 비교 후보, 가림·원거리 사진, 유사 구도를 구분하며 최종 종 동정과 혼동하지 않는다.

최초 조사 ID는 원본 파일명과 정규화 이름의 해시다. 이후 같은 파일·원래 이름은 기존 인덱스의 ID를 재사용해 정규화 규칙 변화로 연결이 끊기지 않게 한다. 원본 이름 수정·다른 파일로 이동하면 바뀔 수 있으므로 기존 도감 ID로 사용하지 않는다. 종명 변경·동의어 통합은 검수한 명시적 매핑으로 해야 한다. 공백과 속 약어를 정리하는 것만으로 인정 학명·품종 등록을 확정하지 않는다. 공식 등록 여부가 없는 `cultivar` 표기는 초안 유형일 뿐이다.

원본 사진 필드에 `photographer`, `rights_evidence_url`, `verification_status`가 추가될 수 있다. 기존 자료는 유지한다. `reuse_allowed: true` 하나로 저장을 승인하지 않는다. 허용 라이선스·저자·허가 원문을 함께 요구한다. 명시적 별도 허가·NC·ND는 자동 승인 대상에서 빼고 검수한다.

## 저장과 공개

1. 허가 미확인 URL: 바이트를 메모리에서 검사한 뒤 폐기. 공개 파일이나 개인 캐시로 저장하지 않는다.
2. 재배포 조건이 있는 후보: `.local/plant-atlas/candidates/`에 원본 저장. `.local/`은 Git 제외. 해시가 같으면 같은 파일을 재사용한다.
3. 허가와 **전신·종 일치·무문자 시각 검수**를 모두 마치고 `verification_status: reviewed_whole_plant_identity`를 기록한 사진만 `dist/images/plant-atlas/` 저장 대상으로 삼는다.

이미지 성공은 Content-Type 확인·실제 전체 디코딩·해상도·바이트 수·해시 검사다. HTML 차단 페이지·가짜 이미지 헤더·잘린 파일은 실패한다. 원본 전체를 저장하며 크롭·워터마크 제거는 하지 않는다. 공개 표시용 리사이즈·최적화와 기존 식물 ID 매핑은 검수 후 수행할 후속 작업이다.

현재 연구 자료는 사이트의 공개 도감에 자동 합치지 않는다. 이름·형태·적합성·권리를 확인한 항목만 기존 도감과 매핑한 뒤 추가한다. 이를 통해 후보 이미지가 공식 종/품종 사진으로 잘못 노출되는 것을 막는다.

## 외부 서비스 근거

- [MediaWiki Imageinfo API](https://www.mediawiki.org/wiki/API:Imageinfo): URL·크기·MIME·extmetadata. 확장 메타데이터는 소량씩 요청한다.
- [Commons 기계 판독 메타데이터](https://commons.wikimedia.org/wiki/Help:Machine-readable_data): 이미지별 저자·이용조건.
- [GBIF API](https://techdocs.gbif.org/en/openapi/): 읽기 전용 출현 검색. 새 분류 체계와 이전 GBIF backbone이 다를 수 있으므로 검색 일치를 현재 학명 검증으로 삼지 않는다.
- [Kew Cryptanthus 목록](https://powo.science.kew.org/taxon/4910-1): 인정종 목록의 출처·CC BY 3.0. Kew 사진은 각각 별도 권리다.

접근 제한은 원인과 상태를 남긴다. 실패한 자료를 이미 다운로드·동정·공개 반영했다고 집계하지 않는다.
