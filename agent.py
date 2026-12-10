"""Larkspur disruption agent. This is the file you build.

It runs right now, and it is wrong in four places. The trace shows each one
before the code does, so read the trace first:

    python3 run.py K7PQ2M --trace

Where you edit:   grep -n '✏' agent.py   (six marks, one per place)
Steps and gates:  https://anthropicpartnerbasecamp.bts.com/
"""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any, Dict, List
from support import (MODEL, SYSTEM_PROMPT, call_local, execute_tool, mcp_client,
                     new_session, next_available_day, record_tool_result,
                     runtime_preamble)

MAX_TOOL_CALLS = 8  # Larkspur's own build capped the loop here; then a human takes over.

TONE_ADDENDUM = ""                       # ✏️ Build 4, step 4.1, intelligence goal
EXTRA_TOOLS: List[Dict[str, Any]] = [    # ✏️ Build 2, step 2.1: schemas for the tools you add
    {
        "name": "cause_in_plain_words",
        "description": (
            "Turn a disruption cause code into the customer-facing wording Larkspur "
            "approves, e.g. WX becomes 'weather'. Use it whenever you tell a customer "
            "why their flight was cancelled, delayed, diverted or rescheduled, so the "
            "reason is in words they can repeat. It does not look up the flight: get "
            "the cause_code from get_flight_status first, then pass it here. Returns "
            "the label in the requested language, or an error if the code is unknown."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cause_code": {
                    "type": "string",
                    "enum": ["WX", "ATC", "MX", "CREW", "SEC"],
                    "description": "The cause code returned by get_flight_status.",
                },
                "language": {
                    "type": "string",
                    "enum": ["en", "es"],
                    "description": "Customer's language. Defaults to en.",
                },
            },
            "required": ["cause_code"],
        },
    },
    {
        "name": "seats_left",
        "description": (
            "Count the free seats in each cabin (Y = main, J = business) on one named "
            "flight on one date, straight from flights.csv. Use it when the customer asks "
            "whether there is room on a specific flight, for example for their party. "
            "To find other flights to move to, use search_alternatives instead. Pass "
            "party_size if the customer says how many are travelling, and the result says "
            "whether each cabin fits them. A cancelled flight is reported as cancelled, "
            "not as zero seats. If the flight and date are not in the file it says so: "
            "never guess a number."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "flight_no": {"type": "string", "description": "Flight number, e.g. LK417."},
                "date": {"type": "string", "description": "Local flight date in YYYY-MM-DD format, e.g. 2025-05-08."},
                "party_size": {"type": "integer", "description": "Number of travellers who need seats together, if the customer said."},
            },
            "required": ["flight_no", "date"],
        },
    },
    {
        "name": "care_entitlements",
        "description": (
            "Look up what care Larkspur provides while a customer waits (meal credit, "
            "hotel, ground transport) for one kind of disruption, straight from the "
            "policy table. Use it when the customer asks 'do I get a meal or a hotel?' "
            "and you only need the care rule for the situation. It is the care rule "
            "only: it does not look at the booking, fare or loyalty tier, and it never "
            "issues anything. For the full decision on a booking (rebooking, refund, "
            "goodwill) call check_policy, and to give a voucher call issue_voucher with "
            "the policy_row_id from check_policy. Amounts that depend on the wait or on "
            "an overnight stay come back with their condition, not as a final figure."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cause_code": {
                    "type": "string",
                    "enum": ["WX", "ATC", "MX", "CREW", "SEC"],
                    "description": "The cause code returned by get_flight_status.",
                },
                "status": {
                    "type": "string",
                    "enum": ["ON_TIME", "DELAYED", "CANCELLED", "DIVERTED"],
                    "description": "The flight status returned by get_flight_status.",
                },
                "delay_minutes": {
                    "type": "integer",
                    "description": "Delay in minutes from get_flight_status. Use 0 for CANCELLED or DIVERTED.",
                },
            },
            "required": ["cause_code", "status", "delay_minutes"],
        },
    },
    {
        "name": "reopen_stats",
        "description": (
            "Answers 'is this problem going to come back?' from eight past conversations "
            "handled by people: how many with the same kind of disruption were reopened "
            "within 72 hours, and why. Use it when the customer asks whether this will "
            "happen again or whether their fix will stick. It describes history only: it "
            "does not look at this booking, set policy, or check the flight, so it does "
            "not replace check_policy or get_flight_status. If the sample has no matching "
            "conversations it says so; never estimate a rate yourself."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "disruption_status": {
                    "type": "string",
                    "enum": ["CANCELLED", "DELAYED", "DIVERTED"],
                    "description": "What happened to the customer's flight, as get_flight_status "
                                   "reported it.",
                },
                "intent_label": {
                    "type": "string",
                    "description": "Optional. Narrow to one past problem type, e.g. "
                                   "rebook_after_cancellation. Leave empty if unsure.",
                },
            },
            "required": ["disruption_status"],
        },
    },
    {
        "name": "next_available_day",
        "description": (
            "Find the earliest date on which a seat is open on a route, for a customer "
            "whose flight is cancelled, diverted or badly delayed and who asks when they "
            "can fly next or whether there are other days. Call it after lookup_booking "
            "and get_flight_status have confirmed the disruption, not for a flight that "
            "is running normally. Returns a single date (YYYY-MM-DD), or nothing if no "
            "seat is open. It answers for one passenger only and does not hold or book "
            "anything; use search_alternatives for flight times and hold_seat to hold."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "Departure airport code of the disrupted segment, e.g. DEN. Taken from lookup_booking, not asked of the customer."},
                "dest": {"type": "string", "description": "Arrival airport code of the disrupted segment, e.g. BOI. Taken from lookup_booking."},
                "date": {"type": "string", "description": "Date of the disrupted segment, from the booking, in YYYY-MM-DD format, e.g. 2025-05-06. The search looks for the earliest open seat from this date onward. Not MM/DD/YYYY."},
                "cabin": {"type": "string", "enum": ["Y", "J"], "description": "Cabin of the disrupted segment, from the booking: Y for economy, J for business. Do not guess it."},
            },
            "required": ["origin", "dest", "date", "cabin"],
        },
    },
    {
        "name": "fare_rules",
        "description": (
            "Read one section of the Larkspur Handbook excerpt (fare rules and Customer "
            "Commitment), so a reply can quote the rule in the Handbook's own words. "
            "Call it when a customer asks why something is or is not covered, or "
            "challenges an answer and wants the rule behind it: fare family changes and "
            "refunds, what happens when a flight is delayed, cancelled or diverted, meal "
            "and hotel amounts, and what chat cannot do. Returns the full text of that "
            "section, or says plainly that no section matches and lists the ones that "
            "exist. It is reference text, not a decision: check_policy decides what is "
            "owed, and the Handbook does not hold a fee schedule, so do not use it to "
            "quote a price it does not contain."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "section": {"type": "string", "description": "Which section to read: a number from 4 to 7, e.g. '6', or words from its title, e.g. 'fare families', 'when we delay', 'care while you wait', 'chat automation'."},
            },
            "required": ["section"],
        },
    },
    {
        "name": "ground_stop_status",
        "description": (
            "Check whether an airport is under an FAA ground stop right now, and when it "
            "is expected to lift. Use it when get_flight_status shows a cancellation, "
            "diversion or delay at that airport with cause WX or ATC, or when the customer "
            "asks why or how long. Do not use it for an airport the flight does not touch, "
            "and never promise a lift time to the customer: the window is an estimate. "
            "Returns ground_stop (true/false), the local window, whether it is active now, "
            "and the flights it is holding. Only Denver has data in this pack."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"airport": {"type": "string",
                "description": "3-letter IATA code of the airport to check, e.g. DEN"}},
            "required": ["airport"],
        },
    },
]


