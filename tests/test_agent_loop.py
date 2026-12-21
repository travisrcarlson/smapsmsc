"""The agent's loop, run with a scripted stand-in model: no key, no library and no call to OpenAI."""
import json
import subprocess
import sys

import pytest

pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import ROOT, agent  # noqa: E402
from intake.cases import Case  # noqa: E402

EURO = chr(0x20AC)
PAGE = (f"Kerstconcert in de Grote Zaal\nZondag 20 december 2026. Aanvang 20:00 uur, zaal open 19:30.\n"
        f"Theater aan het Spui, Spui 187, Den Haag\nKaarten {EURO} 12,50 en {EURO} 20,00\n"
        + "Welkom in ons theater aan het plein. " * 20)
DAY = {"field": "day", "value": "2026-12-20", "quote": "Zondag 20 december 2026"}
TIME = {"field": "time", "value": "20:00", "quote": "Aanvang 20:00 uur"}
FIND = ("find_on_page", {"words": "Kerstconcert"})
PASS = ("submit", {"verdict": "pass", "field": "none", "value": "", "reason": "none", "note": "The page agrees."})
HOLD = ("submit", {"verdict": "hold", "field": "none", "value": "", "reason": "page_unclear", "note": "Unclear."})
FIX = ("submit", {"verdict": "fix", "field": "time", "value": "20:00", "reason": "none", "note": "The page says 20:00."})


def case(text=PAGE, why="model", **listing):
    base = {"title": "Kerstconcert in de Grote Zaal", "venue": "Theater aan het Spui", "address": "Spui 187",
            "town": "Den Haag", "days": ["2026-12-20"], "start_time": "20:00", "end_time": None, "price_min": 12.5,
            "price_max": 20.0}
    base.update(listing)
    return Case(listing_id="101", kind="unchanged", listing=base, why=why, text=text, page_title="Kerstconcert",
                read_on="2026-12-16", shared_by=1, ended_elsewhere=False, others=[], doubles=[], truth=None)


def run(turns, a_case=None, usage=None, **kw):
    client = agent.StandInModel(turns, usage=usage)
    session, trace, used, stats = agent.run_agent(a_case or case(), client, **kw)
    return session, trace, used, stats, client


def test_a_scripted_pass_ends_in_two_model_calls():
    session, trace, used, stats, client = run([[FIND, ("record", DAY), ("record", TIME)], [PASS]])
    assert session.final["verdict"] == "pass" and session.final["supported"] is True and session.final["fallback"] is False
    assert (stats["model_calls"], stats["tool_calls"], stats["error"]) == (2, 4, "") and client.calls == 2
    assert [e["event"] for e in trace] == ["start", "model", "tool", "tool", "tool", "model", "tool", "end"]
    assert trace[0]["message"] == agent.opening_message(case()) and trace[0]["model"] == agent.MODEL
    assert trace[2]["name"] == "find_on_page" and trace[2]["result"]["found"] >= 1
    assert trace[-1]["final"] == session.final and trace[-1]["stats"] == stats and stats["seconds"] >= 0
    assert used == {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0}
    outputs = [i for i in client.seen[1]["input"] if isinstance(i, dict) and i.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outputs] == ["standin_1_0", "standin_1_1", "standin_1_2"]     # every call is answered
    assert all(isinstance(json.loads(o["output"]), dict) for o in outputs)


def test_a_scripted_fix_gives_the_field_and_value():
    session, _, _, stats, _ = run([[("record", TIME)], [FIX]], case(start_time="19:00"))
    assert (session.final["verdict"], session.final["field"], session.final["value"]) == ("fix", "time", "20:00")
    assert stats["model_calls"] == 2 and session.vetoes == []


def test_after_a_veto_the_agent_may_answer_again():
    session, trace, _, stats, _ = run([[FIX], [("record", TIME)], [FIX]], case(start_time="19:00"))
    assert len(session.vetoes) == 1 and session.vetoes[0]["step"] == 1 and session.final["verdict"] == "fix"
    assert stats["model_calls"] == 3 and trace[2]["result"]["accepted"] is False


