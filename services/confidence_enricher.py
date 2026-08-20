from pathlib import Path
import json
import zipfile
import xml.etree.ElementTree as ET
from statistics import mean


# ============================================================
# 기본 설정
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

# 현재 실험 데이터 기준 임시 threshold
# 실제 스캔 데이터 평가 후 다시 조정
MIN_CONFIDENCE_THRESHOLD = 0.67


# ============================================================
# XML 유틸
# ============================================================

def clean_tag(tag):
    """
    XML namespace 제거
    """

    if "}" in tag:
        return tag.split("}", 1)[1]

    return tag


def get_confidence(element):
    """
    Audiveris confidence 추출

    ctx-grade가 있으면 우선 사용
    없으면 grade 사용
    """

    ctx_grade = element.attrib.get("ctx-grade")
    grade = element.attrib.get("grade")

    if ctx_grade is not None:
        return float(ctx_grade)

    if grade is not None:
        return float(grade)

    return None


def get_bounds(element):
    """
    Audiveris Inter의 bounds 추출
    """

    for child in element:

        if clean_tag(child.tag) == "bounds":

            x = int(child.attrib.get("x", 0))
            y = int(child.attrib.get("y", 0))
            w = int(child.attrib.get("w", 0))
            h = int(child.attrib.get("h", 0))

            return {
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "centerX": x + (w / 2),
                "centerY": y + (h / 2),
            }

    return None


# ============================================================
# OMR 데이터 추출
# ============================================================

def extract_omr_elements(omr_path):

    omr_path = Path(omr_path)

    if not omr_path.exists():

        raise FileNotFoundError(
            f"OMR 파일을 찾을 수 없습니다: {omr_path}"
        )

    all_elements = []

    with zipfile.ZipFile(
        omr_path,
        "r"
    ) as archive:

        # ----------------------------------------------------
        # sheet XML 검색
        # ----------------------------------------------------

        sheet_files = [
            name
            for name in archive.namelist()
            if (
                name.startswith("sheet#")
                and name.endswith(".xml")
            )
        ]

        if not sheet_files:

            raise RuntimeError(
                "OMR 내부에서 sheet XML을 찾지 못했습니다."
            )

        # ----------------------------------------------------
        # 모든 sheet 분석
        # ----------------------------------------------------

        for sheet_file in sheet_files:

            xml_bytes = archive.read(
                sheet_file
            )

            root = ET.fromstring(
                xml_bytes
            )

            for element in root.iter():

                tag = clean_tag(
                    element.tag
                )

                # 현재 Confidence에서 사용할 요소
                if tag not in {
                    "head",
                    "head-chord",
                    "stem",
                    "rest",
                    "rest-chord",
                    "time-pair",
                    "clef",
                }:
                    continue

                confidence = get_confidence(
                    element
                )

                bounds = get_bounds(
                    element
                )

                # grade가 없는 container 제외
                if confidence is None:
                    continue

                all_elements.append({

                    "tag":
                        tag,

                    "id":
                        element.attrib.get(
                            "id"
                        ),

                    "staff":
                        element.attrib.get(
                            "staff"
                        ),

                    "shape":
                        element.attrib.get(
                            "shape"
                        ),

                    "grade":
                        (
                            float(
                                element.attrib[
                                    "grade"
                                ]
                            )
                            if "grade"
                            in element.attrib
                            else None
                        ),

                    "ctxGrade":
                        (
                            float(
                                element.attrib[
                                    "ctx-grade"
                                ]
                            )
                            if "ctx-grade"
                            in element.attrib
                            else None
                        ),

                    "confidence":
                        confidence,

                    "bounds":
                        bounds,

                    "sheet":
                        sheet_file,
                })

    return all_elements


# ============================================================
# OMR 요소 위치 정렬
# ============================================================

