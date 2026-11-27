"""How `media prepare` reads: the files to put up with their two steps, and the JSON of the same."""

from __future__ import annotations

import json

import pytest
from fal_ledger_docs import NOON
from fal_upload_records_docs import FILE_URL, OTHER_URL, sha
from falkit.media_cut import PreparedMedia
from falkit.media_prepare import FormUse, PendingUpload, Preparation, RecordedUse
from falkit.media_render import prepared_document, prepared_text, problems_text
from falkit.upload_records import FileOrigin, PreparedRecord, TailOrigin

FOLDER = "/home/user/fal-media/media"
PLATE_USE = FormUse("shot", "input/image_urls[0]", "@file:plate.png")
OTHER_USE = FormUse("shot", "input/image_urls[1]", "@file:other.png")
TAIL_USE = FormUse("next", "input/video_urls[0]", "@tail:clip:3")
NOTICE = (
    "the file is public: anyone who has its address can download it, "
    "and fal documents no expiry for a prepared upload"
)
ONE_FILE = (
    "request shot: 1 file(s) to upload\n"
    "\n"
    f"file      {FOLDER}/file-1a2b3c4d5e6f.png\n"
    f"          1200 bytes, image/png, sha256 {sha('plate copy')}\n"
    "          for @file:plate.png (input/image_urls[0])\n"
    'step 1    MCP upload_file: {"prepare_upload": true, "file_name": "file-1a2b3c4d5e6f.png", '
    '"file_size": 1200}\n'
    f"step 2    falkit upload {FOLDER}/file-1a2b3c4d5e6f.png --url UPLOAD_URL --file-url FILE_URL\n"
    "          UPLOAD_URL is the upload_url of that answer, and it stays private\n"
    "          FILE_URL is its file_url; pass each returned header as --header 'NAME: VALUE'\n"
    "\n"
    f"public    {NOTICE}\n"
    "then      once every file is up: falkit plan next plan.json\n"
)


def made(
    name: str = "file-1a2b3c4d5e6f.png",
    label: str = "plate copy",
    size: int = 1200,
    notes: tuple[str, ...] = (),
) -> PreparedMedia:
    origin = FileOrigin("/work/plate.png", sha("plate"))
    return PreparedMedia(PreparedRecord(sha(label), size, f"{FOLDER}/{name}", origin), notes)


def upload(*uses: FormUse, **fields: object) -> PendingUpload:
    return PendingUpload(made(**fields), uses or (PLATE_USE,))  # type: ignore[arg-type]


def result(
    *pending: PendingUpload,
    recorded: tuple[RecordedUse, ...] = (),
    problems: tuple[str, ...] = (),
    request: str = "shot",
) -> Preparation:
    return Preparation(request, pending, recorded, problems)


