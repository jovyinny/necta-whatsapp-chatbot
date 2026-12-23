"""Read NECTA result pages."""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from src.crawler.client import PageUnchanged, fetch_page
from src.crawler.result_cache import result_cache
from src.crawler.search import CentreSearch
from src.enums import ExamType
from src.logger import logger
from src.results_catalog import result_source
from src.schemas import (
    SchoolResultsSchema,
    StudentPerformanceSchema,
)
from src.settings import (
    INTEGER_PATTERN,
    SCHOOL_INDEX_NUMBER_PATTERN,
    STUDENT_INDEX_NUMBER_PATTERN,
    is_private_centre,
    settings,
)

cache_folder = Path(settings.DATA_DIR)
cache_folder.mkdir(parents=True, exist_ok=True)

SCHOOL_GPA_WITH_REMARKS_PATTERN = re.compile(r"^(\d+?(?:\.\d+))([\w+\s+\(\)]+)$")
NECTA_HOSTS = {"onlinesys.necta.go.tz", "matokeo.necta.go.tz"}

# PSLE (STD 7) indexes are nested: psle.htm -> reg_NN.htm -> distr_NNNN.htm
# -> shl_psNNNNNNN.htm. A year is ~210 pages, about a minute at our pace, so it is
# crawled ahead of time and cached.
PSLE_REGION_LINK = re.compile(r"(?:^|/)reg_\d+\.htm$", re.I)
PSLE_DISTRICT_LINK = re.compile(r"(?:^|/)distr_\d+\.htm$", re.I)
PSLE_SCHOOL_LINK = re.compile(r"(?:^|/)shl_(ps\d{7})\.htm$", re.I)
PSLE_SCHOOL_NAME = re.compile(r"\s*-\s*PS\d{7}\s*$", re.I)
PSLE_CRAWL_WORKERS = 2
# Pages read by a crawl that later failed, so the next try resumes from there.
_psle_pages: dict[str, list[tuple[str, str]]] = {}
PSLE_GRADES = ["A", "B", "C", "D", "E"]
PSLE_PASS_GRADES = ("A", "B", "C")
PSLE_SEX_ROWS = {"WASICHANA": "F", "WAVULANA": "M", "JUMLA": "T"}
PSLE_CANDIDATE = re.compile(r"PS\d{7}-(\d{4})", re.I)
PSLE_SUBJECT_GRADE = re.compile(r"([^,]+?)\s*-\s*([A-Z])\b")
PSLE_AVERAGE_GRADE = "AVERAGE GRADE"
PSLE_SUBJECT_COLUMNS = {
    "NAMBA": "code",
    "SOMO": "subject_name",
    "WALIOSAJILIWA": "reg",
    "WALIOFANYA": "sat",
    "WALIOFUTIWA/SITISHIWA": "withheld",
    "WENYE MATOKEO": "clean",
    "WALIOFAULU (GREDI A-C)": "pass",
    "WASTANI WA ALAMA (/50)": "gpa",
    "KUNDI LA UMAHIRI": "compentency_level",
}
PSLE_SAT = re.compile(r"WALIOFANYA\s+MTIHANI\s*:\s*(\d+)", re.I)
PSLE_SCHOOL_AVERAGE = re.compile(
    r"WASTANI\s+WA\s+SHULE\s*:\s*(\d+(?:\.\d+)?)\s*(DARAJA\s+[A-E](?:\s*\([^)]*\))?)?",
    re.I,
)

# Saved as DATA_DIR/<exam>/<year>/metadata.json (school index) and <school code>.json.


