"""Manually verified NECTA releases. Update this catalog for new releases."""

EXAMS = {
    "acsee": {"years": [2023, 2024, 2025, 2026], "default_year": 2026},
    "csee": {"years": [2023, 2024, 2025], "default_year": 2025},
    "ftna": {"years": [2023, 2024, 2025], "default_year": 2025},
    "psle": {"years": [2025, 2026], "default_year": 2026},
}

FIRST_YEAR = min(year for exam in EXAMS.values() for year in exam["years"])
LAST_YEAR = max(year for exam in EXAMS.values() for year in exam["years"])

RESULT_SOURCES = {
    (exam, year): f"https://onlinesys.necta.go.tz/results/{year}/{exam}/"
    + (f"{exam}.htm" if exam in {"ftna", "psle"} else "index.htm")
    for exam, release in EXAMS.items()
    for year in release["years"]
}
RESULT_SOURCES["psle", 2026] = "https://matokeo.necta.go.tz/results/2026/psle/psle.htm"


def result_source(exam: str, year: int) -> str:
    try:
        return RESULT_SOURCES[exam, year]
    except KeyError as error:
        raise ValueError(
            f"Results for {exam.upper()} {year} are not supported"
        ) from error
