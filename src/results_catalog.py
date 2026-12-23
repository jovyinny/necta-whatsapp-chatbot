"""Manually verified NECTA releases. Update this catalog for new releases."""

EXAMS = {
    "acsee": {"years": [2023, 2024, 2025, 2026], "default_year": 2026},
    "csee": {"years": [2023, 2024, 2025], "default_year": 2025},
    "ftna": {"years": [2023, 2024, 2025], "default_year": 2025},
    "psle": {"years": [2025, 2026], "default_year": 2026},
}

FIRST_YEAR = min(year for exam in EXAMS.values() for year in exam["years"])
LAST_YEAR = max(year for exam in EXAMS.values() for year in exam["years"])

HOSTS = ("onlinesys.necta.go.tz", "matokeo.necta.go.tz")


def release_url(host: str, exam: str, year: int) -> str:
    page = f"{exam}.htm" if exam in {"ftna", "psle"} else "index.htm"
    return f"https://{host}/results/{year}/{exam}/{page}"


RESULT_SOURCES = {
    (exam, year): release_url(HOSTS[0], exam, year)
    for exam, release in EXAMS.items()
    for year in release["years"]
}
RESULT_SOURCES["psle", 2026] = release_url(HOSTS[1], "psle", 2026)


def result_source(exam: str, year: int) -> str:
    try:
        return RESULT_SOURCES[exam, year]
    except KeyError as error:
        raise ValueError(
            f"Results for {exam.upper()} {year} are not supported"
        ) from error