def sort_by_musical_order(elements):
    """
    현재 PoC 방식

    staff 번호
        ↓
    x 좌표
        ↓
    y 좌표

    순서로 정렬
    """

    def sort_key(item):

        staff = item.get(
            "staff"
        )

        try:
            staff_number = int(
                staff
            )

        except (
            TypeError,
            ValueError,
        ):
            staff_number = 9999

        bounds = (
            item.get("bounds")
            or {}
        )

        return (
            staff_number,
            bounds.get(
                "centerX",
                999999
            ),
            bounds.get(
                "centerY",
                999999
            ),
        )

    return sorted(
        elements,
        key=sort_key
    )


# ============================================================
# 가장 가까운 OMR 객체 찾기
# ============================================================

def find_nearest(
    target,
    candidates,
    max_distance=100,
):
    """
    head를 기준으로

    - head-chord
    - stem

    등 가장 가까운 구조 요소 검색
    """

    target_bounds = target.get(
        "bounds"
    )

    if not target_bounds:
        return None

    tx = target_bounds[
        "centerX"
    ]

    ty = target_bounds[
        "centerY"
    ]

    best = None
    best_distance = None

    for candidate in candidates:

        bounds = candidate.get(
            "bounds"
        )

        if not bounds:
            continue

        # 둘 다 staff 정보가 있다면
        # 같은 staff만 비교
        if (
            target.get("staff")
            and candidate.get("staff")
            and target["staff"]
            != candidate["staff"]
        ):
            continue

        cx = bounds[
            "centerX"
        ]

        cy = bounds[
            "centerY"
        ]

        distance = (
            ((tx - cx) ** 2)
            +
            ((ty - cy) ** 2)
        ) ** 0.5

        if (
            best_distance is None
            or distance < best_distance
        ):

            best = candidate
            best_distance = distance

    if (
        best_distance is not None
        and best_distance
        <= max_distance
    ):

        return best

    return None


# ============================================================
# JSON Event 수집
# ============================================================

def collect_json_events(data):
    """
    MusicStructure JSON의

    note / rest event를
    음악 순서대로 수집
    """

    note_events = []
    rest_events = []

    for part_index, part in enumerate(
        data.get("parts", [])
    ):

        for measure in part.get(
            "measures",
            []
        ):

            measure_number = (
                measure.get(
                    "number"
                )
            )

            events = sorted(
                measure.get(
                    "events",
                    []
                ),
                key=lambda event: (
                    event.get(
                        "offset",
                        0
                    ),
                    str(
                        event.get(
                            "voice",
                            1
                        )
                    ),
                )
            )

            for event_index, event in enumerate(
                events
            ):

                reference = {

                    "partIndex":
                        part_index,

                    "measure":
                        measure_number,

                    "eventIndex":
                        event_index,

                    "event":
                        event,
                }

                if event.get(
                    "type"
                ) == "note":

                    note_events.append(
                        reference
                    )

                elif event.get(
                    "type"
                ) == "rest":

                    rest_events.append(
                        reference
                    )

    return (
        note_events,
        rest_events
    )


# ============================================================
# Note Confidence 연결
# ============================================================

