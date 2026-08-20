from pathlib import Path
import json
import subprocess
import sys

from music_describer import MusicDescriber
from confidence_enricher import enrich_confidence
from music_feature_analyzer import analyze_music_features


# ============================================================
# 기본 경로
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

SERVICES_DIR = BASE_DIR / "services"

PARSED_DIR = BASE_DIR / "parsed_output"
CONFIDENCE_DIR = BASE_DIR / "confidence_output"
FEATURE_DIR = BASE_DIR / "feature_output"
SPOKEN_DIR = BASE_DIR / "spoken_output"
PIPELINE_DIR = BASE_DIR / "pipeline_output"


# ============================================================
# 출력 폴더 생성
# ============================================================

for directory in [
    PARSED_DIR,
    CONFIDENCE_DIR,
    FEATURE_DIR,
    SPOKEN_DIR,
    PIPELINE_DIR,
]:

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )


# ============================================================
# MusicXML → MusicStructure JSON
# ============================================================

def run_musicxml_parser(
    mxl_path,
):
    """
    MusicXML을 MusicStructure JSON으로 변환한다.

    현재는 기존 musicxml_parser.py를 별도 프로세스로 실행하는
    구조를 유지한다.

    웹 연결 단계에서는 나중에
    parse_musicxml(...) 같은 함수 직접 호출 방식으로
    변경할 수 있다.

    반환:
        생성된 JSON 파일 Path
    """

    mxl_path = Path(
        mxl_path
    )

    if not mxl_path.exists():

        raise FileNotFoundError(
            f"MusicXML 파일이 없습니다: {mxl_path}"
        )

    output_json = (
        PARSED_DIR
        / f"{mxl_path.stem}.json"
    )

    parser_script = (
        SERVICES_DIR
        / "musicxml_parser.py"
    )

    if not parser_script.exists():

        raise FileNotFoundError(
            f"musicxml_parser.py가 없습니다: "
            f"{parser_script}"
        )

    result = subprocess.run(
        [
            sys.executable,
            str(parser_script),
            str(mxl_path),
            str(output_json),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    if result.returncode != 0:

        raise RuntimeError(
            "MusicXML Parser 실행 실패\n"
            f"{result.stderr}"
        )

    if not output_json.exists():

        raise RuntimeError(
            "Parser 실행 후 JSON이 생성되지 않았습니다.\n"
            f"예상 경로: {output_json}"
        )

    return output_json


# ============================================================
# Confidence / Review
# ============================================================

def run_confidence(
    parsed_json,
    omr_path,
):
    """
    MusicStructure JSON에

    - Audiveris Confidence
    - OMR ↔ JSON Mapping
    - Review HIGH / MEDIUM / LOW

    정보를 추가한다.

    반환:
        confidence JSON Path
        confidence가 추가된 structure dict
    """

    parsed_json = Path(
        parsed_json
    )

    omr_path = Path(
        omr_path
    )

    if not parsed_json.exists():

        raise FileNotFoundError(
            f"Parsed JSON이 없습니다: "
            f"{parsed_json}"
        )

    if not omr_path.exists():

        raise FileNotFoundError(
            f"OMR 파일이 없습니다: "
            f"{omr_path}"
        )

    output_json = (
        CONFIDENCE_DIR
        / parsed_json.name
    )

    structure = enrich_confidence(
        parsed_json,
        omr_path,
        output_json,
    )

    return (
        output_json,
        structure,
    )


# ============================================================
# Music Feature Analysis
# ============================================================

def run_feature_analysis(
    structure,
    name,
):
    """
    Confidence가 반영된 MusicStructure dict를 이용해
    MIDI-PHOR식 구조 특징을 계산한다.

    현재 계산 항목:
    - Pitch Range
    - Melodic Contour
    - Interval
    - Rhythm Density
    - Repeated Rhythm Pattern
    - Measure Feature

    반환:
        feature JSON Path
        features dict
    """

    features = (
        analyze_music_features(
            structure
        )
    )

    output_json = (
        FEATURE_DIR
        / f"{name}.json"
    )

    with open(
        output_json,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            features,
            file,
            ensure_ascii=False,
            indent=2,
        )

    return (
        output_json,
        features,
    )


# ============================================================
# SpokenText
# ============================================================

def run_describer(
    confidence_json,
):
    """
    Confidence가 추가된 MusicStructure JSON을
    규칙 기반 스크린리더용 상세 설명으로 변환한다.

    반환:
        txt Path
        spokenText 문자열
    """

    confidence_json = Path(
        confidence_json
    )

    if not confidence_json.exists():

        raise FileNotFoundError(
            f"Confidence JSON이 없습니다: "
            f"{confidence_json}"
        )

    output_txt = (
        SPOKEN_DIR
        / f"{confidence_json.stem}.txt"
    )

    describer = MusicDescriber(
        confidence_json
    )

    spoken_text = (
        describer.save_text(
            output_txt
        )
    )

    return (
        output_txt,
        spoken_text,
    )


# ============================================================
# 최종 Pipeline Result 생성
# ============================================================

def build_pipeline_result(
    name,
    mxl_path,
    omr_path,
    parsed_json,
    confidence_json,
    feature_json,
    spoken_txt,
    structure,
    features,
    spoken_text,
):
    """
    향후 Web API / IR MusicContent에서
    사용할 수 있는 최종 결과 객체를 생성한다.
    """

    result = {

        # ----------------------------------------------------
        # 기본 정보
        # ----------------------------------------------------

        "id":
            name,

        "status":
            "DONE",

        # ----------------------------------------------------
        # 원본 / OMR 파일
        # ----------------------------------------------------

        "source": {

            "musicXml":
                str(mxl_path),

            "omr":
                str(omr_path),
        },

        # ----------------------------------------------------
        # 중간 산출물
        # ----------------------------------------------------

        "artifacts": {

            "parsedJson":
                str(parsed_json),

            "confidenceJson":
                str(confidence_json),

            "featureJson":
                str(feature_json),

            "spokenTextFile":
                str(spoken_txt),
        },

        # ----------------------------------------------------
        # 악보 Metadata
        # ----------------------------------------------------

        "metadata":
            structure.get(
                "metadata",
                {}
            ),

        # ----------------------------------------------------
        # Confidence
        # ----------------------------------------------------

        "confidence":
            structure.get(
                "confidence"
            ),

        # ----------------------------------------------------
        # OMR ↔ JSON 구조 매칭
        # ----------------------------------------------------

        "mapping":
            structure.get(
                "mapping"
            ),

        # ----------------------------------------------------
        # 검수 정보
        # ----------------------------------------------------

        "review":
            structure.get(
                "review"
            ),

        # ----------------------------------------------------
        # 규칙 기반 상세 설명
        # ----------------------------------------------------

        "spokenText":
            spoken_text,

        # ----------------------------------------------------
        # MIDI-PHOR식 구조 특징
        # ----------------------------------------------------

        "features":
            features,

        # ----------------------------------------------------
        # 다음 단계
        # Local LLM 구조 요약
        # ----------------------------------------------------

        "summary":
            None,
    }

    return result


# ============================================================
# 전체 Music Pipeline
# ============================================================

def analyze_music(
    mxl_path,
    omr_path,
    parsed_json_path=None,
):
    """
    현재 Core Music Pipeline

    MusicXML
        ↓
    MusicStructure JSON
        ↓
    Confidence / Review
        ↓
    Music Feature Analysis
        ↓
    Rule-based SpokenText
        ↓
    Pipeline Result JSON


    현재:
        .mxl + .omr 파일이 이미 존재한다는 전제

    추후 Web 단계:
        image/pdf
            ↓
        preprocessing
            ↓
        Audiveris
            ↓
        이 함수 실행
    """

    mxl_path = Path(
        mxl_path
    )

    omr_path = Path(
        omr_path
    )

    name = (
        mxl_path.stem
    )

    # ========================================================
    # 시작
    # ========================================================

    print(
        "=" * 70
    )

    print(
        f"Music Pipeline 시작: {name}"
    )

    print(
        "=" * 70
    )

    # --------------------------------------------------------
    # 입력 파일 확인
    # --------------------------------------------------------

    if not mxl_path.exists():

        raise FileNotFoundError(
            f"MusicXML 없음: "
            f"{mxl_path}"
        )

    if not omr_path.exists():

        raise FileNotFoundError(
            f"OMR 없음: "
            f"{omr_path}"
        )

    # ========================================================
    # STEP 1
    # MusicXML → MusicStructure JSON
    # ========================================================

    print()
    print(
        "[1/4] MusicXML → MusicStructure JSON"
    )

    if parsed_json_path is not None:

        parsed_json = Path(
            parsed_json_path
        )

        if not parsed_json.exists():

            raise FileNotFoundError(
                f"Parsed JSON 없음: "
                f"{parsed_json}"
            )

        print(
            f"기존 JSON 사용: "
            f"{parsed_json.name}"
        )

    else:

        parsed_json = (
            run_musicxml_parser(
                mxl_path
            )
        )

        print(
            f"생성 완료: "
            f"{parsed_json.name}"
        )

    # ========================================================
    # STEP 2
    # Confidence / Review
    # ========================================================

    print()
    print(
        "[2/4] Confidence / Review"
    )

    (
        confidence_json,
        structure,
    ) = run_confidence(
        parsed_json,
        omr_path,
    )

    print(
        "Confidence:",
        structure.get(
            "confidence"
        )
    )

    print(
        "Mapping:",
        structure.get(
            "mapping"
        )
    )

    print(
        "Review:",
        structure.get(
            "review"
        )
    )

    # ========================================================
    # STEP 3
    # Music Feature Analysis
    # ========================================================

    print()
    print(
        "[3/4] Music Feature Analysis"
    )

    (
        feature_json,
        features,
    ) = run_feature_analysis(
        structure,
        name,
    )

    print(
        "Feature 분석 완료"
    )

    print(
        "Part 수:",
        features.get(
            "partCount"
        )
    )

    print(
        "총 Note:",
        features.get(
            "totalNoteCount"
        )
    )

    print(
        "총 Rest:",
        features.get(
            "totalRestCount"
        )
    )

    # --------------------------------------------------------
    # Part별 주요 Feature 출력
    # --------------------------------------------------------

    for part in features.get(
        "parts",
        []
    ):

        print()

        print(
            "Part:",
            part.get(
                "name"
            )
        )

        print(
            "Pitch Range:",
            part.get(
                "pitchRange"
            )
        )

        print(
            "Contour:",
            part.get(
                "melodicContour"
            )
        )

    # ========================================================
    # STEP 4
    # SpokenText
    # ========================================================

    print()
    print(
        "[4/4] SpokenText"
    )

    (
        spoken_txt,
        spoken_text,
    ) = run_describer(
        confidence_json
    )

    print(
        f"생성 완료: "
        f"{spoken_txt.name}"
    )

    # ========================================================
    # 최종 Pipeline Result
    # ========================================================

    final_result = (
        build_pipeline_result(

            name=
                name,

            mxl_path=
                mxl_path,

            omr_path=
                omr_path,

            parsed_json=
                parsed_json,

            confidence_json=
                confidence_json,

            feature_json=
                feature_json,

            spoken_txt=
                spoken_txt,

            structure=
                structure,

            features=
                features,

            spoken_text=
                spoken_text,
        )
    )

    # ========================================================
    # 최종 JSON 저장
    # ========================================================

    final_output = (
        PIPELINE_DIR
        / f"{name}.json"
    )

    with open(
        final_output,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            final_result,
            file,
            ensure_ascii=False,
            indent=2,
        )

    # ========================================================
    # 완료
    # ========================================================

    print()
    print(
        "=" * 70
    )

    print(
        "Pipeline 완료"
    )

    print(
        "=" * 70
    )

    print(
        "최종 결과:",
        final_output
    )

    print()

    print(
        "Review:",
        final_result.get(
            "review"
        )
    )

    print(
        "Features:",
        "생성 완료"
        if final_result.get(
            "features"
        )
        else "없음"
    )

    print(
        "Summary:",
        final_result.get(
            "summary"
        )
    )

    return final_result


# ============================================================
# M01 단일 테스트
# ============================================================

if __name__ == "__main__":

    # --------------------------------------------------------
    # Audiveris MusicXML
    # --------------------------------------------------------

    mxl_path = (
        BASE_DIR
        / "audiveris_output"
        / "M01_original.mxl"
    )

    # --------------------------------------------------------
    # Audiveris OMR
    # --------------------------------------------------------

    omr_path = (
        BASE_DIR
        / "audiveris_output"
        / "M01_original.omr"
    )

    # --------------------------------------------------------
    # 현재 이미 생성된 Parsed JSON 사용
    #
    # 웹 완전 자동화 단계에서는 이 인자를 제거하고
    # MusicXML Parser를 pipeline에서 직접 호출하게 만들 예정
    # --------------------------------------------------------

    parsed_json = (
        BASE_DIR
        / "parsed_output"
        / "M01_original.json"
    )

    try:

        result = analyze_music(

            mxl_path=
                mxl_path,

            omr_path=
                omr_path,

            parsed_json_path=
                parsed_json,
        )

        print()
        print(
            "=" * 70
        )

        print(
            "최종 확인"
        )

        print(
            "=" * 70
        )

        print(
            "Status:",
            result.get(
                "status"
            )
        )

        print(
            "Review:",
            result.get(
                "review"
            )
        )

        print(
            "Features:",
            "OK"
            if result.get(
                "features"
            )
            else "NONE"
        )

        print(
            "Summary:",
            result.get(
                "summary"
            )
        )

    except Exception as e:

        print()
        print(
            "=" * 70
        )

        print(
            "❌ Pipeline 실패"
        )

        print(
            "=" * 70
        )

        print(
            e
        )