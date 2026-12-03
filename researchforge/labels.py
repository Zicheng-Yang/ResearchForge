"""Plain-English category labels for finding codes, used in the UI and reports."""

CATEGORY_BY_CODE = {
    "MISSING_EVIDENCE": "Missing Evidence",
    "BROKEN_REFERENCE": "Broken Reference",
    "EVIDENCE_KIND_UNKNOWN": "Broken Reference",
    "EXTERNAL_DOCUMENT": "Unverifiable Document",
    "VERIFICATION_INPUT_NOT_CITED": "Evidence Not Cited",
    "CLAIM_NOT_VERIFIED": "Claim Not Verified",
    "NO_CLAIMS": "No Claims To Verify",
    "DATA_FILE_MISSING": "Missing Data File",
    "PATH_OUTSIDE_PROJECT": "Unsafe File Path",
    "HASH_MISMATCH": "Evidence Integrity Violation",
    "HASH_NOT_PINNED": "Hash Not Pinned",
    "CSV_UNREADABLE": "Unreadable Data File",
    "INVALID_VALUES": "Missing Or Invalid Values",
    "INVALID_PARAMETER_VALUE": "Missing Or Invalid Values",
    "COLUMN_MISSING": "Column Missing",
    "PARAMETER_MISMATCH": "Parameter-Record Mismatch",
    "DECLARED_PARAMETERS_NONE": "Parameters Not Cross-Checked",
    "DECLARED_PARAMETER_UNMATCHED": "Parameter Not Matched",
    "DECLARED_PARAMETER_INVALID": "Declared Parameter Invalid",
    "DECLARED_PARAMETER_MISSING": "Declared Value Missing",
    "PARAMETER_MISSING": "Parameter Missing",
    "AMBIGUOUS_SYMBOL": "Ambiguous Symbol",
    "UNIT_UNPARSEABLE": "Unit Not Recognised",
    "UNIT_DIMENSION_MISMATCH": "Unit Inconsistency",
    "BC_MISMATCH": "Boundary-Condition Mismatch",
    "BC_REFERENCE_UNKNOWN": "Boundary Condition Unknown",
    "BC_NOT_SPECIFIED": "Boundary Condition Not Given",
    "BC_TYPE_MISSING": "Boundary Condition Not Typed",
    "DUPLICATE_ID": "Duplicate ID",
    "EMPTY_ID": "Duplicate ID",
    "TOLERANCE_EXCEEDED": "Numerical Calculation Error",
    "VERIFICATION_BLOCKED": "Verification Blocked",
    "OUTSIDE_VALIDITY_RANGE": "Outside Validity Range",
    "SYSTEMATIC_OFFSET": "Systematic Offset",
    "INVALID_TOLERANCE": "Tolerance Not Recognised",
    "FIGURE_UNTRACEABLE": "Figure Not Traceable",
    "FIGURE_COLUMN_MISSING": "Figure Not Traceable",
    "EXPRESSION_REJECTED": "Equation Rejected",
    "UNDECLARED_SYMBOL": "Equation Symbol Undeclared",
    "ASSUMPTIONS_MISSING": "Assumptions Missing",
    "VALIDITY_RULE_INVALID": "Validity Rule Invalid",
    "INTERNAL_ERROR": "Internal Error",
}


def category(code: str) -> str:
    """Readable category for a finding code. Passing checks and unknown codes fall back to a readable form."""
    if code in CATEGORY_BY_CODE:
        return CATEGORY_BY_CODE[code]
    return code.replace("_", " ").capitalize()
