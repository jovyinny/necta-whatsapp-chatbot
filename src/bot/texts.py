"""Every sentence the bot says, in Swahili and English."""

SW, EN = "sw", "en"

EXAM_NAMES = {
    "csee": {SW: "Kidato cha 4 (CSEE)", EN: "Form 4 (CSEE)"},
    "acsee": {SW: "Kidato cha 6 (ACSEE)", EN: "Form 6 (ACSEE)"},
    "ftna": {SW: "Kidato cha 2 (FTNA)", EN: "Form 2 (FTNA)"},
    "psle": {SW: "Darasa la 7 (PSLE)", EN: "Standard 7 (PSLE)"},
}

TEXTS = {
    "welcome": {
        SW: "Karibu! Naweza kukusaidia kuona matokeo ya NECTA.\n\n"
        "Chagua huduma, au andika namba ya mtahiniwa, mfano _S0101/0023_.",
        EN: "Welcome! I can help you find NECTA exam results.\n\n"
        "Choose a service, or type a candidate number, for example _S0101/0023_.",
    },
    "not_understood": {
        SW: "Samahani, sijaelewa. Chagua huduma hapa chini.",
        EN: "Sorry, I did not understand that. Choose a service below.",
    },
    "choose": {SW: "Chagua", EN: "Choose"},
    "result": {SW: "Matokeo ya mwanafunzi", EN: "Student result"},
    "result_note": {SW: "Kwa namba ya mtahiniwa", EN: "By candidate number"},
    "school": {SW: "Ufaulu wa shule", EN: "School performance"},
    "school_note": {SW: "Kwa jina au namba ya shule", EN: "By school name or number"},
    "compare": {SW: "Linganisha shule", EN: "Compare schools"},
    "compare_note": {SW: "Shule mbili, mtihani mmoja", EN: "Two schools, one exam"},
    "language": {SW: "English", EN: "Kiswahili"},
    "language_note": {SW: "Switch to English", EN: "Badili kwenda Kiswahili"},
    "ask_exam": {SW: "Mtihani gani?", EN: "Which exam?"},
    "ask_year": {SW: "*{exam}*\nMwaka gani?", EN: "*{exam}*\nWhich year?"},
    "ask_number": {
        SW: "*{exam} {year}*\nAndika namba ya mtahiniwa, mfano _{example}_.\n\n"
        "Huijui namba ya shule? Andika jina la shule.",
        EN: "*{exam} {year}*\nType the candidate number, for example _{example}_.\n\n"
        "Don't know the school number? Type the school name.",
    },
    "ask_candidate": {
        SW: "Shule namba {school}.\nSasa andika namba ya mtahiniwa ya tarakimu 4, "
        "mfano _0023_.",
        EN: "School number {school}.\nNow type the 4-digit candidate number, "
        "for example _0023_.",
    },
    "ask_school": {
        SW: "*{exam} {year}*\nAndika jina au namba ya shule. Unaweza kuongeza "
        "mkoa au wilaya.",
        EN: "*{exam} {year}*\nType the school name or number. "
        "You can add the region or district.",
    },
    "ask_first": {
        SW: "*{exam} {year}*\nAndika jina au namba ya shule ya kwanza.",
        EN: "*{exam} {year}*\nType the name or number of the first school.",
    },
    "ask_second": {
        SW: "Shule ya kwanza: {school}.\nSasa andika jina au namba ya shule ya pili.",
        EN: "First school: {school}.\nNow type the name or number of the second.",
    },
    "same_school": {
        SW: "Hiyo ndiyo shule ya kwanza. Andika shule nyingine.",
        EN: "That is the first school. Type a different one.",
    },
    "wrong_exam": {
        SW: "Namba {number} si ya mtihani huo. Chagua mtihani wake.",
        EN: "Number {number} does not belong to that exam. Choose its exam.",
    },
    "matches": {
        SW: "Chagua shule yako. Kama haipo, andika jina kamili pamoja na mkoa.",
        EN: "Choose your school. If it is missing, type its full name and region.",
    },
    "no_match": {
        SW: "Sijapata shule hiyo kwenye {exam} {year}. Hakiki jina au namba, "
        "kisha andika tena.",
        EN: "I could not find that school in {exam} {year}. Check the name or number "
        "and type it again.",
    },
    "no_school": {
        SW: "Shule {school} haipo kwenye matokeo ya {exam} {year}. Hakiki namba na "
        "mwaka.",
        EN: "School {school} is not in the {exam} {year} results. Check the number "
        "and year.",
    },
    "no_candidate": {
        SW: "Namba {number} haipo kwenye matokeo ya {exam} {year}. Hakiki namba na "
        "mwaka.",
        EN: "Number {number} is not in the {exam} {year} results. Check the number "
        "and year.",
    },
    "fetching": {
        SW: "Bado napokea matokeo kutoka NECTA. Mara ya kwanza huchukua hadi dakika "
        "moja.\n\nSubiri kidogo, kisha bonyeza *Jaribu tena*.",
        EN: "I am still getting this from NECTA. The first time can take up to a "
        "minute.\n\nWait a little, then tap *Try again*.",
    },
    "unavailable": {
        SW: "Tovuti ya NECTA haipatikani kwa sasa. Jaribu tena baada ya dakika moja.",
        EN: "The NECTA website is not available right now. Try again in a minute.",
    },
    "retry": {SW: "Jaribu tena", EN: "Try again"},
    "menu": {SW: "Mwanzo", EN: "Main menu"},
    "another": {SW: "Mwanafunzi mwingine", EN: "Another student"},
    "this_school": {SW: "Ufaulu wa shule", EN: "This school"},
    "other_school": {SW: "Shule nyingine", EN: "Another school"},
    "compare_this": {SW: "Linganisha", EN: "Compare"},
    "result_title": {SW: "Matokeo ya {exam} {year}", EN: "{exam} {year} result"},
    "school_title": {SW: "Ufaulu, {exam} {year}", EN: "Performance, {exam} {year}"},
    "number": {SW: "Namba", EN: "Number"},
    "sex": {SW: "Jinsia", EN: "Sex"},
    "F": {SW: "Ke", EN: "Female"},
    "M": {SW: "Me", EN: "Male"},
    "division": {SW: "Daraja", EN: "Division"},
    "points": {SW: "Pointi", EN: "Points"},
    "average": {SW: "Wastani", EN: "Average grade"},
    "region": {SW: "Mkoa", EN: "Region"},
    "school_average": {SW: "Wastani wa shule", EN: "School average"},
    "grade": {SW: "Daraja", EN: "Grade"},
    "source": {SW: "Chanzo: NECTA", EN: "Source: NECTA"},
}


def say(key: str, lang: str, **values) -> str:
    return TEXTS[key][lang].format(**values)
