# Daily Telco

통신, 위성, 반도체 업계의 공개된 소식을 분야별로 모은 정적 사이트입니다. Python 3만 있으면 되고 따로 설치할 것은 없습니다.

## 매일 업데이트

```
python scripts/build.py --add "뉴스레터.html"
```

1. 뉴스레터가 발행일 이름으로 `newsletters/`에 저장됩니다. 같은 날짜가 있으면 교체합니다.
2. 기사를 추출해 분류하고, 반복된 기사를 합친 뒤 `docs/`를 새로 만듭니다.
3. 신규, 병합, 보류, 경고 내역이 화면과 `reports/`에 나옵니다. 새로 게시될 본문도 함께 나오니 읽어 본 뒤 커밋하고 푸시합니다.

`docs/index.html`을 더블클릭하면 올리기 전에 미리 볼 수 있습니다.

## 폴더

| 폴더 | 내용 | 공개 저장소 |
|---|---|---|
| `newsletters/` | 원본 HTML | 올리지 않음 |
| `reports/` | 날짜별 점검 보고서 | 올리지 않음 |
| `config/private.json` | 제외 규칙, 숨김·게시 예외 | 올리지 않음 |
| `config/` 나머지 | 분류 키워드, 기업명 | 올림 |
| `scripts/`, `templates/`, `tests/` | 변환기, 화면 틀, 테스트 | 올림 |
| `data/articles.json` | 게시한 기사 데이터 | 올림 |
| `docs/` | 완성된 사이트 (직접 고치지 않음) | 올림 |

`newsletters/`와 `config/private.json`은 GitHub에 없으므로 따로 백업하세요. 둘 다 있어야 사이트를 다시 만들 수 있습니다.

## 게시 범위

제목, 날짜, 매체, 사실 요약, 원문 링크만 게시합니다. 허용한 열만 읽으며, 제외한 문장이 결과에서 발견되면 사이트를 바꾸지 않고 멈춥니다.

보류된 항목을 게시하거나 기사를 숨기려면 `config/private.json`의 `allow`나 `hide`에 제목 일부를 적습니다.

## GitHub Pages

저장소의 Settings > Pages에서 `main` 브랜치의 `/docs` 폴더를 선택합니다.