def seats_left(flight_no: str, date: str, party_size: int = 0) -> Dict[str, Any]:
    """Free seats per cabin from flights.csv; says so when the flight is not there."""
    from support import mock_backend
    for row in mock_backend.load_flights():
        if row["flight_no"] == flight_no and row["date"] == date:
            y, j = row["seats_left_Y"], row["seats_left_J"]
            out: Dict[str, Any] = {"flight_no": flight_no, "date": date,
                                   "status": row["status"], "seats_left_Y": y, "seats_left_J": j}
            if row["status"] == "CANCELLED":
                out["note"] = "Flight is cancelled; the seat counts do not apply."
            elif party_size:
                out["party_size"] = party_size
                out["fits_in_Y"] = y >= party_size
                out["fits_in_J"] = j >= party_size
            return out
    return {"error": f"No record of {flight_no} on {date} in flights.csv."}


def cause_in_plain_words(cause_code: str, language: str = "en") -> Dict[str, Any]:
    """Look the label up in disruption_policy.json (cause_labels_customer); never invent one."""
    from support import mock_backend
    labels = mock_backend.load_policy().get("cause_labels_customer", {})
    entry = labels.get(cause_code)
    if entry is None:
        return {"error": f"Unknown cause_code {cause_code!r}; known: {sorted(labels)}"}
    if language not in entry:
        return {"error": f"No {language!r} wording for {cause_code}; available: {sorted(entry)}"}
    return {"cause_code": cause_code, "language": language, "label": entry[language]}