def test_the_step_limit_ends_in_a_fallback_hold():
    session, trace, _, stats, client = run([[FIND]] * 20)
    assert agent.MAX_STEPS == 12 and stats["model_calls"] == 12 == client.calls and stats["tool_calls"] == 12
    assert session.final["verdict"] == "hold" and session.final["fallback"] is True
    assert "12 model calls" in session.final["note"] and stats["error"] == "" and trace[-1]["event"] == "end"
    short, _, _, short_stats, _ = run([[FIND]] * 20, max_steps=3)
    assert short_stats["model_calls"] == 3 and short.final["fallback"] is True


def test_the_agent_is_told_its_turns_and_sees_them_run_out():
    _, trace, _, _, client = run([[FIND]] * 20)
    assert "You have 12 turns in all" in trace[0]["message"] == client.seen[0]["input"][0]["content"]
    left = {event["step"]: event["result"].get("turns_left") for event in trace if event["event"] == "tool"}
    assert left == {**{step: None for step in range(1, 9)}, 9: 3, 10: 2, 11: 1, 12: None}
    last = [event["result"] for event in trace if event["event"] == "tool" and event["step"] == 11][0]
    assert "last" in last["hurry"]
    _, short, _, _, _ = run([[FIND]] * 20, max_steps=3)
    assert "You have 3 turns in all" in short[0]["message"]
    assert [e["result"].get("turns_left") for e in short if e["event"] == "tool"] == [2, 1, None]


def test_an_api_error_ends_in_a_fallback_hold_and_is_marked():
    class APIConnectionError(Exception):
        pass

    session, trace, _, stats, client = run([[FIND], APIConnectionError("Connection error.")])
    assert stats["error"] == "APIConnectionError: Connection error." and stats["model_calls"] == 1 and client.calls == 2
    assert session.final["verdict"] == "hold" and session.final["fallback"] is True and "error" in session.final["note"]
    assert [e["event"] for e in trace][-2:] == ["error", "end"]


def test_text_without_a_tool_call_gets_a_nudge():
    session, _, _, stats, client = run([[], [HOLD]])
    assert stats["model_calls"] == 2 and session.final["verdict"] == "hold" and session.final["fallback"] is False
    assert client.seen[1]["input"][-1] == {"role": "user", "content": agent.NUDGE}
    assert "submit" in agent.NUDGE
    silent, _, _, silent_stats, _ = run([])                                  # a model that never calls a tool
    assert silent_stats["model_calls"] == 12 and silent.final["fallback"] is True


def test_arguments_that_are_not_json_are_answered():
    session, trace, _, stats, client = run([[("find_on_page", "{not json"), ("read_around", "[1, 2]")], [HOLD]])
    assert "JSON" in trace[2]["result"]["error"] and "JSON" in trace[3]["result"]["error"]
    assert len(session.tool_errors) == 2 and session.final["verdict"] == "hold" and stats["tool_calls"] == 3
    answered = [i for i in client.seen[1]["input"] if isinstance(i, dict) and i.get("type") == "function_call_output"]
    assert len(answered) == 2


def test_the_request_is_p6s():
    items = [{"role": "user", "content": "x"}]
    request = agent.model_request(items)
    assert request == {"model": "gpt-6-luna", "instructions": agent.SYSTEM_PROMPT, "input": items, "tools": agent.TOOLS,
                       "store": False, "max_output_tokens": 8000, "reasoning": {"effort": "medium"},
                       "include": ["reasoning.encrypted_content"]}
    assert len(request["tools"]) == 6 and (agent.MODEL, agent.REASONING_EFFORT) == ("gpt-6-luna", "medium")
    _, _, _, _, client = run([[HOLD]])
    assert client.seen[0]["store"] is False and client.seen[0]["input"][0] == {"role": "user",
                                                                                 "content": agent.opening_message(case())}


def test_tokens_are_summed_and_costed():
    assert agent.PRICES == {"gpt-6-luna": {"input": 0.10, "cache_write": 0.125, "output": 0.50}}
    assert agent.run_cost({"input_tokens": 1_000_000, "output_tokens": 1_000_000}) == 0.625
    assert agent.run_cost({"input_tokens": 12_000, "output_tokens": 3_000}) == 0.003
    assert agent.run_cost({"input_tokens": 1, "output_tokens": 1}, model="another-model") is None
    a_call = {"input_tokens": 1000, "output_tokens": 200, "input_tokens_details": {"cached_tokens": 300, "cache_write_tokens": 500},
              "output_tokens_details": {"reasoning_tokens": 120}}
    _, trace, used, _, _ = run([[FIND], [HOLD]], usage=a_call)
    assert used == {"input_tokens": 2000, "cached_tokens": 600, "cache_write_tokens": 1000, "output_tokens": 400,
                    "reasoning_tokens": 240}
    assert trace[1]["usage"] == a_call and trace[-1]["usage"] == used


