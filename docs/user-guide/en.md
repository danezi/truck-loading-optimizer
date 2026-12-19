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

## Load at the dock with a tablet

**Dock mode**, next to the plan's status (or in the command palette, Ctrl+K), opens one step at a
time for the loading bay: a large card with the item, where it goes, how it is turned, what it rests
on and how its voids are secured, the 3D view showing the place, and two large buttons, **Previous**
and **Next**, that work with gloves. The arrow keys step too. After the last item the screen reminds
you to check the load securing before the doors close. **Plan** at the top, and **Back to the plan** at the end, go back to the plan. The screen
stays on while the dock mode is open, where the browser allows it.

**Without a network.** A plan that is open stays on the screen with all its steps when the network
drops: the badge at the top says **No network**. Computing and saving wait until the network is
back. Do not reload the page while offline: for your data's safety TLO keeps no plan on the device,
so after a reload you need the network to sign in and open the plan again. You can install TLO on
the tablet's home screen (in the browser's menu: **Install app** or **Add to Home Screen**): it
then opens in its own window, also without a network.

## Which van do I need?

**Rent a van** in the menu helps when you move house or carry your own things. Choose the list of
your things (common things such as moving boxes or a washing machine are ready to pick, with
typical sizes), then the vehicles you can rent, and tell us whether you may drive trucks up to
7.5 t. **Find my vehicle** shows the smallest vehicle that takes everything and how much of its
space it fills, the smallest one your licence allows when that is a different one, and two trips
in a smaller vehicle with what goes in each trip. A vehicle your licence may not cover carries a
warning: ask the rental company before you book. **Show me how to load it** opens the steps on
your phone in everyday words: where each thing goes, how it stands, what it stands on and what to
do, such as filling a gap with full boxes or blankets, or holding it with a strap hooked to the
rings. At the end you get checks for before you drive off. Typical sizes are estimates: check that
each thing really fits. These are tips, not a guarantee: as the driver, you are responsible for a
safe load.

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

## Use the free space

The tab **Free space** in the load list shows the usable free spaces of a finished load, ranked:
first those reached directly from an opening, then by size. Each gives its size, whether it is
on the floor or on top of the load, and how much an item in it may weigh. Spaces that may take
no load are listed apart, as volume only. The weight is an estimate of the optimizer for an item
resting on the whole marked area: on top of the load it often holds on part of the space only,
and the text then gives the size of that area, which glows inside the space. Every item you add
is checked against all rules of the plan; its load securing must still be checked by a trained
person. The space you choose glows in the 3D view with its size; by default it is the first
space that may take a load.

**Gaps to secure** lists the voids the check wants secured, each with its step and the measure,
for example a dunnage bag or wedges, bracing, a locking bar, a timber beam, chocks, direct
lashing or moving units. Select a step to see its unit.

Under **Add an item**, choose one more piece of an article on board or a piece the plan left
out, then **Find places**. Every place offered has passed the check with the item. Choose one to
see it as a ghost in the 3D view, then **Load it here**: the plan with the item is checked again
and saved as a new plan, which opens with a link back to the first one. Nothing already loaded
moves, and the first plan stays as it is. If the check refuses the plan with the item, nothing
is loaded and the panel says so. Only
planners can add items. To add a new article, change the load list.

## What TLO will do for you

- **Planners:** compute a safe and legal plan for a vehicle and a list of shipments, with axle
  loads, delivery order and dangerous goods taken into account.
- **Loaders:** follow the plan item by item on a tablet at the loading bay.
- **Private people:** find out which rental van your belongings fit into.

!!! warning "Decision support"
    A load plan must be checked by a trained person before the vehicle leaves. TLO does not
    certify load securing.
