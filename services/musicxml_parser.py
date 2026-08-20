from pathlib import Path
import json

from music21 import (
    converter,
    note,
    chord,
    meter,
    key,
    tempo,
    stream,
    dynamics,
    expressions,
)


class MusicXMLParser:

    def __init__(self, input_path):
        self.input_path = Path(input_path)

        if not self.input_path.exists():
            raise FileNotFoundError(
                f"MusicXML 파일을 찾을 수 없습니다: {self.input_path}"
            )

        self.score = converter.parse(self.input_path)

    # =========================================================
    # Metadata
    # =========================================================

    def _extract_metadata(self):

        metadata = self.score.metadata

        title = None
        composer = None

        if metadata is not None:
            title = metadata.title
            composer = metadata.composer

        # -----------------------------------------
        # Time Signature
        # -----------------------------------------

        time_signatures = list(
            self.score.recurse().getElementsByClass(
                meter.TimeSignature
            )
        )

        time_signature = None

        if time_signatures:
            time_signature = time_signatures[0].ratioString

        # -----------------------------------------
        # Key Signature
        # -----------------------------------------

        key_signatures = list(
            self.score.recurse().getElementsByClass(
                key.KeySignature
            )
        )

        key_signature = None

        if key_signatures:
            key_signature = key_signatures[0].sharps

        # -----------------------------------------
        # Tempo
        # -----------------------------------------

        tempo_marks = list(
            self.score.recurse().getElementsByClass(
                tempo.MetronomeMark
            )
        )

        tempo_value = None

        if tempo_marks:
            if tempo_marks[0].number is not None:
                tempo_value = float(tempo_marks[0].number)

        return {
            "title": title or self.input_path.stem,
            "composer": composer,
            "keySignature": key_signature,
            "timeSignature": time_signature,
            "tempo": tempo_value,
        }

    # =========================================================
    # Pitch
    # =========================================================

    def _extract_pitch(self, pitch):

        alter = 0

        if pitch.accidental is not None:
            alter = pitch.accidental.alter

        return {
            "step": pitch.step,
            "alter": alter,
            "octave": pitch.octave,
            "name": pitch.nameWithOctave,
            "midi": pitch.midi,
        }

    # =========================================================
    # Voice
    # =========================================================

    def _extract_voice(self, element):

        voice = element.getContextByClass(stream.Voice)

        if voice is None:
            return 1

        if voice.id is None:
            return 1

        try:
            return int(voice.id)
        except (ValueError, TypeError):
            return str(voice.id)

    # =========================================================
    # Tie
    # =========================================================

    def _extract_tie(self, element):

        if not hasattr(element, "tie"):
            return None

        if element.tie is None:
            return None

        return element.tie.type

    # =========================================================
    # Slur
    # =========================================================

    def _extract_slur(self, element):

        slurs = []

        try:
            spanners = element.getSpannerSites()

            for spanner in spanners:

                if spanner.__class__.__name__ == "Slur":
                    slurs.append("slur")

        except Exception:
            pass

        return slurs

    # =========================================================
    # Articulation
    # =========================================================

    def _extract_articulations(self, element):

        if not hasattr(element, "articulations"):
            return []

        return [
            articulation.__class__.__name__
            for articulation in element.articulations
        ]

    # =========================================================
    # Dynamics
    # =========================================================

    def _extract_dynamic(self, element):

        dynamic = element.getContextByClass(
            dynamics.Dynamic
        )

        if dynamic is None:
            return None

        return dynamic.value

    # =========================================================
    # Note
    # =========================================================

    def _parse_note(self, element, measure):

        return {
            "type": "note",

            "offset": round(
                float(
                    element.getOffsetInHierarchy(measure)
                ),
                3,
            ),

            "voice": self._extract_voice(element),

            "pitch": self._extract_pitch(
                element.pitch
            ),

            "duration": {
                "quarterLength": float(
                    element.duration.quarterLength
                ),
                "type": element.duration.type,
                "dots": element.duration.dots,
            },

            "rest": False,
            "chord": False,

            "tie": self._extract_tie(element),

            "slur": self._extract_slur(element),

            "articulations":
                self._extract_articulations(element),

            "dynamic":
                self._extract_dynamic(element),
        }

    # =========================================================
    # Rest
    # =========================================================

    def _parse_rest(self, element, measure):

        return {
            "type": "rest",

            "offset": round(
                float(
                    element.getOffsetInHierarchy(measure)
                ),
                3,
            ),

            "voice": self._extract_voice(element),

            "pitch": None,

            "duration": {
                "quarterLength": float(
                    element.duration.quarterLength
                ),
                "type": element.duration.type,
                "dots": element.duration.dots,
            },

            "rest": True,
            "chord": False,

            "tie": None,
            "slur": [],

            "articulations": [],
            "dynamic": None,
        }

    # =========================================================
    # Chord
    # =========================================================

    def _parse_chord(self, element, measure):

        pitches = [
            self._extract_pitch(pitch)
            for pitch in element.pitches
        ]

        return {
            "type": "chord",

            "offset": round(
                float(
                    element.getOffsetInHierarchy(measure)
                ),
                3,
            ),

            "voice": self._extract_voice(element),

            "pitches": pitches,

            "duration": {
                "quarterLength": float(
                    element.duration.quarterLength
                ),
                "type": element.duration.type,
                "dots": element.duration.dots,
            },

            "rest": False,
            "chord": True,

            "tie": None,

            "slur": self._extract_slur(element),

            "articulations":
                self._extract_articulations(element),

            "dynamic":
                self._extract_dynamic(element),
        }

    # =========================================================
    # Barline / Repeat
    # =========================================================

    def _extract_barline(self, measure):

        result = {
            "left": None,
            "right": None,
            "repeat": None,
        }

        if measure.leftBarline is not None:

            result["left"] = (
                measure.leftBarline.type
            )

            if (
                measure.leftBarline.__class__.__name__
                == "Repeat"
            ):
                result["repeat"] = {
                    "direction":
                        measure.leftBarline.direction,
                    "times":
                        measure.leftBarline.times,
                }

        if measure.rightBarline is not None:

            result["right"] = (
                measure.rightBarline.type
            )

            if (
                measure.rightBarline.__class__.__name__
                == "Repeat"
            ):
                result["repeat"] = {
                    "direction":
                        measure.rightBarline.direction,
                    "times":
                        measure.rightBarline.times,
                }

        return result

    # =========================================================
    # Measure
    # =========================================================

    def _parse_measure(self, measure):

        events = []

        for element in measure.recurse():

            if isinstance(element, note.Note):

                events.append(
                    self._parse_note(
                        element,
                        measure,
                    )
                )

            elif isinstance(element, note.Rest):

                events.append(
                    self._parse_rest(
                        element,
                        measure,
                    )
                )

            elif isinstance(element, chord.Chord):

                events.append(
                    self._parse_chord(
                        element,
                        measure,
                    )
                )

        # offset 기준 정렬
        events.sort(
            key=lambda event: (
                event["offset"],
                str(event["voice"]),
            )
        )

        # -----------------------------------------
        # 해당 마디 Time Signature
        # -----------------------------------------

        time_signature = None

        ts = measure.getTimeSignatures()

        if ts:
            time_signature = ts[0].ratioString

        # -----------------------------------------
        # 해당 마디 Key Signature
        # -----------------------------------------

        key_signature = None

        keys = list(
            measure.getElementsByClass(
                key.KeySignature
            )
        )

        if keys:
            key_signature = keys[0].sharps

        return {
            "number": measure.number,

            "timeSignature":
                time_signature,

            "keySignature":
                key_signature,

            "barline":
                self._extract_barline(
                    measure
                ),

            "events": events,
        }

    # =========================================================
    # Part
    # =========================================================

    def _parse_part(self, part, index):

        part_name = part.partName

        if part_name is None:
            part_name = f"Part {index + 1}"

        part_id = part.id

        if part_id is None:
            part_id = f"P{index + 1}"

        measures = []

        for measure in part.getElementsByClass(
            stream.Measure
        ):

            measures.append(
                self._parse_measure(
                    measure
                )
            )

        return {
            "id": str(part_id),
            "name": part_name,
            "measures": measures,
        }

    # =========================================================
    # Parse
    # =========================================================

    def parse(self):

        parts = []

        score_parts = list(
            self.score.parts
        )

        # Part가 없는 MusicXML 대응
        if not score_parts:
            score_parts = [self.score]

        for index, part in enumerate(
            score_parts
        ):

            parts.append(
                self._parse_part(
                    part,
                    index,
                )
            )

        return {
            "source": {
                "fileName":
                    self.input_path.name,

                "format": "MusicXML",
            },

            "metadata":
                self._extract_metadata(),

            "parts": parts,
        }

    # =========================================================
    # JSON 저장
    # =========================================================

    def save_json(self, output_path):

        output_path = Path(output_path)

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        data = self.parse()

        with open(
            output_path,
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2,
            )

        return data


