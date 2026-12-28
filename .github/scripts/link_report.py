"""Decide whether the link check fails, from lychee's JSON report.

Usage: link_report.py REPORT_JSON LYCHEE_EXIT_CODE

Only dead links fail the check: a page that is gone (e.g. HTTP 404), a missing local file, or a site
whose domain no longer exists. Timeouts, server errors (HTTP 5xx) and refused connections usually
pass by themselves, so they are only listed in the run's report.
"""

import json
import os
import socket
import sys
import time
from urllib.parse import urlsplit

TEMPORARY_CODES = {408, 425}


def domain_exists(host):
    """False only when DNS says the name does not exist, not when the lookup itself fails."""
    for attempt in range(3):
        if attempt:
            time.sleep(2)
        try:
            socket.getaddrinfo(host, None)
            return True
        except socket.gaierror as error:
            if error.errno not in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", None)):
                return True
        except UnicodeError:
            return False
    return False


def is_temporary(url, status):
    code = status.get("code")
    if code is not None:
        return code >= 500 or code in TEMPORARY_CODES
    text = status.get("text", "")
    if text.startswith("Timeout"):
        return True
    # lychee reports a refused connection and an unknown domain the same way.
    if text.startswith("Failed: Network error"):
        host = urlsplit(url).hostname
        return bool(host) and domain_exists(host)
    return False


def describe(status):
    if "code" in status:
        return f"HTTP {status['code']}"
    return status.get("details") or status.get("text", "unknown error")


def annotate(level, message):
    message = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::{level}::{message}")


def main():
    path, exit_code = sys.argv[1], sys.argv[2]
    # lychee exits with 0 (all links work) or 2 (some failed); anything else means it did not run.
    if exit_code not in ("0", "2"):
        sys.exit(f"The link checker itself failed (exit code {exit_code}).")
    with open(path, encoding="utf-8") as file:
        report = json.load(file)
    if not report["total"]:
        sys.exit("No links were found, so the check is probably set up wrongly.")

    dead, temporary = [], []
    for source, failures in sorted(report["fail_map"].items()):
        for failure in failures:
            url, status = failure["url"], failure["status"]
            group = temporary if is_temporary(url, status) else dead
            group.append((url, source, describe(status)))
    if exit_code == "2" and not dead and not temporary:
        sys.exit("The link checker reported failures but listed none.")

    lines = [f"Checked {report['total']} links: {len(dead)} dead, {len(temporary)} temporarily unavailable."]
    for title, level, links in (
        ("Dead links", "error", dead),
        ("Temporary errors (these don't fail the check)", "warning", temporary),
    ):
        if links:
            lines += ["", f"## {title}", ""]
        for url, source, reason in links:
            lines.append(f"- <{url}> in `{source}`: {reason}")
            annotate(level, f"{url} in {source}: {reason}")
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(text + "\n")
    sys.exit(1 if dead else 0)


if __name__ == "__main__":
    main()
