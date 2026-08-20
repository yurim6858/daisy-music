from pathlib import Path
import json
import os

import requests


# ============================================================
# 기본 설정
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent


LOCAL_LLM_BASE_URL = os.getenv(
    "LOCAL_LLM_BASE_URL",
    "http://localhost:11434",
)

LOCAL_LLM_MODEL = os.getenv(
    "LOCAL_LLM_MODEL",
    "qwen3:8b",
)

LOCAL_LLM_TIMEOUT = int(
    os.getenv(
        "LOCAL_LLM_TIMEOUT",
        "120",
    )
)


# ============================================================
# LLM에 넘길 Fact 데이터 생성
# ============================================================

def build_summary_facts(
    structure,
    features,
):
    """
    LLM에 전체 MusicStructure를 전부 던지지 않고,
    이미 검증/계산된 구조 정보만 추려서 전달한다.

    목적:
    - hallucination 감소
    - prompt 크기 감소
    - 근거 추적 용이
    """

    metadata = (
        structure.get(
            "metadata",
            {}
        )
        or {}
    )

    review = (
        structure.get(
            "review",
            {}
        )
        or {}
    )

    confidence = (
        structure.get(
            "confidence",
            {}
        )
        or {}
    )

    facts = {

        "metadata": {
            "title":
                metadata.get(
                    "title"
                ),

            "keySignature":
                metadata.get(
                    "keySignature"
                ),

            "timeSignature":
                metadata.get(
                    "timeSignature"
                ),

            "tempo":
                metadata.get(
                    "tempo"
                ),
        },

        "overall": {
            "partCount":
                features.get(
                    "partCount"
                ),

            "totalNoteCount":
                features.get(
                    "totalNoteCount"
                ),

            "totalRestCount":
                features.get(
                    "totalRestCount"
                ),
        },

        "parts": [],

        "confidence": {
            "average":
                confidence.get(
                    "average"
                ),

            "minimum":
                confidence.get(
                    "minimum"
                ),
        },

        "review": {
            "needsReview":
                review.get(
                    "needsReview"
                ),

            "level":
                review.get(
                    "level"
                ),
        },
    }

    # ========================================================
    # Part별 Feature
    # ========================================================

    for part in features.get(
        "parts",
        []
    ):

        pitch_range = (
            part.get(
                "pitchRange",
                {}
            )
            or {}
        )

        contour = (
            part.get(
                "melodicContour",
                {}
            )
            or {}
        )

        rhythm = (
            part.get(
                "rhythm",
                {}
            )
            or {}
        )

        repeated_patterns = (
            rhythm.get(
                "repeatedRhythmPatterns",
                []
            )
            or []
        )

        facts[
            "parts"
        ].append({

            "id":
                part.get(
                    "id"
                ),

            "name":
                part.get(
                    "name"
                ),

            "pitchRange": {

                "minimumPitch":
                    pitch_range.get(
                        "minimumPitch"
                    ),

                "maximumPitch":
                    pitch_range.get(
                        "maximumPitch"
                    ),

                "rangeSemitones":
                    pitch_range.get(
                        "rangeSemitones"
                    ),
            },

            "melodicContour": {

                "ascendingCount":
                    contour.get(
                        "ascendingCount"
                    ),

                "descendingCount":
                    contour.get(
                        "descendingCount"
                    ),

                "repeatedCount":
                    contour.get(
                        "repeatedCount"
                    ),

                "dominantDirection":
                    contour.get(
                        "dominantDirection"
                    ),

                "averageIntervalSemitones":
                    contour.get(
                        "averageIntervalSemitones"
                    ),

                "maxIntervalSemitones":
                    contour.get(
                        "maxIntervalSemitones"
                    ),
            },

            "rhythm": {

                "totalMeasures":
                    rhythm.get(
                        "totalMeasures"
                    ),

                "activeMeasures":
                    rhythm.get(
                        "activeMeasures"
                    ),

                "noteCount":
                    rhythm.get(
                        "noteCount"
                    ),

                "restCount":
                    rhythm.get(
                        "restCount"
                    ),

                "notesPerMeasure":
                    rhythm.get(
                        "notesPerMeasure"
                    ),

                "notesPerActiveMeasure":
                    rhythm.get(
                        "notesPerActiveMeasure"
                    ),

                "durationHistogram":
                    rhythm.get(
                        "durationHistogram"
                    ),

                "repeatedRhythmPatternCount":
                    len(
                        repeated_patterns
                    ),
            },
        })

    return facts


# ============================================================
# System Prompt
# ============================================================