# =============================================================
# 직접 실행 테스트
# =============================================================

if __name__ == "__main__":

    BASE_DIR = (
        Path(__file__)
        .resolve()
        .parent
        .parent
    )

    input_file = (
        BASE_DIR
        / "audiveris_output"
        / "M01_original.mxl"
    )

    output_file = (
        BASE_DIR
        / "parsed_output"
        / "M01_original.json"
    )

    print("=" * 60)
    print("MusicXML Parser")
    print("=" * 60)

    print(
        "입력:",
        input_file,
    )

    parser = MusicXMLParser(
        input_file
    )

    result = parser.save_json(
        output_file
    )

    print(
        "출력:",
        output_file,
    )

    print()
    print("Metadata:")
    print(
        json.dumps(
            result["metadata"],
            ensure_ascii=False,
            indent=2,
        )
    )

    print()
    print(
        "Part 개수:",
        len(result["parts"]),
    )

    measure_count = sum(
        len(part["measures"])
        for part in result["parts"]
    )

    print(
        "Measure 개수:",
        measure_count,
    )

    event_count = sum(
        len(measure["events"])
        for part in result["parts"]
        for measure in part["measures"]
    )

    print(
        "Event 개수:",
        event_count,
    )

    print()
    print("✅ MusicXML → JSON 변환 완료")