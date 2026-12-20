"""Validate a fixed A32 regression cohort independently of a live work queue.

Membership is metadata only: no instruction decoding, evidence promotion or
assumption of semantic equivalence is performed here.
"""
import re


def select_cohort(rows, digest, limit, cohort):
    """Return current inventory rows in fixed historical membership order."""
    if (not isinstance(cohort, dict) or type(cohort.get("schema")) is not int or cohort.get("schema") != 1
            or cohort.get("elf_sha256") != digest
            or not re.fullmatch(r"[0-9a-f]{64}", str(digest))
            or not all(re.fullmatch(r"[0-9a-f]{40}", str(cohort.get(key, "")))
                       for key in ("source_commit", "inventory_blob_sha",
                                   "certificate_blob_sha"))):
        raise ValueError("Invalid regression cohort identity")
    members = cohort.get("members")
    if not isinstance(members, list) or len(members) != limit or limit < 1:
        raise ValueError("Regression cohort size differs from requested limit")
    index = {row["address"]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate inventory addresses")
    selected = []
    seen = set()
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("Invalid cohort member")
        address = member.get("address")
        size = member.get("size")
        if (not isinstance(address, str)
                or not re.fullmatch(r"[0-9a-f]{8}", address)
                or int(address, 16) % 4 != 0
                or type(size) is not int or size <= 0 or size % 4 != 0):
            raise ValueError("Invalid A32 regression cohort member")
        if address in seen or address not in index:
            raise ValueError("Duplicate or missing regression cohort address")
        if index[address]["size"] != size:
            raise ValueError("Regression cohort size changed")
        seen.add(address)
        selected.append(index[address])
    return selected
