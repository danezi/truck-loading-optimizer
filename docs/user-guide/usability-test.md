# Usability test script: a first plan in under ten minutes

This script checks requirement **ER-02**: a new user, without training, makes a simple load plan
in under ten minutes with the [user guide](en.md) alone. Run it before each release that changes
the main flow, with the guide in the language of each participant ([English](en.md),
[French](fr.md), [German](de.md)). The task card and the vehicle sheet below are in English:
translate them, with the same figures, for participants who do not read English, and set the
app to their language.

Until five sessions have been run and recorded below, ER-02 is prepared, not met.

The automated test `tools/tests/test_user_guide.py` keeps the guide in step with the screens: every
button and field the guide names in bold must exist with that exact text in the app, in all three
languages. This script measures what no automated test can: whether people succeed.

## Participants

- Five people who have never used TLO. At least two should work in logistics (planner, dispatcher
  or loader) and at least one should be a private person with no logistics background.
- No participant is a member of the development team.
- Each participant agrees to take part. Record no names: number the participants P1 to P5. Record
  no screen or voice unless the participant agrees in writing; notes on paper are enough. Keep
  consent forms apart from the results and destroy them once the analysis is done.

## Set-up (by the facilitator, before each session)

1. A test company with an empty fleet and no load list, and an account with the roles **planner**
   and **data manager** for the participant.
2. A laptop with a current browser, the TLO sign-in page open, and the user guide open in a second
   tab, in the participant's language.
3. The task card and the vehicle papers below, printed.
4. A stopwatch.

## Task card (give it to the participant)

> You work for a small transport company. Make a load plan for tomorrow's delivery, using the user
> guide when you need it.
>
> - **Company number, user name and password:** on the slip next to the laptop.
> - **Vehicle:** a rigid truck of 7.5 t with a box body. Its papers are on the next page.
> - **What has to go, all to one customer:**
>   - 4 Euro pallets of drinks, each 120 × 80 × 120 cm and 250 kg;
>   - 20 cartons of paper goods, each 60 × 40 × 40 cm and 15 kg.
> - Name the plan "Delivery test".
>
> Tell us when you think the plan is ready to be loaded, or when you would ask a colleague for
> help.

**Vehicle papers (sheet for the participant).** Rigid truck 7.5 t with box body, "Truck 7.5 t".

| Value | Figure |
| --- | --- |
| Inner length × width × height | 610 × 245 × 240 cm |
| Rear door width × height | 240 × 230 cm |
| Gross vehicle weight | 7,490 kg |
| Empty weight (from the papers) | 4,800 kg |
| Payload | 2,690 kg |
| Front axle (steered): distance from the front wall to its centre, permitted load | −120 cm, 3,300 kg |
| Rear axle (driven): distance from the front wall to its centre, permitted load | 360 cm, 5,500 kg |
| Load when empty, from the weighing slip of the body builder: front, rear | 2,500 kg, 2,300 kg |

The catalogue model "Rigid truck 7.5 t with box body" has no figures yet: whether the participant
starts from it or enters the vehicle from scratch, they type in the figures of this sheet. A
participant who starts from the model must, as the guide says, open the saved vehicle again and
set the empty weight to come from the registration papers; otherwise the plan carries the warning
of an estimated empty weight. Note that as a finding on step 2.

When this script was written, these figures and this load gave a plan with all 24 units and no
error from the independent check, only warnings such as gaps to secure. Compute the plan once
yourself before the first session: if the result differs, the task no longer tests the guide
alone.

## Rules for the facilitator

- Start the stopwatch when the participant has read the task card and touches the laptop.
- Do not help. If the participant asks, answer "What would you do if you were alone?" Note the
  question. A participant who is stuck for two minutes and asks again gets one hint; note it.
- Stop the stopwatch when the plan opens and the participant says what its badge means (for
  example "the rules are met, but someone trained must check it before loading").
- Do not correct the participant during the session. Talk about the experience afterwards.

## Success criteria

A session **succeeds** when, in under 10 minutes and without a hint:

1. the participant signed in, added the vehicle, made and saved the load list, and computed the
   plan;
2. the plan has the expected status, **Rules met**, with all 24 units planned;
3. the participant says that a trained person must approve the plan before loading (AR-07).

ER-02 is met when at least four of the five sessions succeed. Each failure, each hint and each
step that took more than three minutes is a finding: fix the guide or the screen, then test again
with new participants.

## Observation sheet (one per participant)

| Step | Start time | End time | Hint given | Notes (where they hesitated, what they said) |
| --- | --- | --- | --- | --- |
| 1. Sign in | | | | |
| 2. Add the vehicle | | | | |
| 3. Make and save the load list | | | | |
| 4. Compute the plan | | | | |
| 5. Read the result | | | | |
| **Total** | | | | |

After the session, ask:

1. What was the hardest part?
2. Was anything in the guide unclear or missing?
3. Who must approve the plan before loading?
4. Did you see any value that was an estimate? How was it shown? (IA-03)
5. Where would you find the load when empty of each axle?

## Results

| Date | Version | Language | Participant | Profile | Time (min) | Hints | Success |
| --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | |

Keep the filled, anonymised sheets in the project's internal files, not in published release
notes. Do not keep personal data of the participants.
