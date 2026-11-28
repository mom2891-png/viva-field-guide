# 식물 시각 도감 작업 이어가기

저장소 `mom2891-png/viva-field-guide`, 작업 브랜치 `codex/plant-atlas-photo-audit`를 받는다. main에는 이번 검수 전 자료를 합치지 않는다.

1. 기존 변경·원격·브랜치를 확인한다. 다른 작업이 있으면 보존하며 reset·clean·자동 stash·강제 전환을 하지 않는다.
2. `AGENTS.md`, `docs/agent-work-rules.md`, `HANDOFF.md` 최신 절, `docs/plant-atlas-pipeline.md`, `research/plant-atlas/CHECKPOINT.json`을 읽는다.
3. Python 3.11+와 `scripts/requirements-plant-atlas.txt`를 준비한다. 이전 PC의 Python 경로·설치 패키지·개인 사진 캐시가 있다고 가정하지 않는다. 사이트 검사는 Node22+로 `node --run check` 또는 `npm run check`.
4. `python scripts/plant-atlas.py`로 로컬 파일 존재 여부와 집계를 다시 계산한다. `.local/` 사진은 Git에 없으므로 새 PC에서는 저장 사진 수가 줄어드는 것이 정상이다. 이전 바이트 검사 이력과 현재 파일 존재를 구분한다.
5. `python scripts/test-plant-atlas.py`를 실행한다. `--download --licensed-only --genus Cryptanthus --limit 12`로 작은 사진 묶음부터 재개한다. 종별 기본3장, 전체 기본20장. 이미 본 사진의 꽃·열매·부분 확대/가림 상태는 `visual-review.json`에서 재사용한다.
6. 기존139개 누락과 새 Cryptanthus65개 항목을 모두 장부로 추적한다. GBIF·Commons 검색 후보를 확보·동정 완료로 세지 않는다. 원예품종·교배·유통명은 상위 종 사진으로 대체하지 않는다. BCR·FCBS·전문 재배자 자료를 대조하되 접근 제한을 우회하지 않는다.
7. Cryptanthus의 종별 특징·적합성·재배 조건을 보완한 뒤 Nidularium → Guzmania 등 CHECKPOINT 순서를 따른다. Kew 인정종64개가 모두 비바리움 적합종이라는 뜻이 아니다.
8. 기존 사이트 편입은 `site-import-queue.json`의 대응 후보를 검수한 뒤 한다. 기존 ID·사진·가격·인기는 보존한다. 허가·전신·정확한 종/품종 일치를 확인하기 전 `dist/`에 후보를 공개하지 않는다.

범위 안에서 계속 작업하고, 바이트 디코딩·현재 저장 파일·허가·식물 동정·공개 반영을 따로 보고한다. 원문 전체·토큰·개인 기록·권리 미확인 이미지 파일은 GitHub에 올리지 않는다.
