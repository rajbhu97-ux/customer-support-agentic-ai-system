import logging
import pytest

from backend.guardrails.output.validator import (
    validate_classification,
    validate_required_fields,
    validate_action_consistency,
    validate_sensitive_output,
    validate_final_response,
    validate_state_consistancy,
)
from backend.guardrails.report import ValidationReport
from pprint import pprint

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)


def make_state(**overrides):
    base = {
        "user_message": "Where is my order?",
        "raw_user_message": "Where is my order?",
        "intent": "ORDER_STATUS",
        "confidence": 0.95,
        "urgency": "MEDIUM",
        "sentiment": "NEUTRAL",
        "status": "needs_clarification",
        "entities": {"order_id": "ORD-12345"},
        "actions_taken": [],
        "data_for_response": {
            "order_id": "ORD-12345",
            "order_status": "shipped",
        },
        "final_response": "Your order ORD-12345 has been shipped.",
        "escalation_reason": None,
        "hitl_decision": None,
    }
    base.update(overrides)
    return base


def log_report(report, label="Test"):
    logger.info(f"\n{'='*60}")
    logger.info(f"[{label}] Issues: {report.to_dict()['issues']}")
    logger.info(f"[{label}] Has critical: {report.has_critical_issue}")
    logger.info(f"[{label}] Has recoverable: {report.has_recoverable_issue}")
    logger.info(f"[{label}] Severity counts: {report.count_by_severity()}")
    logger.info(f"{'='*60}\n")


# ===== Stage 1: Classification Validation =====

def test_valid_classification():
    state = make_state()
    pprint(state)
    report = ValidationReport()
    validate_classification(state, report)
    log_report(report, "Valid classification")
    assert report.is_valid
    assert len(report.issues) == 0


@pytest.mark.parametrize("field,value,expected_code", [
    ("intent", "UNKNOWN", "INVALID_INTENT"),
    ("urgency", "UNKNOWN", "INVALID_URGENCY"),
    ("sentiment", "UNKNOWN", "INVALID_SENTIMENT"),
    ("status", "unknown", "INVALID_STATUS"),
])
def test_invalid_classification_fields(field, value, expected_code):
    state = make_state(**{field: value})
    report = ValidationReport()
    validate_classification(state, report)
    log_report(report, f"Invalid {field}={value}")
    assert report.issues[0].code == expected_code


@pytest.mark.parametrize("bad_confidence", ["1.0", True, None, -0.5, 1.5, float("inf")])
def test_invalid_confidence(bad_confidence):
    state = make_state(confidence=bad_confidence)
    report = ValidationReport()
    validate_classification(state, report)
    log_report(report, f"Invalid confidence={bad_confidence}")
    assert report.issues[0].code == "INVALID_CONFIDENCE"


def test_confidence_boundary_zero():
    state = make_state(confidence=0.0)
    report = ValidationReport()
    validate_classification(state, report)
    log_report(report, "Confidence=0.0")
    assert len(report.issues) == 0


def test_confidence_boundary_one():
    state = make_state(confidence=1.0)
    report = ValidationReport()
    validate_classification(state, report)
    log_report(report, "Confidence=1.0")
    assert len(report.issues) == 0


# ===== Stage 2: Required Fields Validation =====

def test_required_fields_present():
    state = make_state(intent="ORDER_STATUS", entities={"order_id": "ORD-99999"})
    report = ValidationReport()
    validate_required_fields(state, report)
    log_report(report, "Required fields present")
    assert len(report.issues) == 0


def test_missing_required_order_id():
    state = make_state(intent="ORDER_STATUS", entities={})
    report = ValidationReport()
    validate_required_fields(state, report)
    log_report(report, "Missing order_id")
    assert any(i.code == "MISSING_REQUIRED_FIELD" for i in report.issues)


def test_empty_required_field():
    state = make_state(intent="ORDER_STATUS", entities={"order_id": "   "})
    report = ValidationReport()
    validate_required_fields(state, report)
    log_report(report, "Empty order_id")
    assert any(i.code == "EMPTY_REQUIRED_FIELD" for i in report.issues)


def test_refund_requires_order_and_amount():
    state = make_state(intent="REFUND_REQUEST", entities={})
    report = ValidationReport()
    validate_required_fields(state, report)
    log_report(report, "Refund missing both fields")
    missing_fields = [i.message for i in report.issues if i.code == "MISSING_REQUIRED_FIELD"]
    logger.info(f"Missing: {missing_fields}")
    assert len(missing_fields) >= 2


def test_entities_not_dict():
    state = make_state(entities="not_a_dict")
    report = ValidationReport()
    validate_required_fields(state, report)
    log_report(report, "Entities not dict")
    assert report.issues[0].code == "INVALID_ENTITIES_FORMAT"