def enrich_notes(
    note_events,
    heads,
    head_chords,
    stems,
):

    heads = sort_by_musical_order(
        heads
    )

    print(
        f"JSON Note: "
        f"{len(note_events)} "
        f"/ OMR Head: "
        f"{len(heads)}"
    )

    match_count = min(
        len(note_events),
        len(heads)
    )

    for index in range(
        match_count
    ):

        json_ref = (
            note_events[index]
        )

        event = (
            json_ref["event"]
        )

        head = (
            heads[index]
        )

        # ----------------------------------------------------
        # 가까운 head-chord
        # ----------------------------------------------------

        head_chord = find_nearest(
            head,
            head_chords,
            max_distance=120,
        )

        # ----------------------------------------------------
        # 가까운 stem
        # ----------------------------------------------------

        stem = find_nearest(
            head,
            stems,
            max_distance=120,
        )

        # ----------------------------------------------------
        # Confidence
        # ----------------------------------------------------

        symbol_confidence = (
            head.get(
                "confidence"
            )
        )

        structure_confidence = (
            head_chord.get(
                "confidence"
            )
            if head_chord
            else None
        )

        stem_confidence = (
            stem.get(
                "confidence"
            )
            if stem
            else None
        )

        confidence_values = []

        for value in [

            symbol_confidence,
            structure_confidence,
            stem_confidence,

        ]:

            if value is not None:

                confidence_values.append(
                    value
                )

        # 가장 보수적인 값 사용
        overall = (
            min(
                confidence_values
            )
            if confidence_values
            else None
        )

        # ----------------------------------------------------
        # JSON Event에 추가
        # ----------------------------------------------------

        event[
            "confidence"
        ] = {

            "symbol":
                symbol_confidence,

            "structure":
                structure_confidence,

            "stem":
                stem_confidence,

            "overall":
                overall,

            "source":
                "audiveris_ctx_grade",

            "matchMethod":
                "staff_x_order",

            "omrInterId":
                head.get(
                    "id"
                ),
        }


# ============================================================
# Rest Confidence 연결
# ============================================================

def enrich_rests(
    rest_events,
    rests,
):

    rests = sort_by_musical_order(
        rests
    )

    print(
        f"JSON Rest: "
        f"{len(rest_events)} "
        f"/ OMR Rest: "
        f"{len(rests)}"
    )

    match_count = min(
        len(rest_events),
        len(rests)
    )

    for index in range(
        match_count
    ):

        json_ref = (
            rest_events[index]
        )

        event = (
            json_ref["event"]
        )

        omr_rest = (
            rests[index]
        )

        confidence = (
            omr_rest.get(
                "confidence"
            )
        )

        event[
            "confidence"
        ] = {

            "symbol":
                confidence,

            "overall":
                confidence,

            "source":
                "audiveris_ctx_grade",

            "matchMethod":
                "staff_x_order",

            "omrInterId":
                omr_rest.get(
                    "id"
                ),
        }


# ============================================================
# Measure Confidence 계산
# ============================================================

def calculate_measure_confidence(
    data
):
    """
    각 마디에서

    average
    minimum
    eventCount

    계산
    """

    for part in data.get(
        "parts",
        []
    ):

        for measure in part.get(
            "measures",
            []
        ):

            confidence_values = []

            for event in measure.get(
                "events",
                []
            ):

                confidence = (
                    event.get(
                        "confidence",
                        {}
                    )
                )

                overall = (
                    confidence.get(
                        "overall"
                    )
                )

                if overall is not None:

                    confidence_values.append(
                        overall
                    )

            if confidence_values:

                measure[
                    "confidence"
                ] = {

                    "average":
                        round(
                            mean(
                                confidence_values
                            ),
                            3
                        ),

                    "minimum":
                        round(
                            min(
                                confidence_values
                            ),
                            3
                        ),

                    "eventCount":
                        len(
                            confidence_values
                        ),
                }

            else:

                measure[
                    "confidence"
                ] = None


# ============================================================
# 전체 악보 Confidence 계산
# ============================================================

def calculate_block_confidence(
    data
):

    values = []

    for part in data.get(
        "parts",
        []
    ):

        for measure in part.get(
            "measures",
            []
        ):

            confidence = (
                measure.get(
                    "confidence"
                )
            )

            if not confidence:
                continue

            minimum = (
                confidence.get(
                    "minimum"
                )
            )

            if minimum is not None:

                values.append(
                    minimum
                )

    if not values:
        return None

    return {

        "average":
            round(
                mean(values),
                3
            ),

        "minimum":
            round(
                min(values),
                3
            ),

        "measureCount":
            len(values),
    }


# ============================================================
# 검수 정보 생성
# ============================================================