def build_system_prompt():
    """
    LLM의 역할을 강하게 제한한다.
    """

    return """
당신은 악보 구조 설명 도우미입니다.

입력으로 제공된 JSON은 OMR과 MusicXML을 기반으로
이미 추출 및 계산된 음악 구조 데이터입니다.

반드시 아래 규칙을 지키십시오.

1. 입력 JSON에 존재하는 사실만 사용합니다.
2. JSON에 없는 조성, 감정, 분위기, 장르, 난이도,
   작곡 의도 등을 추측하지 않습니다.
3. 새로운 음표나 음악적 사실을 만들어내지 않습니다.
4. dominantDirection은 다음과 같이 설명합니다.
   ASCENDING = 전체적으로 상승하는 진행
   DESCENDING = 전체적으로 하강하는 진행
   REPEATED = 같은 음의 반복이 많은 진행
   MIXED = 상승과 하강이 혼합된 진행
   INSUFFICIENT_DATA = 분석하기에 음표가 부족함
5. rangeSemitones가 12이면 한 옥타브라고 설명할 수 있습니다.
6. notesPerActiveMeasure는 음표가 실제로 존재하는 마디의
   평균 음표 수입니다.
7. notesPerMeasure가 낮더라도 쉼표가 많은 악보에서는
   이것을 단순히 '리듬이 느리다'고 해석하지 않습니다.
8. review.level이 HIGH 또는 MEDIUM이면
   인식 결과에 검수가 필요할 수 있다는 사실만 짧게 언급합니다.
9. LOW이면 검수와 관련된 불필요한 경고를 작성하지 않습니다.
10. 한국어로 간결하게 2~4문장으로 설명합니다.

목적은 음악적 감상문을 작성하는 것이 아니라,
구조 데이터를 사람이 이해하기 쉬운 한국어로 설명하는 것입니다.
""".strip()


# ============================================================
# User Prompt
# ============================================================

def build_user_prompt(
    facts,
):

    facts_json = json.dumps(
        facts,
        ensure_ascii=False,
        indent=2,
    )

    return f"""
다음 악보 구조 데이터를 설명하십시오.

[구조 데이터]

{facts_json}

위 JSON에 있는 사실만 사용하여
시각장애인이 악보의 전체 구조를 이해할 수 있도록
2~4문장의 한국어 요약을 작성하십시오.

설명만 출력하고,
JSON이나 부가 설명은 출력하지 마십시오.
""".strip()


# ============================================================
# Ollama Local LLM 호출
# ============================================================

def call_local_llm(
    system_prompt,
    user_prompt,
):
    """
    Ollama /api/chat 호출
    """

    url = (
        LOCAL_LLM_BASE_URL.rstrip("/")
        + "/api/chat"
    )

    payload = {

        "model":
            LOCAL_LLM_MODEL,

        "stream":
            False,

        "messages": [

            {
                "role":
                    "system",

                "content":
                    system_prompt,
            },

            {
                "role":
                    "user",

                "content":
                    user_prompt,
            },
        ],

        "options": {

            # 구조 요약이므로
            # 창의성을 최대한 낮게 유지
            "temperature":
                0.1,
        },
    }

    response = requests.post(
        url,
        json=payload,
        timeout=LOCAL_LLM_TIMEOUT,
    )

    response.raise_for_status()

    result = response.json()

    message = (
        result.get(
            "message",
            {}
        )
        or {}
    )

    text = (
        message.get(
            "content"
        )
    )

    if not text:

        raise RuntimeError(
            "Local LLM 응답에서 "
            "message.content를 찾지 못했습니다."
        )

    return text.strip()


# ============================================================
# 핵심 함수
# ============================================================

def summarize_music(
    structure,
    features,
):
    """
    Web / Pipeline에서 사용할 핵심 함수.

    dict
      ↓
    Local LLM
      ↓
    summary dict
    """

    facts = build_summary_facts(
        structure,
        features,
    )

    system_prompt = (
        build_system_prompt()
    )

    user_prompt = (
        build_user_prompt(
            facts
        )
    )

    text = call_local_llm(
        system_prompt,
        user_prompt,
    )

    return {

        "text":
            text,

        "source":
            "local_llm",

        "model":
            LOCAL_LLM_MODEL,

        "evidence":
            facts,
    }


# ============================================================
# 파일 단독 테스트
# ============================================================

if __name__ == "__main__":

    confidence_file = (
        BASE_DIR
        / "confidence_output"
        / "M01_original.json"
    )

    feature_file = (
        BASE_DIR
        / "feature_output"
        / "M01_original.json"
    )

    print(
        "=" * 70
    )

    print(
        "Local LLM Music Summarizer"
    )

    print(
        "=" * 70
    )

    # --------------------------------------------------------
    # Confidence JSON
    # --------------------------------------------------------

    with open(
        confidence_file,
        "r",
        encoding="utf-8",
    ) as file:

        structure = json.load(
            file
        )

    # --------------------------------------------------------
    # Feature JSON
    # --------------------------------------------------------

    with open(
        feature_file,
        "r",
        encoding="utf-8",
    ) as file:

        features = json.load(
            file
        )

    # --------------------------------------------------------
    # Local LLM
    # --------------------------------------------------------

    try:

        result = summarize_music(
            structure,
            features,
        )

        print()
        print(
            "[Summary]"
        )

        print(
            result["text"]
        )

        print()
        print(
            "Model:",
            result["model"]
        )

        print()
        print(
            "✅ Local LLM 구조 요약 완료"
        )

    except requests.exceptions.ConnectionError:

        print()
        print(
            "❌ Local LLM 서버에 연결할 수 없습니다."
        )

        print(
            "URL:",
            LOCAL_LLM_BASE_URL
        )

    except requests.exceptions.Timeout:

        print()
        print(
            "❌ Local LLM 응답 시간이 초과되었습니다."
        )

    except Exception as e:

        print()
        print(
            "❌ Local LLM 구조 요약 실패"
        )

        print(
            e
        )