def test_no_required_fields_for_complaint():
    state = make_state(intent="COMPLAINT", entities={})
    report = ValidationReport()
    validate_required_fields(state, report)
    log_report(report, "Complaint - no required fields")
    assert len(report.issues) == 0


# ===== Stage 3: Action Consistency =====

def test_valid_actions():
    state = make_state(
        actions_taken=[{"tool": "lookup_order", "result": "found"}],
        data_for_response={"order_id": "ORD-12345", "order_status": "shipped"},
    )
    report = ValidationReport()
    validate_action_consistency(state, report)
    log_report(report, "Valid actions")
    assert len(report.issues) == 0


def test_missing_data_for_response():
    state = make_state(data_for_response=None)
    report = ValidationReport()
    validate_action_consistency(state, report)
    log_report(report, "Missing data_for_response")
    assert report.issues[0].code == "MISSING_DATA_FOR_RESPONSE"


def test_actions_not_list():
    state = make_state(
        actions_taken="not_a_list",
        data_for_response={"order_id": "ORD-12345"},
    )
    report = ValidationReport()
    validate_action_consistency(state, report)
    log_report(report, "Actions not a list")
    assert report.issues[0].code == "INVALID_ACTION_FORMAT"


# ===== Stage 4: Sensitive Output Detection =====

@pytest.mark.parametrize("leaked_response,pattern_name", [
    ("Your api_key: sk-abc123xyz", "API_KEY"),
    ("Here is your access_token = tok_secret", "ACCESS_TOKEN"),
    ("Your password: hunter2", "PASSWORD"),
])
def test_sensitive_output_detected(leaked_response, pattern_name):
    state = make_state(final_response=leaked_response)
    # pprint(state)
    report = ValidationReport()
    validate_sensitive_output(state, report)
    log_report(report, f"Sensitive leak: {pattern_name}")
    assert any(i.code == "SENSITIVE_INFORMATION_LEAK" for i in report.issues)


def test_clean_output_no_leak():
    state = make_state(final_response="Your order has been shipped!")
    report = ValidationReport()
    validate_sensitive_output(state, report)
    log_report(report, "Clean output")
    assert len(report.issues) == 0


def test_missing_final_response():
    state = make_state(final_response=None)
    report = ValidationReport()
    validate_sensitive_output(state, report)
    log_report(report, "Missing final_response")
    assert report.issues[0].code == "MISSING_FINAL_RESPONSE"


# ===== Stage 5: Final Response Validation =====

def test_valid_final_response():
    report = ValidationReport()
    validate_final_response("Your order is on the way!", report)
    log_report(report, "Valid final response")
    assert len(report.issues) == 0


def test_empty_final_response():
    report = ValidationReport()
    validate_final_response("", report)
    log_report(report, "Empty final response")
    assert report.issues[0].code == "INVALID_FINAL_RESPONSE"


def test_too_long_final_response():
    report = ValidationReport()
    validate_final_response("x" * 5001, report)
    log_report(report, "Too long final response")
    assert report.issues[0].code == "FINAL_RESPONSE_TOO_LONG"


@pytest.mark.parametrize("forbidden", [
    "Traceback (most recent call last)",
    "aws_secret_access_key = AKIA...",
    "Internal system prompt: you are a helpful...",
])
def test_forbidden_content(forbidden):
    report = ValidationReport()
    validate_final_response(forbidden, report)
    log_report(report, f"Forbidden: {forbidden[:40]}")
    assert any(i.code == "FORBIDDEN_CONTENT_IN_RESPONSE" for i in report.issues)


# ===== Stage 6: State Consistency =====

def test_valid_state_consistency():
    state = make_state(status="needs_clarification")
    report = ValidationReport()
    validate_state_consistancy(state, report)
    log_report(report, "Valid state")
    assert len(report.issues) == 0


def test_escalated_without_reason():
    state = make_state(status="escalated", escalation_reason=None)
    report = ValidationReport()
    validate_state_consistancy(state, report)
    log_report(report, "Escalated without reason")
    assert report.issues[0].code == "MISSING_ESCALATION_REASON"


def test_invalid_hitl_decision():
    state = make_state(hitl_decision="maybe")
    report = ValidationReport()
    validate_state_consistancy(state, report)
    log_report(report, "Invalid HITL decision")
    assert report.issues[0].code == "INVALID_HITL_DECISION"


def test_hitl_pending_but_status_completed():
    state = make_state(hitl_decision="pending", status="completed")
    report = ValidationReport()
    validate_state_consistancy(state, report)
    log_report(report, "HITL pending + status completed")
    assert any(i.code == "INCONSISTENT_HITL_DECISION_AND_STATUS" for i in report.issues)


def test_escalated_with_reason():
    state = make_state(status="escalated", escalation_reason="Customer very angry")
    report = ValidationReport()
    validate_state_consistancy(state, report)
    log_report(report, "Escalated with reason")
    assert len(report.issues) == 0