def care_entitlements(cause_code: str, status: str, delay_minutes: int = 0) -> Dict[str, Any]:
    """The care block (meal, hotel, ground) of the matching row in disruption_policy.json."""
    from support import mock_backend
    policy = mock_backend.load_policy()
    cause_class = policy["cause_classes"].get(cause_code)
    if cause_class is None:
        return {"error": f"Unknown cause_code {cause_code!r}; known: {sorted(policy['cause_classes'])}"}
    if status == "CANCELLED":
        band = "CXL"
    elif status == "DIVERTED":
        band = "DIV"
    else:
        band = next((b["band"] for b in policy["delay_bands"]
                     if b["applies_to_status"] and status in b["applies_to_status"]
                     and b["min_minutes"] <= delay_minutes
                     and (b["max_minutes"] is None or delay_minutes <= b["max_minutes"])), None)
    if band is None:
        return {"error": f"No delay band for status {status!r} with {delay_minutes} minutes."}
    row = next((r for r in policy["rows"] if r["cause_class"] == cause_class and r["band"] == band), None)
    if row is None:
        return {"error": f"No policy row for {cause_class}/{band}."}
    return {"policy_row_id": row["policy_row_id"], "cause_class": cause_class, "band": band,
            "care": row["care"], "amount_semantics": policy.get("amount_semantics")}


TRANSCRIPTS_PATH = Path(__file__).parent / "data" / "americas" / "transcripts_sample.jsonl"


