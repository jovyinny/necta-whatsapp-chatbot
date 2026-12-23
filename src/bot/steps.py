"""The conversation: one message in, native messages and the updated chat out.

Button ids carry their whole choice, such as year:result:csee:2025, so an old
button still works and nothing about a chat is stored here.
"""

import re
from collections.abc import Callable

from pydantic import BaseModel, ValidationError

from src import lookups
from src.bot.messages import buttons, clean, rows
from src.bot.texts import EN, EXAM_NAMES, SW, say
from src.lookups import NectaUnavailable, NotFound, StillFetching
from src.results_catalog import EXAMS

SERVICES = ("result", "school", "compare")
MENU_WORDS = {
    *("menu", "mwanzo", "anza", "start", "cancel", "ghairi", "hi", "hello", "hey"),
    *("habari", "mambo", "hujambo", "salamu", "help", "msaada"),
}
MATCHES = 10
SEARCH_LENGTH = 60
# Two schools share the time one answer gets.
COMPARE_SECONDS = 2.5


class Chat(BaseModel):
    """What the channel keeps between messages and sends back each time."""

    lang: str = SW
    service: str | None = None
    exam: str | None = None
    year: int | None = None
    school: str | None = None  # Chosen school, or the first of two to compare.
    number: str | None = None  # Typed before its exam and year were known.


def read_chat(value) -> Chat:
    """Anything unknown or out of date is dropped rather than trusted."""
    try:
        chat = Chat.model_validate(value or {})
    except ValidationError:
        return Chat()
    if chat.lang not in (SW, EN):
        chat.lang = SW
    if chat.service not in SERVICES:
        chat.service = None
    if chat.exam not in EXAMS:
        chat.exam = None
    if chat.exam is None or chat.year not in EXAMS[chat.exam]["years"]:
        chat.year = None
    if chat.school and not lookups.parse_number(chat.school):
        chat.school = None
    if chat.number and not lookups.parse_number(chat.number):
        chat.number = None
    return chat


def reply(text: str, button_id: str | None, chat: Chat) -> list[dict]:
    """Answer one message. `chat` is updated in place."""
    if button_id:
        return _tapped(button_id, chat)
    return _typed(text.strip(), chat)


# What was tapped


def _tapped(button_id: str, chat: Chat) -> list[dict]:
    action, *parts = button_id.split(":")
    if action in SERVICES and not parts:
        return _begin(action, chat)
    if action == "lang" and parts and parts[0] in (SW, EN):
        chat.lang = parts[0]
        return _menu(chat)
    if action not in ("exam", "year", "pick", "get", "find") or len(parts) < 2:
        return _menu(chat)

    service, exam, *rest = parts
    if service not in SERVICES or exam not in EXAMS:
        return _menu(chat)
    if (service, exam) != (chat.service, chat.exam):
        chat.school = None  # An old button from another question.
    chat.service, chat.exam = service, exam
    if action == "exam":
        chat.year = None
        return _ask_next(chat)
    if not rest or not rest[0].isdigit() or int(rest[0]) not in EXAMS[exam]["years"]:
        return _ask_year(chat)
    chat.year, rest = int(rest[0]), rest[1:]
    if action == "year":
        return _ask_next(chat)
    if action == "find" and rest:
        return _find(":".join(rest), chat)
    if not rest or not all(re.fullmatch(r"(PS|S|P)?\d{4,7}", part) for part in rest):
        return _menu(chat)
    if action == "pick":
        return _school_chosen(rest[0], chat)
    if service == "result" and len(rest) == 2:
        return _result(rest[0], rest[1], chat)
    if service == "compare" and len(rest) == 2:
        return _compare(rest[0], rest[1], chat)
    return _school(rest[0], chat)


# What was typed


def _typed(text: str, chat: Chat) -> list[dict]:
    word = text.lower().strip(" .!?")
    if not word or word in MENU_WORDS:
        return _menu(chat)
    if word in ("english", "kiswahili", "swahili"):
        chat.lang = EN if word == "english" else SW
        return _menu(chat)

    number = lookups.parse_number(text)
    if number:
        if number.candidate:
            chat.service = "result"
        elif not chat.service:
            chat.service = "school"
        if number.year:
            chat.year = number.year
        chat.number = _write(number)
        return _ask_next(chat)

    if not chat.service:
        return _menu(chat, "not_understood")
    if not (chat.exam and chat.year):
        return _ask_next(chat)
    if chat.service == "result" and chat.school and re.fullmatch(r"\d{1,4}", text):
        return _result(chat.school, text.zfill(4), chat)
    return _find(text, chat)


def _write(number: lookups.CandidateNumber) -> str:
    return number.school + (f"/{number.candidate}" if number.candidate else "")


