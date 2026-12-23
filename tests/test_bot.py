import hashlib
import hmac
import json
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from src import lookups
from src.app import app
from src.bot.steps import Chat, read_chat, reply
from src.lookups import NotFound, School, SchoolAnswer, StillFetching, StudentAnswer
from src.schemas import SchoolResultsSchema, StudentPerformanceSchema
from src.settings import settings

AZANIA = School("S0101", "AZANIA SECONDARY SCHOOL", None, None)
KIBAHA = School("S0120", "KIBAHA SECONDARY SCHOOL", None, None)
STUDENT = StudentPerformanceSchema.model_validate(
    {
        "index_number": "S0101/0023",
        "sex": "M",
        "aggt": 12,
        "div": "I",
        "average_grade": None,
        "results": [{"name": "HIST", "score": "B"}, {"name": "KISW", "score": "A"}],
    }
)
SECRET = "s" * 40


def ids(messages: list[dict]) -> list[str]:
    last = messages[-1]
    return [choice["id"] for choice in last.get("buttons") or last["items"]]


def summary(exam, year, school, seconds=None):
    found = {s.code: s for s in (AZANIA, KIBAHA)}.get(school)
    if not found:
        raise NotFound("school")
    return SchoolAnswer(found, SchoolResultsSchema.model_construct())


def empty_summary(exam, year, school, seconds=None):
    answer = summary(exam, year, school)
    answer.results.performance = answer.results.metrics = None
    return answer


