import unittest

from app.core.config import Settings
from app.services.supabase_generation_settlement_repository import (
    GenerationSettlementCommand,
    GenerationSettlementPersistenceError,
    SupabaseGenerationSettlementRepository,
)


class SupabaseGenerationSettlementRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    def command(self, **changes):
        values = dict(
            job_id="job-1", owner_id="owner-1", settlement_key="settlement-key-0001",
            provider_job_id="provider-job-1", provider_terminal_status="succeeded",
            usage_digest="a" * 64, tariff_snapshot_digest="b" * 64,
            actual_customer_credits=12, provider_cost_micro_usd=350,
            output_sha256="c" * 64, media_asset_id="asset-1",
        )
        values.update(changes)
        return GenerationSettlementCommand(**values)

    def repo(self, response):
        def rpc(name, payload):
            self.calls.append((name, payload))
            if isinstance(response, Exception):
                raise response
            return response
        return SupabaseGenerationSettlementRepository(self.settings, rpc_call=rpc)

    def test_success_and_exact_replay_outcomes_are_returned(self):
        for response, expected in (("captured", "captured"), (["already_settled"], "already_settled")):
            self.calls.clear()
            result = self.repo(response).settle(self.command())
            self.assertEqual(result, expected)
            name, payload = self.calls[0]
            self.assertEqual(name, "settle_generation_job")
            self.assertEqual(payload["p_job_id"], "job-1")
            self.assertEqual(payload["p_usage_is_estimated"], False)
            self.assertEqual(payload["p_actual_customer_credits"], 12)

    def test_confirmed_zero_usage_failure_is_sent_without_output(self):
        command = self.command(
            provider_terminal_status="failed", actual_customer_credits=0,
            provider_cost_micro_usd=0, output_sha256=None, media_asset_id=None,
        )
        self.assertEqual(self.repo("released").settle(command), "released")
        self.assertIsNone(self.calls[0][1]["p_output_sha256"])

    def test_rejects_estimated_usage_and_malformed_command_before_rpc(self):
        with self.assertRaises(ValueError):
            self.command(usage_is_estimated=True)
        with self.assertRaises(ValueError):
            self.command(usage_digest="not-a-digest")
        self.assertEqual(self.calls, [])

    def test_conflicts_and_unknown_outcomes_fail_closed(self):
        for response in ("settlement_conflict", "provider_or_job_state_conflict",
                         "hold_or_tariff_conflict", "wallet_account_missing",
                         "job_not_found", "hold_not_found", "unexpected"):
            with self.subTest(response=response):
                with self.assertRaises(GenerationSettlementPersistenceError):
                    self.repo(response).settle(self.command())

    def test_transport_error_is_normalized(self):
        with self.assertRaises(GenerationSettlementPersistenceError):
            self.repo(OSError("do not expose transport details")).settle(self.command())

    def test_missing_service_configuration_fails_closed(self):
        repo = SupabaseGenerationSettlementRepository(Settings())
        with self.assertRaises(GenerationSettlementPersistenceError):
            repo.settle(self.command())


if __name__ == "__main__":
    unittest.main()