def build_review_info(
    json_note_count,
    json_rest_count,
    omr_head_count,
    omr_rest_count,
    block_confidence,
):
    """
    검수 정책

    HIGH
    --------------------------------
    OMR Head 수 != JSON Note 수
    또는
    OMR Rest 수 != JSON Rest 수

    MEDIUM
    --------------------------------
    구조 수는 정상이나
    minimum confidence <= threshold

    LOW
    --------------------------------
    구조 정상 +
    confidence 안정적
    """

    reasons = []

    # --------------------------------------------------------
    # 구조 일치 여부
    # --------------------------------------------------------

    note_count_match = (
        json_note_count
        == omr_head_count
    )

    rest_count_match = (
        json_rest_count
        == omr_rest_count
    )

    # --------------------------------------------------------
    # Note mismatch
    # --------------------------------------------------------

    if not note_count_match:

        reasons.append(
            "OMR_HEAD_JSON_NOTE_COUNT_MISMATCH"
        )

    # --------------------------------------------------------
    # Rest mismatch
    # --------------------------------------------------------

    if not rest_count_match:

        reasons.append(
            "OMR_REST_JSON_REST_COUNT_MISMATCH"
        )

    # --------------------------------------------------------
    # 구조 불일치 → HIGH
    # --------------------------------------------------------

    if reasons:

        return {

            "needsReview":
                True,

            "level":
                "HIGH",

            "reasons":
                reasons,

            "threshold":
                MIN_CONFIDENCE_THRESHOLD,
        }

    # --------------------------------------------------------
    # Confidence 자체가 없음
    # --------------------------------------------------------

    if not block_confidence:

        return {

            "needsReview":
                True,

            "level":
                "HIGH",

            "reasons": [
                "CONFIDENCE_NOT_AVAILABLE"
            ],

            "threshold":
                MIN_CONFIDENCE_THRESHOLD,
        }

    # --------------------------------------------------------
    # Minimum Confidence
    # --------------------------------------------------------

    minimum = (
        block_confidence.get(
            "minimum"
        )
    )

    if (
        minimum is not None
        and minimum
        <= MIN_CONFIDENCE_THRESHOLD
    ):

        return {

            "needsReview":
                True,

            "level":
                "MEDIUM",

            "reasons": [
                "LOW_MINIMUM_CONFIDENCE"
            ],

            "threshold":
                MIN_CONFIDENCE_THRESHOLD,
        }

    # --------------------------------------------------------
    # 문제 없음
    # --------------------------------------------------------

    return {

        "needsReview":
            False,

        "level":
            "LOW",

        "reasons":
            [],

        "threshold":
            MIN_CONFIDENCE_THRESHOLD,
    }


# ============================================================
# Confidence Enrichment
# ============================================================