def test_a_run_that_has_reached_its_budget_ends_in_a_fallback_hold():
    costly = {"input_tokens": 150_000, "output_tokens": 10_000}               # USD 0.02375 a call
    session, _, used, stats, client = run([[FIND]] * 20, usage=costly)
    assert agent.RUN_BUDGET_USD == 0.025 and stats["model_calls"] == 2 == client.calls
    assert session.final["fallback"] is True and "budget" in session.final["note"] and stats["error"] == ""
    assert agent.run_cost(used) == 0.0475 < 0.06
    cheap = {"input_tokens": 2_000, "output_tokens": 500}
    _, _, _, cheap_stats, _ = run([[FIND]] * 20, usage=cheap)
    assert cheap_stats["model_calls"] == 12


def test_a_seventh_tool_call_in_one_turn_is_answered_with_an_error():
    session, trace, _, stats, client = run([[FIND] * 8, [HOLD]])
    assert agent.CALLS_A_TURN == 6 and stats["tool_calls"] == 7
    tools = [e for e in trace if e["event"] == "tool"]
    assert [("found" in e["result"]) for e in tools[:8]] == [True] * 6 + [False] * 2
    assert all("error" in e["result"] and "6" in e["result"]["error"] for e in tools[6:8])
    answered = [i for i in client.seen[1]["input"] if isinstance(i, dict) and i.get("type") == "function_call_output"]
    assert len(answered) == 8 and len(session.tool_errors) == 2 and session.final["verdict"] == "hold"


def test_a_key_in_an_error_is_redacted():
    class AuthenticationError(Exception):
        pass

    secret = "sk-proj-abcdEFGH1234_5678-90"
    session, trace, _, stats, _ = run([AuthenticationError(f"Incorrect API key provided: {secret}. Find your key online.")])
    assert stats["error"].startswith("AuthenticationError: ") and "sk-[redacted]" in stats["error"]
    for holder in (stats["error"], json.dumps(trace), session.final["note"]):
        assert "abcdEFGH" not in holder and secret not in holder
    assert agent.redact("key sk-abc123def456 here, and sk-****7890") == "key sk-[redacted] here, and sk-[redacted]"
    assert agent.redact("no key here") == "no key here"


def test_reasoning_items_go_back_to_the_model_but_not_into_the_trace():
    class Thinking(agent.StandInModel):
        def create(self, **request):
            response = super().create(**request)
            response.output.insert(0, {"type": "reasoning", "id": "rs_1", "encrypted_content": "c2VjcmV0"})
            return response

    client = Thinking([[FIND], [HOLD]])
    _, trace, _, _ = agent.run_agent(case(), client)
    assert {"type": "reasoning", "id": "rs_1", "encrypted_content": "c2VjcmV0"} in client.seen[1]["input"]
    assert trace[1]["output"][0] == {"type": "reasoning", "id": "rs_1", "encrypted_content": "[omitted]"}


def test_a_tool_call_without_a_name_is_answered_not_raised():
    class Odd(agent.StandInModel):
        def create(self, **request):
            response = super().create(**request)
            if self.calls == 1:
                response.output.append({"type": "function_call", "arguments": "{}"})      # no name and no call_id
            return response

    client = Odd([[FIND], [HOLD]])
    session, trace, _, stats = agent.run_agent(case(), client)
    assert session.final["verdict"] == "hold" and session.final["fallback"] is False and stats["model_calls"] == 2
    assert len(session.tool_errors) == 1 and "Unknown tool" in session.tool_errors[0]["error"]
    answered = [i for i in client.seen[1]["input"] if isinstance(i, dict) and i.get("type") == "function_call_output"]
    assert len(answered) == 2


def test_the_agent_imports_without_the_openai_library():
    code = ("import sys; sys.modules['openai'] = None; "
            "import intake.agent, intake.verdict, intake.cases; print('imported')")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout.strip() == "imported", done.stderr[-300:]
    for name in ("agent.py", "verdict.py", "cases.py"):
        assert "openai" not in (ROOT / "intake" / name).read_text(encoding="utf-8").replace("OpenAI", "")
