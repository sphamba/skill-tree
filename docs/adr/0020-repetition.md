# 0020: Repetition of completed concepts

## Context

A learner forgets a concept some time after they complete it. A repetition is most useful shortly before this occurs. Each successful repetition makes the memory last longer. The app must find the date of each repetition, and it must not interrupt the learner who wants to continue in the tree.

## Decision

- The app calls this function "Strengthen". It repeats concepts, not single exercises. Each completed concept has one date.
- [FSRS](https://github.com/open-spaced-repetition/py-fsrs) calculates the date, with its default parameters. A concept is due when the probability that the learner remembers it falls to 90%.
- FSRS has no short learning steps and no random change of the dates here. Thus, the same attempts always give the same date.
- `api/services/repetition.py` calculates the dates from the [completions](0010-data-model.md#completions) each time that the app reads a tree. The database stores no dates and no sessions.
- A concept that is not completed is never due.
- The API returns the due concepts of a subject, with the lowest probability first.

### Sessions and grades

FSRS needs one grade for each session.

- Attempts of the same concept are one session if there is less than one hour between an attempt and the next one.
- Only the first try of each exercise in a session counts, because the learner sees the solution after it.
- All sessions count: the first exercises of a concept, "Strengthen", and "Practice again" before the date.

| Grade | Rule for the first tries |
| --- | --- |
| Again | The average score is below 0.5 |
| Hard | The average score is below 0.8, or the average confidence is below 50% |
| Good | All other results |

"I don't know" has the score 0 and no confidence. The app does not use the grade "easy" of FSRS, because the confidence starts at 100%.

### Days

- FSRS gets the date of the last attempt of a session, without its time. Thus, a concept is due during the full day.
- A day starts at midnight in the time zone of the computer that runs the backend, because the app runs on the computer of the learner.

The table shows the days until the next date, if the learner does each session on its date.

| Sessions | Days after each session |
| --- | --- |
| Good each time | 2, 11, 46, 163 |
| Good three times, again, then good two times | 2, 11, 46, 3, 8, 19 |
| Again, then good two times | 1, 2, 6 |
| Hard each time | 1, 3, 7, 12 |

### Exercises of a repetition

- A repetition has two exercises: those that the learner did not use for the longest time. One of them is in the more difficult half of the exercises of the concept. `startStrengthening()` in `src/session.ts` selects them.
- A failed exercise comes back at the end, as in each [session](0010-data-model.md#exercise-sessions).
- The result proposes the next due concept. There is no daily limit.

### Alternatives

| Alternative | Reason against it |
| --- | --- |
| Fixed intervals | They ignore the results of the learner. |
| SM-2 | A failure removes all progress. FSRS keeps a part of it. |
| One date for each exercise | A concept has five exercises, so the learner would get too many repetitions. |
| A table with the dates | It must change with each attempt, correction and deletion. |

## Consequences

- A change of the rules or of the FSRS parameters applies to all old attempts.
- Old attempts count, so some concepts can be due immediately.
- The correction of an exercise deletes its attempts. The concept is not due until the learner passes the new exercise. The other attempts still count.
- The time to read a tree increases with the number of attempts in the subject.
- If the time zone of the computer changes, a date can move by one day.
