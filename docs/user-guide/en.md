# User guide

!!! info "Coming with Phase 1"
    The application is being built. This guide will describe, step by step, how to enter a load
    list, choose a vehicle, read the plan and follow the 3D loading guide.

## Follow the loading steps

In the 3D view of a plan, press **Play** or the Space bar to watch the units go in one by one, in
loading order. The arrow keys step forward and back, and the timeline jumps to any step. The faint
box shows where the next unit goes.

For each step, the details panel says:

- where the unit goes, measured from the front wall, the left wall and the floor;
- how it is turned;
- what it rests on;
- which voids to fill and what the check found.

The movement is only an illustration: only the final position is part of the plan.

## Axle loads, centre of gravity and colours

During the steps, the details panel shows the axle loads, the load on board and the centre of
gravity of the load after the current step. In the 3D view a quartered disc marks the centre of
gravity, with a dashed line down to the floor. While loading, these figures are for information:
the check judges the full load and the load left after each stop. If an axle is beyond its limit
or lifts off at a step, the panel says so: do not move the vehicle in that state and have the
loading order checked. For a semi-trailer the figures assume it is coupled to its tractor.

Under **Display → Colours** you can colour the goods by stop, by type of goods, by fragility, or by
load versus capacity: how much each unit carries with the full load, against the limit the check
applies. A legend explains every colour with an icon and a text.

## Check the finished load

The tab **By unit** in the load list shows every unit in loading order, with its weight,
position, orientation and what it rests on. Select a unit there or click it in the 3D view: it is
outlined, what it rests on is outlined thinly, and the rest of the load fades. The details panel
then shows its size as loaded, its weight, what it rests on, what it carries, its neighbours and
the walls it touches, and the mass resting on it against the most it may carry, in kg. The check
also adds a margin for bumps on the road; the panel names it. Select a step number in the panel to
go to that unit, or **Clear selection** to end it. For a refused plan the list shows positions
only: they are not a loading instruction.

Filter the list by stop, by type of goods or for fragile goods only. Fragile means medium or high
fragility, glass, or fragility not declared, as the check then assumes limited stacking. The 3D
view fades what the filters leave out; **Clear filters** ends them. Under **Display**, **Section
from** and **Section to** cut a slice of the load along its length; **End section** shows it all
again. **Top** and **Doors** show the load from above and from the doors.

Without a selected step, **What is left** gives the remaining volume, the remaining weight and
the voids that cannot be used: too small, or out of reach from an opening. The remaining volume
is an upper bound: filling one space can block another. The remaining weight is the payload left;
axle loads and what the goods below may carry limit where it can go, so plan any added item again.

## What TLO will do for you

- **Planners:** compute a safe and legal plan for a vehicle and a list of shipments, with axle
  loads, delivery order and dangerous goods taken into account.
- **Loaders:** follow the plan item by item on a tablet at the loading bay.
- **Private people:** find out which rental van your belongings fit into.

!!! warning "Decision support"
    A load plan must be checked by a trained person before the vehicle leaves. TLO does not
    certify load securing.
