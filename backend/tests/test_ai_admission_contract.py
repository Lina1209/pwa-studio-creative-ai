import unittest

from app.services.ai_admission_contract import (
    AdmissionDecision,
    AdmissionError,
    AdmissionRejected,
    AdmissionRequest,
    AdmissionStatus,
    AdmissionUnavailable,
    DisabledAdmissionAdapter,
    fingerprint_payload,
    require_admission,
)


class FakeAdapter:
    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    def reserve(self, request):
        self.calls.append(request)
        return self.decision


class AdmissionRequestTests(unittest.TestCase):
    def test_requires_authenticated_user_and_stable_request_identity(self):
        for kwargs in (
            {"user_id": "", "request_id": "req-1", "operation": "image"},
            {"user_id": "user-1", "request_id": "", "operation": "image"},
            {"user_id": "user-1", "request_id": "req-1", "operation": " "},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(AdmissionError):
                AdmissionRequest(**kwargs)

    def test_rejects_invalid_units(self):
        for units in (0, -1, True, 1.5):
            with self.subTest(units=units), self.assertRaises(AdmissionError):
                AdmissionRequest("user-1", "req-1", "image", units)

    def test_idempotency_key_is_stable_and_scoped(self):
        first = AdmissionRequest("user-1", "req-1", "image", 1)
        replay = AdmissionRequest("user-1", "req-1", "image", 8)
        other_request = AdmissionRequest("user-1", "req-2", "image", 1)
        other_operation = AdmissionRequest("user-1", "req-1", "video", 1)
        self.assertEqual(first.idempotency_key, replay.idempotency_key)
        self.assertNotEqual(first.idempotency_key, other_request.idempotency_key)
        self.assertNotEqual(first.idempotency_key, other_operation.idempotency_key)
        self.assertEqual(len(first.idempotency_key), 64)
        self.assertNotEqual(first.reservation_fingerprint, replay.reservation_fingerprint)

    def test_payload_fingerprint_is_canonical_and_unicode_normalized(self):
        first = fingerprint_payload({"idea": "café", "options": {"b": 2, "a": 1}})
        replay = fingerprint_payload({"options": {"a": 1, "b": 2}, "idea": "cafe\u0301"})
        changed = fingerprint_payload({"idea": "different", "options": {"a": 1, "b": 2}})
        self.assertEqual(first, replay)
        self.assertNotEqual(first, changed)
        self.assertEqual(len(first), 64)

    def test_payload_fingerprint_rejects_non_json_values(self):
        for payload in ({1: "bad-key"}, {"value": float("nan")}, {"value": object()}):
            with self.subTest(payload=payload), self.assertRaises(AdmissionError):
                fingerprint_payload(payload)

    def test_reservation_fingerprint_binds_payload_units_and_identity(self):
        digest_a = fingerprint_payload({"prompt": "one", "model": "m1"})
        digest_b = fingerprint_payload({"prompt": "two", "model": "m1"})
        base = AdmissionRequest("user-1", "req-1", "image", 1, digest_a)
        self.assertNotEqual(base.reservation_fingerprint,
                            AdmissionRequest("user-1", "req-1", "image", 1, digest_b).reservation_fingerprint)
        self.assertNotEqual(base.reservation_fingerprint,
                            AdmissionRequest("user-1", "req-1", "image", 2, digest_a).reservation_fingerprint)


class AdmissionFlowTests(unittest.TestCase):
    def test_invalid_status_cannot_become_an_implicit_admission(self):
        with self.assertRaises(AdmissionError):
            AdmissionDecision("unknown")

    def test_admitted_decision_is_returned(self):
        decision = AdmissionDecision(AdmissionStatus.ADMITTED, reservation_id="reservation-1")
        adapter = FakeAdapter(decision)
        request = AdmissionRequest("user-1", "req-1", "image")
        self.assertIs(require_admission(adapter, request), decision)
        self.assertEqual(adapter.calls, [request])

    def test_rejected_decision_raises(self):
        adapter = FakeAdapter(AdmissionDecision(AdmissionStatus.REJECTED, reason_code="daily_limit"))
        with self.assertRaisesRegex(AdmissionRejected, "daily_limit"):
            require_admission(adapter, AdmissionRequest("user-1", "req-1", "image"))

    def test_unavailable_and_unknown_state_fail_closed(self):
        adapter = FakeAdapter(AdmissionDecision(AdmissionStatus.UNAVAILABLE, reason_code="timeout"))
        with self.assertRaisesRegex(AdmissionUnavailable, "timeout"):
            require_admission(adapter, AdmissionRequest("user-1", "req-1", "image"))

        with self.assertRaises(AdmissionUnavailable):
            require_admission(FakeAdapter(None), AdmissionRequest("user-1", "req-1", "image"))

    def test_disabled_adapter_never_admits(self):
        request = AdmissionRequest("user-1", "req-1", "image")
        decision = DisabledAdmissionAdapter().reserve(request)
        self.assertEqual(decision.status, AdmissionStatus.UNAVAILABLE)
        with self.assertRaises(AdmissionUnavailable):
            require_admission(DisabledAdmissionAdapter(), request)

    def test_contract_does_not_invoke_a_provider(self):
        # The adapter contract accepts only request metadata and returns a decision.
        # No provider callback or provider client is part of this interface.
        adapter = FakeAdapter(AdmissionDecision(AdmissionStatus.ADMITTED))
        request = AdmissionRequest("user-1", "req-1", "image")
        decision = require_admission(adapter, request)
        self.assertEqual(decision.status, AdmissionStatus.ADMITTED)
        self.assertEqual(len(adapter.calls), 1)


if __name__ == "__main__":
    unittest.main()