class TestTheFilesToPutUp:
    def test_a_file_comes_with_what_it_is_what_it_is_for_and_the_two_steps(self) -> None:
        assert prepared_text("plan.json", result(upload())) == ONE_FILE

    def test_the_whole_hash_is_shown_and_not_a_start_of_it(self) -> None:
        shown = prepared_text("plan.json", result(upload()))

        assert sha("plate copy") in shown
        assert len(sha("plate copy")) == 64

    def test_every_form_a_file_stands_for_is_named_with_its_place(self) -> None:
        shown = prepared_text("plan.json", result(upload(PLATE_USE, OTHER_USE)))

        both = "@file:plate.png (input/image_urls[0]); @file:other.png (input/image_urls[1])"
        assert f"          for {both}\n" in shown

    def test_two_files_are_two_blocks_apart_from_each_other(self) -> None:
        both = result(upload(), upload(OTHER_USE, name="file-ffffffffffff.jpg", label="other"))

        shown = prepared_text("plan.json", both)

        assert shown.startswith("request shot: 2 file(s) to upload\n\nfile      ")
        assert shown.count("\nfile      ") == 2
        assert shown.count("\n\n") == 3

    def test_a_note_about_a_file_stands_under_its_steps(self) -> None:
        shown = prepared_text("plan.json", result(upload(notes=("'a.gif' is sent as it is",))))

        assert "\nnote      'a.gif' is sent as it is\n\npublic" in shown

    @pytest.mark.parametrize(
        ("name", "content_type"),
        [
            ("tail-1a2b3c4d5e6f-3s.mp4", "video/mp4"),
            ("a.gif", "image/gif"),
            ("song.MP3", "audio/mpeg"),
            ("plate", "application/octet-stream"),
        ],
    )
    def test_the_type_is_the_one_the_name_suggests(self, name: str, content_type: str) -> None:
        shown = prepared_text("plan.json", result(upload(name=name)))

        assert f"          1200 bytes, {content_type}, sha256 " in shown

    def test_a_path_with_a_space_is_one_word_of_the_command_and_a_name_one_value_of_the_call(
        self,
    ) -> None:
        shown = prepared_text("plan.json", result(upload(name="my plate.png")))

        assert f"falkit upload '{FOLDER}/my plate.png' --url UPLOAD_URL" in shown
        assert '"file_name": "my plate.png"' in shown

    def test_the_addresses_are_the_words_of_the_command_and_never_real_ones(self) -> None:
        shown = prepared_text("plan.json", result(upload()))

        assert "--url UPLOAD_URL --file-url FILE_URL\n" in shown
        assert "https://" not in shown

    def test_the_notice_that_the_file_will_be_public_is_given(self) -> None:
        assert f"\npublic    {NOTICE}\n" in prepared_text("plan.json", result(upload()))

    def test_control_characters_of_a_name_cannot_steer_the_terminal(self) -> None:
        shown = prepared_text("plan.json", result(upload(name="a\x1b[31mred.png")))

        assert "\x1b" not in shown
        assert "a?[31mred.png" in shown
        assert '"file_name": "a\\u001b[31mred.png"' in shown


class TestWhatIsUpAlready:
    def test_a_form_that_is_up_is_listed_with_its_address_after_the_files(self) -> None:
        up = RecordedUse(OTHER_USE, FILE_URL)

        shown = prepared_text("plan.json", result(upload(), recorded=(up,)))

        assert f"\nrecorded  @file:other.png (input/image_urls[1]) is {FILE_URL}\npublic" in shown

    def test_an_upload_with_a_known_moment_is_listed_with_it_and_its_age(self) -> None:
        up = RecordedUse(PLATE_USE, FILE_URL, NOON, 4.5 * 86400)

        shown = prepared_text("plan.json", result(recorded=(up,)))

        assert (
            f"recorded  @file:plate.png (input/image_urls[0]) is {FILE_URL}, "
            "uploaded 2026-10-24T12:00:00Z (4 d 12 h ago)\n"
        ) in shown

    def test_a_request_whose_forms_are_all_up_has_nothing_to_upload_and_goes_on(self) -> None:
        up = (RecordedUse(PLATE_USE, FILE_URL), RecordedUse(OTHER_USE, OTHER_URL))

        shown = prepared_text("plan.json", result(recorded=up))

        assert shown == (
            "request shot: every local file is already uploaded\n"
            "\n"
            f"recorded  @file:plate.png (input/image_urls[0]) is {FILE_URL}\n"
            f"recorded  @file:other.png (input/image_urls[1]) is {OTHER_URL}\n"
            "then      falkit plan next plan.json\n"
        )

    def test_a_request_that_names_no_local_media_says_so(self) -> None:
        shown = prepared_text("plan.json", result(request="clip"))

        assert shown == "request clip names no local media, so there is nothing to prepare\n"


class TestWhatStoppedTheRequest:
    def test_the_problems_are_counted_and_listed_below_the_plan(self) -> None:
        stopped = result(problems=('shot: input/image_urls[0] holds "x", but it is gone',))

        assert problems_text("plan.json", stopped) == (
            "plan.json: 1 problem(s) in the media of request shot\n"
            '  shot: input/image_urls[0] holds "x", but it is gone\n'
        )

    def test_text_that_came_from_data_is_made_printable(self) -> None:
        stopped = result(problems=("shot: \x1b[31m red",), request="s\x07hot")

        shown = problems_text("my\nplan.json", stopped)

        assert (
            shown == "my plan.json: 1 problem(s) in the media of request s?hot\n  shot: ?[31m red\n"
        )

    def test_a_request_with_only_problems_has_no_file_text_at_all(self) -> None:
        assert prepared_text("plan.json", result(problems=("shot: a problem",))) == ""

    def test_files_that_could_be_made_are_still_shown_but_nothing_says_to_go_on(self) -> None:
        shown = prepared_text("plan.json", result(upload(), problems=("shot: a problem",)))

        assert shown.startswith("request shot: 1 file(s) to upload\n")
        assert "\nthen" not in shown

    def test_forms_that_are_up_do_not_make_the_request_ready_while_problems_remain(self) -> None:
        up = (RecordedUse(PLATE_USE, FILE_URL),)

        shown = prepared_text("plan.json", result(recorded=up, problems=("shot: a problem",)))

        assert shown.startswith("request shot: no file can go up until its problems are mended\n")
        assert "\nthen" not in shown