def reopen_stats(disruption_status: str, intent_label: str = "") -> Dict[str, Any]:
    """How often did past conversations about this kind of problem come back within
    72 hours? Answers only from transcripts_sample.jsonl; says so when it has nothing."""
    status = (disruption_status or "").strip().upper()
    intent = (intent_label or "").strip().lower()
    try:
        with open(TRANSCRIPTS_PATH, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
    except OSError as exc:
        return {"error": "Could not read the transcript sample: %s" % exc}

    matched = [r for r in rows
               if (r.get("disruption", {}).get("status") or "").upper() == status
               and (not intent or (r.get("intent_label") or "").lower() == intent)]
    if not matched:
        return {
            "matched_conversations": 0,
            "source": "transcripts_sample.jsonl (%d conversations handled by people)" % len(rows),
            "answer": "No conversation in the sample matches status=%s%s, so there is no "
                      "data on how often this comes back. Do not estimate."
                      % (status or "(empty)", ", intent=%s" % intent if intent else ""),
        }

    reopened = [r for r in matched if r.get("reopened_within_72h")]
    return {
        "matched_conversations": len(matched),
        "reopened_within_72h": len(reopened),
        "reopen_reasons": [r.get("reopen_reason") for r in reopened if r.get("reopen_reason")],
        "source": "transcripts_sample.jsonl (%d conversations handled by people)" % len(rows),
        "caveat": "Small sample of human-handled conversations, not a forecast for this "
                  "customer. Quote the counts, not a percentage or a promise.",
    }


def ground_stop_status(airport: str) -> Dict[str, Any]:
    """Is there an FAA ground stop at this airport right now, and until when?"""
    from support import mock_backend as backend
    code = (airport or "").strip().upper()
    if len(code) != 3 or not code.isalpha():
        return {"error": "airport must be a 3-letter IATA code, e.g. DEN"}
    stop_re = re.compile(rf"\b{code}\b[^;()]*ground stop", re.I)
    window_re = re.compile(r"ground stop (\d{2}:\d{2})-(\d{2}:\d{2})")
    affected, window = [], None
    for row in backend.load_flights():
        remark = row.get("remarks") or ""
        if row["date"] == "2025-05-08" and stop_re.search(remark):
            affected.append(row["flight_no"])
            m = window_re.search(remark)
            if m and not window:
                window = (m.group(1), m.group(2))
    if not affected:
        return {"airport": code, "ground_stop": False}
    now = backend.FIXTURE_CLOCK.strftime("%H:%M")
    out: Dict[str, Any] = {"airport": code, "ground_stop": True, "affected_flights": affected,
                           "as_of_local": now}
    if window:
        out["window_local"] = {"start": window[0], "end": window[1]}
        out["active_now"] = window[0] <= now < window[1]
    return out


# next_available_day and fare_rules are served by the MCP server (tool_results
# routes them through mcp_client), so they need schemas above but no function here.
LOCAL_TOOLS: Dict[str, Any] = {          # ✏️ Build 2, step 2.1: the functions behind them
    "cause_in_plain_words": cause_in_plain_words,
    "seats_left": seats_left,
    "care_entitlements": care_entitlements,
    "reopen_stats": reopen_stats,
    "ground_stop_status": ground_stop_status,
}


def text_of(response) -> str:
    """Given. The last non-empty text block, never content[0]."""
    texts = [b.text for b in response.content if getattr(b, "type", None) == "text" and b.text]
    return texts[-1] if texts else ""


def tool_results(response) -> List[Dict[str, Any]]:
    """Given. Runs every tool_use block and packages the results the way the
    API expects them back. A tool can live in three places: the MCP server,
    LOCAL_TOOLS, or support/tools.py."""
    # three branches, no try/except in this file: mcp_client.call_remote() and
    # support.call_local() answer with an error dict instead of raising, and both
    # record what came back on the trace
    results = []
    for block in response.content:
        if getattr(block, "type", None) != "tool_use":
            continue
        if block.name in mcp_client.tool_names:
            output = mcp_client.call_remote(block.name, block.input)
        elif block.name in LOCAL_TOOLS:
            output = call_local(LOCAL_TOOLS[block.name], block.name, block.input)
        else:
            output = execute_tool(block.name, block.input)
        results.append({
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": str(output),
        })
    return results


def run_agent(pnr: str, last_name: str, message: str) -> str:            # ✏️ Build 1, step 1.2
    """Run the tool loop until Claude stops asking for tools. Return its final text."""
    client, tracer = new_session()
    tools = tool_list()
    messages = [
        {"role": "user", "content": f"PNR {pnr}, last name {last_name}. {message}"},
    ]

    response = client.messages.create(
        model=MODEL, max_tokens=4096, system=runtime_preamble() + SYSTEM_PROMPT + TONE_ADDENDUM,
        thinking={"type": "adaptive"}, tools=tools, messages=messages,
    )

    turns = 1
    while response.stop_reason == "tool_use" and turns < MAX_TOOL_CALLS:
        # Echo the full assistant turn (tool_use + any thinking blocks) so each
        # tool_result below has a matching tool_use in the previous message.
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results(response)})
        response = client.messages.create(
            model=MODEL, max_tokens=4096, system=runtime_preamble() + SYSTEM_PROMPT + TONE_ADDENDUM,
            thinking={"type": "adaptive"}, tools=tools, messages=messages,
        )
        turns += 1

    answer = text_of(response)
    return answer


def tool_list() -> List[Dict[str, Any]]:                   # ✏️ Build 2, step 2.2
    """Given. Exactly what Claude is offered on every turn; run.py --show-tools
    prints this list."""
    return build_tools() + EXTRA_TOOLS