def _fits(exam: str, school: str) -> bool:
    return school.startswith("PS") == (exam == "psle")


# Asking


def _menu(chat: Chat, greeting: str = "welcome") -> list[dict]:
    lang = chat.lang
    chat.service = chat.exam = chat.year = chat.school = chat.number = None
    other = EN if lang == SW else SW
    choices = [(s, say(s, lang), say(f"{s}_note", lang)) for s in SERVICES]
    choices.append((f"lang:{other}", say("language", lang), say("language_note", lang)))
    return [rows(say(greeting, lang), say("choose", lang), choices)]


def _begin(service: str, chat: Chat) -> list[dict]:
    chat.service = service
    chat.exam = chat.year = chat.school = chat.number = None
    return _ask_exam(chat)


def _ask_next(chat: Chat) -> list[dict]:
    """Ask for whatever is still missing, or act on a number typed earlier."""
    number = lookups.parse_number(chat.number) if chat.number else None
    if number and chat.exam and not _fits(chat.exam, number.school):
        chat.exam = chat.year = None
        if not number.school.startswith("PS"):
            return _ask_exam(chat, say("wrong_exam", chat.lang, number=chat.number))
    if number and number.school.startswith("PS"):
        chat.exam = "psle"
    if not chat.exam:
        return _ask_exam(chat)
    if chat.year not in EXAMS[chat.exam]["years"]:
        return _ask_year(chat)
    if number:
        chat.number = None
        if number.candidate:
            return _result(number.school, number.candidate, chat)
        return _school_chosen(number.school, chat)

    key = {"result": "ask_number", "school": "ask_school", "compare": "ask_first"}
    example = "PS0101198-0001" if chat.exam == "psle" else "S0101/0023"
    chat.school = None
    return [_text(key[chat.service], chat, example=example)]


def _ask_exam(chat: Chat, body: str | None = None) -> list[dict]:
    lang = chat.lang
    held = lookups.parse_number(chat.number) if chat.number else None
    choices = [
        (f"exam:{chat.service}:{exam}", names[lang], "")
        for exam, names in EXAM_NAMES.items()
        if not held or _fits(exam, held.school)
    ]
    return [rows(body or say("ask_exam", lang), say("choose", lang), choices)]


def _ask_year(chat: Chat) -> list[dict]:
    chat.year = None
    years = sorted(EXAMS[chat.exam]["years"], reverse=True)
    choices = [(f"year:{chat.service}:{chat.exam}:{y}", str(y)) for y in years]
    body = say("ask_year", chat.lang, exam=EXAM_NAMES[chat.exam][chat.lang])
    if len(choices) <= 3:
        return [buttons(body, *choices)]
    return [
        rows(body, say("choose", chat.lang), [(id, title, "") for id, title in choices])
    ]


def _school_chosen(school: str, chat: Chat) -> list[dict]:
    if chat.service == "school":
        return _school(school, chat)
    if chat.service == "compare" and chat.school:
        if chat.school == school:
            return [_text("same_school", chat)]
        return _compare(chat.school, school, chat)
    chat.school = school
    key = "ask_second" if chat.service == "compare" else "ask_candidate"
    return [_text(key, chat, school=school)]


# Looking up


def _look_up(chat: Chat, retry: str, work: Callable[[], list[dict]]) -> list[dict]:
    menu = ("menu", say("menu", chat.lang))
    try:
        return work()
    except (StillFetching, NectaUnavailable) as error:
        key = "fetching" if isinstance(error, StillFetching) else "unavailable"
        again = (retry, say("retry", chat.lang))
        return [buttons(say(key, chat.lang), again, menu)]


def _find(text: str, chat: Chat) -> list[dict]:
    text = clean(text)[:SEARCH_LENGTH]
    scope = f"{chat.service}:{chat.exam}:{chat.year}"

    def work():
        found = lookups.find_schools(chat.exam, chat.year, text, MATCHES)
        if not found:
            return [_text("no_match", chat)]
        choices = [
            (
                f"pick:{scope}:{s.code}",
                s.name,
                # Long names are cut in the title, so the note repeats them.
                ", ".join(filter(None, (s.code, s.district, s.region)))
                if len(s.name) <= 24
                else f"{s.code}, {s.name}",
            )
            for s in found
        ]
        return [rows(say("matches", chat.lang), say("choose", chat.lang), choices)]

    return _look_up(chat, f"find:{scope}:{text}", work)