class NectaScraper:
    """Scrapp necta page."""

    def __init__(
        self,
        exam_type: ExamType | str,
    ) -> None:
        """Initilize."""
        self.exam_type = self._validate_exam_type(exam_type)
        self.func_mapper = {
            "overall_performance": self.___overall_performance_extractor,
            "subjects_performance": self.__subject_performance_extractor,
            "division_performance": self.__division_performance_extractor,
        }

    def _validate_exam_type(self, exam_type: ExamType | str) -> ExamType:
        """Validate exam type."""
        try:
            if isinstance(exam_type, ExamType):
                return exam_type
            if isinstance(exam_type, str):
                return ExamType(exam_type)
            raise ValueError("Invalid exam type")
        except ValueError as e:
            raise ValueError("Invalid exam type") from e

    @property
    def cache_dir(self):
        path = cache_folder / self.exam_type.value
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _get_exam_results_page_url(self, exam_year: int) -> str:
        return result_source(self.exam_type.value, exam_year)

    def __load_page(self, url: str, since: float | None = None) -> str:
        return fetch_page(url, since)

    def validate_school_number(self, school_index_number: str) -> bool:
        return bool(
            re.fullmatch(SCHOOL_INDEX_NUMBER_PATTERN, school_index_number.upper())
        )

    def validate_exam_year(self, exam_year: int) -> bool:
        try:
            result_source(self.exam_type.value, exam_year)
            return isinstance(exam_year, int) and not isinstance(exam_year, bool)
        except ValueError:
            return False

    def __page_links(self, url: str) -> list[tuple[str, str]]:
        """Return (upper-cased text, absolute URL) for NECTA-hosted links."""
        soup = BeautifulSoup(self.__load_page(url), "html.parser")
        links = []
        for link in soup.find_all("a", href=True):
            target = urljoin(url, link["href"].strip().replace("\\", "/"))
            if urlparse(target).hostname in NECTA_HOSTS:
                links.append((link.get_text(" ", strip=True).upper(), target))
        return links

    def __create_psle_metadata(self, url: str, since: float | None = None):
        """Crawl the national -> region -> district -> school PSLE index."""
        if since:
            # One request instead of ~210: the rest is read again only if this changed.
            self.__load_page(url, since)

        read = []

        def matching(page_url: str, pattern: re.Pattern):
            if page_url not in _psle_pages:
                _psle_pages[page_url] = self.__page_links(page_url)
            read.append(page_url)
            return [
                (name, target)
                for name, target in _psle_pages[page_url]
                if pattern.search(urlparse(target).path)
            ]

        regions = matching(url, PSLE_REGION_LINK)
        with ThreadPoolExecutor(max_workers=PSLE_CRAWL_WORKERS) as pool:
            districts = [
                (region, district, district_url)
                for (region, _), links in zip(
                    regions,
                    pool.map(lambda r: matching(r[1], PSLE_DISTRICT_LINK), regions),
                )
                for district, district_url in links
            ]
            schools = list(
                pool.map(lambda d: matching(d[2], PSLE_SCHOOL_LINK), districts)
            )
        for page_url in read:
            _psle_pages.pop(page_url, None)
        metadata = {}
        for (region, district, _), links in zip(districts, schools):
            for name, target in links:
                code = PSLE_SCHOOL_LINK.search(urlparse(target).path).group(1)
                metadata[code.upper()] = {
                    "name": PSLE_SCHOOL_NAME.sub("", name),
                    "url": target,
                    "region": region,
                    "district": district,
                }
        if not metadata:
            raise ValueError("The results index has no recognized school links")
        return metadata

    def __create_metadata(self, url: str, since: float | None = None):
        if self.exam_type == ExamType.PSLE:
            return self.__create_psle_metadata(url, since)
        soup = BeautifulSoup(self.__load_page(url, since), "html.parser")
        metadata = {}
        for link in soup.find_all("a", href=True):
            name = link.get_text(" ", strip=True).upper()
            # NECTA publishes Windows-style paths; browsers normalize them,
            # but urllib treats backslashes as literal filename characters.
            href = link["href"].strip().replace("\\", "/")
            target = urljoin(url, href)
            code = re.search(
                r"(?:^|/)([SP]\d{4})\.htm(?:l)?$", urlparse(target).path, re.I
            )
            if not code:
                continue
            # Store real links, including their exact case and directory.
            if urlparse(target).hostname not in NECTA_HOSTS:
                continue
            metadata[code.group(1).upper()] = {"name": name, "url": target}
        if not metadata:
            raise ValueError("The results index has no recognized school links")
        return metadata

    @staticmethod
    def __if_changed(load):
        """The loaded data, or None when NECTA says the page is unchanged."""
        try:
            return load()
        except PageUnchanged:
            return None

    def _metadata(self, exam_year: int):
        path = self.cache_dir / str(exam_year) / "metadata.json"
        url = self._get_exam_results_page_url(exam_year)
        with result_cache.lock(path):
            data = result_cache.get_or_fetch(
                path,
                lambda: self.__create_metadata(url),
                recheck=lambda since: self.__if_changed(
                    lambda: self.__create_metadata(url, since)
                ),
            )
            # Upgrade legacy metadata that stored names without source URLs.
            if not data or not all(
                isinstance(v, dict) and v.get("url") for v in data.values()
            ):
                data = self.__create_metadata(url)
                result_cache.write(path, data)
                result_cache.service.set(result_cache.key(path), data)
            return data

    def __format_results(
        self,
        *,
        results: dict,
        include_student_results: bool = True,
    ) -> SchoolResultsSchema:
        try:
            metrics = results.get("metrics")
            metrics_keys = (
                list(metrics.keys()) if metrics and isinstance(metrics, dict) else None
            )
            metrics_key_maping = {"M": "male", "F": "female", "T": "total"}
            performance_metrics = results.get("performance") or {}
            matched = None
            return SchoolResultsSchema(
                metrics={
                    metrics_key_maping[key]: [
                        {"name": name, "count": count}
                        for name, count in metrics[key].items()
                    ]
                    for key in metrics_keys
                    if key in metrics_keys
                }
                if metrics
                else None,
                results=[
                    StudentPerformanceSchema(
                        index_number=std_index_number,
                        sex=result.get("sex", "M"),
                        aggt=aggt
                        if (aggt := result.get("aggt"))
                        and re.match(INTEGER_PATTERN, aggt)  # Handle - value
                        else None,
                        div=result.get("div"),
                        average_grade=result.get("average_grade"),
                        results=[
                            {"name": subject_name, "score": score}
                            for subject_name, score in result["results"].items()
                            if result.get("results")
                        ],
                    )
                    for std_index_number, result in results["results"].items()
                ]
                if results.get("results") and include_student_results
                else None,
                index_number=results["index_number"].upper(),
                is_private=results["is_private"],
                performance={
                    "division_performance": [
                        {"name": key, "count": count}
                        for key, count in performance_metrics[
                            "division_performance"
                        ].items()
                    ]
                    if performance_metrics.get("division_performance")
                    else None,
                    "overall_performance": {
                        "examination_centre_region": overall_perf.get(
                            "examination_centre_region",
                        ),
                        "total_passed_candidates": int(total_candidates)
                        if (
                            total_candidates := overall_perf.get(
                                "total_passed_candidates",
                            )
                        )
                        and re.match(INTEGER_PATTERN, total_candidates)
                        else 0,
                        # Extract GPA and remarks
                        "centre_gpa": (
                            float(matched.groups()[0])
                            if (
                                examination_centre_gpa := overall_perf.get(
                                    "examination_centre_gpa",
                                )
                            )
                            and (
                                matched := re.search(
                                    SCHOOL_GPA_WITH_REMARKS_PATTERN,
                                    examination_centre_gpa,
                                )
                            )
                            else overall_perf.get("centre_gpa")
                        ),
                        "centre_gpa_remarks": (
                            matched.groups()[-1].removeprefix(" ")
                            if (matched)
                            else overall_perf.get("centre_gpa_remarks")
                        ),
                    }
                    if (overall_perf := performance_metrics.get("overall_performance"))
                    and isinstance(overall_perf, dict)
                    else None,
                    "subjects_performance": [
                        {
                            "subject_name": subject_name,
                            **performance,
                        }
                        for subject_name, performance in performance_metrics[
                            "subjects_performance"
                        ].items()
                    ]
                    if performance_metrics.get("subjects_performance")
                    else None,
                }
                if performance_metrics and not results["is_private"]
                else None,
            )
        except ValidationError as error:
            logger.exception(f"Exception while formating results: {error}")
            return None

    # School search.
    def school_results(
        self,
        *,
        school_index_number: str,
        exam_year: int,
        format_results: bool = False,
        include_student_results: bool = True,
    ) -> tuple[bool, str | dict | SchoolResultsSchema]:
        school_index_number = school_index_number.strip().upper()
        if not self.validate_school_number(school_index_number):
            return False, "Invalid school number"
        if not self.validate_exam_year(exam_year):
            return (
                False,
                f"Results for {self.exam_type.value.upper()} {exam_year} are not supported",
            )
        path = self.cache_dir / str(exam_year) / f"{school_index_number}.json"

        def fetch(since: float | None = None):
            metadata = self._metadata(exam_year)
            school = metadata.get(school_index_number)
            if not school:
                return None
            data = self.__extract_results_details(school["url"], since)
            if not data.get("metrics") or not data.get("results"):
                raise ValueError("The school page has no recognized results")
            data["index_number"] = school_index_number
            data["is_private"] = is_private_centre(school_index_number)
            overall = (data.get("performance") or {}).get("overall_performance")
            if isinstance(overall, dict) and school.get("region"):
                overall["examination_centre_region"] = school["region"]
            return data

        data = result_cache.get_or_fetch(
            path,
            fetch,
            recheck=lambda since: self.__if_changed(lambda: fetch(since)),
        )
        if data is None:
            return (
                False,
                f"School {school_index_number} not found in {exam_year} results",
            )
        if format_results:
            formatted = self.__format_results(
                results=data, include_student_results=include_student_results
            )
            if formatted is None:
                return False, "The school results could not be read"
            return True, formatted
        return True, data

    def __extract_psle_results(
        self, school_results_link: str, since: float | None = None
    ):
        """Parse a PSLE school page (grades A-E, Swahili headings).

        NECTA's PSLE HTML has unclosed TABLE tags, so work from the flat list
        of cells rather than from table structure.
        """
        soup = BeautifulSoup(
            self.__load_page(school_results_link, since), "html.parser"
        )
        cells = [td.get_text(" ", strip=True) for td in soup.find_all("td")]
        upper = [cell.upper() for cell in cells]

        metrics = {}
        if "JINSI" in upper:
            start = upper.index("JINSI")
            if upper[start + 1 : start + 6] == PSLE_GRADES:
                for i in range(start + 6, len(cells) - 5):
                    sex = PSLE_SEX_ROWS.get(upper[i])
                    counts = cells[i + 1 : i + 6]
                    if sex and all(value.isdigit() for value in counts):
                        metrics[sex] = dict(zip(PSLE_GRADES, map(int, counts)))
                    if len(metrics) == len(PSLE_SEX_ROWS):
                        break

        students = {}
        if "CAND. NO" in upper and "SUBJECTS" in upper:
            start = upper.index("CAND. NO")
            headers = upper[start : upper.index("SUBJECTS", start) + 1]
            sex_at, subjects_at = headers.index("SEX"), len(headers) - 1
            for i, cell in enumerate(cells):
                candidate = PSLE_CANDIDATE.fullmatch(cell)
                if not candidate or i + subjects_at >= len(cells):
                    continue
                sex, subjects = cells[i + sex_at], cells[i + subjects_at]
                if sex not in {"M", "F"}:
                    continue
                grades = {
                    name.strip(): grade
                    for name, grade in PSLE_SUBJECT_GRADE.findall(subjects)
                }
                average = next(
                    (k for k in grades if k.upper() == PSLE_AVERAGE_GRADE), None
                )
                students[candidate.group(1)] = {
                    "sex": sex,
                    "aggt": None,
                    "div": None,
                    "average_grade": grades.pop(average) if average else None,
                    "results": grades or ({"status": subjects} if subjects else {}),
                }

        subjects_performance = {}
        if "NAMBA" in upper and "KUNDI LA UMAHIRI" in upper:
            start = upper.index("NAMBA")
            headers = upper[start : upper.index("KUNDI LA UMAHIRI", start) + 1]
            keys = [PSLE_SUBJECT_COLUMNS.get(h, h.lower()) for h in headers]
            i = start + len(headers)
            while i + len(keys) <= len(cells) and cells[i].isdigit():
                row = dict(zip(keys, cells[i : i + len(keys)]))
                name = row.pop("subject_name", "").lower().replace(" ", "_")
                subjects_performance[name] = row
                i += len(keys)

        text = soup.get_text(" ")
        sat = PSLE_SAT.search(text)
        average = PSLE_SCHOOL_AVERAGE.search(text)
        total = metrics.get("T", {})
        overall = {
            "examination_centre_region": "",
            "total_candidates": sat.group(1) if sat else None,
            # PSLE counts grades A-C as a pass.
            "total_passed_candidates": str(
                sum(total.get(grade, 0) for grade in PSLE_PASS_GRADES)
            ),
            "centre_gpa": float(average.group(1)) if average else None,
            "centre_gpa_remarks": (
                re.sub(r"\s+", " ", average.group(2)).upper()
                if average and average.group(2)
                else None
            ),
        }
        if not metrics or not students:
            raise ValueError("The school results layout is not recognized")
        return {
            "metrics": metrics,
            "results": students,
            "performance": {
                "overall_performance": overall,
                "subjects_performance": subjects_performance,
            },
        }

    def __extract_results_details(
        self, school_results_link: str, since: float | None = None
    ):
        if self.exam_type == ExamType.PSLE:
            return self.__extract_psle_results(school_results_link, since)
        soup = BeautifulSoup(
            self.__load_page(school_results_link, since), "html.parser"
        )
        tables = soup.find_all("table")
        metrics = None
        students = None
        for table in tables:
            text = table.get_text(" ", strip=True).upper()
            if (
                metrics is None
                and "SEX" in text
                and re.search(r"\bI\s+II\s+III\s+IV\s+0\b", text)
            ):
                parsed = self.__results_metric_extractor(table)
                if parsed:
                    metrics = parsed
            if (
                students is None
                and ("CNO" in text or "CANDIDATE" in text)
                and "DETAILED" in text
            ):
                students = self.__student_results_extractor(table)
        if metrics is None or not students:
            raise ValueError("The school results layout is not recognized")
        return {
            "metrics": metrics,
            "results": students,
            "performance": self.__center_performance_extractor(tables),
        }

    def __results_metric_extractor(self, table: Tag):
        details = {}
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"], recursive=False)
            values = [cell.get_text(" ", strip=True) for cell in cells]
            if len(values) >= 6 and values[0].upper() in {"M", "F", "T"}:
                if all(value.isdigit() for value in values[1:6]):
                    details[values[0].upper()] = dict(
                        zip(["I", "II", "III", "IV", "0"], map(int, values[1:6]))
                    )
        return details if "T" in details else {}

    def __student_results_extractor(self, table: Tag):
        results = {}
        columns = None
        for row in table.find_all("tr"):
            headers = [
                re.sub(r"[^A-Z]", "", cell.get_text().upper())
                for cell in row.find_all(["td", "th"], recursive=False)
            ]
            if "SEX" in headers and "AGGT" in headers and "DIV" in headers:
                columns = {
                    "sex": headers.index("SEX"),
                    "aggt": headers.index("AGGT"),
                    "div": headers.index("DIV"),
                    "subjects": len(headers) - 1,
                }
                break
        if columns is None:
            return results
        # Flat cells tolerate malformed historical FTNA rows with a PREM NO column.
        cells = table.find_all(["td", "th"])
        for i, cell in enumerate(cells):
            index = re.fullmatch(r"[SP]\d{4}/(\d{4})", cell.get_text(strip=True), re.I)
            if not index or i + columns["subjects"] >= len(cells):
                continue
            fields = {
                key: cells[i + offset].get_text(" ", strip=True)
                for key, offset in columns.items()
            }
            if fields["sex"] not in {"M", "F"}:
                continue
            subjects = fields.pop("subjects")
            scores = re.findall(r"([\w/(). &-]+?)\s*-\s*['\"]([A-Z])['\"]", subjects)
            results[index.group(1)] = {
                **fields,
                "results": {name.strip(): grade for name, grade in scores}
                or ({"status": subjects} if subjects else {}),
            }
        return results

    def __get_normalized_header_row(self, table: Tag):
        """Return a properly formatted <tr> representing the header row.

        If the table is malformed (header <td>s are directly under <table>), it wraps them in a new <tr>.
        If the table is well-formed, it returns the first <tr> as-is.

        Returns:
            Tag (BeautifulSoup <tr> object)

        """
        # Check for malformed structure: <td> directly under <table>
        direct_tds = table.find_all("td", recursive=False)
        if direct_tds:
            # Use a temporary soup instance to safely create new tags
            temp_soup = BeautifulSoup("", "html.parser")
            new_tr = temp_soup.new_tag("tr")
            for td in direct_tds:
                new_tr.append(td)
            return new_tr
        # Return the first <tr> if it exists
        return table.find("tr")

    def __extract_table(self, table: Tag):
        headers = self.__get_normalized_header_row(table)
        rows = (
            table.find("tbody").find_all("tr")
            if table.find("tbody")
            else table.find_all("tr")
        )
        if not rows:
            return []
        if headers:
            return [headers] + [row for row in rows if row is not headers]
        return rows

    def ___overall_performance_extractor(self, table: Tag):
        rows = self.__extract_table(table)
        performance = {}
        if not rows:
            return performance
        for row in rows:
            columns = row.find_all("td")
            if len(columns) == 2:
                header = columns[0].text.strip().lower().replace(" ", "_")
                value = columns[1].text.strip()
                performance[header] = value

        return performance

    def __division_performance_extractor(self, table: Tag):
        performance = {}
        headers = self.__get_normalized_header_row(table)
        rows = (
            table.find("tbody").find_all("tr")
            if table.find("tbody")
            else table.find_all("tr")
        )

        if not rows:
            return performance
        headers = [
            td.get_text(strip=True).replace("DIV ", "").strip()
            for td in headers.find_all("td")
        ]

        values = [td.get_text(strip=True) for td in rows[-1].find_all("td")]

        # Combine headers and values
        for header, value in zip(headers, values):
            performance[header] = value

        return performance

    def __subject_performance_extractor(self, table: Tag):
        rows = self.__extract_table(table)
        performance = {}
        if not rows:
            return performance
        headers = {}
        subject_name_index = None  # Default to second column
        for index, data in enumerate(rows):
            _row = data.find_all("td")
            if not _row:
                continue
            subject_name = None
            for row_index, details in enumerate(_row):
                if index == 0:
                    value = details.text.strip().lower().replace(" ", "_")
                    if "subject" in value and subject_name_index is None:
                        subject_name_index = row_index
                    headers[row_index] = details.text.strip().lower().replace(" ", "_")
                else:
                    if not subject_name and subject_name_index is not None:
                        subject_name = (
                            _row[subject_name_index]
                            .text.strip()
                            .lower()
                            .replace(" ", "_")
                        )
                        performance[subject_name] = {}
                    column_name = headers[row_index]
                    performance[subject_name][column_name] = details.text.strip()

        return performance

    def __center_performance_extractor(self, tables: list[Tag]):
        """Extract center performance."""
        try:
            if not tables:
                return {}
            details = {}
            current_section = None
            for table in tables:
                if not table:
                    logger.warning("Skipping empty table")
                    continue
                text_content = table.get_text(strip=True).upper()
                if "PERFORMANCE" in text_content:
                    # This is a header table, set the current section
                    if "OVERALL PERFORMANCE" in text_content:
                        current_section = "overall_performance"
                    elif "SUBJECTS PERFORMANCE" in text_content:
                        current_section = "subjects_performance"
                    elif "DIVISION PERFORMANCE" in text_content:
                        current_section = "division_performance"
                    details[current_section] = {}
                    continue
                if current_section and table.find_all("tr"):
                    try:
                        function = self.func_mapper.get(current_section)
                        if function:
                            details[current_section] = function(table)
                    except Exception as error:
                        logger.exception(f"Error processing {current_section}: {error}")
                        continue

            return details
        except Exception as error:
            logger.exception(
                f"Error occurred while extracting center performance: {error}",
            )
            return {}

    # student results seach
    def search_student_results(
        self,
        *,
        school_index_number: str,
        exam_year: int,
        student_index_number: str,
    ) -> tuple[bool, str | StudentPerformanceSchema]:
        """Search student Result."""
        student_index_number = str(student_index_number)
        if not re.fullmatch(STUDENT_INDEX_NUMBER_PATTERN, student_index_number):
            return False, "Invalid student index number"
        _, school_results = self.school_results(
            school_index_number=school_index_number,
            exam_year=exam_year,
            format_results=False,
        )
        if school_results and isinstance(school_results, dict):
            student_results = school_results["results"].get(student_index_number)
            if student_results and isinstance(student_results, dict):
                return True, StudentPerformanceSchema(
                    index_number=student_index_number.upper(),
                    sex=student_results["sex"],
                    aggt=aggt
                    if (aggt := student_results.get("aggt"))
                    and re.match(INTEGER_PATTERN, aggt)  # Handle - value
                    else None,
                    div=student_results.get("div"),
                    average_grade=student_results.get("average_grade"),
                    results=[
                        {"name": name.replace("'", ""), "score": score}
                        for name, score in student_results["results"].items()
                    ],
                )
        return False, "No student results found."

    def school_center_search(
        self, exam_year: int, school_name: str, max_results: int | None = 5
    ):
        self._metadata(exam_year)
        path = self.cache_dir / str(exam_year) / "metadata.json"
        return result_cache.index(path, CentreSearch).search(
            query=school_name, max_results=max_results
        )
