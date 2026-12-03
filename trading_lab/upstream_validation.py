"""FinMem Guardrails boundary port: native schema and at most one schema reask.

Replaces incompatible Guardrails 0.3 serialization/reask machinery, not FinMem's
retrieval, prompts, reflection, decay, promotion or agent step implementation.
"""
import json
from types import SimpleNamespace
import jsonschema


class Guard:
    @classmethod
    def from_pydantic(cls, output_class, prompt, num_reasks=0):
        guard = cls()
        guard.model = output_class
        guard.prompt = prompt
        guard.max_reasks = min(max(int(num_reasks), 0), 1)
        return guard

    def __call__(self, endpoint, prompt_params):
        schema = self.model.model_json_schema()
        prompt = self.prompt.replace("${investment_info}", prompt_params["investment_info"]).replace(
            "${gr.complete_json_suffix_v2}", "Return JSON matching this schema: " + json.dumps(schema))
        outputs = []
        for attempt in range(self.max_reasks + 1):
            text = endpoint(prompt, validation_reask=True) if attempt else endpoint(prompt)
            outputs.append(text)
            try:
                result = json.loads(text)
                jsonschema.validate(result, schema)
                result = self.model.model_validate(result).model_dump()
            except (ValueError, jsonschema.ValidationError) as exc:
                if hasattr(endpoint, "report_validation"):
                    endpoint.report_validation(False, str(exc))
                if attempt >= self.max_reasks:
                    self.history = [SimpleNamespace(raw_outputs=outputs)]
                    # Match the authors' Guardrails contract. Their unchanged
                    # trading_reflection function supplies the labelled HOLD
                    # failure policy; this validator does not invent an action.
                    return SimpleNamespace(validated_output=None,
                        reask=SimpleNamespace(fail_results=[SimpleNamespace(error_message=str(exc))]))
                # Same observation/schema, plus explicit validation feedback.
                # The model supplies the corrected response; no action/ID is fabricated.
                prompt += "\nThe preceding response failed schema validation. Return a corrected JSON object using only the supplied evidence and allowed IDs.\nPrevious response:\n" + text + "\nValidation error:\n" + str(exc)
                continue
            if hasattr(endpoint, "report_validation"):
                endpoint.report_validation(True, None)
            self.history = [SimpleNamespace(raw_outputs=outputs)]
            return SimpleNamespace(validated_output=result)
