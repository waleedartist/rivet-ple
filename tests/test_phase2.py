import json
from unittest import IsolatedAsyncioTestCase, TestCase

from estimate import check_line
from model_adapter import ModelAdapter, DEFAULT, APPROVED
from test_engine import make_run


class ModelTest(TestCase):
    def config(self, name=DEFAULT, provider="google-cloud", **extra):
        return dict(MODEL_NAME=name, MODEL_API=f"{provider}/{name}",
                    MODEL_BASE_URL="http://gateway/v1", MODEL_API_KEY="dummy", **extra)

    def test_official_default(self):
        config = ModelAdapter.from_env(self.config())
        self.assertEqual(config.name, "gemini-3.8-flash")
        self.assertNotIn("dummy", repr(config))

    def test_approved_configurable(self):
        for model in APPROVED:
            self.assertEqual(ModelAdapter.from_env(self.config(model, RIVET_TARGET=model)).name, model)

    def test_isolation(self):
        for env in [self.config("qwen", "openai-compatible"), self.config("qwen", RIVET_TARGET="qwen"),
                    self.config("gemma-4-26b"), self.config(provider="openai-compatible"),
                    self.config(RIVET_MODE="unknown"), self.config(RIVET_MODE="development"),
                    dict(self.config(), MODEL_BASE_URL="https://api.groq.com/openai/v1"),
                    dict(self.config(), MODEL_API_KEY="")]:
            with self.assertRaises(ValueError):
                ModelAdapter.from_env(env)

    def test_development_explicit(self):
        config = self.config("qwen/example", "openai-compatible", RIVET_MODE="development")
        self.assertEqual(ModelAdapter.from_env(config).name,"qwen/example")


class EstimateTest(IsolatedAsyncioTestCase):
    def test_round_total_once(self):
        result = check_line("25.1,10.1", "0+80", "1+15.20", "LF", "10.05","350")
        self.assertEqual(result["quantity_lf"], "36")
        self.assertEqual(result["difference"], "11.80")

    def test_exact_and_overestimate(self):
        result = check_line("5,15", "1+00", "1+20", "LF", "1.25","30")
        self.assertEqual(result["difference"], "-5.00")

    def test_invalid_inputs(self):
        for value, station, unit in [("3", "0+04", "LF"), ("1", "0+01", "m"),
                ("0", "0+00", "LF"), ("NaN", "0+01", "LF"), ("105", "0+105", "LF")]:
            with self.assertRaises(ValueError):
                check_line(value, "0+00", station, unit, "1", "1")

    async def test_function_tool(self):
        tools = make_run().tools
        args = dict(lengths="5,5.1",start="0+00",end="0+10.1",unit="LF",price="1.30",carried="14.30")
        for worker in (False, True):
            self.assertIn("estimate_line", [s["function"]["name"] for s in tools.schemas(worker)])
            result = await tools.call(dict(name="estimate_line",arguments=json.dumps(args)),worker)
            self.assertEqual(json.loads(result)["difference"],"0.00")
