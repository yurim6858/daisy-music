# DAISY Music

악보 인식 결과를 마디별 한국어 설명문으로 바꾸고, 원본 이미지의 상태가 인식에 미치는 영향을 비교하는 Python 프로젝트입니다.

[입력 악보](M01.png) → [파싱 결과](parsed_output/M01_original.json) → [신뢰도 정보](confidence_output/M01_original.json) → [한국어 설명문](spoken_output/M01_original.txt)

> 1마디: 도 4 4분음표, 레 4 4분음표, 미 4 4분음표, 파 4 4분음표.

## 처리 과정

1. [이미지 변형](make_variants.py)에서 원본별로 축소·기울임·저화질 조건을 만듭니다.
2. Audiveris의 MXL과 OMR 파일을 이용해 [음악 구조](services/musicxml_parser.py)를 추출하고 [신뢰도와 검토 정보](services/confidence_enricher.py)를 추가합니다.
3. [특징 분석](services/music_feature_analyzer.py)과 [설명문 생성](services/music_describer.py)을 거쳐 [처리 결과](pipeline_output/M01_original.json)에 산출물 경로와 상태를 기록합니다.

## 기울어진 악보에서는 어떤 오류가 생겼을까?

같은 악보 5개를 조건별로 비교했습니다. 파일 변환에 성공해도 음표와 쉼표를 정확히 읽었다고 볼 수 없어 두 단계를 나눠 평가했습니다.

| 입력 조건 | MXL 생성 성공 | 음높이 평균 정확도 | 쉼표 평균 정확도 |
| --- | ---: | ---: | ---: |
| 원본 | 5/5 | 99.2% | 68.57% |
| 축소 | 5/5 | 97.5% | 68.57% |
| 기울임 | 3/5 | 45.83% | 4.6% |
| 저화질 | 5/5 | 100% | 68.57% |

기울임 조건에서는 2건이 변환 단계에서 실패했습니다. [집계 코드](evaluation/evaluate_omr.py)는 결측값을 제외하므로 이 조건의 정확도 평균에는 성공한 3건만 포함됩니다. 표본이 작아 다른 악보에 그대로 적용하기 어렵습니다.

[조건별 요약](evaluation/omr_condition_summary.csv) · [개별 결과](evaluation/omr_evaluation.csv) · [신뢰도 검토](evaluation/confidence_validation.csv)

## 저장된 예제로 실행하기

저장소 루트에서 Python 가상환경을 활성화한 뒤 실행합니다. 기존 결과를 보존하려면 별도 복사본에서 실행하세요.

```bash
python -m pip install music21 Pillow requests
python services/music_pipeline.py
```

[기본 예제](services/music_pipeline.py)는 저장된 M01_original의 MXL, OMR, 파싱 JSON을 사용합니다. 새 이미지의 악보 인식은 Audiveris에서 별도로 수행합니다. 기본 출력은 텍스트와 JSON이며 [로컬 LLM 요약 모듈](services/local_llm_summarizer.py)은 기본 실행에 연결되어 있지 않습니다.