class BotTests(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()

    def tap(self, button_id):
        return reply("title", button_id, self.chat)

    def say(self, text):
        return reply(text, None, self.chat)

    def test_every_message_fits_whatsapp(self):
        for lang in ("sw", "en"):
            self.chat = Chat(lang=lang)
            for step in ("menu", "result", "exam:result:psle", "exam:compare:csee"):
                for message in self.tap(step):
                    with self.subTest(lang=lang, step=step):
                        self.assertLessEqual(len(message["body"]), 1024)
                        for button in message.get("buttons", []):
                            self.assertLessEqual(len(button["title"]), 20)
                            self.assertNotIn("…", button["title"])
                        for row in message.get("items", []):
                            self.assertLessEqual(len(row["title"]), 24)
                            self.assertNotIn("…", row["title"])

    def test_student_result_from_the_menu(self):
        self.assertIn("exam:result:acsee", ids(self.tap("result")))
        self.assertIn("year:result:acsee:2026", ids(self.tap("exam:result:acsee")))
        self.tap("year:result:acsee:2026")
        answer = StudentAnswer(AZANIA, STUDENT)
        with patch.object(lookups, "student_result", return_value=answer) as look:
            messages = self.say("s0101 23")
        look.assert_called_once_with("acsee", 2026, "S0101", "0023")
        body = messages[0]["body"]
        for expected in ("AZANIA", "S0101/0023", "*I*", "*12*", "KISW: A"):
            self.assertIn(expected, body)
        self.assertIn("get:school:acsee:2026:S0101", ids(messages))

    def test_a_number_typed_first_is_kept_until_exam_and_year_are_known(self):
        exams = ids(self.say("S0101/0023"))
        self.assertNotIn("exam:result:psle", exams)
        self.tap("exam:result:csee")
        with patch.object(lookups, "student_result", side_effect=NotFound("candidate")):
            messages = self.tap("year:result:csee:2025")
        self.assertIn("S0101/0023", messages[0]["body"])
        self.assertIsNone(self.chat.number)

    def test_primary_numbers_need_no_exam(self):
        self.assertIn("year:result:psle:2026", ids(self.say("PS0101198-0001")))

    def test_a_school_name_then_only_the_candidate_number(self):
        self.tap("year:result:csee:2025")
        with patch.object(lookups, "find_schools", return_value=[AZANIA, KIBAHA]):
            self.assertEqual(ids(self.say("azania"))[0], "pick:result:csee:2025:S0101")
        self.tap("pick:result:csee:2025:S0101")
        answer = StudentAnswer(AZANIA, STUDENT)
        with patch.object(lookups, "student_result", return_value=answer) as look:
            self.say("23")
        look.assert_called_once_with("csee", 2025, "S0101", "0023")

    def test_try_again_repeats_the_same_lookup(self):
        self.tap("year:result:csee:2025")
        with patch.object(lookups, "student_result", side_effect=StillFetching) as look:
            retry = ids(self.say("S0101/0023"))[0]
            self.chat = Chat()
            self.assertEqual(ids(self.tap(retry))[0], retry)
        self.assertEqual(look.call_args_list[0], look.call_args_list[1])
        with patch.object(lookups, "find_schools", side_effect=StillFetching) as look:
            self.tap("year:school:csee:2025")
            retry = ids(self.say("st. mary: dodoma"))[0]
            self.tap(retry)
        self.assertEqual(look.call_args.args[2], "st. mary: dodoma")

    def test_compare_two_schools(self):
        self.tap("year:compare:csee:2025")
        self.say("S0101")
        self.assertEqual(self.chat.school, "S0101")
        self.assertIn("shule nyingine", self.say("S0101")[0]["body"])
        with patch.object(lookups, "school_summary", side_effect=empty_summary):
            body = self.say("S0120")[0]["body"]
        self.assertIn("AZANIA", body)
        self.assertIn("KIBAHA", body)

    def test_an_old_button_does_not_reuse_another_questions_school(self):
        self.tap("pick:result:csee:2025:S0101")
        self.tap("pick:compare:csee:2025:S0120")
        self.assertEqual(self.chat.school, "S0120")

    def test_unknown_buttons_and_words_lead_to_the_menu(self):
        for button_id in (
            "x",
            "exam:result:nope",
            "get:result:csee:2025:../x:1",
            "year:school",
        ):
            with self.subTest(button_id):
                self.assertEqual(ids(self.tap(button_id))[0], "result")
        self.assertEqual(ids(self.say("blah"))[0], "result")
        self.assertEqual(ids(self.tap("year:school:csee:1999"))[0][:4], "year")

    def test_language_is_remembered(self):
        self.tap("lang:en")
        self.assertIn("Which exam", self.tap("school")[0]["body"])

    def test_a_chat_from_outside_is_not_trusted(self):
        chat = read_chat(
            {"lang": "fr", "exam": "csee", "year": 1999, "school": "../etc"}
        )
        self.assertEqual(chat, Chat(exam="csee"))
        self.assertEqual(read_chat("nonsense"), Chat())


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        patcher = patch.object(settings, "SARUFI_SIGNING_SECRET", SECRET)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, body, secret=SECRET, at=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        stamp = str(int(at or time.time()))
        digest = hmac.new(
            secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256
        ).hexdigest()
        header = {"X-Sarufi-Signature": f"t={stamp},v1={digest}"}
        return self.client.post("/bot", content=raw, headers=header)

    def test_signed_messages_are_answered(self):
        message = {"type": "button", "text": "Shule", "button_id": "school"}
        response = self.post({"message": message, "variables": {"chat": {}}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["chat"]["service"], "school")
        self.assertEqual(response.json()["messages"][0]["type"], "list")

    def test_others_are_refused(self):
        body = {"message": {"type": "text", "text": "hi"}}
        self.assertEqual(self.client.post("/bot", json=body).status_code, 401)
        self.assertEqual(self.post(body, secret="x" * 40).status_code, 401)
        self.assertEqual(self.post(body, at=time.time() - 600).status_code, 401)
        self.assertEqual(self.post(b"[]").status_code, 400)
        self.assertEqual(self.post(b" " * 70_000).status_code, 413)
        with patch.object(settings, "SARUFI_SIGNING_SECRET", None):
            self.assertEqual(self.post(body).status_code, 503)


if __name__ == "__main__":
    unittest.main()