def _result(school: str, candidate: str, chat: Chat) -> list[dict]:
    lang, exam, year = chat.lang, chat.exam, chat.year
    chat.school = None
    number = f"{school}{'-' if exam == 'psle' else '/'}{candidate}"
    scope = f"{exam}:{year}"

    def work():
        try:
            answer = lookups.student_result(exam, year, school, candidate)
        except NotFound as missing:
            key = "no_school" if missing.what == "school" else "no_candidate"
            return [_text(key, chat, school=school, number=number)]
        student = answer.student
        sex = say(student.sex, lang) if student.sex in ("F", "M") else student.sex
        facts = [f"{say('number', lang)}: {number}", f"{say('sex', lang)}: {sex}"]
        if student.average_grade:
            facts.append(f"{say('average', lang)}: *{student.average_grade}*")
        if student.div:
            facts.append(f"{say('division', lang)}: *{student.div}*")
        if student.aggt is not None:
            facts.append(f"{say('points', lang)}: *{student.aggt}*")
        title = say("result_title", lang, exam=exam.upper(), year=year)
        body = "\n".join(
            [
                f"*{title}*",
                answer.school.name,
                *facts,
                "",
                *(f"{subject.name}: {subject.score}" for subject in student.results),
                "",
                f"_{say('source', lang)}_",
            ]
        )
        return [
            buttons(
                body,
                (f"year:result:{scope}", say("another", lang)),
                (f"get:school:{scope}:{school}", say("this_school", lang)),
                ("menu", say("menu", lang)),
            )
        ]

    return _look_up(chat, f"get:result:{scope}:{school}:{candidate}", work)


def _school(school: str, chat: Chat) -> list[dict]:
    lang, exam, year = chat.lang, chat.exam, chat.year
    scope = f"{exam}:{year}"
    chat.school = None

    def work():
        try:
            answer = lookups.school_summary(exam, year, school)
        except NotFound:
            return [_text("no_school", chat, school=school)]
        title = say("school_title", lang, exam=exam.upper(), year=year)
        lines = [f"*{title}*", *_school_lines(answer, chat), "", _source(lang)]
        return [
            buttons(
                "\n".join(lines),
                (f"pick:compare:{scope}:{school}", say("compare_this", lang)),
                (f"year:school:{scope}", say("other_school", lang)),
                ("menu", say("menu", lang)),
            )
        ]

    return _look_up(chat, f"get:school:{scope}:{school}", work)


def _compare(first: str, second: str, chat: Chat) -> list[dict]:
    lang, exam, year = chat.lang, chat.exam, chat.year
    scope = f"{exam}:{year}"
    chat.school = None

    def work():
        answers, waiting = [], None
        for school in (first, second):
            try:
                answers.append(
                    lookups.school_summary(exam, year, school, COMPARE_SECONDS)
                )
            except NotFound:
                return [_text("no_school", chat, school=school)]
            except StillFetching as error:
                waiting = error  # Both are asked for before giving up on either.
        if waiting:
            raise waiting
        title = say("school_title", lang, exam=exam.upper(), year=year)
        lines = [f"*{title}*"]
        for answer in answers:
            lines += [*_school_lines(answer, chat), ""]
        return [
            buttons(
                "\n".join([*lines, _source(lang)]),
                (f"year:compare:{scope}", say("other_school", lang)),
                ("menu", say("menu", lang)),
            )
        ]

    return _look_up(chat, f"get:compare:{scope}:{first}:{second}", work)


def _school_lines(answer: lookups.SchoolAnswer, chat: Chat) -> list[str]:
    lang = chat.lang
    lines = [f"*{answer.school.name}* ({answer.school.code})"]
    performance = answer.results.performance
    overall = performance.overall_performance if performance else None
    if overall and overall.examination_centre_region:
        lines.append(f"{say('region', lang)}: {overall.examination_centre_region}")
    if overall and overall.centre_gpa is not None:
        label = say("school_average", lang) if chat.exam == "psle" else "GPA"
        remarks = f" {overall.centre_gpa_remarks}" if overall.centre_gpa_remarks else ""
        lines.append(f"{label}: *{overall.centre_gpa:g}*{remarks}")
    metrics = answer.results.metrics
    if metrics and metrics.total:
        label = say("grade" if chat.exam == "psle" else "division", lang)
        counts = ", ".join(f"{grade.name}: {grade.count}" for grade in metrics.total)
        lines.append(f"{label} {counts}")
    return lines


def _source(lang: str) -> str:
    return f"_{say('source', lang)}_"


def _text(key: str, chat: Chat, **values) -> dict:
    """A question or a problem, always with a way back to the menu."""
    exam = EXAM_NAMES[chat.exam][chat.lang] if chat.exam else ""
    body = say(key, chat.lang, exam=exam, year=chat.year, **values)
    return buttons(body, ("menu", say("menu", chat.lang)))
