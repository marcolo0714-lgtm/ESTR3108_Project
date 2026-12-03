"""Validate bounded schema correction without any network or model calls."""
import importlib.util
import unittest

AVAILABLE = importlib.util.find_spec("jsonschema") and importlib.util.find_spec("pydantic")
if AVAILABLE:
    import jsonschema
    from pydantic import BaseModel, Field
    from trading_lab.upstream_validation import Guard

    class Choice(BaseModel):
        memory_index: int = Field(json_schema_extra={"enum": [5, 10, 22]})


@unittest.skipUnless(AVAILABLE, "Requires upstream schema dependencies")
class BoundedValidation(unittest.TestCase):
    def guard(self, reasks=1):
        return Guard.from_pydantic(Choice, "Evidence: ${investment_info}\n${gr.complete_json_suffix_v2}", reasks)

    def test_valid_response_needs_one_call(self):
        calls = []
        def endpoint(prompt, **kwargs):
            calls.append(kwargs)
            return '{"memory_index":5}'
        result = self.guard()(endpoint, {"investment_info": "provided IDs"})
        self.assertEqual(result.validated_output, {"memory_index": 5})
        self.assertEqual(calls, [{}])

    def test_invalid_citation_is_corrected_by_model_and_original_retained(self):
        calls = []
        replies = ['{"memory_index":2}', '{"memory_index":10}']
        def endpoint(prompt, **kwargs):
            calls.append((prompt, kwargs))
            return replies[len(calls) - 1]
        guard = self.guard()
        result = guard(endpoint, {"investment_info": "provided IDs"})
        self.assertEqual(result.validated_output, {"memory_index": 10})
        self.assertIn('"memory_index":2', calls[1][0])
        self.assertTrue(calls[1][1]["validation_reask"])
        self.assertEqual(guard.history[0].raw_outputs, replies)

    def test_two_invalid_responses_return_native_guardrails_failure_contract(self):
        calls = []
        def endpoint(prompt, **kwargs):
            calls.append(prompt)
            return '{"memory_index":999}'
        result = self.guard(99)(endpoint, {"investment_info": "provided IDs"})
        self.assertIsNone(result.validated_output)
        self.assertIn("999", result.reask.fail_results[0].error_message)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
