# PITCH.md

Six lines and a lever. Your words. The last two are scored.

Built:
Does:
Number:
Safety check:
Next:
Still broken:
Lever: <cost | speed | intelligence>

## Priya asked

Costs:
Wrong:
Runs it:
Left out:

## Most expensive turn

Turn 4 was the most expensive (4,030 tokens in) because every turn resends the whole conversation, so it carried the system prompt, all nine tool schemas and the three earlier tool calls with their results, and the last turn could only cost less than turn 3 if that repeated prefix were prompt-cached (cache_control, so it bills as a cheap cache read, not fresh input) and the tool results trimmed, since the trace shows cache_read 0 on every turn.
