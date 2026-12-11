# How the two replanning conditions divide the work

Method `S5_proposed` (conditions `margin` and `periodic`), m^risk = 2 days, L^per = 5 days, 40 campaigns, 1731 days of campaign in all.

## Which condition brings a solution on

* solutions computed: **1731**
* margin alone: **651** (38%)
* the interval alone: **1074** (62%)
* both on the same day: **6** (0%)

## How far apart the solutions fall

* shortest gap: 1 day(s); gaps of one day: 554
* median gap: 5 days; 90th percentile: 5; longest seen: 53
* gaps shorter than L^per = 5: **651**; exactly 5: **950**; longer: **90**; of those, **0** went past the age limit while a task stood in the window (there should be none)
* read day by day instead: a task there to be decided on, the plan 5 days or more old, and no solution that day: **0**

## How long a task waits once it is inside the window

A task is opened as soon as it is predicted to reach the alarm inside the horizon, which may be well before the window reaches it; the wait counted here runs from the first day the task could have been placed on, which is the day the interval begins to answer for it.

* tasks measured: 2789; median wait **2** days, 90th percentile 4, maximum **6** (the interval is 5 days)
* first solution after the arrival was brought on by `margin`: 347 (12%)
* first solution after the arrival was brought on by `periodic`: 2435 (87%)
* first solution after the arrival was brought on by `both`: 7 (0%)
* opened but never reached by the window while it was on the list: 55
