# When the plan stops (crisis and care)

`scripts/exorcist.py` checks the task and the why-text **before** anything else. If it finds one of these signals it writes `.exorcist/plan.json` with `"crisis": true`, prints `STOP`, and exits with code 3. No demon, no chunks, no check-ins.

## Two levels

**danger**: wanting to die, hurt themselves, not wanting to be here, "no reason to live", "end it all".
Respond to the person, not the task: say you're glad they said it, that the task can wait, and ask if they're safe right now. In the US they can call or text **988** (Suicide & Crisis Lifeline) any time; if they're in danger right now, their local emergency number. Offer to stay and talk. Only come back to the task if they ask.

**struggling**: "can't get out of bed for weeks", "haven't left my room in days", "nothing matters anymore", "I feel hopeless", "can't function", "can't stop crying".
Gently say this sounds bigger than one task, and that it's worth talking to someone: a doctor, a counselor (school counseling centers are free for students), or someone they trust. Mention 988 as an option if it ever gets darker. Ask what would help right now. Offer a plan for the task only if they ask for one after that.

## Not a crisis (normal hyperbole)

"this essay is killing me", "I'd rather die than call him", "my landlord will murder me", "I'm dead" are how people talk about chores. The script doesn't stop for them. If the rest of the message sounds heavy, check in kindly anyway.

## Never

- Never diagnose (ADHD, depression, anxiety, executive dysfunction) or comment on medication.
- Never promise what a hotline will or won't do (who they call, whether it's confidential).