class TestTheDocument:
    def test_a_file_is_described_for_a_program_with_the_exact_call_and_command(self) -> None:
        document = prepared_document("plan.json", result(upload(notes=("careful",))))

        assert document == {
            "plan": "plan.json",
            "request": "shot",
            "ok": True,
            "uploads": [
                {
                    "path": f"{FOLDER}/file-1a2b3c4d5e6f.png",
                    "file_name": "file-1a2b3c4d5e6f.png",
                    "bytes": 1200,
                    "content_type": "image/png",
                    "sha256": sha("plate copy"),
                    "uses": [
                        {
                            "request": "shot",
                            "input": "input/image_urls[0]",
                            "form": "@file:plate.png",
                        }
                    ],
                    "notes": ["careful"],
                    "upload_file": {
                        "prepare_upload": True,
                        "file_name": "file-1a2b3c4d5e6f.png",
                        "file_size": 1200,
                    },
                    "upload_command": (
                        f"falkit upload {FOLDER}/file-1a2b3c4d5e6f.png "
                        "--url UPLOAD_URL --file-url FILE_URL"
                    ),
                }
            ],
            "recorded": [],
            "problems": [],
            "notice": NOTICE,
        }

    def test_forms_that_are_up_are_listed_with_their_addresses(self) -> None:
        up = (RecordedUse(TAIL_USE, FILE_URL),)

        document = prepared_document("plan.json", result(recorded=up, request="next"))

        assert document["recorded"] == [
            {
                "request": "next",
                "input": "input/video_urls[0]",
                "form": "@tail:clip:3",
                "url": FILE_URL,
            }
        ]

    def test_an_upload_with_a_known_moment_has_it_and_its_age_in_seconds(self) -> None:
        up = (RecordedUse(TAIL_USE, FILE_URL, NOON, 90061.6),)

        document = prepared_document("plan.json", result(recorded=up, request="next"))

        assert document["recorded"] == [
            {
                "request": "next",
                "input": "input/video_urls[0]",
                "form": "@tail:clip:3",
                "url": FILE_URL,
                "uploaded_at": "2026-10-24T12:00:00Z",
                "age_s": 90062,
            }
        ]
        assert (document["uploads"], document["notice"], document["ok"]) == ([], None, True)

    def test_a_request_with_problems_is_not_ok_and_says_what_they_are(self) -> None:
        document = prepared_document("plan.json", result(problems=("shot: a problem",)))

        assert (document["ok"], document["problems"]) == (False, ["shot: a problem"])

    def test_the_path_and_the_name_are_given_exactly_whatever_they_hold(self) -> None:
        name = "two  spaces\x1b.png"

        document = prepared_document("plan.json", result(upload(name=name)))

        uploads = document["uploads"]
        assert isinstance(uploads, list)
        assert (uploads[0]["path"], uploads[0]["file_name"]) == (f"{FOLDER}/{name}", name)
        assert json.loads(json.dumps(document)) == document

    def test_a_tail_is_described_like_a_file(self) -> None:
        origin = TailOrigin("clip", 3.0, sha("clip output"))
        tail = PreparedMedia(PreparedRecord(sha("tail"), 4096, f"{FOLDER}/tail-1.mp4", origin))

        document = prepared_document("plan.json", result(PendingUpload(tail, (TAIL_USE,))))

        uploads = document["uploads"]
        assert isinstance(uploads, list)
        assert uploads[0]["content_type"] == "video/mp4"
        assert uploads[0]["uses"] == [
            {"request": "next", "input": "input/video_urls[0]", "form": "@tail:clip:3"}
        ]