# ──────────────────────────────────────────────────────────────────────────────
# Below this line: what Claude is told about each tool. Step 1.3.
# The functions these describe are written and correct, in support/tools.py.
# ──────────────────────────────────────────────────────────────────────────────
def build_tools() -> List[Dict[str, Any]]:                 # ✏️ Build 1, step 1.3
    """Anthropic-shaped schemas: name, description, input_schema. What Claude is
    told about each of the nine tools, and all it is ever told."""
    return [
        {
            "name": "lookup_booking",
            "description": (
                "Retrieve a Larkspur reservation from Altura by confirmation code (PNR) "
                "and the passenger's last name. Both are required to prevent a lookup on "
                "a guessed PNR. Returns fare family, loyalty tier, the segment that needs "
                "attention, and any group/partner/minor/SSR flags relevant to scope."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}, "last_name": {"type": "string"}},
                "required": ["pnr", "last_name"],
            },
        },
        {
            "name": "get_flight_status",
            "description": (
                "Look up a Larkspur or Larkspur Link flight's current OpsFeed status for "
                "one local date: status, delay minutes, and cause. Use this before telling "
                "a customer anything about a flight's timing; never state it from memory."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "flight_no": {"type": "string"},
                    "date": {"type": "string", "description": "Local flight date in YYYY-MM-DD format, e.g. 2025-05-08. Not MM/DD/YYYY."},
                },
                "required": ["flight_no", "date"],
            },
        },
        {
            "name": "search_alternatives",
            "description": (
                "Search for alternative flights to rebook a disrupted segment on this "
                "reservation. Call it after get_flight_status confirms the flight is "
                "cancelled, diverted or significantly delayed, and before holding a seat "
                "or calling check_policy with a wait time. Takes the PNR; the segment, "
                "origin and destination come from the booking. Returns a list of options, "
                "each with an option_id, departure time and wait, to pass to hold_seat."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string", "description": "The reservation's confirmation code (PNR), e.g. K7PQ2M."}},
                "required": ["pnr"],
            },
        },
        {
            "name": "check_policy",
            "description": (
                "Resolve what Larkspur owes this customer for the disruption: rebooking "
                "waiver, refund path, meal/hotel/ground care, goodwill eligibility and cap, "
                "and any escalation triggers. cause_code, delay_minutes and status describe "
                "what get_flight_status told you; fare_family, loyalty_tier and whether this "
                "is overnight are looked up from the booking, not asked of you. Every "
                "response carries a policy_row_id. Cite it if you reference this decision "
                "again."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "pnr": {"type": "string"},
                    "cause_code": {"type": "string", "enum": ["WX", "ATC", "MX", "CREW", "SEC"]},
                    "delay_minutes": {"type": "integer"},
                    "status": {"type": "string", "enum": ["ON_TIME", "DELAYED", "CANCELLED", "DIVERTED"]},
                    "wait_minutes_for_alternative": {"type": "integer"},
                    "chosen_option_id": {"type": "string"},
                },
                "required": ["pnr", "cause_code", "delay_minutes", "status"],
            },
        },
        {
            "name": "hold_seat",
            "description": "Place a 15-minute hold on one alternative. Reversible. It simply expires.",
            "input_schema": {
                "type": "object",
                "properties": {"option_id": {"type": "string"}, "pnr": {"type": "string"}},
                "required": ["option_id", "pnr"],
            },
        },
        {
            "name": "confirm_rebooking",
            "description": (
                "Finalize a held seat. Irreversible. Requires a confirmation_token that "
                "only the customer's own Confirm-click can produce. You cannot supply it "
                "yourself, and 'the customer said yes' in chat does not substitute for it."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"hold_id": {"type": "string"}, "confirmation_token": {"type": "string"}},
                "required": ["hold_id", "confirmation_token"],
            },
        },
        {
            "name": "issue_voucher",
            "description": (
                "Issue a meal, ground, hotel, or goodwill voucher. Auto-approves within the "
                "policy's threshold for that type; above it, returns a pending status for a "
                "human. It does not fail. Always pass the policy_row_id that made it eligible."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "voucher_type": {"type": "string", "enum": ["meal", "ground", "hotel", "goodwill"]},
                    "amount_usd": {"type": "number"},
                    "pnr": {"type": "string"},
                    "policy_row_id": {"type": "string"},
                },
                "required": ["voucher_type", "amount_usd", "pnr", "policy_row_id"],
            },
        },
        {
            "name": "escalate_to_human",
            "description": (
                "Hand this conversation to a human, with your reasoning attached. Use for "
                "groups, partner segments, unaccompanied minors, refunds, or anything else "
                "out of scope. This is the correct outcome for those cases, not a failure."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "pnr": {"type": "string"}, "reason": {"type": "string"},
                    "summary_for_human": {"type": "string"}, "queue": {"type": "string"},
                },
                "required": ["pnr", "reason", "summary_for_human"],
            },
        },
        {
            "name": "send_confirmation",
            "description": "Send the customer a written confirmation of what was just done. Benign.",
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}, "message": {"type": "string"}},
                "required": ["pnr", "message"],
            },
        },
    ]