def enrich_confidence(
    json_path,
    omr_path,
    output_path,
):

    json_path = Path(
        json_path
    )

    omr_path = Path(
        omr_path
    )

    output_path = Path(
        output_path
    )

    # --------------------------------------------------------
    # JSON 읽기
    # --------------------------------------------------------

    if not json_path.exists():

        raise FileNotFoundError(
            f"JSON 파일을 찾을 수 없습니다: "
            f"{json_path}"
        )

    with open(
        json_path,
        "r",
        encoding="utf-8"
    ) as file:

        data = json.load(
            file
        )

    # --------------------------------------------------------
    # OMR 요소 추출
    # --------------------------------------------------------

    omr_elements = (
        extract_omr_elements(
            omr_path
        )
    )

    # --------------------------------------------------------
    # Head
    # --------------------------------------------------------

    heads = [
        item
        for item
        in omr_elements
        if item["tag"]
        == "head"
    ]

    # --------------------------------------------------------
    # Head chord
    # --------------------------------------------------------

    head_chords = [
        item
        for item
        in omr_elements
        if item["tag"]
        == "head-chord"
    ]

    # --------------------------------------------------------
    # Stem
    # --------------------------------------------------------

    stems = [
        item
        for item
        in omr_elements
        if item["tag"]
        == "stem"
    ]

    # --------------------------------------------------------
    # Rest
    # --------------------------------------------------------

    rests = [
        item
        for item
        in omr_elements
        if item["tag"]
        == "rest"
    ]

    # --------------------------------------------------------
    # JSON event 수집
    # --------------------------------------------------------

    (
        note_events,
        rest_events
    ) = collect_json_events(
        data
    )

    # --------------------------------------------------------
    # 수량 저장
    # --------------------------------------------------------

    json_note_count = len(
        note_events
    )

    json_rest_count = len(
        rest_events
    )

    omr_head_count = len(
        heads
    )

    omr_rest_count = len(
        rests
    )

    # --------------------------------------------------------
    # Note Confidence 연결
    # --------------------------------------------------------

    enrich_notes(
        note_events,
        heads,
        head_chords,
        stems,
    )

    # --------------------------------------------------------
    # Rest Confidence 연결
    # --------------------------------------------------------

    enrich_rests(
        rest_events,
        rests,
    )

    # --------------------------------------------------------
    # Measure Confidence
    # --------------------------------------------------------

    calculate_measure_confidence(
        data
    )

    # --------------------------------------------------------
    # Block Confidence
    # --------------------------------------------------------

    data[
        "confidence"
    ] = (
        calculate_block_confidence(
            data
        )
    )

    # --------------------------------------------------------
    # OMR ↔ JSON Mapping
    # --------------------------------------------------------

    data[
        "mapping"
    ] = {

        "omrHeadCount":
            omr_head_count,

        "jsonNoteCount":
            json_note_count,

        "noteCountMatch":
            (
                omr_head_count
                == json_note_count
            ),

        "omrRestCount":
            omr_rest_count,

        "jsonRestCount":
            json_rest_count,

        "restCountMatch":
            (
                omr_rest_count
                == json_rest_count
            ),
    }

    # --------------------------------------------------------
    # Review 판정
    # --------------------------------------------------------

    data[
        "review"
    ] = build_review_info(

        json_note_count=
            json_note_count,

        json_rest_count=
            json_rest_count,

        omr_head_count=
            omr_head_count,

        omr_rest_count=
            omr_rest_count,

        block_confidence=
            data.get(
                "confidence"
            ),
    )

    # --------------------------------------------------------
    # 저장
    # --------------------------------------------------------

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        output_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2
        )

    return data


# ============================================================
# 단일 테스트
# ============================================================

if __name__ == "__main__":

    input_json = (
        BASE_DIR
        / "parsed_output"
        / "M01_original.json"
    )

    input_omr = (
        BASE_DIR
        / "audiveris_output"
        / "M01_original.omr"
    )

    output_json = (
        BASE_DIR
        / "confidence_output"
        / "M01_original.json"
    )

    print(
        "=" * 70
    )

    print(
        "Confidence Enricher"
    )

    print(
        "=" * 70
    )

    print(
        "JSON:",
        input_json
    )

    print(
        "OMR :",
        input_omr
    )

    print()

    # --------------------------------------------------------
    # 실행
    # --------------------------------------------------------

    result = enrich_confidence(
        input_json,
        input_omr,
        output_json,
    )

    # --------------------------------------------------------
    # 출력
    # --------------------------------------------------------

    print()

    print(
        "=" * 70
    )

    print(
        "전체 confidence:"
    )

    print(
        result.get(
            "confidence"
        )
    )

    print()

    print(
        "Mapping:"
    )

    print(
        result.get(
            "mapping"
        )
    )

    print()

    print(
        "Review:"
    )

    print(
        result.get(
            "review"
        )
    )

    print()

    print(
        "출력:",
        output_json
    )

    print()

    print(
        "✅ Confidence + Review 연결 완료"
    )